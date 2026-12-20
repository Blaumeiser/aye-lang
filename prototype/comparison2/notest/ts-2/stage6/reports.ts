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
    sorted.map((rental) => openRentalLine(rental, rentals, today)),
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

/** `report customers`: every customer with account, number of open and lost rentals and balance. */
export function customersReport(customers: Customers, rentals: Rentals): string {
  const lines = customers.all().map((customer) => {
    const lost = rentals.rentalsOf(customer.name).filter((rental) => rental.state.kind === "lost").length;
    return (
      `${customer.name} account ${customer.account} backup ${backupText(customer)}` +
      ` open ${rentals.openRentalsOf(customer.name).length} lost ${lost} balance ${customer.balance}`
    );
  });
  return linesOr(lines, "no customers");
}

/**
 * `report debtors`: every customer who owes money, has an overdue rental or has a lost one,
 * with what they owe, their overdue and lost rentals, and when they last paid.
 */
export function debtorsReport(customers: Customers, rentals: Rentals, billing: Billing, today: number): string {
  const lines: string[] = [];
  let totalOwes = 0;
  let totalAccrued = 0;
  for (const customer of customers.all()) {
    const overdueFees = rentals
      .openRentalsOf(customer.name)
      .map((rental) => rentals.latenessOf(rental, today)?.fee)
      .filter((fee): fee is number => fee !== undefined);
    const lost = rentals.rentalsOf(customer.name).filter((rental) => rental.state.kind === "lost").length;
    if (customer.balance === 0 && overdueFees.length === 0 && lost === 0) {
      continue;
    }
    const accrued = overdueFees.reduce((total, fee) => total + fee, 0);
    const lastPaid = billing.lastPaidDay(customer.name);
    const paidText = lastPaid === undefined ? "never" : `day ${lastPaid}`;
    totalOwes += customer.balance;
    totalAccrued += accrued;
    lines.push(
      `${customer.name} owes ${customer.balance} overdue ${overdueFees.length} accrued ${accrued}` +
        ` lost ${lost} since day ${customer.dayAdded} last paid ${paidText}`,
    );
  }
  if (lines.length === 0) {
    return "no debtors";
  }
  return [...lines, `total owes ${totalOwes} accrued ${totalAccrued}`].join("\n");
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
    return `${head} ${rentalStatus(rental, rentals, today)}`;
  });
  return [header, ...rentalLines].join("\n");
}

/** The customer's backup account, or `none`. */
function backupText(customer: Customer): string {
  return customer.backup ?? "none";
}

function itemLine(item: Item): string {
  const line = `${item.code} ${item.category} ${item.state.kind}`;
  const state = item.state;
  return state.kind === "rented" || state.kind === "lost" ? `${line} ${state.rentalId}` : line;
}

function openRentalLine(rental: Rental, rentals: Rentals, today: number): string {
  const line = `${rental.id} ${rental.customer} ${rental.category} ${rental.item} due ${rental.dueDay}`;
  const lateness = rentals.latenessOf(rental, today);
  return lateness === undefined ? line : `${line} ${overdueText(lateness)}`;
}

function rentalStatus(rental: Rental, rentals: Rentals, today: number): string {
  switch (rental.state.kind) {
    case "open": {
      const lateness = rentals.latenessOf(rental, today);
      return lateness === undefined ? "open" : overdueText(lateness);
    }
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
