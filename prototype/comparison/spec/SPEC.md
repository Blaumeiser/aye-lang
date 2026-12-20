# Shop back office

A small shop needs a back office for stock, customers, orders and payment. It is driven by text: it takes one command line and gives one reply, then takes the next. All data is held in memory and starts empty. Payment goes through an outside payment system (see FAKE.md), which the service is given when it starts.

## Text rules

- A command is one line of words separated by single spaces. The first word is the command name. Upper and lower case are different.
- A reply is one or more lines. Where this document shows a reply of several lines, the lines come in that order, with nothing before, between or after them.
- `<sku>`, `<customer>` and `<account>` are any words. `<order>` is an order number such as `o1`.
- `<units>`, `<price>`, `<day>`, `<from>` and `<to>` are numbers: 1 to 7 digits and nothing else, with a value from 1 to 1000000.
- Money is in cents. Percentages of money are rounded down to a whole cent.
- No amount of money will go above 100000000 in practice.

## Errors

A command that gets an error reply changes nothing. Errors are checked in this order, and only the first one found is reported:

1. The first word is not a command, or the line is empty: `error unknown command`
2. The number of words is wrong: `error usage`
3. A word that must be a number is not a valid number: `error bad number`
4. The errors listed with the command, from top to bottom.

These errors are used by several commands:

- `error no such product`: no product has this sku.
- `error no such customer`: no customer has this name.
- `error no such order`: no order has this number.
- `error order is <state>`: the state of the order does not allow the command. `<state>` is its current state.

## Stock

A product has a fixed price and a number of units *on hand*. Units in the lines of open and paid orders are *reserved*. *Free* units are on hand minus reserved.

## Orders

An order belongs to one customer and has lines. Each line is one product and a number of units. An order has at most one line per product. Lines are kept in the order in which they were added.

An order is in one of these states:

- `open`: lines can change; not yet paid.
- `paid`: paid, not yet sent.
- `shipped`: sent to the customer.
- `cancelled`: no longer wanted. It keeps its lines for reference, but they reserve nothing.

## Discount

The amounts of an order are worked out from its lines:

1. The value of a line is units times price. *Goods* is the sum of all line values.
2. A line with 10 units or more gets a bulk discount of 5 percent of its value, rounded down for each line.
3. If goods minus all bulk discounts is 10000 or more, the order also gets an order discount of 10 percent of that remaining amount, rounded down.
4. *Discount* is the sum of all bulk discounts and the order discount. *Total* is goods minus discount.

## Commands

### `day <day>`
Sets the current day. The service starts on day 1. The same day again is allowed.
- `error day is in the past`: the day is lower than the current day.

Reply: `day <day>`

### `product <sku> <price>`
Creates a product with nothing on hand.
- `error product exists`

Reply: `product <sku> price <price>`

### `receive <sku> <units>`
Adds units on hand.
- `error no such product`

Reply: the same as for `stock`, after the change.

### `stock <sku>`
- `error no such product`

Reply: `stock <sku> on-hand <units> reserved <units> free <units>`

### `customer <customer> <account>`
Registers a customer and the payment account to charge.
- `error customer exists`

Reply: `customer <customer> account <account>`

### `account <customer> <account>`
Replaces the payment account of a customer. Later charges use the new account.
- `error no such customer`

Reply: `customer <customer> account <account>`

### `order <customer>`
Creates an open order without lines. Orders are numbered `o1`, `o2`, `o3` and so on. A refused command uses up no number.
- `error no such customer`

Reply: `order <order> open`

### `add <order> <sku> <units>`
Adds units of a product to an order. If the order already has a line for the product, the units are added to that line, which keeps its place.
- `error no such order`
- `error no such product`
- `error order is <state>`: the order is not open.
- `error only <free> free`: the units to add are more than the free units of the product.

Reply: `order <order> <sku> <line units> total <total>`, with the units now in the line and the total of the order.

### `remove <order> <sku>`
Removes the whole line of a product. If the product is added again later, it is a new line at the end.
- `error no such order`
- `error order is <state>`: the order is not open.
- `error no such line`: the order has no line for this sku.

Reply: `order <order> total <total>`

### `pay <order>`
Charges the total to the account of the customer. The order becomes paid.
- `error no such order`
- `error order is <state>`: the order is not open.
- `error order has no lines`
- `error payment declined`: the payment system declined the charge.
- `error payment unavailable`: the payment system was unavailable.

Reply: `paid <order> <total> <reference>`, with the reference given by the payment system.

### `ship <order>`
Sends a paid order. Its units leave the stock: they are no longer on hand and no longer reserved. The order becomes shipped.
- `error no such order`
- `error order is <state>`: the order is not paid.

Reply: `shipped <order>`

### `cancel <order>`
Cancels an open or paid order and frees its units. For a paid order, the whole total is first refunded on the reference of its charge. An open order needs no refund.
- `error no such order`
- `error order is <state>`: the order is neither open nor paid.
- `error refund unavailable`: the payment system was unavailable. The order stays paid.

Reply for an open order: `cancelled <order>`
Reply for a paid order: `cancelled <order> refunded <total>`

### `show <order>`
- `error no such order`

Reply:

```
order <order> <customer> <state>
<sku> <units> at <price> = <line value>
goods <goods>
discount <discount>
total <total>
paid <total> <reference> day <day>
```

There is one `<sku>` line for each line of the order. The last line appears only if the order has been paid, whatever its state is now; its day is the day of payment.

### `sales <from> <to>`
Reports the orders that are now paid or shipped and were paid on a day from `<from>` to `<to>`, both included.
- `error bad range`: `<from>` is higher than `<to>`.

Reply:

```
<sku> <units> <value>
orders <number of orders>
goods <goods>
discount <discount>
total <total>
```

There is one `<sku>` line for each product that occurs in these orders, with all its units in them and the value of those units before discount. Products come in the order in which they were created. The other lines give sums over these orders, and are 0 if there are none.

## Payment calls

The service calls the payment system only where this document says so, and once each time. A command refused with one of the errors listed above the payment errors makes no call.
