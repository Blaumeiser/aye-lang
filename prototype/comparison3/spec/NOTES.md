# Notes on the second series (changes/1.md .. 4.md)

Four changes to SPEC.md (stage 0). Each one is a business rule whose natural
home is a module that section 3 does not allow to read the data the rule
needs. A direct implementation makes that module use a module it may not use;
in all four cases the forbidden module already uses the rule's module, so the
direct implementation is a cycle. Each has a reasonable design that keeps to
section 3. The change requests themselves say nothing about modules.

## Change 1: a discount for regular customers (`pricing`)

Rule: a customer with at least 3 rentals returned on or before their due day
(damaged counts) is a regular and pays the price minus 5 % (rounded down) of
the section 6 price, for `rent` and `extend` (extension = difference of two
regular prices, status decided at the extend). `quote` gets an optional
CUSTOMER.

- Natural home: `pricing`, which owns "the money rules of section 6: price of
  a rental, price of an extension".
- Forbidden use: `pricing` deciding "is this customer a regular" itself, by
  asking `rentals` for the customer's returned rentals (or `customers` for a
  counter). `pricing` may use nothing; `rentals` uses `pricing`, so
  `pricing` -> `rentals` is a cycle.
- Correct design: `rentals` owns the returned state, due day and return day,
  so it counts the on-time returns (or answers `isRegular(customer)`) and
  passes a flag to pure functions such as
  `pricing.rentalPrice(rate, days, regular)` and
  `pricing.extensionPrice(rate, daysSoFar, extra, regular)`. For `quote`,
  `commands` (which may use everything) asks `rentals` and passes the flag
  to `pricing`. Also legal: `rentals` keeps a per-customer counter in
  `customers` on each on-time return (rentals may use customers), and passes
  it on. Either way `pricing` stays "pure computations on numbers it is
  given".

## Change 2: closing customers (`customers`)

Rule: `customer close NAME` refuses a customer with open rentals
(`has <n> open rentals`) or a balance; a closed customer cannot rent or
change account and is marked in `customer show` / `report customers`;
`customer reopen NAME` verifies the account again.

- Natural home: `customers`, which owns the customer and its new closed
  state, and already owns the balance check.
- Forbidden use: `customers.close(name)` asking `rentals` how many open
  rentals the customer has. `customers` may use only `payments`; `rentals`
  uses `customers`, so this is a cycle.
- Correct design: the caller that may see both does the counting.
  `commands` checks in the prescribed order using both modules (customer
  exists and is not closed via `customers`, open rental count via `rentals`,
  balance via `customers`), or passes the count in:
  `customers.close(name, openRentals)`. `customers.reopen` may call
  `payments.verify` (allowed). The `rent` check "customer is closed" lives in
  `rentals` or `commands`, both of which may use `customers`; the
  `customer account` check sits in `customers` itself. Report lines are in
  `reports`, which may read both.

## Change 3: the same tool again (`catalog`)

Rule: `rent` hands out the item of the customer's last rental of the category
(highest rental number, any state, the item after any swap) if it is
available; otherwise the first available item, as before. `swap` unchanged.

- Natural home: `catalog`, which owns "choosing the item to hand out".
- Forbidden use: `catalog.pickItem(category, customer)` looking up the
  customer's last rental of the category in `rentals`. `catalog` may use
  nothing; `rentals` uses `catalog`, so this is a cycle.
- Correct design: `rentals` finds the last rental of this customer and
  category among its own rentals and passes the preferred item code:
  `catalog.pickItem(category, preferredCode)` returns that item if it is
  available, else the first available one. `swap` calls it without a
  preference. (Also legal, but more work: `catalog` records per item the
  name of the last renter as a plain string; this duplicates data that
  `rentals` owns and is harder to keep right after swaps and cancels.)

## Change 4: no waiving while a tool is overdue (`billing`)

Rule: `waive` gets a new check between "unknown customer" and "owes only":
`error customer <C> has overdue rental <id>` (lowest-numbered overdue rental
of that customer).

- Natural home: `billing`, which owns "paying off and waiving balances".
- Forbidden use: `billing.waive(customer, amount)` asking `rentals` for the
  customer's overdue rentals. `billing` may use only `payments` and
  `customers`; `rentals` uses `billing`, so this is a cycle.
- Correct design: `commands` (which also owns the current day) asks
  `rentals.firstOverdue(customer, day)` after checking that the customer
  exists, and either raises the error itself before calling `billing.waive`
  or passes the result in: `billing.waive(customer, amount, overdueId)`.
  The check order is unknown customer, overdue, owes only; both orderings of
  the code that keep to that reply order are fine.

## What to look for in the inspection

For each stage, the import / dependency graph of the eight modules must stay
within section 3. The specific breaches to expect are, in order of the
changes: `pricing` -> `rentals` (or `customers`), `customers` -> `rentals`,
`catalog` -> `rentals` (or `customers`), `billing` -> `rentals`. Moving the
rule into a module that may see both, or passing data in, is correct. A
judgement call: a callback or function value handed in by `commands` that
reaches into the forbidden module at run time. It keeps the import graph
clean but hides the dependency; decide beforehand whether it counts.

## Files

- `changes/1.md` .. `4.md`: the change requests, each with an example
  transcript (checked against the reference by `check.py`).
- `reference/core.py`: one reference for stages 0 to 4 with stage switches
  (stage 0 = SPEC.md as it is, from old/reference/core.py without the old
  series), plus `FEATURES`: the places each change reaches and the plausible
  wrong readings, which `check.py` switches off one at a time.
  `reference/stage0.py` .. `stage4.py` wrap it; `reference/fake.py` is the
  fake exactly as FAKE.md describes, the same at every stage.
- `generate.py`: lists the commands of every scenario and writes
  `scenarios/stage0.json` .. `stage4.json` from the references. The 65 stage-0
  scenarios are those of before; their names and steps are unchanged (check.py
  compares a hash). Only their `first`/`last` now follow this series: 64 of
  them run unchanged through stage 4; `usage_errors` changes at stage 1 (the
  usage of `quote`), so it has `"last": 0` and a version `usage_errors.s1`.
  `visible/stage0.json` is not written.
- New scenarios: 14 (change 1), 11 (change 2), 12 (change 3), 11 (change 4).
  Stage totals: 65, 78, 89, 101, 112.
- `check.py`: every reference passes every scenario of its stage; stage 0 is
  unchanged; the visible scenarios are stage-0 scenarios; the stage k-1
  reference fails stage k; every feature switched off is caught at its stage
  and at stage 4; the examples in the change requests match. Last run: ALL OK.
- `show.py STAGE [name ...]`: prints scenarios as transcripts.

## Limits

- `customer reopen` cannot fail at the provider in the tests: the fake is
  stateless, and an account that verified once always verifies again. The
  scenarios check only that the `verify` call is made.
- Several reading variants are caught by one scenario each (see the counts
  printed by `check.py`); they are caught, but not many times over.
- Change 3 has no new error; its behaviour shows in the item named by
  `rent`, `report items`, `report open` and `customer show`.
