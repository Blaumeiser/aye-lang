# The payment system

The service is given a payment system from outside. It has two operations:

- **charge(account, cents)** takes money from an account. The result is one of: a reference text, *declined*, or *unavailable*.
- **refund(reference, cents)** gives back money from an earlier successful charge. The result is either success or *unavailable*.

After *declined* or *unavailable*, no money has moved.

## The fake used in the tests

The tests give the service a fake with fixed behaviour. Each test scenario starts with a new service and a new fake.

**charge**, by account (the first rule that fits applies):

1. The account starts with `bad`: always declined.
2. The account is exactly `down`: always unavailable.
3. The account starts with `flaky`: the 1st, 3rd, 5th and every further odd charge call for that account is unavailable. The 2nd, 4th, 6th and so on succeed. Each such account is counted on its own.
4. Any other account: succeeds.

Every successful charge gets the next reference: `r1`, `r2`, `r3` and so on, counted over all accounts. Other results use up no reference.

**refund**, by the account of the original charge:

1. The account starts with `stuck`: always unavailable. (Charges on it succeed.)
2. Any other account: succeeds.

The fake does not compare refunds with the amount charged.

## Recorded calls

The fake records every call in order, as text:

```
charge <account> <cents> -> <reference>
charge <account> <cents> -> declined
charge <account> <cents> -> unavailable
refund <reference> <cents> -> ok
refund <reference> <cents> -> unavailable
```

For example: `charge anna 1200 -> r1`, `charge bad1 500 -> declined`, `refund r1 1200 -> ok`.

## Scenarios

A scenario is a list of steps. Each step has a command (`in`), the exact reply (`out`, with a line break between reply lines and none at the end) and the list of calls recorded during that step (`calls`, empty if there are none). Replies and calls must both match exactly.
