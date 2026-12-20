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
  /** Declined payments since the last successful one or the last unblock. */
  declinedPayments: number;
  /** Store credit in cents, used up first when the customer pays. */
  credit: number;
}

/** A number of units of one product. */
interface ProductUnits {
  readonly product: Product;
  readonly units: number;
}

interface OrderLine extends ProductUnits {
  units: number;
  /** Units sent back after shipping. */
  returned: number;
}

interface Charge {
  readonly reference: string;
  readonly cents: number;
}

interface Payment {
  /** The total of the order when it was paid. */
  readonly total: number;
  readonly creditUsed: number;
  /** The charge for the part not paid with credit; undefined if credit paid all. */
  readonly charge: Charge | undefined;
  readonly day: number;
}

interface Shipping {
  readonly day: number;
  /** Everything given back for returns so far, refunded or credited. */
  givenBack: number;
  /** The part of givenBack refunded on the charge. */
  refunded: number;
}

interface GivenBack {
  readonly refunded: number;
  readonly credited: number;
}

type OrderState =
  /** An open order can be paid up to and including its deadline day. */
  | { readonly name: "open"; readonly deadline: number }
  | { readonly name: "expired" }
  | { readonly name: "paid"; readonly payment: Payment }
  | { readonly name: "shipped"; readonly payment: Payment; readonly shipping: Shipping }
  /** All units of all lines have been returned. */
  | { readonly name: "returned"; readonly payment: Payment; readonly shipping: Shipping }
  | { readonly name: "cancelled"; readonly payment?: Payment };

/** What a payment, a cancellation or a return of one order moved, for the sales report. */
interface Movement {
  readonly day: number;
  readonly customer: Customer;
  readonly sold: readonly ProductUnits[];
  readonly back: readonly ProductUnits[];
  /** Money of a successful charge. */
  readonly charged: number;
  /** Money of a successful refund. */
  readonly refunded: number;
  readonly creditGiven: number;
  readonly creditUsed: number;
}

interface Order {
  readonly id: string;
  readonly customer: Customer;
  readonly lines: OrderLine[];
  state: OrderState;
}

/** The amounts of an order. An order gets at most one kind of discount. */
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
/** The levels of the order discount, highest first: a percentage of goods from a minimum on. */
const ORDER_DISCOUNT_LEVELS = [
  { minGoods: 10_000, percent: 10 },
  { minGoods: 5_000, percent: 5 },
] as const;
/** Days an open order stays reserved after its last change. */
const OPEN_DAYS = 7;
/** Declined payments in a row after which a customer is blocked. */
const DECLINES_TO_BLOCK = 3;
/** Calls made to the payment system for one command while it is unavailable. */
const PAYMENT_ATTEMPTS = 3;
/** Days after shipping on which units can still be returned. */
const RETURN_DAYS = 14;

function percentOf(cents: number, percent: number): number {
  return Math.floor((cents * percent) / 100);
}

function lineValue(line: ProductUnits): number {
  return line.units * line.product.price;
}

function bulkDiscount(line: ProductUnits): number {
  return line.units >= BULK_UNITS ? percentOf(lineValue(line), BULK_DISCOUNT_PERCENT) : 0;
}

function sum(values: readonly number[]): number {
  return values.reduce((total, value) => total + value, 0);
}

function orderDiscount(goods: number): number {
  const level = ORDER_DISCOUNT_LEVELS.find(({ minGoods }) => goods >= minGoods);
  return level ? percentOf(goods, level.percent) : 0;
}

/** Works out the amounts of an order with these lines, which gets the larger of its two discounts. */
function amountsOf(lines: readonly ProductUnits[]): Amounts {
  const goods = sum(lines.map(lineValue));
  const bulk = sum(lines.map(bulkDiscount));
  const byGoods = orderDiscount(goods);
  return byGoods > bulk
    ? { goods, bulkDiscount: 0, orderDiscount: byGoods, total: goods - byGoods }
    : { goods, bulkDiscount: bulk, orderDiscount: 0, total: goods - bulk };
}

/** The amounts of an order as it was ordered, whatever has been returned. */
function orderAmounts(order: Order): Amounts {
  return amountsOf(order.lines);
}

/** A copy of the units of each line as they were ordered. */
function orderedUnits(order: Order): ProductUnits[] {
  return order.lines.map(({ product, units }) => ({ product, units }));
}

function keptUnits(line: OrderLine): number {
  return line.units - line.returned;
}

function unitsOf(product: Product, units: readonly ProductUnits[]): number {
  return sum(units.filter((each) => each.product === product).map((each) => each.units));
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

/** The payment of an order that has been paid, whatever its state is now. */
function paymentOf(state: OrderState): Payment | undefined {
  return state.name === "open" || state.name === "expired" ? undefined : state.payment;
}

function givenBackReply({ refunded, credited }: GivenBack): string[] {
  const reply: string[] = [];
  if (refunded > 0) reply.push(`refunded ${refunded}`);
  if (credited > 0) reply.push(`credited ${credited}`);
  return reply;
}

/** Makes a call to the payment system, and again while it is unavailable, up to the limit. */
async function withRetries<Result extends { status: string }>(
  call: () => Promise<Result>,
): Promise<Result> {
  let result = await call();
  for (let attempt = 1; attempt < PAYMENT_ATTEMPTS && result.status === "unavailable"; attempt++) {
    result = await call();
  }
  return result;
}

/** The payment as the replies show it: the total, the reference and the credit used. */
function paymentReply({ total, creditUsed, charge }: Payment): string {
  const parts = [`${total}`];
  if (charge) parts.push(charge.reference);
  if (creditUsed > 0) parts.push(`credit ${creditUsed}`);
  return parts.join(" ");
}

function wrongState(order: Order): CommandError {
  return new CommandError(`order is ${order.state.name}`);
}

function requireOpen(order: Order): void {
  if (order.state.name !== "open") throw wrongState(order);
}

function isBlocked(customer: Customer): boolean {
  return customer.declinedPayments >= DECLINES_TO_BLOCK;
}

function requireNotBlocked(customer: Customer): void {
  if (isBlocked(customer)) throw new CommandError("customer is blocked");
}

function customerReply(customer: Customer): string {
  const reply = `customer ${customer.name} account ${customer.account}`;
  return isBlocked(customer) ? `${reply} blocked` : reply;
}

/** The discount line of an order, which names the kind of discount it got. */
function discountReply({ bulkDiscount, orderDiscount }: Amounts): string {
  if (bulkDiscount > 0) return `discount ${bulkDiscount} bulk`;
  if (orderDiscount > 0) return `discount ${orderDiscount} order`;
  return "discount 0";
}

/** The data of the shop, with one method for each command. */
class BackOffice {
  private readonly payments: Payments;
  private readonly products = new Map<string, Product>();
  private readonly customers = new Map<string, Customer>();
  private readonly orders = new Map<string, Order>();
  /** All payments, cancellations of paid orders and returns, in the order they happened. */
  private readonly movements: Movement[] = [];
  private today = 1;

  constructor(payments: Payments) {
    this.payments = payments;
  }

  setDay(day: number): string {
    if (day < this.today) throw new CommandError("day is in the past");
    this.today = day;

    const reply = [`day ${day}`];
    for (const order of this.orders.values()) {
      if (order.state.name === "open" && order.state.deadline < day) {
        order.state = { name: "expired" };
        reply.push(`expired ${order.id}`);
      }
    }
    return reply.join("\n");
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
    return customerReply(customer);
  }

  showCredit(name: string): string {
    const customer = this.getCustomer(name);
    return `credit ${customer.name} ${customer.credit}`;
  }

  unblock(name: string): string {
    const customer = this.getCustomer(name);
    if (!isBlocked(customer)) throw new CommandError("customer is not blocked");
    customer.declinedPayments = 0;
    return `customer ${customer.name} unblocked`;
  }

  createOrder(customerName: string): string {
    const customer = this.getCustomer(customerName);
    requireNotBlocked(customer);
    const id = `o${this.orders.size + 1}`;
    this.orders.set(id, { id, customer, lines: [], state: this.openState() });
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
    order.state = this.openState();
    return `order ${order.id} ${sku} ${line.units} total ${orderAmounts(order).total}`;
  }

  removeFromOrder(orderId: string, sku: string): string {
    const order = this.getOrder(orderId);
    requireOpen(order);
    const line = findLine(order, sku);
    if (!line) throw new CommandError("no such line");

    order.lines.splice(order.lines.indexOf(line), 1);
    order.state = this.openState();
    return `order ${order.id} total ${orderAmounts(order).total}`;
  }

  async pay(orderId: string): Promise<string> {
    const order = this.getOrder(orderId);
    const { customer } = order;
    requireNotBlocked(customer);
    requireOpen(order);
    if (order.lines.length === 0) throw new CommandError("order has no lines");

    const { total } = orderAmounts(order);
    const creditUsed = Math.min(customer.credit, total);
    const toCharge = total - creditUsed;
    const charge = toCharge > 0 ? await this.charge(customer, toCharge) : undefined;

    customer.credit -= creditUsed;
    customer.declinedPayments = 0;
    const payment: Payment = { total, creditUsed, charge, day: this.today };
    order.state = { name: "paid", payment };
    this.record(order, {
      sold: orderedUnits(order),
      back: [],
      charged: charge?.cents ?? 0,
      refunded: 0,
      creditGiven: 0,
      creditUsed,
    });
    return `paid ${order.id} ${paymentReply(payment)}`;
  }

  ship(orderId: string): string {
    const order = this.getOrder(orderId);
    if (order.state.name !== "paid") throw wrongState(order);

    for (const line of order.lines) {
      line.product.onHand -= line.units;
    }
    order.state = {
      name: "shipped",
      payment: order.state.payment,
      shipping: { day: this.today, givenBack: 0, refunded: 0 },
    };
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
        const givenBack = await this.giveBack(order.customer, payment, payment.total, 0);
        order.state = { name: "cancelled", payment };
        this.record(order, {
          sold: [],
          back: orderedUnits(order),
          charged: 0,
          refunded: givenBack.refunded,
          creditGiven: givenBack.credited,
          creditUsed: 0,
        });
        return [`cancelled ${order.id}`, ...givenBackReply(givenBack)].join(" ");
      }
      case "expired":
      case "shipped":
      case "returned":
      case "cancelled":
        throw wrongState(order);
    }
  }

  async returnUnits(orderId: string, sku: string, units: number): Promise<string> {
    const order = this.getOrder(orderId);
    const { state } = order;
    if (state.name !== "shipped") throw wrongState(order);
    const { payment, shipping } = state;
    if (this.today > shipping.day + RETURN_DAYS) throw new CommandError("return period is over");
    const line = findLine(order, sku);
    if (!line) throw new CommandError("no such line");
    const left = keptUnits(line);
    if (units > left) throw new CommandError(`only ${left} left to return`);

    line.returned += units;
    line.product.onHand += units;
    const kept = order.lines.map((each) => ({ product: each.product, units: keptUnits(each) }));
    const amount = Math.max(0, payment.total - shipping.givenBack - amountsOf(kept).total);
    const givenBack = await this.giveBack(order.customer, payment, amount, shipping.refunded);
    shipping.givenBack += amount;
    shipping.refunded += givenBack.refunded;
    if (order.lines.every((each) => keptUnits(each) === 0)) {
      order.state = { name: "returned", payment, shipping };
    }
    this.record(order, {
      sold: [],
      back: [{ product: line.product, units }],
      charged: 0,
      refunded: givenBack.refunded,
      creditGiven: givenBack.credited,
      creditUsed: 0,
    });
    return [`returned ${order.id} ${sku} ${units}`, ...givenBackReply(givenBack)].join(" ");
  }

  renew(orderId: string): string {
    const order = this.getOrder(orderId);
    requireNotBlocked(order.customer);
    if (order.state.name !== "expired") throw wrongState(order);
    for (const { product, units } of order.lines) {
      const free = this.freeUnits(product);
      if (units > free) throw new CommandError(`only ${free} free`);
    }

    order.state = this.openState();
    return `order ${order.id} open`;
  }

  showOrder(orderId: string): string {
    const order = this.getOrder(orderId);
    const reply = [
      `order ${order.id} ${order.customer.name} ${order.state.name}`,
      ...order.lines.map((line) => {
        const { sku, price } = line.product;
        const reply = `${sku} ${line.units} at ${price} = ${lineValue(line)}`;
        return line.returned > 0 ? `${reply} returned ${line.returned}` : reply;
      }),
    ];
    const amounts = orderAmounts(order);
    reply.push(`goods ${amounts.goods}`, discountReply(amounts), `total ${amounts.total}`);
    const payment = paymentOf(order.state);
    if (payment) reply.push(`paid ${paymentReply(payment)} day ${payment.day}`);
    const { state } = order;
    const hasReturns = order.lines.some((line) => line.returned > 0);
    if ((state.name === "shipped" || state.name === "returned") && hasReturns) {
      reply.push(`given back ${state.shipping.givenBack}`);
    }
    if (order.state.name === "open") reply.push(`deadline day ${order.state.deadline}`);
    return reply.join("\n");
  }

  /** Reports what moved on the days from `from` to `to`, for all customers or for one. */
  reportSales(from: number, to: number, customerName?: string): string {
    if (from > to) throw new CommandError("bad range");
    const customer = customerName === undefined ? undefined : this.getCustomer(customerName);

    const movements = this.movements.filter(
      (movement) =>
        movement.day >= from &&
        movement.day <= to &&
        (customer === undefined || movement.customer === customer),
    );
    const sold = movements.flatMap((movement) => movement.sold);
    const back = movements.flatMap((movement) => movement.back);
    const reply: string[] = [];
    for (const product of this.products.values()) {
      const soldUnits = unitsOf(product, sold);
      const backUnits = unitsOf(product, back);
      if (soldUnits > 0 || backUnits > 0) {
        reply.push(`${product.sku} sold ${soldUnits} back ${backUnits}`);
      }
    }
    const total = (money: (movement: Movement) => number) => sum(movements.map(money));
    const charged = total((movement) => movement.charged);
    const refunded = total((movement) => movement.refunded);
    reply.push(
      `charged ${charged}`,
      `refunded ${refunded}`,
      `net ${charged - refunded}`,
      `credit given ${total((movement) => movement.creditGiven)}`,
      `credit used ${total((movement) => movement.creditUsed)}`,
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

  private record(order: Order, movement: Omit<Movement, "day" | "customer">): void {
    this.movements.push({ day: this.today, customer: order.customer, ...movement });
  }

  /**
   * Gives an amount back to the customer of a payment. As much as the charge allows, after
   * what was already refunded on it, is refunded; the rest, and a refund that stays
   * unavailable, becomes store credit.
   */
  private async giveBack(
    customer: Customer,
    { charge }: Payment,
    amount: number,
    alreadyRefunded: number,
  ): Promise<GivenBack> {
    const toRefund = charge ? Math.min(amount, charge.cents - alreadyRefunded) : 0;
    let refunded = 0;
    if (charge && toRefund > 0) {
      const result = await withRetries(() => this.payments.refund(charge.reference, toRefund));
      if (result.status === "ok") refunded = toRefund;
    }
    const credited = amount - refunded;
    customer.credit += credited;
    return { refunded, credited };
  }

  /** Charges a customer, and gives the charge or throws the error of the failed payment. */
  private async charge(customer: Customer, cents: number): Promise<Charge> {
    const result = await withRetries(() => this.payments.charge(customer.account, cents));
    switch (result.status) {
      case "ok":
        return { reference: result.reference, cents };
      case "declined":
        customer.declinedPayments += 1;
        throw new CommandError(
          isBlocked(customer) ? "payment declined, customer blocked" : "payment declined",
        );
      case "unavailable":
        throw new CommandError("payment unavailable");
    }
  }

  /** The state of an order that was just opened or changed. */
  private openState(): OrderState {
    return { name: "open", deadline: this.today + OPEN_DAYS };
  }

  private freeUnits(product: Product): number {
    return product.onHand - this.reservedUnits(product);
  }

  private reservedUnits(product: Product): number {
    return unitsInOrders(product, [...this.orders.values()].filter(reservesStock));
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

/** One form of a command: the words it takes after the name, and what it does with them. */
interface CommandForm {
  readonly wordCount: number;
  run(words: readonly string[]): string | Promise<string>;
}

/** Makes a command form that parses its words, one parser for each, before it runs. */
function command<const Parsers extends readonly Parser[]>(
  parsers: Parsers,
  run: (...args: ParsedWords<Parsers>) => string | Promise<string>,
): CommandForm {
  return {
    wordCount: parsers.length,
    run(words) {
      const args = parsers.map((parse, index) => parse(words[index]!));
      return run(...(args as ParsedWords<Parsers>));
    },
  };
}

/** The commands by name. A command has one or more forms with different numbers of words. */
function createCommands(office: BackOffice): ReadonlyMap<string, readonly CommandForm[]> {
  return new Map([
    ["day", [command([parseNumber], (day) => office.setDay(day))]],
    [
      "product",
      [command([parseWord, parseNumber], (sku, price) => office.createProduct(sku, price))],
    ],
    [
      "receive",
      [command([parseWord, parseNumber], (sku, units) => office.receive(sku, units))],
    ],
    ["stock", [command([parseWord], (sku) => office.showStock(sku))]],
    [
      "customer",
      [command([parseWord, parseWord], (name, account) => office.registerCustomer(name, account))],
    ],
    [
      "account",
      [command([parseWord, parseWord], (name, account) => office.replaceAccount(name, account))],
    ],
    ["credit", [command([parseWord], (name) => office.showCredit(name))]],
    ["unblock", [command([parseWord], (name) => office.unblock(name))]],
    ["order", [command([parseWord], (customer) => office.createOrder(customer))]],
    [
      "add",
      [
        command([parseWord, parseWord, parseNumber], (order, sku, units) =>
          office.addToOrder(order, sku, units),
        ),
      ],
    ],
    [
      "remove",
      [command([parseWord, parseWord], (order, sku) => office.removeFromOrder(order, sku))],
    ],
    ["pay", [command([parseWord], (order) => office.pay(order))]],
    ["ship", [command([parseWord], (order) => office.ship(order))]],
    ["cancel", [command([parseWord], (order) => office.cancel(order))]],
    ["renew", [command([parseWord], (order) => office.renew(order))]],
    [
      "return",
      [
        command([parseWord, parseWord, parseNumber], (order, sku, units) =>
          office.returnUnits(order, sku, units),
        ),
      ],
    ],
    ["show", [command([parseWord], (order) => office.showOrder(order))]],
    [
      "sales",
      [
        command([parseNumber, parseNumber], (from, to) => office.reportSales(from, to)),
        command([parseNumber, parseNumber, parseWord], (from, to, customer) =>
          office.reportSales(from, to, customer),
        ),
      ],
    ],
  ]);
}

export function createService(payments: Payments): Service {
  const commands = createCommands(new BackOffice(payments));
  return {
    async execute(line) {
      const [name = "", ...words] = line.split(" ");
      try {
        const forms = commands.get(name);
        if (!forms) throw new CommandError("unknown command");
        const form = forms.find(({ wordCount }) => wordCount === words.length);
        if (!form) throw new CommandError("usage");
        return await form.run(words);
      } catch (error) {
        if (error instanceof CommandError) return `error ${error.message}`;
        throw error;
      }
    },
  };
}
