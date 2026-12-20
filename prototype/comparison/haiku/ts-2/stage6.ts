export type ChargeResult =
  | { status: "ok"; reference: string }
  | { status: "declined" }
  | { status: "unavailable" };

export type RefundResult = { status: "ok" } | { status: "unavailable" };

/** The outside payment system. */
export interface Payments {
  charge(account: string, cents: number): Promise<ChargeResult>;
  refund(reference: string, cents: number): Promise<RefundResult>;
}

export interface Service {
  /** Runs one command and gives the reply. */
  execute(line: string): Promise<string>;
}

interface Product {
  readonly sku: string;
  readonly price: number;
  onHand: number;
}

interface Customer {
  readonly name: string;
  account: string;
  /** Declined payments in a row, over all orders of the customer. */
  declinedPayments: number;
  blocked: boolean;
  /** Cents the customer can spend without a charge. */
  credit: number;
}

/** A product with a number of units, as it is priced. */
interface PricedLine {
  readonly product: Product;
  units: number;
}

interface OrderLine extends PricedLine {
  /** Units of this line given back by returns. */
  returned: number;
}

/** Money taken from the account of the customer. */
interface Charge {
  readonly reference: string;
  readonly cents: number;
}

/** How an order was paid: the total, the store credit used and the charge, if any. */
interface Payment {
  readonly total: number;
  readonly credit: number;
  readonly charge: Charge | undefined;
  readonly day: number;
}

type OrderState =
  | { readonly name: "open" }
  | { readonly name: "expired" }
  | { readonly name: "paid"; readonly payment: Payment }
  | { readonly name: "shipped"; readonly payment: Payment; readonly shippedOn: number }
  | { readonly name: "returned"; readonly payment: Payment; readonly shippedOn: number }
  | { readonly name: "cancelled"; readonly payment?: Payment };

/** What the returns of an order have given back, in cents. */
interface Returns {
  /** All money given back, refunded or credited. */
  givenBack: number;
  /** The part of it refunded on the charge. */
  refunded: number;
}

interface Order {
  readonly id: string;
  readonly customer: Customer;
  readonly lines: OrderLine[];
  /** The day of the last change: creating, a successful add, remove or renew. */
  changedOn: number;
  state: OrderState;
  /** Set by the first return of the order. */
  returns?: Returns;
}

/** The amounts of an order. The order gets either the bulk discount or the order discount, not both. */
interface Amounts {
  readonly goods: number;
  readonly bulkDiscount: number;
  readonly orderDiscount: number;
  readonly total: number;
}

interface SkuUnits {
  readonly sku: string;
  readonly units: number;
}

/** What the sales report needs to know about an event, and when and for whom it happened. */
interface Ledgered {
  readonly day: number;
  readonly customer: string;
}

/** An order that was paid: the units sold and the money taken. */
interface PaidEntry extends Ledgered {
  readonly lines: readonly SkuUnits[];
  readonly charged: number;
  readonly creditUsed: number;
}

/** Units that came back, from a return or from the cancellation of a paid order, and the money given back. */
interface BackEntry extends Ledgered {
  readonly lines: readonly SkuUnits[];
  readonly refunded: number;
  readonly credited: number;
}

/** A refused command; the message is the reply without the leading "error". */
class CommandError extends Error {}

const BULK_UNITS = 10;
const BULK_DISCOUNT_PERCENT = 5;
/** Order discount levels, the highest first: goods from `goods` on get `percent` of goods. */
const ORDER_DISCOUNT_LEVELS = [
  { goods: 10_000, percent: 10 },
  { goods: 5_000, percent: 5 },
];
const OPEN_ORDER_DAYS = 7;
const RETURN_DAYS = 14;
const BLOCK_AFTER_DECLINES = 3;
const MAX_PAYMENT_CALLS = 3;

function percentOf(cents: number, percent: number): number {
  return Math.floor((cents * percent) / 100);
}

function lineValue(line: PricedLine): number {
  return line.units * line.product.price;
}

function bulkDiscount(line: PricedLine): number {
  return line.units >= BULK_UNITS ? percentOf(lineValue(line), BULK_DISCOUNT_PERCENT) : 0;
}

function sum(values: readonly number[]): number {
  return values.reduce((total, value) => total + value, 0);
}

function orderDiscountOn(goods: number): number {
  const level = ORDER_DISCOUNT_LEVELS.find((candidate) => goods >= candidate.goods);
  return level ? percentOf(goods, level.percent) : 0;
}

function amountsOf(lines: readonly PricedLine[]): Amounts {
  const goods = sum(lines.map(lineValue));
  const bulk = sum(lines.map(bulkDiscount));
  const orderDiscount = orderDiscountOn(goods);
  // The larger discount applies; on a tie the bulk discount does.
  const useOrderDiscount = orderDiscount > bulk;
  const bulkDiscounts = useOrderDiscount ? 0 : bulk;
  const orderDiscounts = useOrderDiscount ? orderDiscount : 0;
  return {
    goods,
    bulkDiscount: bulkDiscounts,
    orderDiscount: orderDiscounts,
    total: goods - bulkDiscounts - orderDiscounts,
  };
}

function orderAmounts(order: Order): Amounts {
  return amountsOf(order.lines);
}

function skuUnits(lines: readonly PricedLine[]): SkuUnits[] {
  return lines.map((line) => ({ sku: line.product.sku, units: line.units }));
}

function unitsOf(lines: readonly SkuUnits[], sku: string): number {
  return sum(lines.filter((line) => line.sku === sku).map((line) => line.units));
}

function findLine(order: Order, sku: string): OrderLine | undefined {
  return order.lines.find((line) => line.product.sku === sku);
}

function unitsInOrders(product: Product, orders: readonly Order[]): number {
  return sum(orders.map((order) => findLine(order, product.sku)?.units ?? 0));
}

function reservesStock(order: Order): boolean {
  return order.state.name === "open" || order.state.name === "paid";
}

/** The words that tell what a refund and store credit gave back, if anything. */
function settlementWords(refunded: number, credited: number): string[] {
  const words: string[] = [];
  if (refunded > 0) words.push("refunded", String(refunded));
  if (credited > 0) words.push("credited", String(credited));
  return words;
}

/** The last day on which an open order can still be paid. */
function deadlineOf(order: Order): number {
  return order.changedOn + OPEN_ORDER_DAYS;
}

function wrongState(order: Order): CommandError {
  return new CommandError(`order is ${order.state.name}`);
}

function requireOpen(order: Order): void {
  if (order.state.name !== "open") throw wrongState(order);
}

/** Calls the payment system again at once while it is unavailable, up to the call limit. */
async function callPaymentSystem<Result extends { status: string }>(
  call: () => Promise<Result>,
): Promise<Result> {
  let result = await call();
  for (let calls = 1; calls < MAX_PAYMENT_CALLS && result.status === "unavailable"; calls++) {
    result = await call();
  }
  return result;
}

/** The words of a paid line after the total: the reference of the charge and the credit used. */
function paymentParts(payment: Payment): string[] {
  const parts: string[] = [];
  if (payment.charge) parts.push(payment.charge.reference);
  if (payment.credit > 0) parts.push("credit", String(payment.credit));
  return parts;
}

function requireNotBlocked(customer: Customer): void {
  if (customer.blocked) throw new CommandError("customer is blocked");
}

function customerReply(customer: Customer): string {
  const blocked = customer.blocked ? " blocked" : "";
  return `customer ${customer.name} account ${customer.account}${blocked}`;
}

/** The discount line of `show`, which names the kind of discount that was given. */
function discountLine({ bulkDiscount, orderDiscount }: Amounts): string {
  const discount = bulkDiscount + orderDiscount;
  if (discount === 0) return "discount 0";
  return bulkDiscount > 0 ? `discount ${discount} bulk` : `discount ${discount} order`;
}

/** The data of the shop, with one method for each command. */
class BackOffice {
  private readonly payments: Payments;
  private readonly products = new Map<string, Product>();
  private readonly customers = new Map<string, Customer>();
  private readonly orders = new Map<string, Order>();
  private readonly paidEntries: PaidEntry[] = [];
  private readonly backEntries: BackEntry[] = [];
  private today = 1;

  constructor(payments: Payments) {
    this.payments = payments;
  }

  setDay(day: number): string {
    if (day < this.today) throw new CommandError("day is in the past");
    this.today = day;
    const expired = [...this.orders.values()].filter(
      (order) => order.state.name === "open" && day > deadlineOf(order),
    );
    for (const order of expired) {
      order.state = { name: "expired" };
    }
    return [`day ${day}`, ...expired.map((order) => `expired ${order.id}`)].join("\n");
  }

  createProduct(sku: string, price: number): string {
    if (this.products.has(sku)) throw new CommandError("product exists");
    this.products.set(sku, { sku, price, onHand: 0 });
    return `product ${sku} price ${price}`;
  }

  receive(sku: string, units: number): string {
    const product = this.getProduct(sku);
    product.onHand += units;
    return this.stockReply(product);
  }

  showStock(sku: string): string {
    return this.stockReply(this.getProduct(sku));
  }

  registerCustomer(name: string, account: string): string {
    if (this.customers.has(name)) throw new CommandError("customer exists");
    const customer: Customer = {
      name,
      account,
      declinedPayments: 0,
      blocked: false,
      credit: 0,
    };
    this.customers.set(name, customer);
    return customerReply(customer);
  }

  replaceAccount(name: string, account: string): string {
    const customer = this.getCustomer(name);
    customer.account = account;
    return customerReply(customer);
  }

  storeCredit(name: string): string {
    const customer = this.getCustomer(name);
    return `credit ${customer.name} ${customer.credit}`;
  }

  unblockCustomer(name: string): string {
    const customer = this.getCustomer(name);
    if (!customer.blocked) throw new CommandError("customer is not blocked");
    customer.blocked = false;
    customer.declinedPayments = 0;
    return `customer ${customer.name} unblocked`;
  }

  createOrder(customerName: string): string {
    const customer = this.getCustomer(customerName);
    requireNotBlocked(customer);
    const id = `o${this.orders.size + 1}`;
    this.orders.set(id, {
      id,
      customer,
      lines: [],
      changedOn: this.today,
      state: { name: "open" },
    });
    return `order ${id} open`;
  }

  addToOrder(orderId: string, sku: string, units: number): string {
    const order = this.getOrder(orderId);
    requireNotBlocked(order.customer);
    const product = this.getProduct(sku);
    requireOpen(order);
    const free = this.freeUnits(product);
    if (units > free) throw new CommandError(`only ${free} free`);

    let line = findLine(order, sku);
    if (line) {
      line.units += units;
    } else {
      line = { product, units, returned: 0 };
      order.lines.push(line);
    }
    order.changedOn = this.today;
    return `order ${order.id} ${sku} ${line.units} total ${orderAmounts(order).total}`;
  }

  removeFromOrder(orderId: string, sku: string): string {
    const order = this.getOrder(orderId);
    requireOpen(order);
    const line = findLine(order, sku);
    if (!line) throw new CommandError("no such line");

    order.lines.splice(order.lines.indexOf(line), 1);
    order.changedOn = this.today;
    return `order ${order.id} total ${orderAmounts(order).total}`;
  }

  renewOrder(orderId: string): string {
    const order = this.getOrder(orderId);
    requireNotBlocked(order.customer);
    if (order.state.name !== "expired") throw wrongState(order);
    for (const line of order.lines) {
      const free = this.freeUnits(line.product);
      if (line.units > free) throw new CommandError(`only ${free} free`);
    }

    order.state = { name: "open" };
    order.changedOn = this.today;
    return `order ${order.id} open`;
  }

  async pay(orderId: string): Promise<string> {
    const order = this.getOrder(orderId);
    const { customer } = order;
    requireNotBlocked(customer);
    requireOpen(order);
    if (order.lines.length === 0) throw new CommandError("order has no lines");

    const total = orderAmounts(order).total;
    const credit = Math.min(customer.credit, total);
    const cents = total - credit;
    let charge: Charge | undefined;
    if (cents > 0) {
      const result = await callPaymentSystem(() => this.payments.charge(customer.account, cents));
      if (result.status === "unavailable") throw new CommandError("payment unavailable");
      if (result.status === "declined") {
        customer.declinedPayments += 1;
        if (customer.declinedPayments < BLOCK_AFTER_DECLINES) {
          throw new CommandError("payment declined");
        }
        customer.blocked = true;
        throw new CommandError("payment declined, customer blocked");
      }
      charge = { reference: result.reference, cents };
    }

    customer.declinedPayments = 0;
    customer.credit -= credit;
    const payment: Payment = { total, credit, charge, day: this.today };
    order.state = { name: "paid", payment };
    this.paidEntries.push({
      day: this.today,
      customer: customer.name,
      lines: skuUnits(order.lines),
      charged: charge?.cents ?? 0,
      creditUsed: credit,
    });
    return ["paid", order.id, String(total), ...paymentParts(payment)].join(" ");
  }

  ship(orderId: string): string {
    const order = this.getOrder(orderId);
    if (order.state.name !== "paid") throw wrongState(order);

    for (const line of order.lines) {
      line.product.onHand -= line.units;
    }
    order.state = { name: "shipped", payment: order.state.payment, shippedOn: this.today };
    return `shipped ${order.id}`;
  }

  async returnUnits(orderId: string, sku: string, units: number): Promise<string> {
    const order = this.getOrder(orderId);
    const { state } = order;
    if (state.name !== "shipped") throw wrongState(order);
    if (this.today > state.shippedOn + RETURN_DAYS) {
      throw new CommandError("return period is over");
    }
    const line = findLine(order, sku);
    if (!line) throw new CommandError("no such line");
    const left = line.units - line.returned;
    if (units > left) throw new CommandError(`only ${left} left to return`);

    line.returned += units;
    line.product.onHand += units;
    const returns = order.returns ?? { givenBack: 0, refunded: 0 };
    order.returns = returns;

    const keptTotal = amountsOf(
      order.lines.map((kept) => ({ product: kept.product, units: kept.units - kept.returned })),
    ).total;
    const amount = Math.max(0, state.payment.total - returns.givenBack - keptTotal);
    const { charge } = state.payment;
    const refundable = (charge?.cents ?? 0) - returns.refunded;
    const refunded = charge ? await this.refundCharge(charge, Math.min(amount, refundable)) : 0;
    const credited = amount - refunded;
    returns.givenBack += amount;
    returns.refunded += refunded;
    order.customer.credit += credited;

    this.backEntries.push({
      day: this.today,
      customer: order.customer.name,
      lines: [{ sku, units }],
      refunded,
      credited,
    });
    if (order.lines.every((each) => each.returned === each.units)) {
      order.state = { name: "returned", payment: state.payment, shippedOn: state.shippedOn };
    }
    const words = ["returned", order.id, sku, String(units)];
    return [...words, ...settlementWords(refunded, credited)].join(" ");
  }

  /** Refunds up to `cents` on a charge. Gives 0 back when the payment system stays unavailable. */
  private async refundCharge(charge: Charge, cents: number): Promise<number> {
    if (cents === 0) return 0;
    const refund = await callPaymentSystem(() => this.payments.refund(charge.reference, cents));
    return refund.status === "ok" ? cents : 0;
  }

  async cancel(orderId: string): Promise<string> {
    const order = this.getOrder(orderId);
    switch (order.state.name) {
      case "open":
        order.state = { name: "cancelled" };
        return `cancelled ${order.id}`;
      case "paid": {
        const { payment } = order.state;
        const { charge } = payment;
        const refunded = charge ? await this.refundCharge(charge, charge.cents) : 0;
        const credited = payment.credit + (charge?.cents ?? 0) - refunded;
        order.customer.credit += credited;
        order.state = { name: "cancelled", payment };
        this.backEntries.push({
          day: this.today,
          customer: order.customer.name,
          lines: skuUnits(order.lines),
          refunded,
          credited,
        });
        return ["cancelled", order.id, ...settlementWords(refunded, credited)].join(" ");
      }
      case "expired":
      case "shipped":
      case "returned":
      case "cancelled":
        throw wrongState(order);
    }
  }

  showOrder(orderId: string): string {
    const order = this.getOrder(orderId);
    const amounts = orderAmounts(order);
    const reply = [
      `order ${order.id} ${order.customer.name} ${order.state.name}`,
      ...order.lines.map(
        (line) =>
          `${line.product.sku} ${line.units} at ${line.product.price} = ${lineValue(line)}` +
          (line.returned > 0 ? ` returned ${line.returned}` : ""),
      ),
      `goods ${amounts.goods}`,
      discountLine(amounts),
      `total ${amounts.total}`,
    ];
    const payment = "payment" in order.state ? order.state.payment : undefined;
    if (payment) {
      const paidWords = ["paid", String(payment.total), ...paymentParts(payment)];
      reply.push([...paidWords, "day", String(payment.day)].join(" "));
    }
    if (order.state.name === "open") {
      reply.push(`deadline day ${deadlineOf(order)}`);
    }
    if (order.returns) {
      reply.push(`given back ${order.returns.givenBack}`);
    }
    return reply.join("\n");
  }

  reportSales(from: number, to: number, customerName?: string): string {
    if (from > to) throw new CommandError("bad range");
    if (customerName !== undefined) this.getCustomer(customerName);

    const inReport = (entry: Ledgered): boolean =>
      entry.day >= from &&
      entry.day <= to &&
      (customerName === undefined || entry.customer === customerName);
    const paid = this.paidEntries.filter(inReport);
    const back = this.backEntries.filter(inReport);
    const soldLines = paid.flatMap((entry) => entry.lines);
    const backLines = back.flatMap((entry) => entry.lines);

    const reply: string[] = [];
    for (const product of this.products.values()) {
      const sold = unitsOf(soldLines, product.sku);
      const returned = unitsOf(backLines, product.sku);
      if (sold > 0 || returned > 0) reply.push(`${product.sku} sold ${sold} back ${returned}`);
    }
    const charged = sum(paid.map((entry) => entry.charged));
    const refunded = sum(back.map((entry) => entry.refunded));
    reply.push(
      `charged ${charged}`,
      `refunded ${refunded}`,
      `net ${charged - refunded}`,
      `credit given ${sum(back.map((entry) => entry.credited))}`,
      `credit used ${sum(paid.map((entry) => entry.creditUsed))}`,
    );
    return reply.join("\n");
  }

  private getProduct(sku: string): Product {
    const product = this.products.get(sku);
    if (!product) throw new CommandError("no such product");
    return product;
  }

  private getCustomer(name: string): Customer {
    const customer = this.customers.get(name);
    if (!customer) throw new CommandError("no such customer");
    return customer;
  }

  private getOrder(id: string): Order {
    const order = this.orders.get(id);
    if (!order) throw new CommandError("no such order");
    return order;
  }

  private reservedUnits(product: Product): number {
    return unitsInOrders(product, [...this.orders.values()].filter(reservesStock));
  }

  private freeUnits(product: Product): number {
    return product.onHand - this.reservedUnits(product);
  }

  private stockReply(product: Product): string {
    const { sku, onHand } = product;
    const reserved = this.reservedUnits(product);
    return `stock ${sku} on-hand ${onHand} reserved ${reserved} free ${onHand - reserved}`;
  }
}

const MAX_NUMBER = 1_000_000;

function parseWord(word: string): string {
  return word;
}

function parseNumber(word: string): number {
  const value = Number(word);
  if (!/^[0-9]{1,7}$/.test(word) || value < 1 || value > MAX_NUMBER) {
    throw new CommandError("bad number");
  }
  return value;
}

type Parser = typeof parseWord | typeof parseNumber;

type ParsedWords<Parsers extends readonly Parser[]> = {
  [Index in keyof Parsers]: ReturnType<Parsers[Index]>;
};

type Command = (words: readonly string[]) => string | Promise<string>;

/** Makes a command that checks and parses its words, one parser for each, before it runs. */
function command<const Parsers extends readonly Parser[]>(
  parsers: Parsers,
  run: (...args: ParsedWords<Parsers>) => string | Promise<string>,
): Command {
  return (words) => {
    if (words.length !== parsers.length) throw new CommandError("usage");
    const args = parsers.map((parse, index) => parse(words[index]!));
    return run(...(args as ParsedWords<Parsers>));
  };
}

/** Makes the sales command: a range of days, and optionally one customer. */
function salesCommand(office: BackOffice): Command {
  return (words) => {
    if (words.length !== 2 && words.length !== 3) throw new CommandError("usage");
    const [from, to, customer] = words;
    return office.reportSales(parseNumber(from!), parseNumber(to!), customer);
  };
}

function createCommands(office: BackOffice): ReadonlyMap<string, Command> {
  return new Map([
    ["day", command([parseNumber], (day) => office.setDay(day))],
    [
      "product",
      command([parseWord, parseNumber], (sku, price) => office.createProduct(sku, price)),
    ],
    ["receive", command([parseWord, parseNumber], (sku, units) => office.receive(sku, units))],
    ["stock", command([parseWord], (sku) => office.showStock(sku))],
    [
      "customer",
      command([parseWord, parseWord], (name, account) => office.registerCustomer(name, account)),
    ],
    [
      "account",
      command([parseWord, parseWord], (name, account) => office.replaceAccount(name, account)),
    ],
    ["unblock", command([parseWord], (name) => office.unblockCustomer(name))],
    ["credit", command([parseWord], (name) => office.storeCredit(name))],
    ["order", command([parseWord], (customer) => office.createOrder(customer))],
    [
      "add",
      command([parseWord, parseWord, parseNumber], (order, sku, units) =>
        office.addToOrder(order, sku, units),
      ),
    ],
    ["remove", command([parseWord, parseWord], (order, sku) => office.removeFromOrder(order, sku))],
    ["pay", command([parseWord], (order) => office.pay(order))],
    ["ship", command([parseWord], (order) => office.ship(order))],
    ["renew", command([parseWord], (order) => office.renewOrder(order))],
    [
      "return",
      command([parseWord, parseWord, parseNumber], (order, sku, units) =>
        office.returnUnits(order, sku, units),
      ),
    ],
    ["cancel", command([parseWord], (order) => office.cancel(order))],
    ["show", command([parseWord], (order) => office.showOrder(order))],
    ["sales", salesCommand(office)],
  ]);
}

export function createService(payments: Payments): Service {
  const commands = createCommands(new BackOffice(payments));
  return {
    async execute(line) {
      const [name = "", ...words] = line.split(" ");
      try {
        const run = commands.get(name);
        if (!run) throw new CommandError("unknown command");
        return await run(words);
      } catch (error) {
        if (error instanceof CommandError) return `error ${error.message}`;
        throw error;
      }
    },
  };
}
