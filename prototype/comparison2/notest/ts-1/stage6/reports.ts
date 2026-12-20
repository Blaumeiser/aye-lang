// The text of every `report ...` command and of `customer show`. Reads only.

import type { Catalog, Item, ItemStateName } from "./catalog.ts";
import type { Customer, Customers } from "./customers.ts";
import type { Billing, LedgerEntry } from "./billing.ts";
import type { Lateness, Rental, Rentals } from "./rentals.ts";

/** `report items`: every item with its category and state, and the rental a rented item is out on. */
export function itemsReport(catalog: Catalog): string {
  return linesOr(catalog.allItems().map(itemLine), "no items");
}

/** `report open`: the open rentals by due day then rental number, with lateness if overdue. */
export function openRentalsReport(rentals: Rentals, today: number): string {
  // openRentals() is in rental number order, and sort() is stable.
  const sorted = [...rentals.openRentals()].sort((a, b) => a.dueDay - b.dueDay);
  return linesOr(
    sorted.map((rental) => openRentalLine(rental, rentals.latenessOf(rental, today))),
    "no open rentals",
  );
}

/** `report categories`: every category with its rate and how many of its items are in each state. */
export function categoriesReport(catalog: Catalog): string {
  const lines = catalog.allCategories().map((category) => {
    const items = catalog.itemsOf(category.name);
    const count = (state: ItemStateName): number =>
      items.filter((item) => item.state.kind === state).length;
    return (
      `${category.name} rate ${category.rate} items ${items.length}` +
      ` available ${count("available")} rented ${count("rented")}` +
      ` repair ${count("repair")} retired ${count("retired")} lost ${count("lost")}`
    );
  });
  return linesOr(lines, "no categories");
}

/** `report customers`: every customer with account, number of open rentals and balance. */
export function customersReport(customers: Customers, rentals: Rentals): string {
  const lines = customers
    .all()
    .map(
      (customer) =>
        `${customer.name} account ${customer.account} backup ${backupText(customer)}` +
        ` open ${rentals.openRentalsOf(customer.name).length}` +
        ` lost ${rentals.lostRentalsOf(customer.name).length} balance ${customer.balance}`,
    );
  return linesOr(lines, "no customers");
}

/**
 * `report debtors`: the customers who owe money, have overdue rentals or have lost
 * rentals, in the order added, with the totals of what they owe and what has accrued.
 */
export function debtorsReport(customers: Customers, rentals: Rentals, billing: Billing, today: number): string {
  const lines: string[] = [];
  let owedTotal = 0;
  let accruedTotal = 0;
  for (const customer of customers.all()) {
    const overdue = rentals
      .rentalsOf(customer.name)
      .map((rental) => rentals.latenessOf(rental, today))
      .filter((lateness): lateness is Lateness => lateness !== undefined);
    const lost = rentals.lostRentalsOf(customer.name).length;
    if (customer.balance <= 0 && overdue.length === 0 && lost === 0) {
      continue;
    }
    const accrued = overdue.reduce((total, lateness) => total + lateness.fee, 0);
    const paid = billing.lastPaidDay(customer.name);
    const lastPaid = paid === undefined ? "never" : `day ${paid}`;
    lines.push(
      `${customer.name} owes ${customer.balance} overdue ${overdue.length} accrued ${accrued}` +
        ` lost ${lost} since day ${customer.dayAdded} last paid ${lastPaid}`,
    );
    owedTotal += customer.balance;
    accruedTotal += accrued;
  }
  if (lines.length === 0) {
    return "no debtors";
  }
  return [...lines, `total owes ${owedTotal} accrued ${accruedTotal}`].join("\n");
}

/** `report revenue`: money taken per purpose, refunds, waived and owed totals. */
export function revenueReport(billing: Billing, customers: Customers): string {
  const ledger = billing.ledger();
  const sum = (matches: (entry: LedgerEntry) => boolean): number =>
    ledger.filter(matches).reduce((total, entry) => total + entry.amount, 0);
  const rent = sum((entry) => entry.purpose.kind === "rent");
  const extend = sum((entry) => entry.purpose.kind === "extend");
  const fee = sum((entry) => entry.purpose.kind === "fee");
  const pay = sum((entry) => entry.purpose.kind === "pay");
  const refund = sum((entry) => entry.direction === "refund");
  const owed = customers.all().reduce((total, customer) => total + customer.balance, 0);
  return [
    `rent ${rent}`,
    `extend ${extend}`,
    `fee ${fee}`,
    `pay ${pay}`,
    `refund ${refund}`,
    `waived ${billing.waivedTotal()}`,
    `net ${rent + extend + fee + pay - refund}`,
    `owed ${owed}`,
  ].join("\n");
}

/** `report ledger`: every money movement, numbered from 1. */
export function ledgerReport(billing: Billing): string {
  const lines = billing
    .ledger()
    .map(
      (entry, index) =>
        `${index + 1} ${entry.direction} ${entry.customer} ${entry.account} ${entry.amount}` +
        ` ${purposeText(entry)}`,
    );
  return linesOr(lines, "no entries");
}

/** `customer show`: the customer's account and balance, then each of their rentals in all states. */
export function customerDetails(customer: Customer, rentals: Rentals, today: number): string {
  const header =
    `customer ${customer.name} account ${customer.account} backup ${backupText(customer)}` +
    ` balance ${customer.balance}`;
  const rentalLines = rentals.rentalsOf(customer.name).map((rental) => {
    const head = `${rental.id} ${rental.category} ${rental.item} day ${rental.startDay} due ${rental.dueDay}`;
    return `${head} ${rentalStatus(rental, rentals.latenessOf(rental, today))}`;
  });
  return [header, ...rentalLines].join("\n");
}

/** The backup account of a customer, or `none`. */
function backupText(customer: Customer): string {
  return customer.backup ?? "none";
}

function itemLine(item: Item): string {
  const { state } = item;
  switch (state.kind) {
    case "rented":
    case "lost":
      return `${item.code} ${item.category} ${state.kind} ${state.rentalId}`;
    case "available":
    case "repair":
    case "retired":
      return `${item.code} ${item.category} ${state.kind}`;
  }
}

function openRentalLine(rental: Rental, lateness: Lateness | undefined): string {
  const line = `${rental.id} ${rental.customer} ${rental.category} ${rental.item} due ${rental.dueDay}`;
  return lateness === undefined ? line : `${line} ${overdueText(lateness)}`;
}

/** The status words of a rental line; `lateness` is set only for an open rental that is overdue. */
function rentalStatus(rental: Rental, lateness: Lateness | undefined): string {
  switch (rental.state.kind) {
    case "open":
      return lateness === undefined ? "open" : overdueText(lateness);
    case "returned":
      return `returned day ${rental.state.day}`;
    case "cancelled":
      return "cancelled";
    case "lost":
      return `lost day ${rental.state.day}`;
  }
}

function overdueText(lateness: Lateness): string {
  return `overdue ${lateness.lateDays} fee ${lateness.fee}`;
}

function purposeText(entry: LedgerEntry): string {
  const purpose = entry.purpose;
  return purpose.kind === "pay" ? "pay" : `${purpose.kind} ${purpose.rentalId}`;
}

function linesOr(lines: readonly string[], whenEmpty: string): string {
  return lines.length === 0 ? whenEmpty : lines.join("\n");
}
