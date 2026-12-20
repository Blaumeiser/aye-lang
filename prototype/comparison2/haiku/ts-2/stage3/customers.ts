// The customers: their payment accounts, the balances they owe, and the
// check of an account with the payment provider whenever one is set.

import type { Provider } from "./payments.ts";

export interface Customer {
  readonly name: string;
  /** The main account at the payment provider that charges go to. */
  readonly account: string;
  /** The account charged when the main one declines; undefined when the customer has none. */
  readonly backup: string | undefined;
  /** Money the customer owes the shop, in cents; never below 0. */
  readonly balance: number;
  readonly dayAdded: number;
}

export type UnknownCustomer = { readonly kind: "unknownCustomer"; readonly customer: string };
export type ProviderUnavailable = { readonly kind: "paymentUnavailable" };

export type AccountFailure =
  | { readonly kind: "accountInvalid"; readonly account: string }
  | ProviderUnavailable;

export type BackupIsAccount = { readonly kind: "backupIsAccount" };
export type NoBackup = { readonly kind: "noBackup"; readonly customer: string };

export type CustomerFailure =
  | UnknownCustomer
  | { readonly kind: "customerExists"; readonly customer: string }
  | BackupIsAccount
  | NoBackup
  | AccountFailure;

type Mutable<T> = { -readonly [K in keyof T]: T[K] };

/** Whether the customer owes the shop money. */
export function owesMoney(customer: Customer): boolean {
  return customer.balance > 0;
}

export class Customers {
  // A Map keeps its entries in the order they were added.
  private readonly customers = new Map<string, Mutable<Customer>>();

  constructor(private readonly provider: Provider) {}

  /**
   * Adds a customer with balance 0 after checking the accounts with the
   * provider; fails if the name is taken or an account is not accepted. The
   * backup is optional and must differ from the main account.
   */
  async add(
    name: string,
    account: string,
    today: number,
    backup: string | undefined,
  ): Promise<CustomerFailure | undefined> {
    if (this.customers.has(name)) {
      return { kind: "customerExists", customer: name };
    }
    if (backup === account) {
      return { kind: "backupIsAccount" };
    }
    const accountFailure = await this.checkAccount(account);
    if (accountFailure !== undefined) {
      return accountFailure;
    }
    if (backup !== undefined) {
      const backupFailure = await this.checkAccount(backup);
      if (backupFailure !== undefined) {
        return backupFailure;
      }
    }
    this.customers.set(name, { name, account, backup, balance: 0, dayAdded: today });
    return undefined;
  }

  /** Points a customer's later charges to a new main account, after checking it with the provider. */
  async changeAccount(name: string, account: string): Promise<CustomerFailure | undefined> {
    const customer = this.customers.get(name);
    if (customer === undefined) {
      return { kind: "unknownCustomer", customer: name };
    }
    if (account === customer.backup) {
      return { kind: "backupIsAccount" };
    }
    const accountFailure = await this.checkAccount(account);
    if (accountFailure !== undefined) {
      return accountFailure;
    }
    customer.account = account;
    return undefined;
  }

  /** Sets or replaces a customer's backup account, after checking it with the provider. */
  async setBackup(name: string, account: string): Promise<CustomerFailure | undefined> {
    const customer = this.customers.get(name);
    if (customer === undefined) {
      return { kind: "unknownCustomer", customer: name };
    }
    if (account === customer.account) {
      return { kind: "backupIsAccount" };
    }
    const accountFailure = await this.checkAccount(account);
    if (accountFailure !== undefined) {
      return accountFailure;
    }
    customer.backup = account;
    return undefined;
  }

  /** Removes a customer's backup account. */
  removeBackup(name: string): CustomerFailure | undefined {
    const customer = this.customers.get(name);
    if (customer === undefined) {
      return { kind: "unknownCustomer", customer: name };
    }
    if (customer.backup === undefined) {
      return { kind: "noBackup", customer: name };
    }
    customer.backup = undefined;
    return undefined;
  }

  find(name: string): Customer | undefined {
    return this.customers.get(name);
  }

  /** All customers, in the order they were added. */
  all(): readonly Customer[] {
    return [...this.customers.values()];
  }

  /** Adds money the customer owes. */
  addToBalance(name: string, cents: number): void {
    this.mustFind(name).balance += cents;
  }

  /** Takes money off what the customer owes; the caller makes sure it is not more than the balance. */
  deductFromBalance(name: string, cents: number): void {
    const customer = this.mustFind(name);
    if (cents > customer.balance) {
      throw new Error(`customers: ${name} owes less than ${cents}`);
    }
    customer.balance -= cents;
  }

  private async checkAccount(account: string): Promise<AccountFailure | undefined> {
    const result = await this.provider.verify(account);
    switch (result.status) {
      case "ok":
        return undefined;
      case "invalid":
        return { kind: "accountInvalid", account };
      case "unavailable":
        return { kind: "paymentUnavailable" };
    }
  }

  private mustFind(name: string): Mutable<Customer> {
    const customer = this.customers.get(name);
    if (customer === undefined) {
      throw new Error(`customers: unknown customer ${name}`);
    }
    return customer;
  }
}
