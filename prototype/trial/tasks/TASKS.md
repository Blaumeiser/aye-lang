# Tasks

Names, types and signatures given here are fixed, because other code calls them. Everything else is up to you.

## 1. `money.aye`, module `shop.money`

`pub fn parse_cents(text: Str) -> Int ! MoneyError` turns an amount such as `"12.50"` into cents, here 1250.

- Spaces around the text are ignored. A leading `-` makes the amount negative.
- The rest is one or more digits, optionally followed by a dot and one or two digits. `"3.5"` is 350.
- `pub enum MoneyError` has the variants `Empty` (nothing but spaces), `TooPrecise(text: Str)` (well formed, but with more than two digits after the dot) and `Malformed(text: Str)` (anything else, such as `".5"`, `"5."`, `"+5"` or `"1.2.3"`).
- Add examples.

## 2. `ledger.aye`, module `bank.ledger`

- An account id is an integer that cannot be confused with other integers: `AccountId`. An amount is an integer of at least 1: `Amount`.
- `pub record Order { from: AccountId, to: AccountId, amount: Amount }`
- `pub enum TransferError` has the variants `SameAccount`, `UnknownAccount(id: AccountId)` and `Insufficient(missing: Int)`.
- `transfer(balances: Map<AccountId, Int>, order: Order)` is public and returns the new balances. It checks for errors in the order of the variants above, and looks at `from` before `to`. No balance may fall below zero.
- `run_all(balances: Map<AccountId, Int>, orders: List<Order>)` is public, applies the orders one after another, skips those that fail, and returns `{ balances: Map<AccountId, Int>, failed: List<Int> }`, where `failed` holds the positions of the skipped orders, counted from 0.

## 3. `notify.aye`, module `app.notify`

- `pub enum MailError` has the variants `Rejected(address: Str)` and `Unavailable`.
- `pub capability Mailer` has one operation: `send(to: Str, subject: Str)`, which returns nothing and can fail with `MailError`.
- `pub record Failure { address: Str, error: MailError }`
- `notify_all(addresses: List<Str>, subject: Str)` is public and returns a `List<Failure>`. It sends one mail to each address, even if the address occurs twice. `Unavailable` is tried again, with three attempts in total and a pause of 100 ms in between. `Rejected` is not tried again. One failure does not stop the others. The result lists the addresses that failed in the end, in order.
- `recording(sent: Cell<List<Str>>)` is public and returns a `Mailer` for tests. It adds each address to `sent`, except that an address without `@` is rejected and not added.

## 4. `users.aye`, module `shop.users`

An HTTP service on port 8080. The database has the tables `users (id, email, name)`, where `id` is assigned by the database and `email` is unique, and `audit (action, user_id)`.

- `GET /users/<id>` answers with the user as JSON, 404 if there is none, or 400 if the id is not an integer.
- `POST /users` takes JSON with `email` and `name`. It adds the user and a row in `audit` with the action `created`, both or neither, and answers 201 with the user. Bad JSON gives 400. An email that is already taken gives 409.
- Other database errors give 500. Any other path gives 404.

## 5. `prices.aye`, module `shop.prices`

`total(skus: List<Str>)` is public and returns `{ sum: Int, missing: List<Str> }`.

- The price of a SKU is the body of `https://prices.example/<sku>`, an integer as text. Each request may take one second.
- At most four requests run at once. The whole call may take five seconds, and otherwise fails with `Timeout`.
- A SKU whose request fails, or whose body is not an integer, goes into `missing`, in the order of `skus`. `sum` adds up the others.

## 6. Change `cart.aye`

`cart.aye` exists and works. Keep its behaviour and its examples, apart from these changes:

- An `Item` can have a limit per cart line, `max_per_line: Int? = none`. A line above it fails with a new error `TooMany(sku: Str, max: Int)`. This check comes before the stock check.
- A `Coupon` gets a field `last_day: Int`. `checkout` gets a third parameter, `today: Int`. A coupon with `today` after `last_day` fails with a new error `CouponExpired(code: Str)`. This check comes before the check of the minimum.
- `describe` gives `at most 3 of mug` and `coupon TEN has expired` for the new errors.
