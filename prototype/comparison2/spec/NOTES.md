# Notes for the test organiser

## What is here

| path | what |
|------|------|
| SPEC.md, FAKE.md | the service before any change (stage 0): a tool hire back office with a payment provider (`verify`, `charge`, `refund`) |
| changes/1.md .. 6.md | the six change requests, in order |
| reference/core.py | the reference implementation of all stages (`Service(stage, fake)`) |
| reference/stage0.py .. stage6.py | the reference of each stage (`new_service(fake)`), thin wrappers around core.py |
| reference/fake.py | the fake provider (`Fake(stage)`; the stage matters only for change 4) |
| generate.py | the commands of every scenario; writes scenarios/ and visible/ from the references |
| scenarios/stage0.json .. stage6.json | every scenario valid at that stage (hidden) |
| visible/stage0.json | the 10 scenarios the implementers see (without `first`/`last`) |
| check.py | runs all checks (below); `python3 generate.py && python3 check.py` |
| show.py | prints scenarios as transcripts: `python3 show.py 3 c3_` |

Scenarios per stage: 65, 77, 87, 99, 109, 118, 126. A scenario whose replies
change at some stage is split automatically by generate.py into versions:
`name` (up to the stage before) and `name.sK` (from stage K on). So a
stage-0 scenario such as `report_customers` comes back at stage 1 as
`report_customers.s1` with the new `lost` column, and at stage 3 as
`report_customers.s3` with the backup column; 17 stage-0 scenarios run
unchanged up to stage 6. New scenarios of change K are named `cK_...`.

## What check.py checks

1. Every reference passes every scenario of its stage.
2. The visible scenarios are stage-0 scenarios.
3. The reference of stage K−1 fails scenarios of stage K (each change is
   visible).
4. **Each place a change reaches is tested.** core.FEATURES lists, per
   change, the places it reaches (33 in all). For each one, check.py runs the
   reference of that stage with only that place left at its old behaviour
   (a model of a maintainer who forgot it) and requires that some scenario
   fails, both at the change's stage and at stage 6. All 33 are noticed;
   most by several scenarios, the thinnest (`4.extend`, `3.differ`,
   `1.retire_lost`, `3.backup_pay` at stage 6) by one or two.
5. The example transcripts in changes/K.md are exactly what the stage K
   reference does.

## Modules each change reaches

The modules: payments, catalog, pricing, customers, billing, rentals,
reports, commands (SPEC.md section 3).

| change | kind | modules reached | places (each has scenarios) |
|--------|------|-----------------|-----------------------------|
| 1 lost tools | new state | commands, rentals, catalog, reports (+ billing/customers for the balance) | `lost`, `item found`; extend/return/swap/cancel on a lost rental; item repair/fixed/retire on a lost item; rent limit and choice of item; customer show; report items, open, categories, customers |
| 2 new late fee | shared rule | pricing, rentals, reports | return, lost, customer show, report open (and from change 6 on, report debtors); punctuality spoiled by late returns and late losses, not by open, cancelled, on-time or other customers' rentals |
| 3 backup account | data shape | customers, billing, commands, reports, rentals | customer add / account / backup / nobackup; charging in rent, extend, pay (fallback on declined only, not on unavailable); reply suffix; cancel refund to the account that paid; customer show; report customers |
| 4 charge limit | lower operation gains a failure | payments (+ fake), billing, commands, rentals | rent and extend (error), pay (part payment, also on the backup), limit triggers the backup; refund unaffected |
| 5 fee at return | outside call in a new place | rentals, billing, reports, commands | return charges the fee (main, backup, failures to balance, limit to balance in full, fee 0 no call); lost unchanged; ledger purpose `fee`; revenue line |
| 6 debtors report | new report across modules | reports, commands, billing (day of each payment), customers (day added), rentals | inclusion by balance / overdue / lost; accrued by the change 2 rule; last paid counting only `pay` (including part payments); since day; totals |

## Things I am unsure of

- **Size.** I did not write the TypeScript version. My estimate for a
  straightforward stage-0 implementation with the eight modules, the fake
  and a scenario runner is 1,200–1,500 lines; it could land a bit lower in a
  terse style. `waive`, `swap` and `quote` are partly there for size and for
  more places that later changes must not break.
- **Change 2 and module boundaries.** Punctuality needs the rental history
  (rentals), while the fee formula lives in pricing; reports must then ask
  rentals. That is intended (it is what makes the rule change reach three
  modules), but an implementer may instead move the whole fee into rentals;
  the module split does not forbid that.
- **Change 4 changes the fake.** Implementers must update their own fake
  (the change request gives the rule). If your harness supplies a fake
  instead, it must switch to `Fake(4)` behaviour from stage 4 on;
  reference/fake.py takes the stage.
- **Change 6 "since day".** SPEC.md already says a customer keeps the day
  added (unused until change 6). An implementer who stored it at stage 0
  does not need to touch customers in change 6.
- **Deliberate fine points** that careless maintenance tends to miss, all
  stated in the texts: the fee-0 line (`late 1 days fee 0 added to balance`)
  in changes 2 and 5; no backup after `unavailable` (change 3); part
  payment only in `pay`, never at a return (changes 4 and 5); the cancel
  refund goes to the account that paid the rent, not the current one
  (stage 0 and change 3); punctuality excludes the rental being priced.
- **The models of careless maintenance** in core.FEATURES are my guesses.
  Real agents may slip in other ways, which the scenarios may or may not
  catch.
- **References share one program** with stage switches instead of seven
  separate copies, so the references are not independent of each other;
  check.py's point 4 is what guards against a scenario set that misses a
  place.

## Trial by an independent implementer

A fresh agent that read only SPEC.md, FAKE.md, visible/stage0.json and the
change requests (one at a time) built all seven stages in Python. Its build
passed every hidden scenario at every stage, 0 failures. The one open point
it raised, whether `customer backup` checks an account that is already the
backup, is now stated in changes/3.md (yes, it checks it again). Its code
was deleted afterwards.
