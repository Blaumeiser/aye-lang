// Money: charging customers and refunding them through the payment provider,
// paying off and waiving balances, and the ledger of all money that moved.

import type { Provider } from "./payments.ts";
import {
  owesMoney,
  type Customers,
  type ProviderUnavailable,
  type UnknownCustomer,
} from "./customers.ts";

/** Either a value, or the reason why the operation did nothing. */
export type Outcome<T, F> =
  | { readonly ok: true; readonly value: T }
  | { readonly ok: false; readonly failure: F };

export function succeeded<T>(value: T): { readonly ok: true; readonly value: T } {
  return { ok: true, value };
}

export function failed<F>(failure: F): { readonly ok: false; readonly failure: F } {
  return { ok: false, failure };
}

export type ChargePurpose =
  | { readonly kind: "rent"; readonly rentalId: string }
  | { readonly kind: "extend"; readonly rentalId: string }
  | { readonly kind: "fee"; readonly rentalId: string }
  | { readonly kind: "pay" };

export type RefundPurpose = { readonly kind: "cancel"; readonly rentalId: string };

interface Movement {
  readonly customer: string;
  readonly account: string;
  readonly amount: number;
}

/** One successful money movement through the provider. */
export type LedgerEntry =
  | (Movement & { readonly direction: "charge"; readonly purpose: ChargePurpose })
  | (Movement & { readonly direction: "refund"; readonly purpose: RefundPurpose });

export type PaymentFailure =
  | { readonly kind: "paymentDeclined" }
  /** The account refuses this amount in one charge; `limit` is the most it accepts. */
  | { readonly kind: "overLimit"; readonly account: string; readonly limit: number }
  | ProviderUnavailable;

/** A charge that was paid: by the customer's main account, or by their backup after the main one refused. */
export interface Payment {
  readonly account: string;
  readonly fromBackup: boolean;
}

/** A balance paid off: the amount, how it was paid, and what is still owed. */
export interface BalancePaid {
  readonly amount: number;
  readonly payment: Payment;
  readonly remaining: number;
}

/** Whether an account refused a charge, as opposed to the provider being unavailable. */
function isRefusal(failure: PaymentFailure): boolean {
  return failure.kind === "paymentDeclined" || failure.kind === "overLimit";
}

export type BalanceFailure =
  | UnknownCustomer
  | { readonly kind: "owesNothing"; readonly customer: string }
  | { readonly kind: "owesOnly"; readonly customer: string; readonly balance: number };

export class Billing {
  private readonly entries: LedgerEntry[] = [];
  private waived = 0;
  /** The day of each customer's latest successful pay charge. */
  private readonly paidOn = new Map<string, number>();

  constructor(
    private readonly provider: Provider,
    private readonly customers: Customers,
  ) {}

  /**
   * Charges a customer: the main account first, and the backup account if the
   * main one declines. On success records the charge in the ledger and gives
   * the account that paid.
   */
  async charge(
    customerName: string,
    amount: number,
    purpose: ChargePurpose,
  ): Promise<Outcome<Payment, PaymentFailure>> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      throw new Error(`billing: unknown customer ${customerName}`);
    }
    const { account, backup } = customer;
    const mainCharge = await this.chargeAccount(customerName, account, amount, purpose);
    if (mainCharge.ok) {
      return succeeded({ account, fromBackup: false });
    }
    if (!isRefusal(mainCharge.failure) || backup === undefined) {
      return mainCharge;
    }
    const backupCharge = await this.chargeAccount(customerName, backup, amount, purpose);
    if (!backupCharge.ok) {
      return backupCharge;
    }
    return succeeded({ account: backup, fromBackup: true });
  }

  /** One charge to one account: on success records it in the ledger. */
  private async chargeAccount(
    customerName: string,
    account: string,
    amount: number,
    purpose: ChargePurpose,
  ): Promise<Outcome<void, PaymentFailure>> {
    const result = await this.provider.charge(account, amount);
    switch (result.status) {
      case "ok":
        this.entries.push({ direction: "charge", customer: customerName, account, amount, purpose });
        return succeeded(undefined);
      case "declined":
        return failed({ kind: "paymentDeclined" });
      case "limit":
        return failed({ kind: "overLimit", account, limit: result.value });
      case "unavailable":
        return failed({ kind: "paymentUnavailable" });
    }
  }

  /** Gives money back to the given account of a customer; on success records the refund in the ledger. */
  async refund(
    customerName: string,
    account: string,
    amount: number,
    purpose: RefundPurpose,
  ): Promise<ProviderUnavailable | undefined> {
    const result = await this.provider.refund(account, amount);
    switch (result.status) {
      case "ok":
        this.entries.push({ direction: "refund", customer: customerName, account, amount, purpose });
        return undefined;
      case "unavailable":
        return { kind: "paymentUnavailable" };
    }
  }

  /**
   * Charges a customer the whole balance and clears it. If the account refuses
   * the whole amount for its limit, pays the limit instead, leaving the rest owed.
   */
  async payBalance(
    customerName: string,
    today: number,
  ): Promise<Outcome<BalancePaid, BalanceFailure | PaymentFailure>> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      return failed({ kind: "unknownCustomer", customer: customerName });
    }
    if (!owesMoney(customer)) {
      return failed({ kind: "owesNothing", customer: customerName });
    }
    const amount = customer.balance;
    const payment = await this.charge(customerName, amount, { kind: "pay" });
    if (payment.ok) {
      this.customers.deductFromBalance(customerName, amount);
      this.paidOn.set(customerName, today);
      return succeeded({ amount, payment: payment.value, remaining: 0 });
    }
    if (payment.failure.kind !== "overLimit") {
      return payment;
    }
    const { account, limit } = payment.failure;
    const partial = await this.chargeAccount(customerName, account, limit, { kind: "pay" });
    if (!partial.ok) {
      return partial;
    }
    this.customers.deductFromBalance(customerName, limit);
    this.paidOn.set(customerName, today);
    const paidBy = { account, fromBackup: account !== customer.account };
    return succeeded({ amount: limit, payment: paidBy, remaining: amount - limit });
  }

  /** The day of the customer's latest successful pay charge, or undefined if they never paid. */
  lastPaidDay(customerName: string): number | undefined {
    return this.paidOn.get(customerName);
  }

  /** Forgives part of a customer's balance, without moving money; gives the new balance. */
  waive(customerName: string, amount: number): Outcome<number, BalanceFailure> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      return failed({ kind: "unknownCustomer", customer: customerName });
    }
    if (amount > customer.balance) {
      return failed({ kind: "owesOnly", customer: customerName, balance: customer.balance });
    }
    const newBalance = customer.balance - amount;
    this.customers.deductFromBalance(customerName, amount);
    this.waived += amount;
    return succeeded(newBalance);
  }

  /** All successful money movements, in the order they happened. */
  ledger(): readonly LedgerEntry[] {
    return [...this.entries];
  }

  /** The sum of all amounts forgiven with `waive`. */
  waivedTotal(): number {
    return this.waived;
  }
}
