// The service's entry point: reads a command line, checks its form
// (SPEC.md section 5), keeps the current day, calls the other modules, and
// words the replies and error messages of every command that is not a report.

import type { Provider } from "./payments.ts";
import { Catalog, type CatalogFailure } from "./catalog.ts";
import { Customers, type CustomerFailure } from "./customers.ts";
import { rentalPrice } from "./pricing.ts";
import {
  Billing,
  failed,
  succeeded,
  type BalanceFailure,
  type Outcome,
  type Payment,
  type PaymentFailure,
} from "./billing.ts";
import {
  Rentals,
  type CancelFailure,
  type Lateness,
  type ExtendFailure,
  type RentFailure,
  type ReturnFailure,
  type SwapFailure,
} from "./rentals.ts";
import * as reports from "./reports.ts";

export interface Service {
  execute(line: string): Promise<string>;
}

/** Creates the service, with all its state in memory, taking payments through `provider`. */
export function createService(provider: Provider): Service {
  const shop = openShop(provider);
  return {
    async execute(line: string): Promise<string> {
      const parsed = parseLine(line);
      if (!parsed.ok) {
        return errorReply(parsed.failure);
      }
      const { command, args } = parsed.value;
      const reply = await command.run(shop, args);
      return typeof reply === "string" ? reply : errorReply(reply);
    },
  };
}

// ---------------------------------------------------------------------------
// The shop's state

interface Shop {
  /** The current day; only the `day` command changes it, and never back. */
  today: number;
  readonly catalog: Catalog;
  readonly customers: Customers;
  readonly billing: Billing;
  readonly rentals: Rentals;
}

function openShop(provider: Provider): Shop {
  const catalog = new Catalog();
  const customers = new Customers(provider);
  const billing = new Billing(provider, customers);
  const rentals = new Rentals(catalog, customers, billing);
  return { today: 1, catalog, customers, billing, rentals };
}

// ---------------------------------------------------------------------------
// The commands

/** A command's reply: the text on success, or why it failed (and changed nothing). */
type Reply = string | Failure;

interface CommandDefinition {
  /** The command words, then its arguments, exactly as `error usage: ...` shows them. */
  readonly usage: string;
  readonly run: (shop: Shop, args: Args) => Reply | Promise<Reply>;
}

const COMMAND_DEFINITIONS: readonly CommandDefinition[] = [
  {
    usage: "day DAY",
    run: (shop, args) => {
      const day = args.number("DAY");
      if (day < shop.today) {
        return { kind: "dayBefore", day, today: shop.today };
      }
      shop.today = day;
      return `day ${day}`;
    },
  },
  {
    usage: "category add NAME RATE",
    run: (shop, args) => {
      const [name, rate] = [args.name("NAME"), args.number("RATE")];
      return shop.catalog.addCategory(name, rate) ?? `category ${name} rate ${rate}`;
    },
  },
  {
    usage: "category rate NAME RATE",
    run: (shop, args) => {
      const [name, rate] = [args.name("NAME"), args.number("RATE")];
      return shop.catalog.setRate(name, rate) ?? `category ${name} rate ${rate}`;
    },
  },
  {
    usage: "item add CODE CATEGORY",
    run: (shop, args) => {
      const [code, category] = [args.name("CODE"), args.name("CATEGORY")];
      return shop.catalog.addItem(code, category) ?? `item ${code} added to ${category}`;
    },
  },
  {
    usage: "item repair CODE",
    run: (shop, args) => {
      const code = args.name("CODE");
      return shop.catalog.sendToRepair(code) ?? `item ${code} in repair`;
    },
  },
  {
    usage: "item fixed CODE",
    run: (shop, args) => {
      const code = args.name("CODE");
      return shop.catalog.markFixed(code) ?? `item ${code} available`;
    },
  },
  {
    usage: "item retire CODE",
    run: (shop, args) => {
      const code = args.name("CODE");
      return shop.catalog.retire(code) ?? `item ${code} retired`;
    },
  },
  {
    usage: "item found CODE",
    run: (shop, args) => {
      const code = args.name("CODE");
      return shop.catalog.markFound(code) ?? `item ${code} found in repair`;
    },
  },
  {
    usage: "customer add NAME ACCOUNT [BACKUP]",
    run: async (shop, args) => {
      const name = args.name("NAME");
      const failure = await shop.customers.add(name, args.name("ACCOUNT"), args.optionalName("BACKUP"), shop.today);
      return failure ?? `customer ${name} added`;
    },
  },
  {
    usage: "customer account NAME ACCOUNT",
    run: async (shop, args) => {
      const [name, account] = [args.name("NAME"), args.name("ACCOUNT")];
      const failure = await shop.customers.changeAccount(name, account);
      return failure ?? `customer ${name} account ${account}`;
    },
  },
  {
    usage: "customer backup NAME ACCOUNT",
    run: async (shop, args) => {
      const [name, account] = [args.name("NAME"), args.name("ACCOUNT")];
      const failure = await shop.customers.setBackup(name, account);
      return failure ?? `customer ${name} backup ${account}`;
    },
  },
  {
    usage: "customer nobackup NAME",
    run: (shop, args) => {
      const name = args.name("NAME");
      return shop.customers.removeBackup(name) ?? `customer ${name} backup none`;
    },
  },
  {
    usage: "customer show NAME",
    run: (shop, args) => {
      const name = args.name("NAME");
      const customer = shop.customers.find(name);
      if (customer === undefined) {
        return { kind: "unknownCustomer", customer: name };
      }
      return reports.customerDetails(customer, shop.rentals, shop.today);
    },
  },
  {
    usage: "rent CUSTOMER CATEGORY DAYS",
    run: async (shop, args) => {
      const customer = args.name("CUSTOMER");
      const outcome = await shop.rentals.rent(customer, args.name("CATEGORY"), args.number("DAYS"), shop.today);
      return replyFor(outcome, ({ rental, price, payment }) =>
        `rented ${rental.id} ${rental.item} to ${customer} until day ${rental.dueDay} for ${price}` +
        backupText(payment));
    },
  },
  {
    usage: "extend RENTAL DAYS",
    run: async (shop, args) => {
      const outcome = await shop.rentals.extend(args.name("RENTAL"), args.number("DAYS"), shop.today);
      return replyFor(outcome, ({ rental, price, payment }) =>
        `extended ${rental.id} until day ${rental.dueDay} for ${price}` + backupText(payment));
    },
  },
  {
    usage: "return RENTAL [damaged]",
    run: async (shop, args) => {
      const condition = args.has("damaged") ? "damaged" : "intact";
      const outcome = await shop.rentals.returnItem(args.name("RENTAL"), condition, shop.today);
      return replyFor(outcome, ({ rental, lateness, feePaidBy }) => {
        const itemNow = condition === "damaged" ? "in repair" : "available";
        const lines = [`returned ${rental.id} item ${rental.item} ${itemNow}`];
        if (lateness !== undefined) {
          lines.push(lateFeeLine(lateness, feePaidBy));
        }
        return lines.join("\n");
      });
    },
  },
  {
    usage: "lost RENTAL",
    run: (shop, args) => {
      const outcome = shop.rentals.lose(args.name("RENTAL"), shop.today);
      return replyFor(outcome, ({ rental, fee, lateness }) => {
        const lines = [`lost ${rental.id} item ${rental.item} fee ${fee} added to balance`];
        if (lateness !== undefined) {
          lines.push(lateFeeLine(lateness, undefined));
        }
        return lines.join("\n");
      });
    },
  },
  {
    usage: "swap RENTAL",
    run: (shop, args) => {
      const id = args.name("RENTAL");
      return replyFor(shop.rentals.swap(id), ({ oldItem, newItem }) =>
        `swapped ${id} ${oldItem} for ${newItem}`);
    },
  },
  {
    usage: "cancel RENTAL",
    run: async (shop, args) => {
      const id = args.name("RENTAL");
      const outcome = await shop.rentals.cancel(id, shop.today);
      return replyFor(outcome, (refund) => `cancelled ${id} refund ${refund}`);
    },
  },
  {
    usage: "pay CUSTOMER",
    run: async (shop, args) => {
      const customer = args.name("CUSTOMER");
      const outcome = await shop.billing.payBalance(customer, shop.today);
      return replyFor(outcome, ({ amount, payment, owed }) => {
        const stillOwes = owed > 0 ? ` still owes ${owed}` : "";
        return `paid ${amount} by ${customer}${backupText(payment)}${stillOwes}`;
      });
    },
  },
  {
    usage: "waive CUSTOMER AMOUNT",
    run: (shop, args) => {
      const [customer, amount] = [args.name("CUSTOMER"), args.number("AMOUNT")];
      return replyFor(shop.billing.waive(customer, amount), (balance) =>
        `waived ${amount} for ${customer} balance ${balance}`);
    },
  },
  {
    usage: "quote CATEGORY DAYS",
    run: (shop, args) => {
      const [name, days] = [args.name("CATEGORY"), args.number("DAYS")];
      const category = shop.catalog.findCategory(name);
      if (category === undefined) {
        return { kind: "unknownCategory", category: name };
      }
      return `quote ${name} ${days} days ${rentalPrice(category.rate, days)}`;
    },
  },
  { usage: "report items", run: (shop) => reports.itemsReport(shop.catalog) },
  { usage: "report open", run: (shop) => reports.openRentalsReport(shop.rentals, shop.today) },
  { usage: "report categories", run: (shop) => reports.categoriesReport(shop.catalog) },
  { usage: "report customers", run: (shop) => reports.customersReport(shop.customers, shop.rentals) },
  { usage: "report revenue", run: (shop) => reports.revenueReport(shop.billing, shop.customers) },
  { usage: "report ledger", run: (shop) => reports.ledgerReport(shop.billing) },
  {
    usage: "report debtors",
    run: (shop) => reports.debtorsReport(shop.customers, shop.rentals, shop.billing, shop.today),
  },
];

function replyFor<T, F extends Failure>(outcome: Outcome<T, F>, describe: (value: T) => string): Reply {
  return outcome.ok ? describe(outcome.value) : outcome.failure;
}

/** The end of a reply when a charge was taken from the backup account; empty otherwise. */
function backupText(payment: Payment): string {
  return payment.fromBackup ? ` from backup ${payment.account}` : "";
}

/**
 * The second reply line of `return` and `lost` when the rental was overdue:
 * the late fee charged to an account, or added to the balance when `chargedTo` is undefined.
 */
function lateFeeLine(lateness: Lateness, chargedTo: Payment | undefined): string {
  const outcome = chargedTo === undefined ? "added to balance" : `charged${backupText(chargedTo)}`;
  return `late ${lateness.lateDays} days fee ${lateness.fee} ${outcome}`;
}

// ---------------------------------------------------------------------------
// Reading a command line (SPEC.md section 5)

/** Arguments that are numbers; every other argument is a name. */
const NUMBER_ARGUMENTS: ReadonlySet<string> = new Set(["DAY", "RATE", "DAYS", "AMOUNT"]);

/** The first words that need a second word to name the command. */
const COMMAND_GROUPS: ReadonlySet<string> = new Set(["category", "item", "customer", "report"]);

/**
 * An argument of a command, or something that may be left out (written in
 * brackets in the usage): a fixed word such as `[damaged]`, or a name
 * argument such as `[BACKUP]`.
 */
type Parameter =
  | { readonly kind: "name" | "number"; readonly label: string }
  | { readonly kind: "optionalName"; readonly label: string }
  | { readonly kind: "optionalWord"; readonly word: string };

interface Command extends CommandDefinition {
  readonly parameters: readonly Parameter[];
}

/** The commands by their command words, such as `rent` or `category add`. */
const COMMANDS: ReadonlyMap<string, Command> = new Map(
  COMMAND_DEFINITIONS.map((definition) => {
    const words = definition.usage.split(" ");
    const commandWordCount = COMMAND_GROUPS.has(words[0] ?? "") ? 2 : 1;
    const parameters = words.slice(commandWordCount).map(parameterFromUsage);
    return [words.slice(0, commandWordCount).join(" "), { ...definition, parameters }];
  }),
);

function parameterFromUsage(word: string): Parameter {
  const optionalWord = /^\[([a-z]+)\]$/.exec(word);
  if (optionalWord?.[1] !== undefined) {
    return { kind: "optionalWord", word: optionalWord[1] };
  }
  const optionalName = /^\[([A-Z]+)\]$/.exec(word);
  if (optionalName?.[1] !== undefined) {
    return { kind: "optionalName", label: optionalName[1] };
  }
  return { kind: NUMBER_ARGUMENTS.has(word) ? "number" : "name", label: word };
}

/** The checked arguments of a command line, looked up by their label in the usage. */
class Args {
  constructor(
    private readonly names: ReadonlyMap<string, string>,
    private readonly numbers: ReadonlyMap<string, number>,
    private readonly words: ReadonlySet<string>,
  ) {}

  name(label: string): string {
    return mustGet(this.names, label);
  }

  /** A name argument that may have been left out. */
  optionalName(label: string): string | undefined {
    return this.names.get(label);
  }

  number(label: string): number {
    return mustGet(this.numbers, label);
  }

  /** Whether an optional fixed word was given. */
  has(word: string): boolean {
    return this.words.has(word);
  }
}

function mustGet<V>(map: ReadonlyMap<string, V>, label: string): V {
  const value = map.get(label);
  if (value === undefined) {
    throw new Error(`commands: no argument ${label}`);
  }
  return value;
}

type ParseFailure =
  | { readonly kind: "emptyCommand" }
  | { readonly kind: "unknownCommand" }
  | { readonly kind: "usage"; readonly usage: string }
  | { readonly kind: "badNumber"; readonly word: string }
  | { readonly kind: "badName"; readonly word: string };

function parseLine(line: string): Outcome<{ command: Command; args: Args }, ParseFailure> {
  const words = line.split(" ").filter((word) => word !== "");
  if (words.length === 0) {
    return failed({ kind: "emptyCommand" });
  }
  const commandWordCount = COMMAND_GROUPS.has(words[0] ?? "") ? 2 : 1;
  const command = COMMANDS.get(words.slice(0, commandWordCount).join(" "));
  if (command === undefined) {
    return failed({ kind: "unknownCommand" });
  }
  const argumentWords = words.slice(commandWordCount);
  if (!fitsUsage(command.parameters, argumentWords)) {
    return failed({ kind: "usage", usage: command.usage });
  }
  return readArguments(command, argumentWords);
}

/** Whether the number of words fits the parameters, and optional fixed words are exactly those words. */
function fitsUsage(parameters: readonly Parameter[], words: readonly string[]): boolean {
  if (words.length > parameters.length) {
    return false;
  }
  return parameters.every((parameter, index) => {
    const word = words[index];
    switch (parameter.kind) {
      case "optionalWord":
        return word === undefined || word === parameter.word;
      case "optionalName":
        return true;
      case "name":
      case "number":
        return word !== undefined;
    }
  });
}

/** Checks the form of each argument, left to right; the first bad one fails. */
function readArguments(
  command: Command,
  words: readonly string[],
): Outcome<{ command: Command; args: Args }, ParseFailure> {
  const names = new Map<string, string>();
  const numbers = new Map<string, number>();
  const givenWords = new Set<string>();
  for (const [index, word] of words.entries()) {
    const parameter = command.parameters[index];
    if (parameter === undefined) {
      throw new Error("commands: more words than parameters");
    }
    if (parameter.kind === "optionalWord") {
      givenWords.add(word);
    } else if (parameter.kind === "number") {
      const value = numberValue(word);
      if (value === undefined) {
        return failed({ kind: "badNumber", word });
      }
      numbers.set(parameter.label, value);
    } else {
      if (!isName(word)) {
        return failed({ kind: "badName", word });
      }
      names.set(parameter.label, word);
    }
  }
  return succeeded({ command, args: new Args(names, numbers, givenWords) });
}

/** The value of a number argument: 1 to 6 decimal digits, at least 1; undefined if bad. */
function numberValue(word: string): number | undefined {
  if (!/^[0-9]{1,6}$/.test(word)) {
    return undefined;
  }
  const value = Number(word);
  return value >= 1 ? value : undefined;
}

/** A name: 1 to 12 lowercase letters or digits, the first a letter. */
function isName(word: string): boolean {
  return /^[a-z][a-z0-9]{0,11}$/.test(word);
}

// ---------------------------------------------------------------------------
// Error messages

type Failure =
  | ParseFailure
  | { readonly kind: "dayBefore"; readonly day: number; readonly today: number }
  | CatalogFailure
  | CustomerFailure
  | BalanceFailure
  | PaymentFailure
  | RentFailure
  | ExtendFailure
  | ReturnFailure
  | SwapFailure
  | CancelFailure;

function errorReply(failure: Failure): string {
  return `error ${failureMessage(failure)}`;
}

function failureMessage(failure: Failure): string {
  switch (failure.kind) {
    case "emptyCommand":
      return "empty command";
    case "unknownCommand":
      return "unknown command";
    case "usage":
      return `usage: ${failure.usage}`;
    case "badNumber":
      return `bad number ${failure.word}`;
    case "badName":
      return `bad name ${failure.word}`;
    case "dayBefore":
      return `day ${failure.day} is before day ${failure.today}`;
    case "categoryExists":
      return `category ${failure.category} exists`;
    case "unknownCategory":
      return `unknown category ${failure.category}`;
    case "itemExists":
      return `item ${failure.code} exists`;
    case "unknownItem":
      return `unknown item ${failure.code}`;
    case "itemInState":
      return `item ${failure.code} is ${failure.state}`;
    case "noneAvailable":
      return `no ${failure.category} available`;
    case "customerExists":
      return `customer ${failure.customer} exists`;
    case "backupSameAsAccount":
      return "backup must differ from account";
    case "noBackup":
      return `customer ${failure.customer} has no backup`;
    case "unknownCustomer":
      return `unknown customer ${failure.customer}`;
    case "accountInvalid":
      return `account ${failure.account} invalid`;
    case "paymentDeclined":
      return "payment declined";
    case "paymentOverLimit":
      return `payment over limit ${failure.limit}`;
    case "paymentUnavailable":
      return "payment service unavailable";
    case "owesNothing":
      return `customer ${failure.customer} owes nothing`;
    case "owesOnly":
      return `customer ${failure.customer} owes only ${failure.balance}`;
    case "customerOwes":
      return `customer ${failure.customer} owes ${failure.balance}`;
    case "tooManyOpenRentals":
      return `customer ${failure.customer} has ${failure.limit} open rentals`;
    case "unknownRental":
      return `unknown rental ${failure.rental}`;
    case "rentalNotOpen":
      return `rental ${failure.rental} is ${failure.state}`;
    case "rentalOverdue":
      return `rental ${failure.rental} is overdue`;
    case "startedEarlier":
      return `rental ${failure.rental} started on day ${failure.startDay}`;
  }
}
