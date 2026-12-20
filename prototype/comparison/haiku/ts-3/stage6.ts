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
  /** Declined payments in a row; a successful payment sets it back to 0. */
  declinedInRow: number;
  /** Store credit in cents. */
  credit: number;
}

/** A product with a number of units, as the discount rules price it. */
interface PricedLine {
  readonly product: Product;
  readonly units: number;
}

interface OrderLine {
  readonly product: Product;
  units: number;
  /** Units of the line that were returned. */
  returned: number;
}

interface Charge {
  readonly reference: string;
  readonly cents: number;
}

interface Payment {
  /** The total of the order when it was paid. */
  readonly cents: number;
  /** The part of the total paid with store credit. */
  readonly creditUsed: number;
  /** The part charged to the account; absent if the credit covered the total. */
  readonly charge?: Charge;
  readonly day: number;
}

type OrderState =
  | { readonly name: "open" }
  | { readonly name: "expired" }
  | { readonly name: "paid"; readonly payment: Payment }
  | { readonly name: "shipped"; readonly payment: Payment; readonly shippedOn: number }
  | { readonly name: "returned"; readonly payment: Payment }
  | { readonly name: "cancelled"; readonly payment?: Payment };

interface Order {
  readonly id: string;
  readonly customer: Customer;
  readonly lines: OrderLine[];
  state: OrderState;
  /** The day of the last change: creation, a successful add, remove or renew. */
  lastChangeDay: number;
  /** The part of the charge refunded by returns. */
  refundedByReturns: number;
  /** The amount given back by all returns; undefined until the first return. */
  givenBack?: number;
}

interface Amounts {
  readonly goods: number;
  readonly bulkDiscount: number;
  readonly orderDiscount: number;
  readonly total: number;
}

/** A refused command; the message is the reply without the leading "error". */
class CommandError extends Error {}

const BULK_UNITS = 10;
const BULK_DISCOUNT_PERCENT = 5;
/** The order discount from the highest goods level that is reached. */
const ORDER_DISCOUNT_LEVELS = [
  { fromGoods: 10_000, percent: 10 },
  { fromGoods: 5_000, percent: 5 },
];
const ORDER_LIFETIME_DAYS = 7;
const RETURN_DAYS = 14;
const BLOCK_AFTER_DECLINES = 3;
const MAX_PAYMENT_CALLS = 3;

function percentOf(cents: number, percent: number): number {
  return Math.floor((cents * percent) / 100);
}

function lineValue(line: PricedLine): number {
  return line.units * line.product.price;
}

function lineBulkDiscount(line: PricedLine): number {
  return line.units >= BULK_UNITS ? percentOf(lineValue(line), BULK_DISCOUNT_PERCENT) : 0;
}

function sum(values: readonly number[]): number {
  return values.reduce((total, value) => total + value, 0);
}

function orderDiscountOf(goods: number): number {
  const level = ORDER_DISCOUNT_LEVELS.find(({ fromGoods }) => goods >= fromGoods);
  return level ? percentOf(goods, level.percent) : 0;
}

/** Only the larger of the bulk discount and the order discount counts; a tie is a bulk discount. */
function amountsOf(lines: readonly PricedLine[]): Amounts {
  const goods = sum(lines.map(lineValue));
  const bulk = sum(lines.map(lineBulkDiscount));
  const orderLevel = orderDiscountOf(goods);
  const [bulkDiscount, orderDiscount] = orderLevel > bulk ? [0, orderLevel] : [bulk, 0];
  return { goods, bulkDiscount, orderDiscount, total: goods - bulkDiscount - orderDiscount };
}

function orderAmounts(order: Order): Amounts {
  return amountsOf(order.lines);
}

/** The amounts of the units of an order that are still kept, after returns. */
function keptAmounts(order: Order): Amounts {
  return amountsOf(
    order.lines.map(({ product, units, returned }) => ({ product, units: units - returned })),
  );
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

/** A reply with the money parts that are not zero, as `cancel` and `return` give them. */
function moneyReply(head: string, refunded: number, credited: number): string {
  const parts = [head];
  if (refunded > 0) parts.push(`refunded ${refunded}`);
  if (credited > 0) parts.push(`credited ${credited}`);
  return parts.join(" ");
}

function deadlineOf(order: Order): number {
  return order.lastChangeDay + ORDER_LIFETIME_DAYS;
}

function paymentOf(state: OrderState): Payment | undefined {
  return "payment" in state ? state.payment : undefined;
}

function isBlocked(customer: Customer): boolean {
  return customer.declinedInRow >= BLOCK_AFTER_DECLINES;
}

function requireNotBlocked(customer: Customer): void {
  if (isBlocked(customer)) throw new CommandError("customer is blocked");
}

/** Calls the payment system again while it is unavailable, up to MAX_PAYMENT_CALLS calls. */
async function callPayments<Result extends { status: string }>(
  call: () => Promise<Result>,
): Promise<Result> {
  let result = await call();
  for (let calls = 1; result.status === "unavailable" && calls < MAX_PAYMENT_CALLS; calls++) {
    result = await call();
  }
  return result;
}

/** The money of a payment, as the reply of `pay` and `show` gives it, without the day. */
function paymentSummary(payment: Payment): string {
  const parts = [`${payment.cents}`];
  if (payment.charge) parts.push(payment.charge.reference);
  if (payment.creditUsed > 0) parts.push(`credit ${payment.creditUsed}`);
  return parts.join(" ");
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

function discountReply({ bulkDiscount, orderDiscount }: Amounts): string {
  const discount = bulkDiscount + orderDiscount;
  if (discount === 0) return "discount 0";
  return `discount ${discount} ${bulkDiscount > 0 ? "bulk" : "order"}`;
}

type MoneyKind = "charged" | "refunded" | "creditGiven" | "creditUsed";

/** Money that moved on a day, for the sales report. */
interface MoneyMovement {
  readonly day: number;
  readonly customer: Customer;
  readonly kind: MoneyKind;
  readonly cents: number;
}

/** Units sold or taken back on a day, for the sales report. */
interface UnitMovement {
  readonly day: number;
  readonly customer: Customer;
  readonly sku: string;
  readonly kind: "sold" | "back";
  readonly units: number;
}

/** The data of the shop, with one method for each command. */
class BackOffice {
  private readonly payments: Payments;
  private readonly products = new Map<string, Product>();
  private readonly customers = new Map<string, Customer>();
  private readonly orders = new Map<string, Order>();
  private readonly moneyMovements: MoneyMovement[] = [];
  private readonly unitMovements: UnitMovement[] = [];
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
    const customer: Customer = { name, account, declinedInRow: 0, credit: 0 };
    this.customers.set(name, customer);
    return customerReply(customer);
  }

  replaceAccount(name: string, account: string): string {
    const customer = this.getCustomer(name);
    customer.account = account;
    const blocked = isBlocked(customer) ? " blocked" : "";
    return `${customerReply(customer)}${blocked}`;
  }

  showCredit(name: string): string {
    return `credit ${name} ${this.getCustomer(name).credit}`;
  }

  unblockCustomer(name: string): string {
    const customer = this.getCustomer(name);
    if (!isBlocked(customer)) throw new CommandError("customer is not blocked");
    customer.declinedInRow = 0;
    return `customer ${name} unblocked`;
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
      lastChangeDay: this.today,
      refundedByReturns: 0,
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
    order.lastChangeDay = this.today;
    return `order ${order.id} ${sku} ${line.units} total ${orderAmounts(order).total}`;
  }

  removeFromOrder(orderId: string, sku: string): string {
    const order = this.getOrder(orderId);
    requireOpen(order);
    const line = findLine(order, sku);
    if (!line) throw new CommandError("no such line");

    order.lines.splice(order.lines.indexOf(line), 1);
    order.lastChangeDay = this.today;
    return `order ${order.id} total ${orderAmounts(order).total}`;
  }

  renew(orderId: string): string {
    const order = this.getOrder(orderId);
    requireNotBlocked(order.customer);
    if (order.state.name !== "expired") throw wrongState(order);
    for (const line of order.lines) {
      const free = this.freeUnits(line.product);
      if (line.units > free) throw new CommandError(`only ${free} free`);
    }

    order.state = { name: "open" };
    order.lastChangeDay = this.today;
    return `order ${order.id} open`;
  }

  async pay(orderId: string): Promise<string> {
    const order = this.getOrder(orderId);
    const { customer } = order;
    requireNotBlocked(customer);
    requireOpen(order);
    if (order.lines.length === 0) throw new CommandError("order has no lines");

    const total = orderAmounts(order).total;
    const creditUsed = Math.min(customer.credit, total);
    const toCharge = total - creditUsed;
    let charge: Charge | undefined;
    if (toCharge > 0) {
      const result = await callPayments(() => this.payments.charge(customer.account, toCharge));
      if (result.status === "unavailable") throw new CommandError("payment unavailable");
      if (result.status === "declined") {
        customer.declinedInRow += 1;
        throw new CommandError(
          isBlocked(customer) ? "payment declined, customer blocked" : "payment declined",
        );
      }
      charge = { reference: result.reference, cents: toCharge };
    }

    customer.declinedInRow = 0;
    customer.credit -= creditUsed;
    if (charge) this.recordMoney(customer, "charged", charge.cents);
    if (creditUsed > 0) this.recordMoney(customer, "creditUsed", creditUsed);
    for (const line of order.lines) {
      this.recordUnits(customer, line.product.sku, "sold", line.units);
    }
    const payment: Payment = { cents: total, creditUsed, charge, day: this.today };
    order.state = { name: "paid", payment };
    return `paid ${order.id} ${paymentSummary(payment)}`;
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

  async cancel(orderId: string): Promise<string> {
    const order = this.getOrder(orderId);
    switch (order.state.name) {
      case "open":
        order.state = { name: "cancelled" };
        return `cancelled ${order.id}`;
      case "paid":
        return this.cancelPaid(order, order.state.payment);
      case "expired":
      case "shipped":
      case "returned":
      case "cancelled":
        throw wrongState(order);
    }
  }

  /** Refunds the charged part and gives the rest to the store credit of the customer. */
  private async cancelPaid(order: Order, payment: Payment): Promise<string> {
    let refunded = 0;
    let credited = payment.creditUsed;
    if (payment.charge) {
      const { reference, cents } = payment.charge;
      if (await this.refundCharge(order.customer, reference, cents)) {
        refunded = cents;
      } else {
        credited += cents;
      }
    }
    this.addCredit(order.customer, credited);
    for (const line of order.lines) {
      this.recordUnits(order.customer, line.product.sku, "back", line.units);
    }
    order.state = { name: "cancelled", payment };
    return moneyReply(`cancelled ${order.id}`, refunded, credited);
  }

  async returnUnits(orderId: string, sku: string, units: number): Promise<string> {
    const order = this.getOrder(orderId);
    if (order.state.name !== "shipped") throw wrongState(order);
    const { payment, shippedOn } = order.state;
    if (this.today > shippedOn + RETURN_DAYS) throw new CommandError("return period is over");
    const line = findLine(order, sku);
    if (!line) throw new CommandError("no such line");
    const left = line.units - line.returned;
    if (units > left) throw new CommandError(`only ${left} left to return`);

    line.returned += units;
    line.product.onHand += units;
    this.recordUnits(order.customer, sku, "back", units);
    const givenBackBefore = order.givenBack ?? 0;
    const amount = Math.max(0, payment.cents - givenBackBefore - keptAmounts(order).total);

    // Refunds never exceed the charged part; the rest of the amount becomes store credit.
    const { charge } = payment;
    const refundable = Math.min(amount, (charge?.cents ?? 0) - order.refundedByReturns);
    let refunded = 0;
    let credited = amount - refundable;
    if (charge && refundable > 0) {
      if (await this.refundCharge(order.customer, charge.reference, refundable)) {
        refunded = refundable;
        order.refundedByReturns += refundable;
      } else {
        credited += refundable;
      }
    }

    this.addCredit(order.customer, credited);
    order.givenBack = givenBackBefore + amount;
    if (order.lines.every((item) => item.returned === item.units)) {
      order.state = { name: "returned", payment };
    }
    return moneyReply(`returned ${order.id} ${sku} ${units}`, refunded, credited);
  }

  /** Refunds on a charge; true if the payment system accepted it, after up to 3 calls. */
  private async refundCharge(
    customer: Customer,
    reference: string,
    cents: number,
  ): Promise<boolean> {
    const refund = await callPayments(() => this.payments.refund(reference, cents));
    if (refund.status !== "ok") return false;
    this.recordMoney(customer, "refunded", cents);
    return true;
  }

  private addCredit(customer: Customer, cents: number): void {
    if (cents === 0) return;
    customer.credit += cents;
    this.recordMoney(customer, "creditGiven", cents);
  }

  private recordMoney(customer: Customer, kind: MoneyKind, cents: number): void {
    this.moneyMovements.push({ day: this.today, customer, kind, cents });
  }

  private recordUnits(customer: Customer, sku: string, kind: "sold" | "back", units: number): void {
    this.unitMovements.push({ day: this.today, customer, sku, kind, units });
  }

  showOrder(orderId: string): string {
    const order = this.getOrder(orderId);
    const amounts = orderAmounts(order);
    const reply = [
      `order ${order.id} ${order.customer.name} ${order.state.name}`,
      ...order.lines.map((line) => {
        const { sku, price } = line.product;
        const value = `${sku} ${line.units} at ${price} = ${lineValue(line)}`;
        return line.returned > 0 ? `${value} returned ${line.returned}` : value;
      }),
      `goods ${amounts.goods}`,
      discountReply(amounts),
      `total ${amounts.total}`,
    ];
    const payment = paymentOf(order.state);
    if (payment) {
      reply.push(`paid ${paymentSummary(payment)} day ${payment.day}`);
    }
    if (order.state.name === "open") {
      reply.push(`deadline day ${deadlineOf(order)}`);
    }
    if (order.givenBack !== undefined) {
      reply.push(`given back ${order.givenBack}`);
    }
    return reply.join("\n");
  }

  /** Reports what happened from day `from` to day `to`, for all customers or for one of them. */
  reportSales(from: number, to: number, customerName?: string): string {
    if (from > to) throw new CommandError("bad range");
    const customer = customerName === undefined ? undefined : this.getCustomer(customerName);
    const inReport = (movement: { day: number; customer: Customer }): boolean =>
      movement.day >= from &&
      movement.day <= to &&
      (customer === undefined || movement.customer === customer);
    const units = this.unitMovements.filter(inReport);
    const money = this.moneyMovements.filter(inReport);

    const reply: string[] = [];
    for (const product of this.products.values()) {
      const unitsOf = (kind: UnitMovement["kind"]): number =>
        sum(units.filter((m) => m.sku === product.sku && m.kind === kind).map((m) => m.units));
      const sold = unitsOf("sold");
      const back = unitsOf("back");
      if (sold > 0 || back > 0) reply.push(`${product.sku} sold ${sold} back ${back}`);
    }
    const centsOf = (kind: MoneyKind): number =>
      sum(money.filter((m) => m.kind === kind).map((m) => m.cents));
    const charged = centsOf("charged");
    const refunded = centsOf("refunded");
    reply.push(
      `charged ${charged}`,
      `refunded ${refunded}`,
      `net ${charged - refunded}`,
      `credit given ${centsOf("creditGiven")}`,
      `credit used ${centsOf("creditUsed")}`,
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

/** Makes the `sales` command, which takes a range and an optional customer. */
function salesCommand(office: BackOffice): Command {
  return (words) => {
    if (words.length !== 2 && words.length !== 3) throw new CommandError("usage");
    const from = parseNumber(words[0]!);
    const to = parseNumber(words[1]!);
    return office.reportSales(from, to, words[2]);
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
    ["renew", command([parseWord], (order) => office.renew(order))],
    ["unblock", command([parseWord], (customer) => office.unblockCustomer(customer))],
    ["credit", command([parseWord], (customer) => office.showCredit(customer))],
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
