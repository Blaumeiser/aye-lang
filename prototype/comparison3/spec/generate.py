"""Write the scenarios of every stage.

Every reply and every recorded call comes from the references
(reference/stage0.py .. stage4.py with reference/fake.py); this file only lists
the commands. A scenario is run at every stage from its `first` to its `last`;
where the replies of a later stage differ from those of an earlier one, the
scenario is split into versions (`name` for the first run of stages, `name.sK`
for the version used from stage K on), so that each version carries one fixed
expected transcript.

The stage 0 scenarios are those of the earlier series, unchanged (names and
steps); only their `first`/`last` follow this series.

Output: scenarios/stage0.json .. stage4.json. visible/stage0.json is left as it
is (check.py confirms it is still a part of stage 0).
"""

import importlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "reference"))
from fake import Fake  # noqa: E402

LAST = 4
STAGES = range(LAST + 1)
REFS = {k: importlib.import_module("stage%d" % k) for k in STAGES}

SCENARIOS = []


def sc(name, cmds, first=0, last=LAST):
    assert all(s["name"] != name for s in SCENARIOS), name
    SCENARIOS.append(dict(name=name, cmds=cmds, first=first, last=last))


def run(stage, cmds):
    fake = Fake()
    svc = REFS[stage].new_service(fake)
    steps = []
    for line in cmds:
        out = svc.handle(line)
        steps.append({"in": line, "out": out, "calls": fake.take_calls()})
    return steps


BASE = [
    "category add drill 1500",
    "category add saw 800",
    "category add ladder 333",
    "item add d1 drill",
    "item add d2 drill",
    "item add s1 saw",
    "item add l1 ladder",
    "customer add ann ann1",
    "customer add bob bob1",
]

# ============================================================== stage 0

sc("empty_and_unknown", [
    "", "   ", "hello", "Day 3", "category", "category list", "report",
    "report everything", "customer", "item", "lost r1", "customer backup ann x1",
    "report debtors", "item found d1", "customer nobackup ann",
])

sc("usage_errors", [
    "day", "day 1 2", "category add drill", "category add drill 100 5",
    "category rate drill", "item add d1", "item repair", "item retire d1 d2",
    "customer add ann", "customer add ann acc1 acc2", "customer account ann",
    "customer show", "rent ann drill", "rent ann drill 2 3", "extend r1",
    "return", "return r1 broken", "return r1 damaged now", "swap", "cancel r1 r2",
    "pay", "waive ann", "quote drill", "report items now", "report revenue 3",
])

sc("bad_tokens", [
    "day 0", "day x1", "day -1", "day 1234567", "day 123456",
    "category add Drill 100", "category add 1drill 100", "category add drill 0",
    "category add drill 1x", "category add abcdefghijklm 100",
    "category add abcdefghijkl 100", "category add drill 000", "category add d-rill 5",
    "rent ann drill 0", "return R1 damaged", "return R1 broken", "extend r1 7days",
    "customer add ann Acc1", "waive ann 0",
])

sc("first_bad_token_wins", [
    "category add Drill 0", "rent Ann Drill 0", "rent ann Drill 0", "rent ann drill 0",
    "item add D1 X", "customer add bob acc_1",
])

sc("spaces", [
    "  day   4  ", "category  add   drill 1500", "report  categories ",
    " item add d1 drill", "quote drill  2",
])

sc("day_moves", ["day 1", "day 5", "day 5", "day 4", "day 12", "day 11", "day 1"])

sc("leading_zeros", [
    "day 007", "category add drill 0100", "quote drill 07", "report categories", "day 0",
])

sc("category_add_and_rate", [
    "report categories", "category add drill 1500", "category add drill 900",
    "category rate drill 1700", "category rate saw 100", "category add saw 800",
    "category add ladder 333", "report categories", "quote drill 2",
])

sc("item_add", [
    "item add d1 drill", "category add drill 1500", "item add d1 drill",
    "item add d1 drill", "item add d2 saw", "item add D2 drill", "item add saw drill",
    "report items", "report categories",
])

sc("item_states", BASE + [
    "item repair d1", "item repair d1", "item fixed d1", "item fixed d1",
    "item retire d1", "item retire d1", "item repair d1", "item fixed d1",
    "item repair x9", "item fixed x9", "item retire x9", "report items", "report categories",
])

sc("item_retire_from_repair", [
    "category add drill 1500", "item add d1 drill", "item add d2 drill",
    "item repair d1", "item retire d1", "item retire d2", "report items",
    "report categories",
])

sc("item_rented_states", BASE + [
    "rent ann drill 2", "item repair d1", "item retire d1", "item fixed d1",
    "report items", "report categories",
])

sc("customer_add_verify", [
    "customer add ann acc1", "customer add ann acc2", "customer add bob void1",
    "customer add bob off1", "customer add bob bad1", "customer add cy down1",
    "customer add di stuck1", "report customers",
])

sc("customer_account_change", [
    "customer add ann acc1", "customer account ann acc2", "customer account ann void2",
    "customer account ann off2", "customer account zed acc3", "customer account ann acc2",
    "customer show ann",
])

sc("customer_show_new", [
    "customer show ann", "customer add ann acc1", "customer show ann", "customer show bob",
    "report customers",
])

sc("rent_basic", BASE + [
    "day 3", "rent ann drill 4", "report items", "customer show ann", "report open",
    "report ledger", "report customers",
])

sc("rent_discount", BASE + [
    "rent ann ladder 7", "rent bob drill 10", "rent ann saw 6", "report ledger",
    "report revenue",
])

sc("rent_check_order", BASE + [
    "rent zed hammer 3", "rent ann hammer 3", "item repair d1", "item repair d2",
    "rent ann drill 3", "rent ann saw 3", "report ledger",
])

sc("rent_owes_before_limit", BASE + [
    "item add d3 drill", "item add s2 saw", "rent ann drill 1", "rent ann drill 5",
    "rent ann saw 5", "day 3", "return r1", "rent ann saw 1", "item add d4 drill",
    "rent ann drill 1", "pay ann", "rent ann drill 1", "rent ann drill 1",
])

sc("rent_picks_first_available", BASE + [
    "item add d3 drill", "item repair d1", "rent ann drill 2", "rent bob drill 2",
    "item fixed d1", "rent bob drill 1", "report items",
])

sc("rent_none_left", BASE + [
    "rent ann drill 1", "rent bob drill 1", "rent ann drill 1", "item retire l1",
    "rent bob ladder 1", "report ledger",
])

sc("rent_max_three", BASE + [
    "item add d3 drill", "item add s2 saw", "rent ann drill 1", "rent ann drill 1",
    "rent ann saw 1", "rent ann drill 1", "rent ann ladder 1", "return r1",
    "rent ann drill 1", "report customers", "rent bob saw 1",
])

sc("rent_declined", BASE + [
    "customer add cat bad1", "rent cat drill 2", "report items", "report ledger",
    "rent cat saw 1", "customer account cat cat2", "rent cat saw 1", "report open",
])

sc("rent_unavailable", BASE + [
    "customer add dan down1", "rent dan drill 2", "report open", "report revenue",
])

sc("rental_ids_skip_failed", BASE + [
    "customer add cat bad1", "rent ann drill 1", "rent cat drill 1", "rent zed drill 1",
    "rent bob drill 1", "rent bob drill 1", "rent bob saw 1", "report open",
])

sc("rate_locked", BASE + [
    "rent ann drill 3", "category rate drill 2000", "quote drill 3", "extend r1 2",
    "rent bob drill 3", "day 6", "day 8", "return r1", "customer show ann",
    "report ledger", "report open",
])

sc("quote", BASE + [
    "quote drill 1", "quote drill 6", "quote drill 7", "quote ladder 7",
    "quote ladder 13", "quote hammer 2", "quote drill 0", "quote saw 30",
])

sc("extend_basic", BASE + [
    "rent ann drill 3", "extend r1 2", "extend r1 1", "customer show ann", "report open",
    "report ledger",
])

sc("extend_across_discount", BASE + [
    "rent ann ladder 5", "extend r1 3", "extend r1 10", "rent bob drill 7",
    "extend r2 1", "report ledger",
])

sc("extend_errors", BASE + [
    "extend r9 1", "rent ann drill 2", "rent bob drill 2", "return r2", "extend r2 1",
    "rent bob saw 1", "cancel r3", "extend r3 2", "extend R1 1", "extend r1 0",
])

sc("extend_on_due_day_and_overdue", BASE + [
    "rent ann drill 2", "day 3", "extend r1 1", "day 5", "extend r1 1",
    "customer show ann", "report open",
])

sc("extend_owes", BASE + [
    "rent ann drill 1", "rent ann saw 5", "day 3", "return r1", "extend r2 1",
    "pay ann", "extend r2 1", "report ledger",
])

sc("extend_payment_fails", BASE + [
    "rent ann drill 2", "customer account ann bad2", "extend r1 1",
    "customer account ann down2", "extend r1 1", "customer show ann",
    "customer account ann ann3", "extend r1 1", "report ledger",
])

sc("return_on_time", BASE + [
    "rent ann drill 3", "day 4", "return r1", "report items", "customer show ann",
    "report customers", "report open",
])

sc("return_late_fee_rounding", BASE + [
    "rent ann ladder 2", "rent bob ladder 1", "day 6", "return r1", "customer show ann",
    "report revenue",
])

sc("return_late_one_day", BASE + [
    "rent ann saw 2", "day 4", "return r1", "customer show ann", "report customers",
])

sc("return_damaged", BASE + [
    "rent ann drill 1", "return r1 damaged", "report items", "rent bob drill 1",
    "item fixed d1", "report items", "report categories",
])

sc("return_damaged_late", BASE + [
    "rent ann drill 1", "day 3", "return r1 damaged", "report items", "customer show ann",
])

sc("return_errors", BASE + [
    "return r1", "rent ann drill 1", "return r1", "return r1", "return r1 damaged",
    "report open", "report items",
])

sc("late_blocks_then_pay", BASE + [
    "rent ann drill 1", "day 4", "return r1", "rent ann saw 1", "customer show ann",
    "pay ann", "pay ann", "rent ann saw 1", "report revenue", "report ledger",
])

sc("pay_errors", BASE + [
    "pay zed", "pay ann", "rent ann drill 1", "day 3", "return r1",
    "customer account ann bad2", "pay ann", "customer account ann down2", "pay ann",
    "customer show ann", "customer account ann ann3", "pay ann", "report ledger",
])

sc("waive", BASE + [
    "waive ann 10", "rent ann drill 1", "day 3", "return r1", "waive ann 5000",
    "waive ann 250", "waive zed 1", "customer show ann", "rent ann saw 1",
    "waive ann 2000", "rent ann saw 1", "report revenue", "report ledger",
])

sc("swap_basic", BASE + [
    "item add d3 drill", "rent ann drill 3", "swap r1", "report items",
    "customer show ann", "report open", "return r1", "report items",
])

sc("swap_none", BASE + [
    "rent ann drill 3", "rent bob drill 3", "swap r1", "swap r9", "return r2",
    "swap r2", "swap r1", "report items",
])

sc("swap_then_cancel", BASE + [
    "rent ann drill 2", "swap r1", "cancel r1", "report items", "report ledger",
    "report categories",
])

sc("swap_overdue", BASE + [
    "rent ann drill 1", "day 5", "swap r1", "report open", "return r1",
    "customer show ann",
])

sc("extend_after_swap", BASE + [
    "rent ann drill 2", "swap r1", "extend r1 5", "report open", "report ledger",
])

sc("cancel_same_day", BASE + [
    "day 2", "rent ann drill 3", "extend r1 2", "cancel r1", "report items",
    "customer show ann", "report revenue", "report ledger", "report open",
])

sc("cancel_later_day", BASE + [
    "rent ann drill 3", "day 2", "cancel r1", "report open", "day 2", "cancel r1",
])

sc("cancel_refund_to_rent_account", BASE + [
    "rent ann drill 3", "customer account ann ann2", "extend r1 1", "cancel r1",
    "report ledger",
])

sc("cancel_refund_unavailable", BASE + [
    "customer add sue stuck1", "rent sue drill 2", "cancel r1", "report open",
    "customer account sue sue2", "cancel r1", "report items", "report revenue",
])

sc("cancel_errors", BASE + [
    "cancel r1", "rent ann drill 1", "return r1", "cancel r1", "rent ann drill 1",
    "cancel r2", "cancel r2", "rent ann drill 1", "report open",
])

sc("report_open_order", BASE + [
    "item add d3 drill", "rent ann drill 5", "rent bob drill 2", "rent ann saw 5",
    "rent bob ladder 2", "report open", "day 4", "extend r2 4", "report open", "day 7",
    "report open", "day 9", "report open",
])

sc("reports_empty", [
    "report open", "report items", "report categories", "report customers",
    "report ledger", "report revenue",
])

sc("report_customers", BASE + [
    "customer add cy cy1", "rent bob drill 1", "rent bob saw 2", "day 4", "return r1",
    "report customers",
])

sc("report_revenue_mix", BASE + [
    "rent ann drill 2", "rent bob saw 7", "extend r1 1", "rent ann ladder 1",
    "cancel r3", "day 6", "return r1", "return r2", "pay ann", "waive bob 100",
    "report revenue", "report ledger",
])

sc("customer_show_all_states", BASE + [
    "item add d3 drill", "rent ann drill 2", "rent ann drill 2", "cancel r2",
    "rent ann saw 1", "rent bob drill 9", "day 2", "return r3", "day 5", "customer show ann",
    "customer show bob",
])

sc("due_day_boundary", BASE + [
    "rent ann drill 3", "day 4", "report open", "customer show ann", "day 5",
    "report open", "customer show ann", "return r1", "customer show ann",
])

sc("low_account_big_charges", BASE + [
    "customer add lea low1", "rent lea drill 5", "extend r1 2", "day 12", "return r1",
    "pay lea", "rent lea saw 2", "cancel r2", "report ledger",
])

sc("retired_items_not_rented", BASE + [
    "item retire d1", "item retire d2", "rent ann drill 1", "item add d3 drill",
    "rent ann drill 1", "report categories",
])

sc("new_account_used_for_charges", BASE + [
    "rent ann drill 1", "customer account ann ann9", "rent ann saw 1", "day 4",
    "return r1", "pay ann", "report ledger",
])

sc("two_late_returns_add_up", BASE + [
    "rent ann drill 1", "rent ann saw 2", "day 5", "return r1", "return r2",
    "customer show ann", "report customers", "pay ann", "report revenue",
])

sc("errors_change_nothing", BASE + [
    "customer add cat bad1", "rent cat drill 3", "rent ann drill 3", "extend r1 0",
    "cancel r9", "customer account ann void1", "customer show ann", "report items",
    "report revenue", "report ledger",
])

sc("busy_week", BASE + [
    "item add d3 drill", "item add s2 saw", "customer add cy cy1", "rent ann drill 2",
    "rent bob drill 3", "rent cy saw 7", "day 2", "swap r1", "extend r2 2",
    "rent ann ladder 1", "day 3", "return r4", "day 4", "return r1 damaged", "item fixed d1",
    "day 8", "return r2", "report open", "report items", "report customers", "pay bob",
    "day 9", "return r3", "report revenue", "report ledger",
])

sc("customer_names_independent", [
    "category add drill 1500", "item add drill drill", "customer add drill drill",
    "rent drill drill 1", "report items", "customer show drill",
])


# ============================================================== change 1: regular customers

# Three rentals of ann returned on time (r1..r3, saw, day 1): ann is a regular.
REG_ANN = ["rent ann saw 1", "return r1", "rent ann saw 1", "return r2",
           "rent ann saw 1", "return r3"]

sc("c1_becomes_regular", BASE + [
    "rent ann saw 1", "return r1", "rent ann saw 1", "return r2", "rent ann drill 4",
    "rent ann saw 1", "return r4", "rent ann drill 4", "rent ann ladder 3",
    "report ledger", "report revenue", "cancel r6", "report revenue",
], first=1)

sc("c1_regular_week_discount", BASE + REG_ANN + [
    "rent ann ladder 7", "rent ann drill 10", "rent ann saw 6", "report ledger",
    "quote ladder 7 ann", "quote drill 10 ann", "quote drill 10",
], first=1)

sc("c1_late_returns_do_not_count", BASE + [
    "rent ann saw 1", "return r1", "rent ann saw 1", "day 3", "return r2", "pay ann",
    "rent ann saw 1", "day 5", "return r3", "pay ann", "rent ann drill 2",
    "return r4", "rent ann drill 2", "customer show ann",
], first=1)

sc("c1_due_day_return_counts", BASE + [
    "rent ann saw 2", "day 3", "return r1", "rent ann saw 1", "day 4", "return r2",
    "quote drill 2 ann", "rent ann ladder 3", "day 7", "return r3", "quote drill 2 ann",
    "rent ann drill 2",
], first=1)

sc("c1_damaged_returns_count", BASE + [
    "item add s2 saw", "rent ann saw 1", "return r1 damaged", "rent ann saw 1",
    "return r2 damaged", "quote saw 4 ann", "rent ann drill 1", "return r3 damaged",
    "rent ann ladder 4", "report items",
], first=1)

sc("c1_open_and_cancelled_do_not_count", BASE + [
    "item add d3 drill", "rent ann saw 1", "cancel r1", "rent ann saw 1", "cancel r2",
    "rent ann saw 1", "cancel r3", "rent ann drill 1", "rent ann drill 1",
    "rent ann ladder 1", "quote drill 3 ann", "return r4", "return r5", "return r6",
    "quote drill 3 ann",
], first=1)

sc("c1_extend_regular", BASE + REG_ANN + [
    "rent ann ladder 5", "extend r4 3", "rent bob drill 5", "extend r5 3",
    "rent ann drill 2", "extend r6 5", "report ledger", "report revenue",
], first=1)

sc("c1_extend_after_becoming_regular", BASE + [
    "item add d3 drill", "rent ann saw 1", "return r1", "rent ann saw 1", "return r2",
    "rent ann drill 5", "rent ann saw 1", "return r4", "extend r3 3", "rent bob drill 5",
    "extend r5 3", "cancel r3", "report ledger",
], first=1)

sc("c1_quote_with_customer", BASE + [
    "quote drill 3 ann", "quote drill 3", "quote drill 3 zed", "quote hammer 3 zed",
    "quote hammer 3 ann", "quote drill 3 Ann", "quote drill 0 ann", "quote Drill 3 ann",
    "quote drill 3 ann bob", "quote drill", "quote", "quote ladder 13 bob",
] + REG_ANN + [
    "quote drill 3 ann", "quote ladder 13 ann", "quote ladder 13 bob", "quote ladder 13",
    "category rate ladder 400", "quote ladder 13 ann",
], first=1)

sc("c1_regular_is_per_customer", BASE + REG_ANN + [
    "rent bob drill 2", "rent ann drill 2", "quote saw 3 bob", "quote saw 3 ann",
    "customer add cy cy1", "rent cy ladder 7", "report ledger",
], first=1)

sc("c1_small_amounts", [
    "category add nail 19", "category add pin 1", "item add n1 nail", "item add p1 pin",
    "customer add ann ann1", "rent ann pin 1", "return r1", "rent ann pin 1", "return r2",
    "rent ann pin 1", "return r3", "quote nail 1 ann", "quote nail 3 ann",
    "quote nail 7 ann", "quote pin 19 ann", "quote pin 40 ann", "rent ann nail 3",
    "extend r4 4", "report ledger",
], first=1)

sc("c1_late_fee_unchanged_for_regulars", BASE + REG_ANN + [
    "rent ann ladder 2", "day 6", "customer show ann", "report open", "return r4",
    "pay ann", "report revenue",
], first=1)

sc("c1_regular_payment_fails", BASE + REG_ANN + [
    "customer account ann bad2", "rent ann drill 2", "customer account ann down2",
    "rent ann drill 2", "customer account ann ann3", "rent ann drill 2",
    "customer account ann bad3", "extend r4 1", "report ledger",
], first=1)

# ============================================================== change 2: closing customers

sc("c2_close_and_reopen", BASE + [
    "customer close bob", "report customers", "customer show bob", "rent bob drill 1",
    "customer account bob bob2", "customer reopen bob", "report customers",
    "customer show bob", "rent bob drill 1", "customer account bob bob2", "report ledger",
], first=2)

sc("c2_close_errors", BASE + [
    "customer close zed", "customer reopen zed", "customer reopen ann",
    "customer close ann", "customer close ann", "customer close", "customer close ann bob",
    "customer reopen", "customer reopen ann x", "customer close Ann", "customer reopen 9a",
    "customer shut ann", "customer reopen ann", "customer reopen ann",
], first=2)

sc("c2_close_with_open_rentals", BASE + [
    "rent ann drill 2", "rent ann saw 2", "customer close ann", "return r1",
    "customer close ann", "rent bob drill 1", "cancel r3", "customer close bob",
    "return r2", "customer close ann", "report customers",
], first=2)

sc("c2_close_owes", BASE + [
    "rent ann drill 1", "day 4", "return r1", "customer close ann", "waive ann 1000",
    "customer close ann", "pay ann", "customer close ann", "customer show ann",
], first=2)

sc("c2_close_check_order", BASE + [
    "rent ann drill 1", "rent ann saw 6", "day 3", "return r1", "customer close ann",
    "return r2", "customer close ann", "waive ann 2250", "customer close ann",
    "customer close ann",
], first=2)

sc("c2_rent_closed_check_order", BASE + [
    "customer close bob", "rent bob hammer 1", "rent bob drill 0", "rent zed drill 1",
    "rent bob drill 1", "item repair d1", "item repair d2", "rent bob drill 1",
    "customer reopen bob", "rent bob drill 1", "rent bob saw 2", "report open",
], first=2)

sc("c2_account_of_closed", [
    "customer add ann ann1", "customer close ann", "customer account ann ann2",
    "customer account ann void2", "customer account ann off2", "customer account zed z1",
    "customer show ann", "customer reopen ann", "customer account ann void2",
    "customer account ann ann2", "customer close ann", "customer reopen ann",
    "customer show ann",
], first=2)

sc("c2_reopen_verifies_current_account", BASE + [
    "customer account ann down1", "customer close ann", "customer reopen ann",
    "rent ann drill 1", "customer account ann stuck1", "customer close ann",
    "customer reopen ann", "rent ann drill 1", "report ledger",
], first=2)

sc("c2_closed_elsewhere_unchanged", BASE + [
    "rent ann drill 2", "day 2", "return r1", "rent ann saw 1", "cancel r2",
    "customer close ann", "customer show ann", "pay ann", "waive ann 5",
    "customer add ann ann9", "quote drill 2 ann", "report open", "report revenue",
    "report ledger", "extend r1 1", "cancel r2", "report customers",
], first=2)

sc("c2_regular_after_reopen", BASE + REG_ANN + [
    "customer close ann", "quote drill 2 ann", "rent ann drill 2", "customer reopen ann",
    "rent ann drill 2", "report customers",
], first=2)

sc("c2_close_new_customer", [
    "day 3", "customer add cy cy1", "customer close cy", "report customers",
    "customer add di di1", "report customers", "customer show cy", "customer close di",
    "customer reopen cy", "report customers",
], first=2)

# ============================================================== change 3: same tool again

sc("c3_same_item_again", BASE + [
    "item add d3 drill", "rent ann drill 1", "rent bob drill 1", "return r1", "return r2",
    "rent bob drill 1", "rent ann drill 1", "report items", "report open",
    "customer show ann", "customer show bob",
], first=3)

sc("c3_last_item_taken", BASE + [
    "item add d3 drill", "rent ann drill 1", "return r1", "rent bob drill 1",
    "rent ann drill 1", "report items", "return r2", "return r3", "rent ann drill 1",
    "report items",
], first=3)

sc("c3_only_most_recent_rental", BASE + [
    "item add d3 drill", "rent bob drill 1", "rent bob drill 1", "rent ann drill 1",
    "return r3", "return r2", "item repair d3", "rent ann drill 1", "return r4 damaged",
    "item fixed d3", "return r1", "rent ann drill 1", "report items", "customer show ann",
], first=3)

sc("c3_cancelled_rental_counts", BASE + [
    "rent ann drill 1", "return r1", "rent bob drill 1", "rent ann drill 1",
    "return r2", "cancel r3", "rent ann drill 1", "report items", "customer show ann",
], first=3)

sc("c3_after_swap", BASE + [
    "rent ann drill 2", "swap r1", "return r1", "item fixed d1", "report items",
    "rent ann drill 2", "report items", "report open",
], first=3)

sc("c3_other_customers_do_not_count", BASE + [
    "rent bob drill 1", "rent bob drill 1", "return r1", "return r2", "rent ann drill 1",
    "rent bob drill 1", "report items", "customer show bob",
], first=3)

sc("c3_swap_takes_first_available", BASE + [
    "item add d3 drill", "rent ann drill 3", "rent ann drill 3", "rent ann drill 3",
    "return r1", "return r2", "swap r3", "report items", "return r3", "rent ann drill 1",
    "report items",
], first=3)

sc("c3_preferred_item_retired_or_in_repair", BASE + [
    "item add d3 drill", "rent ann drill 1", "rent ann drill 1", "return r1", "return r2",
    "item retire d2", "rent ann drill 1", "return r3", "item repair d1", "rent ann drill 1",
    "report items", "report categories",
], first=3)

sc("c3_none_available", BASE + [
    "rent ann drill 1", "return r1", "rent bob drill 1", "rent bob drill 1",
    "rent ann drill 1", "return r2", "rent ann drill 1", "report items",
], first=3)

sc("c3_failed_rent_keeps_items", BASE + [
    "item add d3 drill", "rent ann drill 1", "rent ann drill 1", "return r2",
    "return r1", "customer account ann bad1", "rent ann drill 1", "report items",
    "customer account ann ann2", "rent ann drill 1", "report items", "report ledger",
], first=3)

sc("c3_per_category_and_reopen", BASE + [
    "item add s2 saw", "item add d3 drill", "rent ann saw 1", "rent ann saw 1", "return r1",
    "rent ann drill 1", "rent ann drill 1", "return r3", "return r2", "return r4",
    "customer close ann", "customer reopen ann", "rent ann saw 1", "rent ann drill 1",
    "report items",
], first=3)

sc("c3_open_most_recent", BASE + [
    "item add d3 drill", "rent ann drill 5", "return r1", "rent ann drill 5",
    "rent ann drill 5", "report items", "return r2", "rent ann drill 2", "report open",
], first=3)

# ============================================================== change 4: no waiving while overdue

sc("c4_waive_blocked_while_overdue", BASE + [
    "rent ann drill 1", "rent ann saw 1", "day 4", "return r1", "waive ann 100",
    "customer show ann", "report revenue", "return r2", "waive ann 100",
    "customer show ann", "report revenue",
], first=4)

sc("c4_due_day_is_not_overdue", BASE + [
    "rent ann drill 1", "rent ann saw 3", "day 3", "return r1", "day 4", "waive ann 100",
    "day 5", "waive ann 100", "return r2", "waive ann 100",
], first=4)

sc("c4_lowest_overdue_named", BASE + [
    "item add d3 drill", "rent ann drill 1", "rent ann drill 3", "rent ann saw 2",
    "day 3", "return r1", "day 6", "waive ann 10", "return r2",
    "waive ann 10", "return r3", "waive ann 10", "customer show ann",
], first=4)

sc("c4_overdue_before_balance_check", BASE + [
    "rent ann drill 1", "day 3", "waive ann 1", "waive ann 999999", "return r1",
    "waive ann 999999", "waive ann 2250", "waive ann 1",
], first=4)

sc("c4_other_customers_do_not_block", BASE + [
    "rent ann drill 1", "rent bob saw 1", "day 4", "return r1", "waive ann 4500",
    "waive bob 1", "waive zed 1", "report revenue",
], first=4)

sc("c4_swap_and_extend", BASE + [
    "item add d3 drill", "rent ann drill 1", "rent ann drill 2", "day 2", "extend r1 3",
    "day 4", "return r2", "waive ann 100", "day 6", "swap r1", "waive ann 100",
    "return r1", "waive ann 100", "report revenue",
], first=4)

sc("c4_open_not_overdue_and_cancelled", BASE + [
    "rent ann drill 1", "day 3", "return r1", "rent bob drill 1", "cancel r2",
    "rent ann saw 9", "waive ann 50", "day 20", "waive ann 50", "customer show ann",
], first=4)

sc("c4_waive_whole_then_rent", BASE + [
    "rent ann ladder 1", "rent ann saw 1", "day 5", "return r1", "rent ann drill 1",
    "waive ann 1498", "pay ann", "return r2", "waive ann 3000", "waive ann 600",
    "rent ann drill 1", "report revenue", "report ledger",
], first=4)

sc("c4_closed_and_regular", BASE + REG_ANN + [
    "rent ann ladder 1", "day 3", "waive ann 1", "customer close ann", "return r4",
    "waive ann 499", "customer close ann", "customer close ann", "waive ann 1",
    "report customers",
], first=4)

sc("c4_pay_still_allowed", BASE + [
    "rent ann drill 1", "rent ann saw 1", "day 4", "return r1", "waive ann 4500",
    "pay ann", "report revenue", "return r2", "waive ann 2400", "report revenue",
    "report ledger",
], first=4)

sc("c4_form_errors_first", BASE + [
    "rent ann drill 1", "day 3", "waive Ann 5", "waive ann 0", "waive ann",
    "waive ann 5 6", "waive zed 0", "waive ann 5", "waive bob 5", "customer show ann",
], first=4)

VISIBLE = [
    "usage_errors", "bad_tokens", "item_states", "customer_add_verify", "rent_basic",
    "rent_discount", "extend_basic", "late_blocks_then_pay", "cancel_same_day",
    "report_open_order",
]


def build():
    per_stage = {k: [] for k in STAGES}
    for s in SCENARIOS:
        runs = []  # [start, end, steps]
        for k in range(s["first"], s["last"] + 1):
            steps = run(k, s["cmds"])
            if runs and runs[-1][2] == steps:
                runs[-1][1] = k
            else:
                runs.append([k, k, steps])
        for i, (a, b, steps) in enumerate(runs):
            entry = {"name": s["name"] if i == 0 else "%s.s%d" % (s["name"], a)}
            if a > 0:
                entry["first"] = a
            if b < LAST:
                entry["last"] = b
            entry["steps"] = steps
            for k in range(a, b + 1):
                per_stage[k].append(entry)
    return per_stage


def dump(path, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=1)
        f.write("\n")


def main():
    per_stage = build()
    for k in STAGES:
        dump(os.path.join(HERE, "scenarios", "stage%d.json" % k), per_stage[k])
    for k in STAGES:
        new = sum(1 for e in per_stage[k] if e.get("first", 0) == k)
        print("stage %d: %d scenarios (%d new at this stage)" % (k, len(per_stage[k]), new))


if __name__ == "__main__":
    main()
