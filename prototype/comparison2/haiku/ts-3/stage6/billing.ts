// Money: charging customers and refunding them through the payment provider,
// paying off and waiving balances, and the ledger of all money that moved.

import type { Provider } from "./payments.ts";
import {
  owesMoney,
  type Customer,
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

/** The account that paid a charge, and whether it was the customer's backup account. */
export interface Paid {
  readonly account: string;
  readonly fromBackup: boolean;
}

interface Movement {
  readonly customer: string;
  readonly account: string;
  readonly amount: number;
}

/** One successful money movement through the provider. */
export type LedgerEntry =
  | (Movement & { readonly direction: "charge"; readonly purpose: ChargePurpose })
  | (Movement & { readonly direction: "refund"; readonly purpose: RefundPurpose });

/** The account refused the amount as above its limit for one charge; `account` is the one that answered. */
export type OverLimit = { readonly kind: "paymentOverLimit"; readonly limit: number; readonly account: string };

export type PaymentFailure = { readonly kind: "paymentDeclined" } | ProviderUnavailable | OverLimit;

/** Money paid towards a balance: the amount, the account that paid it, and what is still owed. */
export interface Settled {
  readonly amount: number;
  readonly paid: Paid;
  readonly balance: number;
}

export type BalanceFailure =
  | UnknownCustomer
  | { readonly kind: "owesNothing"; readonly customer: string }
  | { readonly kind: "owesOnly"; readonly customer: string; readonly balance: number };

/** The account that paid a charge, as the customer's main or backup account. */
function paidBy(customer: Customer, account: string): Paid {
  return { account, fromBackup: account === customer.backup };
}

export class Billing {
  private readonly entries: LedgerEntry[] = [];
  private waived = 0;
  /** The day of each customer's latest successful payment of a balance. */
  private readonly lastPaid = new Map<string, number>();

  constructor(
    private readonly provider: Provider,
    private readonly customers: Customers,
  ) {}

  /**
   * Charges a customer's main account; if it declines and the customer has a
   * backup, charges the backup the same amount. Gives the account that paid.
   */
  async charge(customerName: string, amount: number, purpose: ChargePurpose): Promise<Outcome<Paid, PaymentFailure>> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      throw new Error(`billing: unknown customer ${customerName}`);
    }
    const main = await this.chargeAccount(customerName, customer.account, amount, purpose);
    if (main.ok) {
      return succeeded(paidBy(customer, customer.account));
    }
    const refused = main.failure.kind === "paymentDeclined" || main.failure.kind === "paymentOverLimit";
    if (!refused || customer.backup === undefined) {
      return main;
    }
    const backup = await this.chargeAccount(customerName, customer.backup, amount, purpose);
    return backup.ok ? succeeded(paidBy(customer, customer.backup)) : backup;
  }

  /** One charge call to one account; on success records it in the ledger. */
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
        return failed({ kind: "paymentOverLimit", limit: result.value, account });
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

  /** Charges a customer the whole balance and clears it; gives the amount paid and the account that paid it. */
  async payBalance(customerName: string, today: number): Promise<Outcome<Settled, BalanceFailure | PaymentFailure>> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      return failed({ kind: "unknownCustomer", customer: customerName });
    }
    if (!owesMoney(customer)) {
      return failed({ kind: "owesNothing", customer: customerName });
    }
    const owed = customer.balance;
    const payment = await this.charge(customerName, owed, { kind: "pay" });
    if (payment.ok) {
      this.customers.deductFromBalance(customerName, owed);
      this.lastPaid.set(customerName, today);
      return succeeded({ amount: owed, paid: payment.value, balance: 0 });
    }
    const failure = payment.failure;
    if (failure.kind !== "paymentOverLimit") {
      return payment;
    }
    // The account refused the whole balance: it pays what its limit allows instead.
    const partial = await this.chargeAccount(customerName, failure.account, failure.limit, { kind: "pay" });
    if (!partial.ok) {
      return partial;
    }
    this.customers.deductFromBalance(customerName, failure.limit);
    this.lastPaid.set(customerName, today);
    return succeeded({
      amount: failure.limit,
      paid: paidBy(customer, failure.account),
      balance: owed - failure.limit,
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

  /** The day of the customer's latest successful payment of a balance, if they have made one. */
  lastPaidDay(customerName: string): number | undefined {
    return this.lastPaid.get(customerName);
  }

  /** The sum of all amounts forgiven with `waive`. */
  waivedTotal(): number {
    return this.waived;
  }
}
