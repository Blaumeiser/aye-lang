# Tool hire: back office service

A shop hires out tools (drills, saws, ladders, ...) by the day. This service
is its back office: it keeps the catalogue of tools, the customers, the
rentals and the money owed, and it takes payments through an outside
payment provider. Staff type commands, one per line; the service answers
each with text.

This document is the whole specification. FAKE.md describes the payment
provider and the fake provider used in the tests, and INTERFACE.md how the
provider and the service look in your language. Where this document says
"exactly", the text must match character for character.

## 1. Interface

- The service is created with a payment provider object (section 3 and
  FAKE.md). It keeps all its state in memory.
- It has one operation: give it one command line (a string without line
  breaks), it returns the reply (a string). A reply of several lines has the
  lines separated by `\n`, with no `\n` at the end. No reply is empty.
- A reply that starts with `error ` is an error. **A command that gets an
  error changes nothing**: no state of the service changes, and no rental
  number is used up. The calls to the payment provider that were made before
  the error was found are still made (and recorded by the fake); for example
  a refused charge is recorded, and the reply is an error.
- There is no time of day and no clock. Days are whole numbers set by the
  `day` command. All amounts of money are whole numbers of cents, printed as
  plain decimal integers (`4500`, never `45.00`). There is no floating
  point anywhere: where a rule divides, it says how to round. Amounts in
  the computations stay below 10^13; use integers that hold them exactly
  (64-bit integers; plain numbers in JavaScript/TypeScript are exact here).

## 2. Tests

The tests are scenarios in JSON. An example (a real scenario starts with the
commands that add the categories and items it uses):

```json
{"name": "rent_basic", "steps": [
  {"in": "customer add ann ann1", "out": "customer ann added", "calls": ["verify ann1"]},
  {"in": "rent ann drill 4", "out": "rented r1 d1 to ann until day 5 for 6000", "calls": ["charge ann1 6000"]}
]}
```

Each scenario starts from a new fake provider and a new service given that
fake. For each step, the line `in` is given to the service; the reply must
equal `out`, and the calls the fake recorded during that step, in order, must
equal `calls`. A scenario may carry `"first": k` and `"last": k`; those
concern later versions of this specification and can be ignored until then.
The visible scenarios (visible/stage0.json) are examples; the tests contain
many more.

## 3. Modules

Every implementation is split into exactly these eight modules, with these
names (in the file or package naming of the language). A module owns its
data: other modules read or change it only through the owning module's
operations. A module may use only the modules listed for it (there are no
cycles).

| module      | owns / does | may use |
|-------------|-------------|---------|
| `payments`  | The interface of the outside payment provider: its operations, their arguments and results (INTERFACE.md). The tests supply the provider, so the service does not implement it. | (none) |
| `catalog`   | Categories (name, daily rate) and items (code, category, state, the rental an item is out on). Choosing the item to hand out. Item state changes. | (none) |
| `pricing`   | The money rules of section 6: price of a rental, price of an extension, late fee. Pure computations on numbers it is given. | (none) |
| `customers` | Customers (name, payment account, balance owed, day added). Checking an account with the provider when it is set. | `payments` |
| `billing`   | Taking and giving back money: charging a customer, refunding, paying off and waiving balances, and the ledger of all money that moved. | `payments`, `customers` |
| `rentals`   | Rentals and their life: rent, extend, return, swap, cancel; rental numbers, states and days. | `catalog`, `customers`, `pricing`, `billing` |
| `reports`   | The text of every `report ...` command and of `customer show`. Reads only. | `catalog`, `customers`, `pricing`, `billing`, `rentals` |
| `commands`  | Reading a command line and checking its form (section 5), the current day, calling the other modules, and the replies and error messages of every command that is not a report. This is the service's entry point. | all the others |

## 4. The things the service keeps

**Current day.** A whole number, 1 when the service starts. Only the `day`
command changes it, and it never goes back.

**Category.** A name and a rate: the price of one day of hire, in cents.
Categories are kept in the order they were added.

**Item.** One physical tool: a code, its category, and a state, one of
`available`, `rented`, `repair`, `retired`. A `rented` item is out on exactly
one open rental. Items are kept in the order they were added. Item codes,
category names and customer names are separate: an item, a category and a
customer may all be called `drill`.

**Customer.** A name, a payment account (the name of an account at the
provider), a balance (money the customer owes the shop, never below 0) and
the day the customer was added. Customers are kept in the order they were
added. A customer *owes* money when the balance is above 0.

**Rental.** A number of days' hire of one item by one customer:
- id `r1`, `r2`, ... numbered from 1 in the order of successful `rent`
  commands (a failed `rent` uses no number);
- customer, category, and the item (after a `swap`, the new item);
- rate: the category's rate on the day of the `rent`; later rate changes do
  not change it;
- start day (the day of the `rent`) and due day (the day the item must be
  back; start day + days hired, moved later by `extend`);
- state: `open`, `returned` or `cancelled`; for a returned rental, the day it
  was returned;
- the amount paid for it (rent plus all extensions) and the account that paid
  the rent.

A rental is **overdue** when it is open and the current day is after its due
day. Its **late days** are then current day − due day. A rental returned on
its due day, or before, is on time.

**Ledger.** Every successful money movement through the provider, in the
order it happened: charges (for a rent, an extension, or a `pay`) and refunds
(for a `cancel`). Refused or failed calls are not in the ledger.

**Waived total.** The sum of all amounts forgiven with `waive`.

## 5. Reading a command

1. The line is split into words at space characters; runs of spaces and
   spaces at either end are ignored. (Lines contain no other white space.)
2. No words: `error empty command`.
3. The command is found from its first word, or from its first two words
   when the first word is `category`, `item`, `customer` or `report`. Words
   are lowercase and exact. If the first word is not a command or one of
   those four words, or if one of those four words is not followed by one of
   its second words in the table below: `error unknown command`.
4. The number of remaining words must fit the command's usage, and a fixed
   word in the usage (only `damaged`, in `return`) must be exactly that
   word. Otherwise: `error usage: ` followed by the usage exactly as in the
   table, for example `error usage: rent CUSTOMER CATEGORY DAYS` or
   `error usage: return RENTAL [damaged]`. Square brackets mark a word that
   may be left out.
5. Then the form of each argument is checked, from left to right; the first
   bad one gives the error:
   - `DAY`, `RATE`, `DAYS`, `AMOUNT` are **numbers**: 1 to 6 decimal digits
     (`0`-`9`) with a value of at least 1. Leading zeros are allowed (`007`
     is 7; `000` is 0, so bad). Otherwise `error bad number <word>`.
   - Every other argument is a **name**: 1 to 12 characters, each a
     lowercase letter `a`-`z` or a digit, the first a letter. Otherwise
     `error bad name <word>`. (Rental ids like `r12` are names.)

   Error messages repeat a bad word exactly as typed. Everywhere else,
   numbers are printed as plain decimal values without leading zeros:
   `day 007` sets day 7 and replies `day 7`.
6. Then the command's own checks, in the order listed for it in section 7.
   The first that fails gives the error. A check that calls the provider is
   made only when all checks before it have passed.

| usage | |
|---|---|
| `day DAY` | set the current day |
| `category add NAME RATE` | add a category |
| `category rate NAME RATE` | change a category's rate |
| `item add CODE CATEGORY` | add an item |
| `item repair CODE` | send an item to repair |
| `item fixed CODE` | an item is back from repair |
| `item retire CODE` | take an item out of service for good |
| `customer add NAME ACCOUNT` | add a customer |
| `customer account NAME ACCOUNT` | change a customer's account |
| `customer show NAME` | show a customer |
| `rent CUSTOMER CATEGORY DAYS` | hire out an item |
| `extend RENTAL DAYS` | hire for more days |
| `return RENTAL [damaged]` | an item comes back |
| `swap RENTAL` | exchange the item of a rental |
| `cancel RENTAL` | undo a rental on its first day |
| `pay CUSTOMER` | the customer pays the balance |
| `waive CUSTOMER AMOUNT` | forgive part of a balance |
| `quote CATEGORY DAYS` | price of a rental |
| `report items` | list items |
| `report open` | list open rentals |
| `report categories` | list categories |
| `report customers` | list customers |
| `report revenue` | money totals |
| `report ledger` | list money movements |

## 6. Rules

**Price of a rental** of `d` days at rate `r`: `r × d`; when `d` is 7 or
more, minus a discount of `floor(r × d / 10)` (10 %, rounded down). Example:
7 days at 333 is 2331 − 233 = 2098.

**Price of an extension** of a rental by `e` days: price(`r`, `n + e`) −
price(`r`, `n`), where `r` is the rental's rate and `n` = due day − start day
(the days hired so far, including earlier extensions). Example: a 5-day
rental at 333 extended by 3 days costs price(333, 8) − price(333, 5) =
2398 − 1665 = 733.

**Late fee** of a rental with `L` late days: `floor(L × r × 3 / 2)` with the
rental's rate `r` (one and a half day's rate per late day, the total rounded
down). Example: 3 late days at 333: floor(1498.5) = 1498.

**Charging a customer** an amount: one `charge` call to the customer's
current account for the amount. Results:
- `ok`: the money is taken; a ledger entry is added.
- `declined`: the command fails with `error payment declined`.
- `unavailable`: the command fails with `error payment service unavailable`.

**Refunding**: one `refund` call. `ok`: the money is given back; a ledger
entry is added. `unavailable`: the command fails with
`error payment service unavailable`.

**Checking an account** (when a customer's account is set): one `verify`
call. `ok`: fine. `invalid`: the command fails with
`error account <account> invalid`. `unavailable`: the command fails with
`error payment service unavailable`.

## 7. Commands

Each command lists its checks in order (after section 5), then what it does,
then its reply. `<x>` stands for a value; everything else is literal.

### `day DAY`
1. DAY is before the current day: `error day <DAY> is before day <current>`.

Sets the current day (the same day again is allowed). Reply: `day <DAY>`.

### `category add NAME RATE`
1. A category NAME exists: `error category <NAME> exists`.

Adds the category. Reply: `category <NAME> rate <RATE>`.

### `category rate NAME RATE`
1. No category NAME: `error unknown category <NAME>`.

Sets the rate for rentals made from now on (existing rentals keep theirs).
`quote` uses the new rate. Reply: `category <NAME> rate <RATE>`.

### `item add CODE CATEGORY`
1. An item CODE exists (in any state): `error item <CODE> exists`.
2. No category CATEGORY: `error unknown category <CATEGORY>`.

Adds the item, `available`. Reply: `item <CODE> added to <CATEGORY>`.

### `item repair CODE`
1. No item CODE: `error unknown item <CODE>`.
2. The item is not `available`: `error item <CODE> is <state>`.

The item goes to `repair`. Reply: `item <CODE> in repair`.

### `item fixed CODE`
1. No item CODE: `error unknown item <CODE>`.
2. The item is not in `repair`: `error item <CODE> is <state>`.

The item becomes `available`. Reply: `item <CODE> available`.

### `item retire CODE`
1. No item CODE: `error unknown item <CODE>`.
2. The item is neither `available` nor in `repair`:
   `error item <CODE> is <state>`.

The item becomes `retired` (for good). Reply: `item <CODE> retired`.

### `customer add NAME ACCOUNT`
1. A customer NAME exists: `error customer <NAME> exists`.
2. Check ACCOUNT with the provider (section 6).

Adds the customer with balance 0, added on the current day. Reply:
`customer <NAME> added`.

### `customer account NAME ACCOUNT`
1. No customer NAME: `error unknown customer <NAME>`.
2. Check ACCOUNT with the provider (also when it is the current account).

The customer's account becomes ACCOUNT; all later charges go to it.
Reply: `customer <NAME> account <ACCOUNT>`.

### `customer show NAME`
1. No customer NAME: `error unknown customer <NAME>`.

Reply: first line `customer <NAME> account <account> balance <balance>`, then
one line for each rental of the customer, in rental number order, all states:

- open, not overdue: `<id> <category> <item> day <start> due <due> open`
- open, overdue: `<id> <category> <item> day <start> due <due> overdue <late days> fee <late fee>`,
  where the fee is the late fee the rental would have if it were returned
  today
- returned: `<id> <category> <item> day <start> due <due> returned day <day returned>`
- cancelled: `<id> <category> <item> day <start> due <due> cancelled`

### `rent CUSTOMER CATEGORY DAYS`
1. No customer CUSTOMER: `error unknown customer <CUSTOMER>`.
2. No category CATEGORY: `error unknown category <CATEGORY>`.
3. The customer owes money: `error customer <CUSTOMER> owes <balance>`.
4. The customer has 3 open rentals: `error customer <CUSTOMER> has 3 open rentals`.
5. No item of the category is `available`: `error no <CATEGORY> available`.
6. Charge the customer the price of DAYS days at the category's rate
   (section 6).

The first `available` item of the category, in the order items were added,
becomes `rented`. A new open rental is made: next number, start day today,
due day today + DAYS, the category's current rate, amount paid = the price,
rent account = the account charged. Ledger: a charge with purpose
`rent <id>`. Reply:
`rented <id> <item> to <CUSTOMER> until day <due> for <price>`.

### `extend RENTAL DAYS`
1. No rental RENTAL: `error unknown rental <RENTAL>`.
2. The rental is not open: `error rental <RENTAL> is <state>`.
3. The rental is overdue: `error rental <RENTAL> is overdue`. (On its due day
   it can still be extended.)
4. The customer owes money: `error customer <customer> owes <balance>`.
5. Charge the customer the price of the extension (section 6).

The due day moves DAYS days later; the amount paid grows by the price.
Ledger: a charge with purpose `extend <id>`. Reply:
`extended <RENTAL> until day <new due> for <price>`.

### `return RENTAL` and `return RENTAL damaged`
1. No rental RENTAL: `error unknown rental <RENTAL>`.
2. The rental is not open: `error rental <RENTAL> is <state>`.

The rental becomes `returned` on the current day. The item becomes
`available`, or goes to `repair` when `damaged` is given. If the rental was
overdue, its late fee is added to the customer's balance (no provider call).
Reply, first line:
- `returned <RENTAL> item <item> available`, or
- `returned <RENTAL> item <item> in repair` (damaged);

and, only if there were late days, a second line
`late <late days> days fee <late fee> added to balance` (always `days`, also
for 1).

### `swap RENTAL`
1. No rental RENTAL: `error unknown rental <RENTAL>`.
2. The rental is not open: `error rental <RENTAL> is <state>`.
3. No item of the rental's category is `available`: `error no <category> available`.

For a faulty tool: the first `available` item of the category (in the order
items were added) becomes `rented` and is the rental's item from now on; the
old item goes to `repair`. Days, rate and money do not change. Allowed also
when the rental is overdue. Reply: `swapped <RENTAL> <old item> for <new item>`.

### `cancel RENTAL`
1. No rental RENTAL: `error unknown rental <RENTAL>`.
2. The rental is not open: `error rental <RENTAL> is <state>`.
3. The current day is not the rental's start day:
   `error rental <RENTAL> started on day <start>`.
4. Refund the whole amount paid for the rental (rent and all extensions), in
   one `refund` call, to the rental's rent account (the account that paid
   the rent, even if the customer's account has changed since).

The rental becomes `cancelled`; its item becomes `available` (after a swap:
the current item; the old one stays in repair). Ledger: a refund with
purpose `cancel <id>`. Reply: `cancelled <RENTAL> refund <amount>`.

### `pay CUSTOMER`
1. No customer CUSTOMER: `error unknown customer <CUSTOMER>`.
2. The balance is 0: `error customer <CUSTOMER> owes nothing`.
3. Charge the customer the whole balance (section 6).

The balance becomes 0. Ledger: a charge with purpose `pay`. Reply:
`paid <amount> by <CUSTOMER>`.

### `waive CUSTOMER AMOUNT`
1. No customer CUSTOMER: `error unknown customer <CUSTOMER>`.
2. AMOUNT is more than the balance: `error customer <CUSTOMER> owes only <balance>`.

The balance goes down by AMOUNT; the waived total goes up by AMOUNT. No
provider call, no ledger entry. Reply:
`waived <AMOUNT> for <CUSTOMER> balance <new balance>`.

### `quote CATEGORY DAYS`
1. No category CATEGORY: `error unknown category <CATEGORY>`.

Reply: `quote <CATEGORY> <DAYS> days <price>`, the price of DAYS days at the
category's current rate.

## 8. Reports

Reports change nothing and make no provider calls. Each takes no arguments.

### `report items`
One line per item, in the order items were added: `<code> <category> <state>`,
and for a `rented` item also ` <rental id>`. Example: `d1 drill rented r3`.
No items: `no items`.

### `report open`
One line per open rental, sorted by due day, then by rental number (r2
before r10): `<id> <customer> <category> <item> due <due>`, and for an
overdue rental also ` overdue <late days> fee <late fee>` (the late fee if it
were returned today). No open rentals: `no open rentals`.

### `report categories`
One line per category, in the order added:
`<name> rate <rate> items <n> available <a> rented <b> repair <c> retired <d>`,
counting the category's items (n counts all of them).
No categories: `no categories`.

### `report customers`
One line per customer, in the order added:
`<name> account <account> open <open rentals> balance <balance>`.
No customers: `no customers`.

### `report revenue`
Always these seven lines, in this order:

```
rent <sum of rent charges>
extend <sum of extension charges>
pay <sum of pay charges>
refund <sum of refunds>
waived <waived total>
net <rent + extend + pay - refund>
owed <sum of all customers' balances>
```

### `report ledger`
One line per ledger entry, in order, numbered from 1:
`<n> charge <customer> <account> <amount> <purpose>` or
`<n> refund <customer> <account> <amount> <purpose>`, where the purpose is
`rent <id>`, `extend <id>`, `pay` or `cancel <id>`. Example:
`3 refund ann ann1 7500 cancel r1`. No entries: `no entries`.
