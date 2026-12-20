// The customers: their payment accounts, the balances they owe, and the
// check of an account with the payment provider whenever one is set.

import type { Provider } from "./payments.ts";

export interface Customer {
  readonly name: string;
  /** The account at the payment provider that charges go to. */
  readonly account: string;
  /** Money the customer owes the shop, in cents; never below 0. */
  readonly balance: number;
  readonly dayAdded: number;
  /** A closed customer may not hire or change the account; it can be reopened. */
  readonly closed: boolean;
}

export type UnknownCustomer = { readonly kind: "unknownCustomer"; readonly customer: string };
export type ProviderUnavailable = { readonly kind: "paymentUnavailable" };
export type CustomerClosed = { readonly kind: "customerClosed"; readonly customer: string };

export type AccountFailure =
  | { readonly kind: "accountInvalid"; readonly account: string }
  | ProviderUnavailable;

export type CustomerFailure =
  | UnknownCustomer
  | CustomerClosed
  | { readonly kind: "customerNotClosed"; readonly customer: string }
  | { readonly kind: "customerExists"; readonly customer: string }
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
   * Adds a customer with balance 0 after checking the account with the
   * provider; fails if the name is taken or the account is not accepted.
   */
  async add(name: string, account: string, today: number): Promise<CustomerFailure | undefined> {
    if (this.customers.has(name)) {
      return { kind: "customerExists", customer: name };
    }
    const accountFailure = await this.checkAccount(account);
    if (accountFailure !== undefined) {
      return accountFailure;
    }
    this.customers.set(name, { name, account, balance: 0, dayAdded: today, closed: false });
    return undefined;
  }

  /** Points a customer's later charges to a new account, after checking it with the provider. */
  async changeAccount(name: string, account: string): Promise<CustomerFailure | undefined> {
    const customer = this.customers.get(name);
    if (customer === undefined) {
      return { kind: "unknownCustomer", customer: name };
    }
    if (customer.closed) {
      return { kind: "customerClosed", customer: name };
    }
    const accountFailure = await this.checkAccount(account);
    if (accountFailure !== undefined) {
      return accountFailure;
    }
    customer.account = account;
    return undefined;
  }

  /** Closes or reopens a customer. Reopening checks the current account with the provider first. */
  async reopen(name: string): Promise<CustomerFailure | undefined> {
    const customer = this.customers.get(name);
    if (customer === undefined) {
      return { kind: "unknownCustomer", customer: name };
    }
    if (!customer.closed) {
      return { kind: "customerNotClosed", customer: name };
    }
    const accountFailure = await this.checkAccount(customer.account);
    if (accountFailure !== undefined) {
      return accountFailure;
    }
    customer.closed = false;
    return undefined;
  }

  /** Marks a customer closed; the caller makes sure the customer may be closed. */
  close(name: string): void {
    this.mustFind(name).closed = true;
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
