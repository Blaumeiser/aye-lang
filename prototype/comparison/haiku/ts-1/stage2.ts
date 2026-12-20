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
  /** Payments declined in a row; a successful payment sets it back to 0. */
  declinedPayments: number;
}

interface OrderLine {
  readonly product: Product;
  units: number;
}

interface Payment {
  readonly cents: number;
  readonly reference: string;
  readonly day: number;
}

type OrderState =
  | { readonly name: "open" }
  | { readonly name: "paid"; readonly payment: Payment }
  | { readonly name: "shipped"; readonly payment: Payment }
  | { readonly name: "cancelled"; readonly payment?: Payment }
  | { readonly name: "expired" };

interface Order {
  readonly id: string;
  readonly customer: Customer;
  readonly lines: OrderLine[];
  state: OrderState;
  /** The day of the last change: creation, add, remove or renew. */
  changedOn: number;
}

interface Amounts {
  readonly goods: number;
  readonly discount: number;
  readonly total: number;
}

/** A refused command; the message is the reply without the leading "error". */
class CommandError extends Error {}

const BULK_UNITS = 10;
const BULK_DISCOUNT_PERCENT = 5;
const ORDER_DISCOUNT_THRESHOLD = 10_000;
const ORDER_DISCOUNT_PERCENT = 10;
const EXPIRY_DAYS = 7;
const BLOCKING_DECLINES = 3;

function percentOf(cents: number, percent: number): number {
  return Math.floor((cents * percent) / 100);
}

function lineValue(line: OrderLine): number {
  return line.units * line.product.price;
}

function bulkDiscount(line: OrderLine): number {
  return line.units >= BULK_UNITS ? percentOf(lineValue(line), BULK_DISCOUNT_PERCENT) : 0;
}

function sum(values: readonly number[]): number {
  return values.reduce((total, value) => total + value, 0);
}

function orderAmounts(order: Order): Amounts {
  const goods = sum(order.lines.map(lineValue));
  const bulkDiscounts = sum(order.lines.map(bulkDiscount));
  const remaining = goods - bulkDiscounts;
  const orderDiscount =
    remaining >= ORDER_DISCOUNT_THRESHOLD ? percentOf(remaining, ORDER_DISCOUNT_PERCENT) : 0;
  return {
    goods,
    discount: bulkDiscounts + orderDiscount,
    total: remaining - orderDiscount,
  };
}

function sumAmounts(amounts: readonly Amounts[]): Amounts {
  return {
    goods: sum(amounts.map(({ goods }) => goods)),
    discount: sum(amounts.map(({ discount }) => discount)),
    total: sum(amounts.map(({ total }) => total)),
  };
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

function isSoldBetween(order: Order, from: number, to: number): boolean {
  const { state } = order;
  return (
    (state.name === "paid" || state.name === "shipped") &&
    state.payment.day >= from &&
    state.payment.day <= to
  );
}

function wrongState(order: Order): CommandError {
  return new CommandError(`order is ${order.state.name}`);
}

function requireOpen(order: Order): void {
  if (order.state.name !== "open") throw wrongState(order);
}

function customerReply(customer: Customer): string {
  return `customer ${customer.name} account ${customer.account}`;
}

function isBlocked(customer: Customer): boolean {
  return customer.declinedPayments >= BLOCKING_DECLINES;
}

function requireNotBlocked(customer: Customer): void {
  if (isBlocked(customer)) throw new CommandError("customer is blocked");
}

function amountsReply({ goods, discount, total }: Amounts): string[] {
  return [`goods ${goods}`, `discount ${discount}`, `total ${total}`];
}

/** The data of the shop, with one method for each command. */
class BackOffice {
  private readonly payments: Payments;
  private readonly products = new Map<string, Product>();
  private readonly customers = new Map<string, Customer>();
  private readonly orders = new Map<string, Order>();
  private today = 1;

  constructor(payments: Payments) {
    this.payments = payments;
  }

  setDay(day: number): string {
    if (day < this.today) throw new CommandError("day is in the past");
    this.today = day;
    return [`day ${day}`, ...this.expireOrders()].join("\n");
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
    const customer: Customer = { name, account, declinedPayments: 0 };
    this.customers.set(name, customer);
    return customerReply(customer);
  }

  replaceAccount(name: string, account: string): string {
    const customer = this.getCustomer(name);
    customer.account = account;
    return customerReply(customer) + (isBlocked(customer) ? " blocked" : "");
  }

  unblockCustomer(name: string): string {
    const customer = this.getCustomer(name);
    if (!isBlocked(customer)) throw new CommandError("customer is not blocked");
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
      state: { name: "open" },
      changedOn: this.today,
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
      line = { product, units };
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
    requireNotBlocked(order.customer);
    requireOpen(order);
    if (order.lines.length === 0) throw new CommandError("order has no lines");

    const cents = orderAmounts(order).total;
    const charge = await this.payments.charge(order.customer.account, cents);
    if (charge.status === "declined") {
      order.customer.declinedPayments += 1;
      throw new CommandError(
        isBlocked(order.customer) ? "payment declined, customer blocked" : "payment declined",
      );
    }
    if (charge.status === "unavailable") throw new CommandError("payment unavailable");

    order.customer.declinedPayments = 0;
    const { reference } = charge;
    order.state = { name: "paid", payment: { cents, reference, day: this.today } };
    return `paid ${order.id} ${cents} ${reference}`;
  }

  ship(orderId: string): string {
    const order = this.getOrder(orderId);
    if (order.state.name !== "paid") throw wrongState(order);

    for (const line of order.lines) {
      line.product.onHand -= line.units;
    }
    order.state = { name: "shipped", payment: order.state.payment };
    return `shipped ${order.id}`;
  }

  async cancel(orderId: string): Promise<string> {
    const order = this.getOrder(orderId);
    switch (order.state.name) {
      case "open":
        order.state = { name: "cancelled" };
        return `cancelled ${order.id}`;
      case "paid": {
        const { payment } = order.state;
        const refund = await this.payments.refund(payment.reference, payment.cents);
        if (refund.status !== "ok") throw new CommandError("refund unavailable");
        order.state = { name: "cancelled", payment };
        return `cancelled ${order.id} refunded ${payment.cents}`;
      }
      case "shipped":
      case "cancelled":
      case "expired":
        throw wrongState(order);
    }
  }

  showOrder(orderId: string): string {
    const order = this.getOrder(orderId);
    const reply = [
      `order ${order.id} ${order.customer.name} ${order.state.name}`,
      ...order.lines.map(
        (line) =>
          `${line.product.sku} ${line.units} at ${line.product.price} = ${lineValue(line)}`,
      ),
      ...amountsReply(orderAmounts(order)),
    ];
    if ("payment" in order.state && order.state.payment) {
      const { cents, reference, day } = order.state.payment;
      reply.push(`paid ${cents} ${reference} day ${day}`);
    }
    if (order.state.name === "open") {
      reply.push(`deadline day ${this.deadline(order)}`);
    }
    return reply.join("\n");
  }

  reportSales(from: number, to: number): string {
    if (from > to) throw new CommandError("bad range");

    const soldOrders = [...this.orders.values()].filter((order) => isSoldBetween(order, from, to));
    const reply: string[] = [];
    for (const product of this.products.values()) {
      const units = unitsInOrders(product, soldOrders);
      if (units > 0) reply.push(`${product.sku} ${units} ${units * product.price}`);
    }
    reply.push(
      `orders ${soldOrders.length}`,
      ...amountsReply(sumAmounts(soldOrders.map(orderAmounts))),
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

  private deadline(order: Order): number {
    return order.changedOn + EXPIRY_DAYS;
  }

  /** Expires the open orders whose deadline is before today; gives one reply line for each. */
  private expireOrders(): string[] {
    const expired: string[] = [];
    for (const order of this.orders.values()) {
      if (order.state.name === "open" && this.deadline(order) < this.today) {
        order.state = { name: "expired" };
        expired.push(`expired ${order.id}`);
      }
    }
    return expired;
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
    ["cancel", command([parseWord], (order) => office.cancel(order))],
    ["show", command([parseWord], (order) => office.showOrder(order))],
    ["sales", command([parseNumber, parseNumber], (from, to) => office.reportSales(from, to))],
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
