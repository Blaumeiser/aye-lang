// The catalogue: categories of tools with their daily rates, and the items
// (physical tools) in them with their states.

/**
 * The state of an item. A rented item is out on exactly one open rental; a
 * lost item stays tied to the rental it was lost on, until it is found or retired.
 */
export type ItemState =
  | { readonly kind: "available" }
  | { readonly kind: "rented"; readonly rentalId: string }
  | { readonly kind: "lost"; readonly rentalId: string }
  | { readonly kind: "repair" }
  | { readonly kind: "retired" };

export type ItemStateName = ItemState["kind"];

/** How an item comes back from a rental: intact items can be hired again, damaged ones go to repair. */
export type ItemCondition = "intact" | "damaged";

export interface Category {
  readonly name: string;
  /** The price of one day of hire, in cents. */
  readonly rate: number;
}

export interface Item {
  readonly code: string;
  readonly category: string;
  readonly state: ItemState;
}

export type UnknownCategory = { readonly kind: "unknownCategory"; readonly category: string };
export type NoneAvailable = { readonly kind: "noneAvailable"; readonly category: string };

export type CatalogFailure =
  | UnknownCategory
  | { readonly kind: "categoryExists"; readonly category: string }
  | { readonly kind: "itemExists"; readonly code: string }
  | { readonly kind: "unknownItem"; readonly code: string }
  | { readonly kind: "itemInState"; readonly code: string; readonly state: ItemStateName };

type Mutable<T> = { -readonly [K in keyof T]: T[K] };

const AVAILABLE: ItemState = { kind: "available" };
const REPAIR: ItemState = { kind: "repair" };
const RETIRED: ItemState = { kind: "retired" };

export class Catalog {
  // Maps keep their entries in the order they were added.
  private readonly categories = new Map<string, Mutable<Category>>();
  private readonly items = new Map<string, Mutable<Item>>();

  /** Adds a category; fails if one of that name exists. */
  addCategory(name: string, rate: number): CatalogFailure | undefined {
    if (this.categories.has(name)) {
      return { kind: "categoryExists", category: name };
    }
    this.categories.set(name, { name, rate });
    return undefined;
  }

  /** Sets a category's rate for rentals made from now on. */
  setRate(name: string, rate: number): UnknownCategory | undefined {
    const category = this.categories.get(name);
    if (category === undefined) {
      return { kind: "unknownCategory", category: name };
    }
    category.rate = rate;
    return undefined;
  }

  findCategory(name: string): Category | undefined {
    return this.categories.get(name);
  }

  /** All categories, in the order they were added. */
  allCategories(): readonly Category[] {
    return [...this.categories.values()];
  }

  /** Adds an available item to a category; fails if the code is taken or the category is unknown. */
  addItem(code: string, category: string): CatalogFailure | undefined {
    if (this.items.has(code)) {
      return { kind: "itemExists", code };
    }
    if (!this.categories.has(category)) {
      return { kind: "unknownCategory", category };
    }
    this.items.set(code, { code, category, state: AVAILABLE });
    return undefined;
  }

  findItem(code: string): Item | undefined {
    return this.items.get(code);
  }

  /** All items, in the order they were added. */
  allItems(): readonly Item[] {
    return [...this.items.values()];
  }

  /** The items of one category, in the order they were added. */
  itemsOf(category: string): readonly Item[] {
    return this.allItems().filter((item) => item.category === category);
  }

  /** Sends an available item to repair. */
  sendToRepair(code: string): CatalogFailure | undefined {
    return this.changeState(code, ["available"], REPAIR);
  }

  /** Makes an item that is back from repair available. */
  markFixed(code: string): CatalogFailure | undefined {
    return this.changeState(code, ["repair"], AVAILABLE);
  }

  /** Takes an available, repaired or lost item out of service for good. */
  retire(code: string): CatalogFailure | undefined {
    return this.changeState(code, ["available", "repair", "lost"], RETIRED);
  }

  /** Makes a lost item that has been found go to repair; it is no longer tied to its rental. */
  markFound(code: string): CatalogFailure | undefined {
    return this.changeState(code, ["lost"], REPAIR);
  }

  /** The item that is handed out next from a category: its first available item, if any. */
  firstAvailable(category: string): Item | undefined {
    return this.itemsOf(category).find((item) => item.state.kind === "available");
  }

  /** Marks an available item as rented out on the given rental. */
  handOut(code: string, rentalId: string): void {
    this.mustChangeState(code, "available", { kind: "rented", rentalId });
  }

  /** Takes a rented item back: available again if intact, to repair if damaged. */
  takeBack(code: string, condition: ItemCondition): void {
    this.mustChangeState(code, "rented", condition === "intact" ? AVAILABLE : REPAIR);
  }

  /** Marks a rented item as lost on the given rental. */
  markLost(code: string, rentalId: string): void {
    this.mustChangeState(code, "rented", { kind: "lost", rentalId });
  }

  private changeState(
    code: string,
    allowedFrom: readonly ItemStateName[],
    to: ItemState,
  ): CatalogFailure | undefined {
    const item = this.items.get(code);
    if (item === undefined) {
      return { kind: "unknownItem", code };
    }
    if (!allowedFrom.includes(item.state.kind)) {
      return { kind: "itemInState", code, state: item.state.kind };
    }
    item.state = to;
    return undefined;
  }

  /** A state change the caller has made sure is allowed; anything else is a bug. */
  private mustChangeState(code: string, from: ItemStateName, to: ItemState): void {
    const failure = this.changeState(code, [from], to);
    if (failure !== undefined) {
      throw new Error(`catalog: cannot change item ${code}: ${failure.kind}`);
    }
  }
}
