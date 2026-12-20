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

export type PaymentFailure = { readonly kind: "paymentDeclined" } | ProviderUnavailable;

/** A balance paid off: the amount, and the account that paid it. */
export interface Settled {
  readonly amount: number;
  readonly paid: Paid;
}

export type BalanceFailure =
  | UnknownCustomer
  | { readonly kind: "owesNothing"; readonly customer: string }
  | { readonly kind: "owesOnly"; readonly customer: string; readonly balance: number };

export class Billing {
  private readonly entries: LedgerEntry[] = [];
  private waived = 0;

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
      return succeeded({ account: customer.account, fromBackup: false });
    }
    if (main.failure.kind !== "paymentDeclined" || customer.backup === undefined) {
      return main;
    }
    const backup = await this.chargeAccount(customerName, customer.backup, amount, purpose);
    return backup.ok ? succeeded({ account: customer.backup, fromBackup: true }) : backup;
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
  async payBalance(customerName: string): Promise<Outcome<Settled, BalanceFailure | PaymentFailure>> {
    const customer = this.customers.find(customerName);
    if (customer === undefined) {
      return failed({ kind: "unknownCustomer", customer: customerName });
    }
    if (!owesMoney(customer)) {
      return failed({ kind: "owesNothing", customer: customerName });
    }
    const amount = customer.balance;
    const payment = await this.charge(customerName, amount, { kind: "pay" });
    if (!payment.ok) {
      return payment;
    }
    this.customers.deductFromBalance(customerName, amount);
    return succeeded({ amount, paid: payment.value });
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
