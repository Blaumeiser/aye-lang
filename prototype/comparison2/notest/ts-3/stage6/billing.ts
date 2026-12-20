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
  | ProviderUnavailable
  | { readonly kind: "paymentOverLimit"; readonly account: string; readonly limit: number };

/** The account that paid a charge, and whether it was the customer's backup. */
export interface Payment {
  readonly account: string;
  readonly fromBackup: boolean;
}

/** A balance paid off: the amount paid now, how it was paid, and what is still owed. */
export interface BalancePaid {
  readonly amount: number;
  readonly payment: Payment;
  readonly owes: number;
}

export type BalanceFailure =
  | UnknownCustomer
  | { readonly kind: "owesNothing"; readonly customer: string }
  | { readonly kind: "owesOnly"; readonly customer: string; readonly balance: number };

export class Billing {
  private readonly entries: LedgerEntry[] = [];
  private readonly lastPaidDays = new Map<string, number>();
  private waived = 0;

  constructor(
    private readonly provider: Provider,
    private readonly customers: Customers,
  ) {}

  /**
   * Charges a customer's main account, or their backup account when the main
   * one declines; on success records the charge in the ledger and gives who paid.
   */
  async charge(customerName: string, amount: number, purpose: ChargePurpose): Promise<Outcome<Payment, PaymentFailure>> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      throw new Error(`billing: unknown customer ${customerName}`);
    }
    const mainCharge = await this.chargeAccount(customerName, customer.account, amount, purpose);
    if (mainCharge.ok) {
      return succeeded({ account: customer.account, fromBackup: false });
    }
    const mainKind = mainCharge.failure.kind;
    const triesBackup = mainKind === "paymentDeclined" || mainKind === "paymentOverLimit";
    if (!triesBackup || customer.backup === undefined) {
      return mainCharge;
    }
    const backupCharge = await this.chargeAccount(customerName, customer.backup, amount, purpose);
    if (!backupCharge.ok) {
      return backupCharge;
    }
    return succeeded({ account: customer.backup, fromBackup: true });
  }

  /** One charge to one account; on success records it in the ledger. */
  private async chargeAccount(
    customerName: string,
    account: string,
    amount: number,
    purpose: ChargePurpose,
  ): Promise<Outcome<undefined, PaymentFailure>> {
    const result = await this.provider.charge(account, amount);
    switch (result.status) {
      case "ok":
        this.entries.push({ direction: "charge", customer: customerName, account, amount, purpose });
        return succeeded(undefined);
      case "declined":
        return failed({ kind: "paymentDeclined" });
      case "unavailable":
        return failed({ kind: "paymentUnavailable" });
      case "limit":
        return failed({ kind: "paymentOverLimit", account, limit: result.value });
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
   * Charges a customer the whole balance and clears it. When the provider's
   * limit stops that, pays the limit instead (on the account that gave it)
   * and leaves the rest owed.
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
      this.lastPaidDays.set(customerName, today);
      return succeeded({ amount, payment: payment.value, owes: customer.balance });
    }
    const { failure } = payment;
    if (failure.kind !== "paymentOverLimit") {
      return payment;
    }
    const limited = await this.chargeAccount(customerName, failure.account, failure.limit, { kind: "pay" });
    if (!limited.ok) {
      return limited;
    }
    this.customers.deductFromBalance(customerName, failure.limit);
    this.lastPaidDays.set(customerName, today);
    const fromBackup = failure.account === customer.backup;
    return succeeded({
      amount: failure.limit,
      payment: { account: failure.account, fromBackup },
      owes: customer.balance,
    });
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

  /** The day of the customer's latest payment of the balance, if they have paid one. */
  lastPaidDayOf(customerName: string): number | undefined {
    return this.lastPaidDays.get(customerName);
  }

  /** The sum of all amounts forgiven with `waive`. */
  waivedTotal(): number {
    return this.waived;
  }
}
