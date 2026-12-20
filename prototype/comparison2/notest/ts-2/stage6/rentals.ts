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
  /** The account that took the charge. */
  readonly payment: Payment;
}

export interface Returned {
  readonly rental: Rental;
  /** Present when the rental came back late. */
  readonly lateness: Lateness | undefined;
  /** The account the late fee was charged to; undefined when it went on the balance instead, or there was no fee. */
  readonly feePaidBy: Payment | undefined;
}

/** A rental reported lost: the loss fee charged to the balance, and the late fee if it was overdue. */
export interface Lost {
  readonly rental: Rental;
  readonly fee: number;
  readonly lateness: Lateness | undefined;
}

export type LostFailure = UnknownRental | RentalNotOpen;

export interface Swapped {
  readonly oldItem: string;
  readonly newItem: string;
}

type Mutable<T> = { -readonly [K in keyof T]: T[K] };
type OpenLookup = Outcome<Mutable<Rental>, UnknownRental | RentalNotOpen>;

/** Whether a rental was closed (returned or lost) after its due day. */
function closedLate(rental: Rental): boolean {
  const state = rental.state;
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
   * goes to repair if damaged. A late fee is charged to the customer; if that
   * charge does not go through, the fee is added to the balance instead.
   */
  async returnItem(id: string, condition: ItemCondition, today: number): Promise<Outcome<Returned, ReturnFailure>> {
    const found = this.findOpen(id);
    if (!found.ok) {
      return found;
    }
    const rental = found.value;
    const lateness = this.latenessOf(rental, today);
    rental.state = { kind: "returned", day: today };
    this.catalog.takeBack(rental.item, condition);
    const feePaidBy = await this.settleLateFee(rental, lateness);
    return succeeded({ rental, lateness, feePaidBy });
  }

  /** Charges a late fee to the customer, or adds it to the balance if the charge fails. Gives the payment, if charged. */
  private async settleLateFee(rental: Rental, lateness: Lateness | undefined): Promise<Payment | undefined> {
    if (lateness === undefined || lateness.fee === 0) {
      return undefined;
    }
    const payment = await this.billing.charge(rental.customer, lateness.fee, {
      kind: "fee",
      rentalId: rental.id,
    });
    if (payment.ok) {
      return payment.value;
    }
    this.customers.addToBalance(rental.customer, lateness.fee);
    return undefined;
  }

  /**
   * Closes an open rental as lost today. Its item stays lost on this rental;
   * the loss fee, and a late fee if it was overdue, are added to the balance.
   */
  lose(id: string, today: number): Outcome<Lost, LostFailure> {
    const found = this.findOpen(id);
    if (!found.ok) {
      return found;
    }
    const rental = found.value;
    const lateness = this.latenessOf(rental, today);
    rental.state = { kind: "lost", day: today };
    this.catalog.markLost(rental.item, id);
    const fee = lossFee(rental.rate);
    this.customers.addToBalance(rental.customer, fee);
    if (lateness !== undefined) {
      this.customers.addToBalance(rental.customer, lateness.fee);
    }
    return succeeded({ rental, fee, lateness });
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

  /** The rental's lateness if it is open and past its due day, else undefined. */
  latenessOf(rental: Rental, today: number): Lateness | undefined {
    if (rental.state.kind !== "open" || today <= rental.dueDay) {
      return undefined;
    }
    const lateDays = today - rental.dueDay;
    return { lateDays, fee: lateFee(rental.rate, lateDays, this.isPunctual(rental)) };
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

  /** A customer is punctual unless another of their rentals was closed late. */
  private isPunctual(rental: Rental): boolean {
    return !this.rentalsOf(rental.customer).some(
      (other) => other.id !== rental.id && closedLate(other),
    );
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
