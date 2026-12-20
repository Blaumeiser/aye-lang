"""Regenerates scenarios/*.json and visible/stage0.json from the references.

Run: python3 generate.py

Only the commands are written here. Every reply and every payment call comes
from running the reference of the stage. A scenario is used from stage `first`
on, up to stage `last` if it is given.
"""

import importlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "reference"))
sys.dont_write_bytecode = True

from fake import FakePayments  # noqa: E402

LAST_STAGE = 6
SCENARIOS = []  # (first, last, name, commands)


def s(first, name, commands, last=LAST_STAGE):
    steps = [c.strip() for c in commands.replace("\n", ";").split(";") if c.strip()]
    SCENARIOS.append((first, last, name, steps))


VISIBLE = [
    "stock of a new product",
    "simple order from start to shipping",
    "adding to the same line",
    "reserved units cannot be ordered twice",
    "bulk discount on one line",
    "declined payment leaves the order open",
    "flaky account",
    "cancel a paid order",
    "sales report with two products",
    "commands refused because of the state",
]

# ----- stage 0: the base service -----

s(0, "stock of a new product", """
    product mug 500; stock mug; receive mug 10; receive mug 5; stock mug""")
s(0, "product errors", """
    product mug 500; product mug 700; receive cup 3; stock cup; stock mug""")
s(0, "unknown commands", """
    hello; Product mug 500; orders; product mug 500; stock mug""")
s(0, "wrong number of words", """
    product mug; product mug 500 3; stock; day; sales 1; customer anna; pay; add o1 mug; cancel o1 now""")
s(0, "bad numbers", """
    product mug 0; product mug -5; product mug 5.5; product mug 1000001; product mug ten
    product mug 1000000; receive mug 0; receive mug +1; receive mug 12345678; stock mug""")
s(0, "numbers are checked before everything else", """
    receive cup x; add o9 cup 0; sales 5 x; sales 0 3; day 0; product mug 500; product mug x""")
s(0, "customers", """
    customer anna acc1; customer anna acc2; account anna acc3; account ben acc4; customer ben acc3""")
s(0, "the day only moves forward", """
    day 5; day 5; day 4; day 12; day 11""")
s(0, "order numbers", """
    order anna; customer anna acc1; customer ben acc2; order anna; order carl; order ben; order anna""")
s(0, "simple order from start to shipping", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 3; stock mug
    pay o1; stock mug; ship o1; stock mug; show o1""")
s(0, "adding to the same line", """
    product mug 500; product pen 33; receive mug 10; receive pen 10; customer anna acc1; order anna
    add o1 mug 2; add o1 pen 1; add o1 mug 4; show o1; stock mug""")
s(0, "reserved units cannot be ordered twice", """
    product mug 500; receive mug 5; customer anna acc1; customer ben acc2; order anna; order ben
    add o1 mug 3; add o2 mug 3; add o2 mug 2; add o1 mug 1; receive mug 1; add o1 mug 1""")
s(0, "adding a product without stock", """
    product mug 500; customer anna acc1; order anna; add o1 mug 1; show o1; receive mug 1; add o1 mug 1""")
s(0, "removing a line", """
    product mug 500; product pen 33; receive mug 10; receive pen 10; customer anna acc1; order anna
    add o1 mug 2; add o1 pen 3; remove o1 mug; stock mug; remove o1 mug; add o1 mug 1; show o1""")
s(0, "errors of add in order", """
    product mug 500; receive mug 5; customer anna acc1; add o1 cup 1; order anna; add o1 cup 1
    add o1 mug 1; pay o1; add o1 cup 1; add o1 mug 99""")
s(0, "errors of remove in order", """
    remove o1 mug; product mug 500; receive mug 5; customer anna acc1; order anna; remove o1 mug
    remove o1 cup; add o1 mug 1; pay o1; remove o1 cup; remove o1 mug""")
s(0, "bulk discount on one line", """
    product mug 101; receive mug 50; customer anna acc1; order anna; add o1 mug 9; add o1 mug 1
    show o1; pay o1""")
s(0, "bulk discount rounds down for each line", """
    product pen 33; product pin 13; product mug 100; receive pen 50; receive pin 50; receive mug 50
    customer anna acc1; order anna; add o1 pen 11; add o1 pin 13; add o1 mug 9; show o1; pay o1""")
s(0, "large order without bulk lines", """
    product lamp 3333; product mug 1; receive lamp 9; receive mug 9; customer anna acc1; order anna
    add o1 lamp 3; add o1 mug 1; show o1; add o1 mug 1; show o1; pay o1""")
s(0, "large order with a bulk line", """
    product mug 1057; receive mug 50; customer anna acc1; order anna; add o1 mug 9; add o1 mug 1
    show o1; pay o1; show o1""")
s(0, "goods over 10000 but less after bulk discount", """
    product mug 1050; product pen 25; receive mug 50; receive pen 1; customer anna acc1; order anna
    add o1 mug 10; show o1; add o1 pen 1; show o1""", last=3)
s(0, "large order with bulk and normal lines", """
    product lamp 2499; product pen 77; receive lamp 9; receive pen 99; customer anna acc1; order anna
    add o1 lamp 4; add o1 pen 15; show o1; remove o1 pen; show o1; pay o1; sales 1 1""")
s(0, "declined payment leaves the order open", """
    product mug 500; receive mug 10; customer anna bad1; order anna; add o1 mug 2; pay o1; show o1
    stock mug; account anna acc1; pay o1; show o1""")
s(0, "unavailable payment leaves the order open", """
    product mug 500; receive mug 10; customer anna down; order anna; add o1 mug 2; pay o1; pay o1
    show o1; stock mug; account anna down2; pay o1""")
s(0, "flaky account", """
    product mug 500; receive mug 10; customer anna flaky1; order anna; order anna; add o1 mug 2
    add o2 mug 1; pay o1; pay o1; pay o2; pay o2; sales 1 1""")
s(0, "flaky accounts are counted on their own", """
    product mug 500; receive mug 10; customer anna flakyA; customer ben flakyB; order anna; order ben
    add o1 mug 1; add o2 mug 1; pay o1; pay o2; pay o1; pay o2""")
s(0, "errors of pay in order", """
    pay o1; customer anna bad1; order anna; pay o1; product mug 500; receive mug 5; add o1 mug 1
    pay o1; account anna acc1; pay o1; pay o1""")
s(0, "references count successful charges only", """
    product mug 500; receive mug 10; customer anna acc1; customer ben bad1; order anna; order ben
    order anna; add o1 mug 1; add o2 mug 1; add o3 mug 2; pay o2; pay o1; pay o2; pay o3""")
s(0, "cancel an open order", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 4; cancel o1
    stock mug; show o1; cancel o1; order anna; cancel o2""")
s(0, "cancel a paid order", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 4; day 3; pay o1
    cancel o1; stock mug; show o1; sales 1 9""")
s(0, "refund uses the first account and the discounted total", """
    product mug 990; receive mug 20; customer anna acc1; order anna; add o1 mug 12; pay o1
    account anna bad1; cancel o1; show o1""")
s(0, "refund unavailable", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 4; pay o1
    cancel o1; show o1; stock mug; cancel o1; ship o1""", last=2)
s(0, "commands refused because of the state", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 1; ship o1; pay o1
    add o1 mug 1; ship o1; ship o1; pay o1; cancel o1; remove o1 mug""")
s(0, "a cancelled order allows nothing more", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 1; cancel o1
    add o1 mug 1; remove o1 mug; pay o1; ship o1; cancel o1; show o1""")
s(0, "unknown order for every command", """
    customer anna acc1; order anna; pay o2; ship o2; cancel o2; show o2; remove o2 mug; add o2 mug 1
    show O1; show 1""")
s(0, "freed units can be ordered again", """
    product mug 500; receive mug 3; customer anna acc1; order anna; add o1 mug 3; order anna
    add o2 mug 1; cancel o1; add o2 mug 3; pay o2; ship o2; stock mug; add o2 mug 1""")
s(0, "show an empty order", """
    customer anna acc1; order anna; show o1; product mug 500; receive mug 1; add o1 mug 1
    remove o1 mug; show o1; pay o1""")
s(0, "sales report with nothing sold", """
    sales 1 1; sales 2 1; product mug 500; receive mug 5; customer anna acc1; order anna
    add o1 mug 1; sales 1 9""")
s(0, "sales report with two products", """
    product mug 500; product pen 33; product cup 80; receive mug 20; receive pen 40; customer anna acc1
    order anna; add o1 pen 12; add o1 mug 2; order anna; add o2 mug 3; pay o1; pay o2; ship o2; sales 1 1""")
s(0, "sales report by day of payment", """
    product mug 500; receive mug 20; customer anna acc1; order anna; order anna; add o1 mug 1
    add o2 mug 2; day 4; pay o1; day 6; pay o2; sales 1 5; sales 4 6; sales 6 6; sales 7 9""")
s(0, "sales report with discounts", """
    product mug 1057; product pen 30; receive mug 20; receive pen 40; customer anna acc1; order anna
    order anna; add o1 mug 10; add o2 pen 15; pay o1; pay o2; sales 1 1; sales 1 1000000""")

# ----- change 1: expiry -----

s(1, "order expires after its deadline", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 4; show o1; day 8
    stock mug; day 9; stock mug; show o1""")
s(1, "order can be paid on its deadline day", """
    product mug 500; receive mug 10; customer anna acc1; day 3; order anna; add o1 mug 1; day 10
    show o1; pay o1; day 50; show o1; stock mug""")
s(1, "adding and removing move the deadline", """
    product mug 500; receive mug 10; customer anna acc1; order anna; day 5; add o1 mug 4; day 11
    show o1; remove o1 mug; show o1; day 18; day 19; show o1""")
s(1, "refused commands do not move the deadline", """
    product mug 500; receive mug 2; customer anna bad1; order anna; add o1 mug 1; day 6; add o1 mug 5
    add o1 cup 1; remove o1 cup; pay o1; show o1; day 9; pay o1""")
s(1, "several orders expire together", """
    product mug 500; receive mug 20; customer anna acc1; customer ben acc2; order anna; order ben
    order anna; order ben; add o3 mug 2; add o2 mug 1; pay o3; day 4; add o2 mug 1; day 11; day 12""")
s(1, "an earlier day expires nothing", """
    customer anna acc1; day 5; order anna; day 4; day 5; show o1; day 1000000; day 1000000""")
s(1, "an expired order allows nothing but renew and show", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 1; day 9; add o1 mug 1
    add o1 cup 1; remove o1 mug; pay o1; ship o1; cancel o1; show o1; stock mug""")
s(1, "renew an expired order", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 4; day 20; renew o1
    show o1; stock mug; renew o1; day 27; pay o1; ship o1""")
s(1, "a renewed order can expire again", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 4; day 9; renew o1
    day 16; day 17; stock mug; renew o1; show o1""")
s(1, "renew when units are gone", """
    product mug 500; product pen 30; receive mug 5; receive pen 5; customer anna acc1; order anna
    add o1 mug 4; add o1 pen 3; day 9; order anna; add o2 pen 4; add o2 mug 3; renew o1; remove o2 mug
    renew o1""")
s(1, "a refused renew reserves nothing", """
    product mug 500; product pen 30; receive mug 5; receive pen 5; customer anna acc1; order anna
    add o1 mug 4; add o1 pen 3; day 9; order anna; add o2 pen 3; renew o1; stock mug; cancel o2
    renew o1""")
s(1, "renew is refused in other states", """
    renew o1; renew; customer anna acc1; order anna; renew o1; cancel o1; renew o1; product mug 500
    receive mug 1; order anna; add o2 mug 1; pay o2; renew o2; ship o2; renew o2""")
s(1, "an expired empty order", """
    customer anna acc1; order anna; day 9; show o1; renew o1; show o1; pay o1""")
s(1, "expired orders are not in the sales report", """
    product mug 500; receive mug 10; customer anna acc1; order anna; order anna; add o1 mug 1
    add o2 mug 2; pay o2; day 9; sales 1 9""")
s(1, "cancelled and shipped orders do not expire", """
    product mug 500; receive mug 10; customer anna acc1; order anna; order anna; order anna
    add o2 mug 2; cancel o1; pay o2; ship o2; day 30; show o1; show o2; show o3""")

# ----- change 2: blocked customers -----

s(2, "blocked after three declined payments", """
    product mug 500; receive mug 10; customer anna bad1; order anna; add o1 mug 1; pay o1; pay o1
    pay o1; pay o1; show o1; account anna bad1; stock mug""")
s(2, "declines count over all orders of a customer", """
    product mug 500; receive mug 10; customer anna bad1; customer ben bad2; order anna; order anna
    order ben; add o1 mug 1; add o2 mug 1; add o3 mug 1; pay o1; pay o2; pay o3; pay o1; pay o3""")
s(2, "a blocked customer cannot order, add, pay or renew", """
    product mug 500; receive mug 10; customer anna bad1; order anna; add o1 mug 1; pay o1; pay o1
    pay o1; order anna; add o1 mug 1; add o1 cup 1; add o2 mug 1; renew o1; pay o1; pay o2""")
s(2, "a blocked customer can remove and cancel", """
    product mug 500; product pen 30; receive mug 10; receive pen 9; customer anna bad1; order anna
    add o1 mug 1; add o1 pen 1; pay o1; pay o1; pay o1; remove o1 pen; show o1; cancel o1; pay o1""")
s(2, "a paid order of a blocked customer can be shipped", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 1; pay o1; order anna
    add o2 mug 2; account anna bad1; pay o2; pay o2; pay o2; ship o1; pay o1; sales 1 1""")
s(2, "a paid order of a blocked customer can be cancelled", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 1; pay o1; order anna
    add o2 mug 2; account anna bad1; pay o2; pay o2; pay o2; cancel o1; ship o2""")
s(2, "unblock a customer", """
    product mug 500; receive mug 10; customer anna bad1; order anna; add o1 mug 1; pay o1; pay o1
    pay o1; unblock anna; account anna bad2; pay o1; pay o1; pay o1; account anna acc1; pay o1""")
s(2, "errors of unblock", """
    unblock anna; unblock; customer anna bad1; unblock anna; product mug 500; receive mug 1
    order anna; add o1 mug 1; pay o1; pay o1; unblock anna; pay o1; unblock anna; unblock anna""")
s(2, "a successful payment resets the count", """
    product mug 500; receive mug 10; customer anna bad1; order anna; order anna; add o1 mug 1
    add o2 mug 1; pay o1; pay o1; account anna acc1; pay o1; account anna bad1; pay o2; pay o2; pay o2""")
s(2, "other failures do not change the count", """
    product mug 500; receive mug 10; customer anna bad1; order anna; order anna; add o1 mug 1; pay o1
    pay o1; account anna down; pay o1; pay o2; pay o9; account anna bad3; pay o1""")
s(2, "changing the account does not unblock", """
    product mug 500; receive mug 10; customer anna bad1; order anna; add o1 mug 1; pay o1; pay o1
    pay o1; account anna acc1; pay o1; unblock anna; account anna acc1; pay o1""")
s(2, "orders of a blocked customer expire", """
    product mug 500; receive mug 10; customer anna bad1; order anna; add o1 mug 3; pay o1; pay o1
    pay o1; day 9; stock mug; renew o1; pay o1; unblock anna; renew o1; show o1""")
s(2, "customers are blocked one by one", """
    product mug 500; receive mug 10; customer anna bad1; customer ben acc1; order anna; order ben
    add o1 mug 1; add o2 mug 1; pay o1; pay o1; pay o1; order ben; pay o2; unblock ben""")

# ----- change 3: retries and store credit -----

s(3, "a flaky account is charged at the second try", """
    product mug 500; receive mug 10; customer anna flaky1; order anna; add o1 mug 1; pay o1; show o1
    order anna; add o2 mug 2; pay o2""")
s(3, "three tries on an unavailable account", """
    product mug 500; receive mug 10; customer anna down; order anna; add o1 mug 1; pay o1; show o1
    pay o1; account anna acc1; pay o1""")
s(3, "a declined charge is not retried", """
    product mug 500; receive mug 10; customer anna bad1; order anna; add o1 mug 1; pay o1; account anna flaky1
    pay o1; credit anna""")
s(3, "a failed refund becomes store credit", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 4; pay o1
    credit anna; cancel o1; credit anna; show o1; stock mug; cancel o1""")
s(3, "errors of credit", """
    credit anna; credit; customer anna acc1; credit anna; credit anna 5""")
s(3, "credit pays a part of an order", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 1; pay o1; cancel o1
    order anna; add o2 mug 3; account anna acc1; pay o2; show o2; credit anna; ship o2; show o2""")
s(3, "credit pays a whole order", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 3; pay o1; cancel o1
    account anna down; order anna; add o2 mug 2; pay o2; show o2; credit anna; order anna""")
s(3, "credit pays an order exactly", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 3; pay o1; cancel o1
    order anna; add o2 mug 3; pay o2; credit anna; cancel o2; credit anna; show o2""")
s(3, "credit stays when the payment fails", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 1; pay o1; cancel o1
    order anna; add o2 mug 3; account anna bad1; pay o2; credit anna; account anna down; pay o2; credit anna""")
s(3, "cancel an order paid with charge and credit", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 1; pay o1; cancel o1
    order anna; add o2 mug 3; account anna acc1; pay o2; cancel o2; credit anna; show o2""")
s(3, "credit and failed refund are credited as one sum", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 1; pay o1; cancel o1
    order anna; add o2 mug 3; pay o2; credit anna; cancel o2; credit anna""")
s(3, "a payment with credit only after declines", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 1; pay o1; cancel o1
    account anna bad1; order anna; add o2 mug 2; pay o2; pay o2; remove o2 mug; add o2 mug 1; pay o2""")
s(3, "a blocked customer keeps the credit", """
    product mug 500; receive mug 10; customer ann stuck1; order ann; order ann; add o1 mug 1; add o2 mug 2
    pay o1; account ann bad1; pay o2; pay o2; pay o2; cancel o1; credit ann; pay o2""")
s(3, "credit belongs to one customer", """
    product mug 500; receive mug 10; customer anna stuck1; customer ben acc1; order anna; order ben
    add o1 mug 1; add o2 mug 1; pay o1; cancel o1; credit ben; pay o2; credit anna""")
s(3, "sales report with credit", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 1; pay o1; cancel o1
    order anna; add o2 mug 3; pay o2; sales 1 1""")

# ----- change 4: the larger discount -----

s(4, "levels of the order discount", """
    product lamp 1; product mug 4999; receive lamp 9; receive mug 9; customer anna acc1; order anna
    add o1 mug 1; show o1; add o1 lamp 1; show o1; add o1 mug 1; show o1; add o1 lamp 1; show o1""")
s(4, "order discount rounds down", """
    product mug 5039; receive mug 9; customer anna acc1; order anna; add o1 mug 1; show o1
    add o1 mug 1; show o1; pay o1""")
s(4, "equal discounts count as bulk", """
    product mug 500; receive mug 30; customer anna acc1; order anna; add o1 mug 10; show o1; pay o1
    sales 1 1""")
s(4, "bulk discount below 5000", """
    product mug 101; receive mug 30; customer anna acc1; order anna; add o1 mug 10; show o1; pay o1""")
s(4, "order discount beats bulk discount", """
    product mug 1000; receive mug 30; customer anna acc1; order anna; add o1 mug 9; show o1
    add o1 mug 1; show o1; pay o1; cancel o1""")
s(4, "bulk on one line, order discount on all", """
    product mug 300; product lamp 2500; receive mug 30; receive lamp 9; customer anna acc1; order anna
    add o1 mug 10; show o1; add o1 lamp 1; show o1; remove o1 mug; show o1""")
s(4, "rounding decides between bulk and order discount", """
    product pen 259; product pin 259; receive pen 30; receive pin 30; customer anna acc1; order anna
    add o1 pen 10; add o1 pin 10; show o1; remove o1 pin; show o1; pay o1""")
s(4, "a bulk discount of zero", """
    product pin 1; receive pin 50; customer anna acc1; order anna; add o1 pin 19; show o1; add o1 pin 1
    show o1; pay o1""")
s(4, "sales report with both kinds of discount", """
    product mug 101; product lamp 2500; receive mug 50; receive lamp 9; customer anna acc1; order anna
    add o1 mug 10; order anna; add o2 lamp 2; add o2 mug 1; pay o1; pay o2; sales 1 1""", last=5)
s(4, "sales report over several days with discounts", """
    product mug 100; product lamp 2500; receive mug 50; receive lamp 9; customer anna acc1; order anna
    order anna; add o1 mug 20; add o2 lamp 4; pay o1; day 2; pay o2; sales 1 1; sales 2 2; sales 1 2""")
s(4, "credit pays a discounted order", """
    product lamp 2500; receive lamp 9; customer anna stuck1; order anna; add o1 lamp 2; pay o1
    cancel o1; order anna; add o2 lamp 4; pay o2; show o2; cancel o2; credit anna""")

# ----- change 5: returns -----

s(5, "return a part of an order", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 3; pay o1; ship o1
    return o1 mug 1; stock mug; show o1; return o1 mug 3; return o1 mug 1; show o1""")
s(5, "return everything", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 3; pay o1; ship o1
    return o1 mug 3; show o1; return o1 mug 1; cancel o1; ship o1; pay o1; stock mug""")
s(5, "return all lines one after the other", """
    product mug 500; product pen 30; receive mug 5; receive pen 5; customer anna acc1; order anna
    add o1 mug 2; add o1 pen 3; pay o1; ship o1; return o1 pen 3; show o1; return o1 pen 1
    return o1 mug 2; show o1""")
s(5, "errors of return in order", """
    return o1 mug 0; return o1 mug 1; product mug 500; receive mug 5; customer anna acc1; order anna
    return o1 cup 1; add o1 mug 1; pay o1; return o1 mug 1; ship o1; return o1 cup 1; return o1 mug 2
    day 16; return o1 cup 1""")
s(5, "return period", """
    product mug 500; receive mug 10; customer anna acc1; order anna; add o1 mug 3; pay o1; day 4
    ship o1; day 18; return o1 mug 1; day 19; return o1 mug 1; show o1""")
s(5, "a return can lose the bulk discount", """
    product mug 101; receive mug 10; customer anna acc1; order anna; add o1 mug 10; pay o1; ship o1
    return o1 mug 1; return o1 mug 1; show o1; return o1 mug 8; show o1""")
s(5, "a return that gives back nothing", """
    product mug 500; receive mug 20; customer anna acc1; order anna; add o1 mug 20; pay o1; ship o1
    return o1 mug 1; show o1; return o1 mug 1; show o1; return o1 mug 18; show o1; sales 1 1""")
s(5, "a failed refund of a return becomes credit", """
    product mug 500; receive mug 10; customer anna stuck1; order anna; add o1 mug 3; pay o1; ship o1
    return o1 mug 1; credit anna; return o1 mug 2; credit anna; show o1""")
s(5, "return of an order paid with charge and credit", """
    product mug 500; receive mug 20; customer anna stuck1; order anna; add o1 mug 2; pay o1; cancel o1
    account anna acc1; order anna; add o2 mug 5; pay o2; ship o2; return o2 mug 4; return o2 mug 1; show o2""")
s(5, "refunds of returns stop at the charged part", """
    product mug 500; receive mug 20; customer anna stuck1; order anna; add o1 mug 3; pay o1; cancel o1
    account anna acc1; order anna; add o2 mug 4; pay o2; ship o2; return o2 mug 1; return o2 mug 1; credit anna""")
s(5, "failed refunds do not use up the charged part", """
    product mug 500; receive mug 20; customer anna stuck1; order anna; add o1 mug 2; pay o1; cancel o1
    order anna; add o2 mug 4; pay o2; ship o2; return o2 mug 1; return o2 mug 2; return o2 mug 1; credit anna""")
s(5, "return of an order paid with credit only", """
    product mug 500; receive mug 20; customer anna stuck1; order anna; add o1 mug 4; pay o1; cancel o1
    order anna; add o2 mug 3; pay o2; ship o2; return o2 mug 1; credit anna; return o2 mug 2; show o2""")
s(5, "a blocked customer can return goods", """
    product mug 500; receive mug 20; customer ann acc1; order ann; order ann; add o1 mug 2; add o2 mug 1
    pay o1; ship o1; account ann bad1; pay o2; pay o2; pay o2; return o1 mug 1; add o1 mug 1""")
s(5, "returned units can be sold again", """
    product mug 500; receive mug 2; customer anna acc1; order anna; add o1 mug 2; pay o1; ship o1
    order anna; add o2 mug 1; return o1 mug 1; add o2 mug 1; stock mug""")
s(5, "sales report with returns", """
    product mug 500; receive mug 9; customer anna acc1; order anna; order anna; add o1 mug 2
    add o2 mug 3; pay o1; pay o2; ship o1; ship o2; return o1 mug 2; return o2 mug 1; sales 1 1""")
s(5, "return with the order discount", """
    product lamp 2500; product pen 333; receive lamp 9; receive pen 9; customer anna acc1; order anna
    add o1 lamp 4; add o1 pen 1; pay o1; ship o1; return o1 pen 1; return o1 lamp 2; return o1 lamp 1; show o1""")

# ----- change 6: the new sales report -----

s(6, "sales report with a return on a later day", """
    product mug 500; receive mug 9; customer anna acc1; order anna; add o1 mug 3; pay o1; ship o1
    day 5; return o1 mug 1; sales 1 4; sales 5 9; sales 1 5""")
s(6, "sales report with a cancellation on a later day", """
    product mug 500; receive mug 9; customer anna acc1; order anna; add o1 mug 3; day 2; pay o1
    day 3; cancel o1; sales 2 2; sales 3 3; sales 2 3""")
s(6, "an open order that is cancelled does not count", """
    product mug 500; receive mug 9; customer anna acc1; order anna; add o1 mug 3; cancel o1; order anna
    add o2 mug 1; day 9; sales 1 9""")
s(6, "sales report with credit given and used", """
    product mug 500; receive mug 9; customer anna stuck1; order anna; add o1 mug 2; pay o1; day 2
    cancel o1; order anna; add o2 mug 3; day 3; pay o2; sales 2 2; sales 3 3; sales 1 3""")
s(6, "sales report with credit that goes back", """
    product mug 500; receive mug 9; customer anna stuck1; order anna; add o1 mug 1; pay o1; cancel o1
    account anna acc1; order anna; add o2 mug 3; pay o2; day 2; cancel o2; sales 2 2; sales 1 2""")
s(6, "sales report of a return paid back in two ways", """
    product mug 500; receive mug 9; customer anna stuck1; order anna; add o1 mug 2; pay o1; cancel o1
    account anna acc1; order anna; add o2 mug 3; pay o2; ship o2; day 2; return o2 mug 2; sales 2 2""")
s(6, "sales report of one customer", """
    product mug 500; product pen 30; receive mug 9; receive pen 9; customer anna acc1; customer ben acc2
    order anna; order ben; add o1 mug 1; add o2 pen 2; pay o1; pay o2; sales 1 1 anna; sales 1 1 ben; sales 1 1""")
s(6, "cancellations and returns of one customer", """
    product mug 500; receive mug 9; customer ann acc1; customer ben stuck2; order ann; order ben
    add o1 mug 3; add o2 mug 2; pay o1; pay o2; ship o1; return o1 mug 1; cancel o2; sales 1 1 ann; sales 1 1 ben""")
s(6, "errors of the sales report in order", """
    sales 1; sales 2 1; sales 1 1 anna; sales 2 1 anna; sales 1 x anna; customer anna acc1
    sales 1 1 anna; sales 1 1 anna ben; sales 2 1 anna""")
s(6, "failed payments are not in the sales report", """
    product mug 500; receive mug 9; customer anna bad1; customer ben down; customer carl flaky1
    order anna; order ben; order carl; add o1 mug 1; add o2 mug 1; add o3 mug 1; pay o1; pay o2; pay o3
    sales 1 1""")
s(6, "sales report with discounts and returns", """
    product mug 500; receive mug 20; customer anna acc1; order anna; add o1 mug 20; pay o1; ship o1
    return o1 mug 1; sales 1 1; return o1 mug 2; sales 1 1""")
s(6, "products in the sales report keep their order", """
    product pen 30; product mug 500; product cup 80; receive pen 9; receive mug 9; receive cup 9
    customer anna acc1; order anna; add o1 cup 1; add o1 pen 2; pay o1; sales 1 1""")
s(6, "renewed order in the sales report", """
    product mug 500; receive mug 9; customer anna acc1; order anna; add o1 mug 2; day 9; renew o1
    day 10; pay o1; sales 1 9; sales 10 10; show o1""")


def run(service_class, commands):
    payments = FakePayments()
    service = service_class(payments)
    steps = []
    for command in commands:
        before = len(payments.calls)
        reply = service.execute(command)
        steps.append({"in": command, "out": reply, "calls": payments.calls[before:]})
    return steps


def write(path, scenarios):
    with open(os.path.join(HERE, path), "w") as file:
        json.dump(scenarios, file, indent=1)
        file.write("\n")


def main():
    names = [name for _, _, name, _ in SCENARIOS]
    assert len(names) == len(set(names)), "scenario names must differ"
    for _, _, name, commands in SCENARIOS:
        assert 3 <= len(commands) <= 15, (name, len(commands))
    for stage in range(LAST_STAGE + 1):
        service_class = importlib.import_module(f"stage{stage}").Service
        scenarios = [{"name": name, "steps": run(service_class, commands)}
                     for first, last, name, commands in SCENARIOS
                     if first <= stage <= last]
        write(f"scenarios/stage{stage}.json", scenarios)
        print(f"stage {stage}: {len(scenarios)} scenarios")
        if stage == 0:
            by_name = {scenario["name"]: scenario for scenario in scenarios}
            write("visible/stage0.json", [by_name[name] for name in VISIBLE])


if __name__ == "__main__":
    main()
