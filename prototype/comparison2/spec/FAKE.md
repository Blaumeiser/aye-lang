# The payment provider and its fake

The shop takes money through an outside payment provider. The service does
not create the provider: it is given one when it is created (in the tests,
the fake described below). The interface of the provider belongs to the
module `payments` (SPEC.md section 3). The tests supply the fake;
INTERFACE.md says how it reaches the service in your language.

## Operations

Every operation answers with exactly one result. Accounts are names
(SPEC.md section 5); amounts are whole cents, at least 1.

| operation | takes | results |
|-----------|-------|---------|
| `verify`  | account | `ok` (the account exists and may be charged) / `invalid` (no such account) / `unavailable` (the provider cannot be reached) |
| `charge`  | account, amount | `ok` (the money is taken) / `declined` (the account refuses this charge) / `unavailable` |
| `refund`  | account, amount | `ok` (the money is given back) / `unavailable` |

An `unavailable` result means nothing happened at the provider.

## The fake used in the tests

The fake decides every result from the account name alone. The rules are
tried in this order, and the first that matches decides:

| account starts with | `verify` | `charge` | `refund` |
|---------------------|----------|----------|----------|
| `void`  | `invalid`     | `declined`    | `ok` |
| `off`   | `unavailable` | `unavailable` | `unavailable` |
| `down`  | `ok`          | `unavailable` | `unavailable` |
| `bad`   | `ok`          | `declined`    | `ok` |
| `stuck` | `ok`          | `ok`          | `unavailable` |
| anything else | `ok`    | `ok`          | `ok` |

For example `bad1` is always declined, `down2` can be added as a customer's
account but can never be charged, and `stuck1` can be charged but never
refunded. The fake keeps no other state: the same call always gives the same
result.

## Recorded calls

The fake records every call, whatever its result, as one line of text, in
the order the calls were made:

| call | recorded as |
|------|-------------|
| `verify(account)` | `verify <account>` |
| `charge(account, amount)` | `charge <account> <amount>` |
| `refund(account, amount)` | `refund <account> <amount>` |

Examples: `verify ann1`, `charge bad1 3000`, `refund ann1 7500`. The amount
is a plain decimal integer. The result is not part of the record.

The tests compare, for each command, the list of calls recorded while the
service handled that command (an empty list when there were none) with the
expected list. So the service must make exactly the calls this
specification asks for, in that order, and no others.
