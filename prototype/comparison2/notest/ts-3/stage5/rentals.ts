// Rentals and their life: rent, extend, return, swap and cancel.

import type { Catalog, ItemCondition, NoneAvailable, UnknownCategory } from "./catalog.ts";
import {
  owesMoney,
  type Customer,
  type Customers,
  type ProviderUnavailable,
  type UnknownCustomer,
} from "./customers.ts";
import { extensionPrice, lateFee, lossFee, rentalPrice } from "./pricing.ts";
import {
  failed,
  succeeded,
  type Billing,
  type Outcome,
  type Payment,
  type PaymentFailure,
} from "./billing.ts";

/** A customer may have at most this many open rentals. */
export const MAX_OPEN_RENTALS = 3;

export type RentalState =
  | { readonly kind: "open" }
  | { readonly kind: "returned"; readonly day: number }
  | { readonly kind: "cancelled" }
  | { readonly kind: "lost"; readonly day: number };

export type RentalStateName = RentalState["kind"];

export interface Rental {
  /** `r1`, `r2`, ... in the order of successful rents. */
  readonly id: string;
  readonly customer: string;
  readonly category: string;
  /** The item out on the rental; after a swap, the new one. */
  readonly item: string;
  /** The daily rate in cents, fixed on the day of the rent. */
  readonly rate: number;
  readonly startDay: number;
  /** The day the item must be back. */
  readonly dueDay: number;
  readonly state: RentalState;
  /** Rent plus all extensions, in cents. */
  readonly amountPaid: number;
  /** The account that paid the rent; a cancel refunds to it. */
  readonly rentAccount: string;
}

/** How late an overdue rental is, and the fee it would cost if returned now. */
export interface Lateness {
  readonly lateDays: number;
  readonly fee: number;
}

export type UnknownRental = { readonly kind: "unknownRental"; readonly rental: string };
export type RentalNotOpen = {
  readonly kind: "rentalNotOpen";
  readonly rental: string;
  readonly state: RentalStateName;
};
export type CustomerOwes = {
  readonly kind: "customerOwes";
  readonly customer: string;
  readonly balance: number;
};

export type RentFailure =
  | UnknownCustomer
  | UnknownCategory
  | CustomerOwes
  | { readonly kind: "tooManyOpenRentals"; readonly customer: string; readonly limit: number }
  | NoneAvailable
  | PaymentFailure;

export type ExtendFailure =
  | UnknownRental
  | RentalNotOpen
  | { readonly kind: "rentalOverdue"; readonly rental: string }
  | CustomerOwes
  | PaymentFailure;

export type ReturnFailure = UnknownRental | RentalNotOpen;

export type LostFailure = UnknownRental | RentalNotOpen;

export type SwapFailure = UnknownRental | RentalNotOpen | NoneAvailable;

export type CancelFailure =
  | UnknownRental
  | RentalNotOpen
  | { readonly kind: "startedEarlier"; readonly rental: string; readonly startDay: number }
  | ProviderUnavailable;

export interface Priced {
  readonly rental: Rental;
  /** What the customer was charged, in cents. */
  readonly price: number;
  /** Which account paid the charge. */
  readonly payment: Payment;
}

export interface Returned {
  readonly rental: Rental;
  /** Present when the rental came back late. */
  readonly lateness: Lateness | undefined;
  /** Which account paid the late fee at the counter; undefined when the fee went on the balance or was 0. */
  readonly feePaidBy: Payment | undefined;
}

export interface Lost {
  readonly rental: Rental;
  /** What the customer was charged for the tool, in cents. */
  readonly lossFee: number;
  /** Present when the rental was overdue; its late fee was added to the customer's balance. */
  readonly lateness: Lateness | undefined;
}

export interface Swapped {
  readonly oldItem: string;
  readonly newItem: string;
}

type Mutable<T> = { -readonly [K in keyof T]: T[K] };
type OpenLookup = Outcome<Mutable<Rental>, UnknownRental | RentalNotOpen>;

/** Whether a rental was closed after its due day: returned late or lost late. */
function closedLate(rental: Rental): boolean {
  const { state } = rental;
  return (state.kind === "returned" || state.kind === "lost") && state.day > rental.dueDay;
}

/** The days hired so far, including extensions. */
function daysHired(rental: Rental): number {
  return rental.dueDay - rental.startDay;
}

export class Rentals {
  private readonly rentals: Mutable<Rental>[] = [];

  constructor(
    private readonly catalog: Catalog,
    private readonly customers: Customers,
    private readonly billing: Billing,
  ) {}

  /**
   * The rental's lateness if it is open and past its due day, else undefined.
   * The fee depends on whether the customer is punctual: no other rental of
   * theirs was closed late (the rental itself never counts).
   */
  latenessOf(rental: Rental, today: number): Lateness | undefined {
    if (rental.state.kind !== "open" || today <= rental.dueDay) {
      return undefined;
    }
    const lateDays = today - rental.dueDay;
    const punctual = !this.rentals.some(
      (other) => other.customer === rental.customer && other.id !== rental.id && closedLate(other),
    );
    return { lateDays, fee: lateFee(rental.rate, lateDays, punctual) };
  }

  /** Hires out the first available item of a category to a customer for `days` days, charging the price. */
  async rent(
    customerName: string,
    categoryName: string,
    days: number,
    today: number,
  ): Promise<Outcome<Priced, RentFailure>> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      return failed({ kind: "unknownCustomer", customer: customerName });
    }
    const category = this.catalog.findCategory(categoryName);
    if (category === undefined) {
      return failed({ kind: "unknownCategory", category: categoryName });
    }
    const debt = debtOf(customer);
    if (debt !== undefined) {
      return failed(debt);
    }
    if (this.openRentalsOf(customerName).length >= MAX_OPEN_RENTALS) {
      return failed({ kind: "tooManyOpenRentals", customer: customerName, limit: MAX_OPEN_RENTALS });
    }
    const item = this.catalog.firstAvailable(categoryName);
    if (item === undefined) {
      return failed({ kind: "noneAvailable", category: categoryName });
    }
    const id = `r${this.rentals.length + 1}`;
    const price = rentalPrice(category.rate, days);
    const payment = await this.billing.charge(customerName, price, { kind: "rent", rentalId: id });
    if (!payment.ok) {
      return payment;
    }
    this.catalog.handOut(item.code, id);
    const rental: Mutable<Rental> = {
      id,
      customer: customerName,
      category: categoryName,
      item: item.code,
      rate: category.rate,
      startDay: today,
      dueDay: today + days,
      state: { kind: "open" },
      amountPaid: price,
      rentAccount: payment.value.account,
    };
    this.rentals.push(rental);
    return succeeded({ rental, price, payment: payment.value });
  }

  /** Moves the due day of an open, not overdue rental `days` days later, charging the extension. */
  async extend(id: string, days: number, today: number): Promise<Outcome<Priced, ExtendFailure>> {
    const found = this.findOpen(id);
    if (!found.ok) {
      return found;
    }
    const rental = found.value;
    if (this.latenessOf(rental, today) !== undefined) {
      return failed({ kind: "rentalOverdue", rental: id });
    }
    const debt = debtOf(this.customerOf(rental));
    if (debt !== undefined) {
      return failed(debt);
    }
    const price = extensionPrice(rental.rate, daysHired(rental), days);
    const payment = await this.billing.charge(rental.customer, price, { kind: "extend", rentalId: id });
    if (!payment.ok) {
      return payment;
    }
    rental.dueDay += days;
    rental.amountPaid += price;
    return succeeded({ rental, price, payment: payment.value });
  }

  /**
   * Closes an open rental as returned today. The item becomes available, or
   * goes to repair if damaged. A late fee is charged to the customer; if the
   * charge does not go through, it is added to the customer's balance.
   */
  async returnItem(id: string, condition: ItemCondition, today: number): Promise<Outcome<Returned, ReturnFailure>> {
    const found = this.findOpen(id);
    if (!found.ok) {
      return found;
    }
    const rental = found.value;
    const lateness = this.latenessOf(rental, today);
    const feePaidBy = lateness === undefined ? undefined : await this.chargeLateFee(rental, lateness.fee);
    rental.state = { kind: "returned", day: today };
    this.catalog.takeBack(rental.item, condition);
    if (lateness !== undefined && feePaidBy === undefined) {
      this.customers.addToBalance(rental.customer, lateness.fee);
    }
    return succeeded({ rental, lateness, feePaidBy });
  }

  /** Charges a late fee at the counter. Gives who paid, or undefined if the fee is 0 or the charge did not go through. */
  private async chargeLateFee(rental: Rental, fee: number): Promise<Payment | undefined> {
    if (fee === 0) {
      return undefined;
    }
    const payment = await this.billing.charge(rental.customer, fee, { kind: "fee", rentalId: rental.id });
    return payment.ok ? payment.value : undefined;
  }

  /**
   * Closes an open rental as lost today. The item stays tied to the rental
   * as lost; the loss fee, and a late fee if overdue, are added to the
   * customer's balance. Nothing is refunded and no provider call is made.
   */
  lose(id: string, today: number): Outcome<Lost, LostFailure> {
    const found = this.findOpen(id);
    if (!found.ok) {
      return found;
    }
    const rental = found.value;
    const lateness = this.latenessOf(rental, today);
    const fee = lossFee(rental.rate);
    rental.state = { kind: "lost", day: today };
    this.catalog.markLost(rental.item, id);
    this.customers.addToBalance(rental.customer, fee);
    if (lateness !== undefined) {
      this.customers.addToBalance(rental.customer, lateness.fee);
    }
    return succeeded({ rental, lossFee: fee, lateness });
  }

  /**
   * Exchanges the item of an open rental for the first available item of
   * its category; the old item goes to repair. Days and money stay as they are.
   */
  swap(id: string): Outcome<Swapped, SwapFailure> {
    const found = this.findOpen(id);
    if (!found.ok) {
      return found;
    }
    const rental = found.value;
    const replacement = this.catalog.firstAvailable(rental.category);
    if (replacement === undefined) {
      return failed({ kind: "noneAvailable", category: rental.category });
    }
    const oldItem = rental.item;
    this.catalog.takeBack(oldItem, "damaged");
    this.catalog.handOut(replacement.code, id);
    rental.item = replacement.code;
    return succeeded({ oldItem, newItem: replacement.code });
  }

  /**
   * Undoes an open rental on its start day: refunds everything paid for it
   * to the account that paid the rent, and makes its item available. Gives
   * the amount refunded.
   */
  async cancel(id: string, today: number): Promise<Outcome<number, CancelFailure>> {
    const found = this.findOpen(id);
    if (!found.ok) {
      return found;
    }
    const rental = found.value;
    if (today !== rental.startDay) {
      return failed({ kind: "startedEarlier", rental: id, startDay: rental.startDay });
    }
    const refundFailure = await this.billing.refund(
      rental.customer,
      rental.rentAccount,
      rental.amountPaid,
      { kind: "cancel", rentalId: id },
    );
    if (refundFailure !== undefined) {
      return failed(refundFailure);
    }
    rental.state = { kind: "cancelled" };
    this.catalog.takeBack(rental.item, "intact");
    return succeeded(rental.amountPaid);
  }

  /** All rentals, in rental number order. */
  all(): readonly Rental[] {
    return [...this.rentals];
  }

  /** The open rentals, in rental number order. */
  openRentals(): readonly Rental[] {
    return this.rentals.filter((rental) => rental.state.kind === "open");
  }

  /** A customer's rentals in all states, in rental number order. */
  rentalsOf(customerName: string): readonly Rental[] {
    return this.rentals.filter((rental) => rental.customer === customerName);
  }

  /** A customer's open rentals, in rental number order. */
  openRentalsOf(customerName: string): readonly Rental[] {
    return this.openRentals().filter((rental) => rental.customer === customerName);
  }

  /** A customer's lost rentals, in rental number order. */
  lostRentalsOf(customerName: string): readonly Rental[] {
    return this.rentalsOf(customerName).filter((rental) => rental.state.kind === "lost");
  }

  private findOpen(id: string): OpenLookup {
    const rental = this.rentals.find((candidate) => candidate.id === id);
    if (rental === undefined) {
      return failed({ kind: "unknownRental", rental: id });
    }
    if (rental.state.kind !== "open") {
      return failed({ kind: "rentalNotOpen", rental: id, state: rental.state.kind });
    }
    return succeeded(rental);
  }

  private customerOf(rental: Rental): Customer {
    const customer = this.customers.find(rental.customer);
    if (customer === undefined) {
      throw new Error(`rentals: ${rental.id} has unknown customer ${rental.customer}`);
    }
    return customer;
  }
}

/** Why a customer may not hire more: the money they owe, if any. */
function debtOf(customer: Customer): CustomerOwes | undefined {
  if (!owesMoney(customer)) {
    return undefined;
  }
  return { kind: "customerOwes", customer: customer.name, balance: customer.balance };
}
