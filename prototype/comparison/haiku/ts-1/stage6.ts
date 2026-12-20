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
  /** Money given back to the customer, in cents, to pay later orders with. */
  credit: number;
}

/** A product with a number of units, as priced in an order. */
interface PricedLine {
  readonly product: Product;
  readonly units: number;
}

interface OrderLine {
  readonly product: Product;
  units: number;
  /** Units given back by returns. */
  returned: number;
}

/** The money charged to the payment system for a payment. */
interface Charge {
  readonly cents: number;
  readonly reference: string;
  /** Money refunded on this charge so far. */
  refunded: number;
}

type MoneyKind = "charged" | "refunded" | "credit given" | "credit used";
type UnitKind = "sold" | "back";

/** Money that moved on a day, for the sales report. */
interface MoneyMovement {
  readonly day: number;
  readonly customer: string;
  readonly kind: MoneyKind;
  readonly cents: number;
}

/** Units that were sold or came back on a day, for the sales report. */
interface UnitMovement {
  readonly day: number;
  readonly customer: string;
  readonly kind: UnitKind;
  readonly sku: string;
  readonly units: number;
}

interface Payment {
  /** The total of the order when it was paid. */
  readonly cents: number;
  /** The part of the total paid with store credit. */
  readonly credit: number;
  /** Present only if money was charged. */
  readonly charge?: Charge;
  readonly day: number;
}

type OrderState =
  | { readonly name: "open" }
  | { readonly name: "paid"; readonly payment: Payment }
  | { readonly name: "shipped"; readonly payment: Payment; readonly shippedOn: number }
  | { readonly name: "returned"; readonly payment: Payment; readonly shippedOn: number }
  | { readonly name: "cancelled"; readonly payment?: Payment }
  | { readonly name: "expired" };

interface Order {
  readonly id: string;
  readonly customer: Customer;
  readonly lines: OrderLine[];
  state: OrderState;
  /** The day of the last change: creation, add, remove or renew. */
  changedOn: number;
  /** Money given back by returns so far: refunded and credited. */
  givenBack: number;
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
const LARGE_ORDER_GOODS = 10_000;
const LARGE_ORDER_PERCENT = 10;
const MEDIUM_ORDER_GOODS = 5_000;
const MEDIUM_ORDER_PERCENT = 5;
const EXPIRY_DAYS = 7;
const BLOCKING_DECLINES = 3;
const MAX_PAYMENT_CALLS = 3;
const RETURN_DAYS = 14;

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

/** The order discount for goods of this value; 0 for small orders. */
function orderDiscountOf(goods: number): number {
  if (goods >= LARGE_ORDER_GOODS) return percentOf(goods, LARGE_ORDER_PERCENT);
  if (goods >= MEDIUM_ORDER_GOODS) return percentOf(goods, MEDIUM_ORDER_PERCENT);
  return 0;
}

/** The amounts of an order, from the units its lines have now. */
function amountsOf(lines: readonly PricedLine[]): Amounts {
  const goods = sum(lines.map(lineValue));
  const bulk = sum(lines.map(bulkDiscount));
  const orderDiscount = orderDiscountOf(goods);
  // The order gets only the larger discount; a tie counts as bulk.
  const useOrderDiscount = orderDiscount > bulk;
  const bulkGiven = useOrderDiscount ? 0 : bulk;
  const orderGiven = useOrderDiscount ? orderDiscount : 0;
  return {
    goods,
    bulkDiscount: bulkGiven,
    orderDiscount: orderGiven,
    total: goods - bulkGiven - orderGiven,
  };
}

/** The amounts of an order as it was paid: the units of its lines, before any return. */
function orderAmounts(order: Order): Amounts {
  return amountsOf(order.lines);
}

/** The amounts of the units an order still keeps after its returns. */
function keptAmounts(order: Order): Amounts {
  return amountsOf(
    order.lines.map((line) => ({ product: line.product, units: line.units - line.returned })),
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

function sumWhere<Item>(
  items: readonly Item[],
  matches: (item: Item) => boolean,
  value: (item: Item) => number,
): number {
  return sum(items.filter(matches).map(value));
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

/** Makes a payment call again at once while the payment system is unavailable: 3 calls in all. */
async function callUntilAvailable<Result extends { status: string }>(
  call: () => Promise<Result>,
): Promise<Result> {
  let result = await call();
  for (let calls = 1; result.status === "unavailable" && calls < MAX_PAYMENT_CALLS; calls++) {
    result = await call();
  }
  return result;
}

/** The part of a paid reply after the order number: the total, the reference, the credit used. */
function paymentText({ cents, charge, credit }: Payment): string {
  const parts = [`${cents}`];
  if (charge) parts.push(charge.reference);
  if (credit > 0) parts.push(`credit ${credit}`);
  return parts.join(" ");
}

/** The reply of a command that gives money back: its head, then the amounts that are not 0. */
function givenBackReply(head: string, refunded: number, credited: number): string {
  const parts = [head];
  if (refunded > 0) parts.push(`refunded ${refunded}`);
  if (credited > 0) parts.push(`credited ${credited}`);
  return parts.join(" ");
}

function isBlocked(customer: Customer): boolean {
  return customer.declinedPayments >= BLOCKING_DECLINES;
}

function requireNotBlocked(customer: Customer): void {
  if (isBlocked(customer)) throw new CommandError("customer is blocked");
}

function discountText({ bulkDiscount, orderDiscount }: Amounts): string {
  if (orderDiscount > 0) return `discount ${orderDiscount} order`;
  if (bulkDiscount > 0) return `discount ${bulkDiscount} bulk`;
  return "discount 0";
}

function showAmounts(amounts: Amounts): string[] {
  return [`goods ${amounts.goods}`, discountText(amounts), `total ${amounts.total}`];
}

/** The data of the shop, with one method for each command. */
class BackOffice {
  private readonly payments: Payments;
  private readonly products = new Map<string, Product>();
  private readonly customers = new Map<string, Customer>();
  private readonly orders = new Map<string, Order>();
  private today = 1;
  private readonly moneyMovements: MoneyMovement[] = [];
  private readonly unitMovements: UnitMovement[] = [];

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
    const customer: Customer = { name, account, declinedPayments: 0, credit: 0 };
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

  showCredit(name: string): string {
    return `credit ${name} ${this.getCustomer(name).credit}`;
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
      givenBack: 0,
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

    const cents = orderAmounts(order).total;
    const credit = Math.min(customer.credit, cents);
    const charge =
      cents > credit ? await this.chargeCustomer(customer, cents - credit) : undefined;

    customer.declinedPayments = 0;
    customer.credit -= credit;
    const payment: Payment = { cents, credit, charge, day: this.today };
    order.state = { name: "paid", payment };
    this.recordMoney(customer, "credit used", credit);
    for (const line of order.lines) {
      this.recordUnits(customer, "sold", line.product.sku, line.units);
    }
    return `paid ${order.id} ${paymentText(payment)}`;
  }

  /** Charges the account of a customer; a declined charge counts towards blocking the customer. */
  private async chargeCustomer(customer: Customer, cents: number): Promise<Charge> {
    const result = await callUntilAvailable(() => this.payments.charge(customer.account, cents));
    if (result.status === "declined") {
      customer.declinedPayments += 1;
      throw new CommandError(
        isBlocked(customer) ? "payment declined, customer blocked" : "payment declined",
      );
    }
    if (result.status === "unavailable") throw new CommandError("payment unavailable");
    this.recordMoney(customer, "charged", cents);
    return { cents, reference: result.reference, refunded: 0 };
  }

  /** Refunds an amount on a charge; false if the payment system did not give it back. */
  private async refundCharge(customer: Customer, charge: Charge, cents: number): Promise<boolean> {
    const result = await callUntilAvailable(() => this.payments.refund(charge.reference, cents));
    if (result.status !== "ok") return false;
    charge.refunded += cents;
    this.recordMoney(customer, "refunded", cents);
    return true;
  }

  private recordMoney(customer: Customer, kind: MoneyKind, cents: number): void {
    if (cents > 0) {
      this.moneyMovements.push({ day: this.today, customer: customer.name, kind, cents });
    }
  }

  private recordUnits(customer: Customer, kind: UnitKind, sku: string, units: number): void {
    this.unitMovements.push({ day: this.today, customer: customer.name, kind, sku, units });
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
    if (order.state.name !== "shipped") throw wrongState(order);
    const { payment, shippedOn } = order.state;
    if (this.today > shippedOn + RETURN_DAYS) throw new CommandError("return period is over");
    const line = findLine(order, sku);
    if (!line) throw new CommandError("no such line");
    const left = line.units - line.returned;
    if (units > left) throw new CommandError(`only ${left} left to return`);

    line.returned += units;
    line.product.onHand += units;
    const amount = Math.max(0, payment.cents - order.givenBack - keptAmounts(order).total);
    order.givenBack += amount;

    const { charge } = payment;
    const refundable = charge ? charge.cents - charge.refunded : 0;
    const refundAmount = Math.min(amount, refundable);
    let refunded = 0;
    const refundedNow =
      charge !== undefined &&
      refundAmount > 0 &&
      (await this.refundCharge(order.customer, charge, refundAmount));
    if (refundedNow) {
      refunded = refundAmount;
    }
    const credited = amount - refunded;
    order.customer.credit += credited;
    this.recordMoney(order.customer, "credit given", credited);
    this.recordUnits(order.customer, "back", sku, units);

    if (order.lines.every((each) => each.returned === each.units)) {
      order.state = { name: "returned", payment, shippedOn };
    }
    return givenBackReply(`returned ${order.id} ${sku} ${units}`, refunded, credited);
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
        let refunded = 0;
        let credited = payment.credit;
        if (charge) {
          if (await this.refundCharge(order.customer, charge, charge.cents)) {
            refunded = charge.cents;
          } else {
            credited += charge.cents;
          }
        }
        order.customer.credit += credited;
        this.recordMoney(order.customer, "credit given", credited);
        for (const line of order.lines) {
          this.recordUnits(order.customer, "back", line.product.sku, line.units);
        }
        order.state = { name: "cancelled", payment };
        return givenBackReply(`cancelled ${order.id}`, refunded, credited);
      }
      case "shipped":
      case "returned":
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
          `${line.product.sku} ${line.units} at ${line.product.price} = ${lineValue(line)}` +
          (line.returned > 0 ? ` returned ${line.returned}` : ""),
      ),
      ...showAmounts(orderAmounts(order)),
    ];
    if ("payment" in order.state && order.state.payment) {
      const { payment } = order.state;
      reply.push(`paid ${paymentText(payment)} day ${payment.day}`);
    }
    if (order.lines.some((line) => line.returned > 0)) {
      reply.push(`given back ${order.givenBack}`);
    }
    if (order.state.name === "open") {
      reply.push(`deadline day ${this.deadline(order)}`);
    }
    return reply.join("\n");
  }

  reportSales(from: number, to: number, customerName?: string): string {
    if (from > to) throw new CommandError("bad range");
    const customer = customerName === undefined ? undefined : this.getCustomer(customerName).name;
    const inReport = (movement: { readonly day: number; readonly customer: string }): boolean =>
      movement.day >= from &&
      movement.day <= to &&
      (customer === undefined || movement.customer === customer);
    const units = this.unitMovements.filter(inReport);
    const money = this.moneyMovements.filter(inReport);

    const reply: string[] = [];
    for (const product of this.products.values()) {
      const unitsOf = (kind: UnitKind): number =>
        sumWhere(
          units,
          (movement) => movement.sku === product.sku && movement.kind === kind,
          (movement) => movement.units,
        );
      const sold = unitsOf("sold");
      const back = unitsOf("back");
      if (sold > 0 || back > 0) reply.push(`${product.sku} sold ${sold} back ${back}`);
    }

    const moneyOf = (kind: MoneyKind): number =>
      sumWhere(
        money,
        (movement) => movement.kind === kind,
        (movement) => movement.cents,
      );
    const charged = moneyOf("charged");
    const refunded = moneyOf("refunded");
    reply.push(
      `charged ${charged}`,
      `refunded ${refunded}`,
      `net ${charged - refunded}`,
      `credit given ${moneyOf("credit given")}`,
      `credit used ${moneyOf("credit used")}`,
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

/** The sales command takes a range and, optionally, the name of one customer. */
function salesCommand(office: BackOffice): Command {
  return (words) => {
    if (words.length !== 2 && words.length !== 3) throw new CommandError("usage");
    const [fromWord = "", toWord = "", customer] = words;
    return office.reportSales(parseNumber(fromWord), parseNumber(toWord), customer);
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
    ["credit", command([parseWord], (name) => office.showCredit(name))],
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
