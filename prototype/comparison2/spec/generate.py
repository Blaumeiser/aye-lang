"""Write the scenarios of every stage from the commands below.

Every reply and every recorded call comes from the references
(reference/stage0.py .. stage6.py with reference/fake.py). A scenario is run at
every stage from its `first` to its `last`; where the replies of a later stage
differ from those of an earlier one, the scenario is split into versions
(`name` for the first run of stages, `name.sK` for the version used from stage
K on), so that each version carries one fixed expected transcript.

Output: scenarios/stage0.json .. stage6.json and visible/stage0.json.
"""

import importlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "reference"))
from fake import Fake  # noqa: E402

STAGES = range(7)
REFS = {k: importlib.import_module("stage%d" % k) for k in STAGES}

SCENARIOS = []


def sc(name, cmds, first=0, last=6):
    assert all(s["name"] != name for s in SCENARIOS), name
    SCENARIOS.append(dict(name=name, cmds=cmds, first=first, last=last))


def run(stage, cmds):
    fake = Fake(stage)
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

# ============================================================== change 1: lost

sc("c1_lost_basic", BASE + [
    "rent ann drill 3", "lost r1", "report items", "customer show ann",
    "report customers", "report categories", "report open", "rent ann saw 1",
    "pay ann", "rent ann drill 1", "report revenue",
], first=1)

sc("c1_lost_late", BASE + [
    "rent ann ladder 2", "day 6", "lost r1", "customer show ann", "report customers",
], first=1)

sc("c1_lost_on_due_day", BASE + [
    "rent ann saw 2", "day 3", "lost r1", "customer show ann",
], first=1)

sc("c1_lost_errors", BASE + [
    "lost r1", "lost", "lost r1 r2", "lost R1", "rent ann drill 1", "return r1", "lost r1",
    "rent ann drill 1", "cancel r2", "lost r2", "rent ann drill 1", "lost r3", "lost r3",
], first=1)

sc("c1_lost_rental_is_closed", BASE + [
    "item add d3 drill", "rent ann drill 2", "lost r1", "extend r1 1", "return r1",
    "return r1 damaged", "swap r1", "cancel r1", "report open",
], first=1)

sc("c1_item_found", BASE + [
    "rent ann drill 2", "lost r1", "item found d1", "item found d1", "item found d2",
    "item found x1", "item found D1", "report items", "item fixed d1", "rent bob drill 1",
    "customer show ann", "report categories",
], first=1)

sc("c1_lost_item_states", BASE + [
    "rent ann drill 2", "lost r1", "item repair d1", "item fixed d1", "report categories",
    "item retire d1", "report items", "report categories", "item found d1",
], first=1)

sc("c1_lost_not_counted_as_open", BASE + [
    "item add d3 drill", "item add d4 drill", "customer add rich rich1",
    "rent rich drill 2", "rent rich drill 2", "rent rich drill 2", "rent rich drill 2",
    "lost r1", "waive rich 30000", "rent rich drill 2", "report customers",
], first=1)

sc("c1_lost_after_swap", BASE + [
    "item add d3 drill", "rent ann drill 2", "swap r1", "lost r1", "report items",
    "customer show ann",
], first=1)

sc("c1_report_open_skips_lost", BASE + [
    "item add d3 drill", "rent ann drill 1", "rent bob drill 2", "rent ann saw 3",
    "day 4", "lost r2", "report open", "report items", "report customers",
], first=1)

sc("c1_lost_owes_blocks", BASE + [
    "rent ann saw 4", "rent ann drill 4", "lost r1", "rent ann ladder 1", "extend r2 1",
    "waive ann 15999", "rent ann ladder 1", "waive ann 1", "extend r2 1", "report revenue",
], first=1)

sc("c1_retire_lost_item", BASE + [
    "rent ann drill 2", "rent bob saw 2", "lost r1", "lost r2", "item retire s1",
    "item found d1", "item retire d1", "report items", "report categories",
    "customer show ann",
], first=1)

# ============================================================== change 2: late fee rule

sc("c2_return_punctual", BASE + [
    "rent ann drill 2", "day 6", "return r1", "customer show ann", "report customers",
], first=2)

sc("c2_one_day_late_free", BASE + [
    "rent ann drill 1", "day 3", "return r1", "pay ann", "customer show ann",
    "rent ann drill 1", "day 5", "return r2", "customer show ann",
], first=2)

sc("c2_on_time_and_cancelled_keep_punctual", BASE + [
    "rent ann drill 1", "return r1", "rent ann drill 2", "cancel r2", "rent ann saw 2",
    "day 3", "return r3", "rent ann drill 1", "day 7", "return r4", "customer show ann",
], first=2)

sc("c2_other_customer_irrelevant", BASE + [
    "rent bob drill 1", "rent ann drill 1", "day 4", "return r1", "return r2",
    "customer show ann", "customer show bob",
], first=2)

sc("c2_lost_rule", BASE + [
    "rent ann drill 1", "day 5", "lost r1", "customer show ann", "rent bob ladder 2",
    "day 7", "lost r2",
], first=2)

sc("c2_lost_late_spoils_punctual", BASE + [
    "rent ann saw 1", "day 4", "lost r1", "waive ann 17600", "rent ann drill 1",
    "day 7", "return r2", "customer show ann",
], first=2)

sc("c2_lost_on_time_keeps_punctual", BASE + [
    "rent ann saw 3", "day 2", "lost r1", "waive ann 16000", "rent ann drill 1",
    "day 5", "return r2", "customer show ann",
], first=2)

sc("c2_report_open_accrued", BASE + [
    "item add d3 drill", "rent bob drill 1", "day 3", "return r1", "rent bob drill 1",
    "rent ann drill 2", "day 4", "report open", "day 7", "report open",
    "customer show ann", "customer show bob",
], first=2)

sc("c2_open_rentals_do_not_spoil", BASE + [
    "item add d3 drill", "rent ann drill 1", "rent ann drill 2", "day 6", "report open",
    "customer show ann", "return r1", "report open", "customer show ann", "return r2",
], first=2)

sc("c2_lost_late_spoils_open", BASE + [
    "rent ann saw 1", "rent ann drill 1", "day 5", "report open", "lost r1",
    "report open", "customer show ann",
], first=2)

# ============================================================== change 3: backup account

sc("c3_add_with_backup", [
    "customer add ann acc1 acc2", "customer add ann acc5", "customer add bob acc1 acc1",
    "customer add cy void1 acc3", "customer add cy acc3 void3", "customer add cy acc3 off3",
    "customer add cy acc3 Acc4", "customer add cy acc3 acc4 acc5", "customer add cy acc3",
    "customer show ann", "customer show cy", "report customers",
], first=3)

sc("c3_backup_commands", [
    "customer add ann acc1", "customer backup ann acc1", "customer backup ann void2",
    "customer backup zed acc2", "customer backup ann acc2", "customer show ann",
    "customer account ann acc2", "customer account ann acc3", "customer backup ann acc4",
    "customer nobackup ann", "customer nobackup ann", "customer nobackup zed",
    "customer account ann acc4", "customer backup", "customer nobackup", "customer show ann",
], first=3)

sc("c3_rent_from_backup", BASE + [
    "customer add cat bad1 cat2", "rent cat drill 2", "report ledger", "customer show cat",
    "report items",
], first=3)

sc("c3_rent_both_declined", BASE + [
    "customer add cat bad1 bad2", "rent cat drill 2", "customer add eve bad3 down3",
    "rent eve drill 2", "report open",
], first=3)

sc("c3_main_unavailable_no_backup", BASE + [
    "customer add dan down1 dan2", "rent dan drill 2", "report open",
], first=3)

sc("c3_main_ok_backup_unused", BASE + [
    "customer add cat cat1 bad2", "rent cat drill 2", "extend r1 1", "report ledger",
], first=3)

sc("c3_extend_from_backup", BASE + [
    "customer backup ann ann2", "rent ann drill 2", "customer account ann bad1",
    "extend r1 1", "customer account ann down1", "extend r1 1", "report ledger",
], first=3)

sc("c3_pay_from_backup", BASE + [
    "rent ann drill 1", "day 4", "return r1", "customer account ann bad1",
    "pay ann", "customer backup ann ann2", "pay ann", "report ledger", "customer show ann",
], first=3)

sc("c3_cancel_refund_to_backup", BASE + [
    "customer add cat bad1 cat2", "rent cat drill 2", "cancel r1", "report ledger",
    "customer add sue bad3 stuck3", "rent sue drill 1", "customer nobackup sue",
    "customer account sue sue4", "cancel r2", "report open",
], first=3)

sc("c3_backup_removed_not_used", BASE + [
    "customer backup ann ann2", "customer account ann bad1", "customer nobackup ann",
    "rent ann drill 1", "report customers",
], first=3)

sc("c3_account_and_backup_must_differ", [
    "customer add ann acc1 acc2", "customer account ann acc2", "customer backup ann acc1",
    "customer backup ann acc3", "customer account ann acc2", "customer backup ann acc2",
    "customer show ann",
], first=3)

sc("c3_pay_backup_results", BASE + [
    "rent ann drill 1", "rent bob drill 1", "day 4", "return r1", "return r2",
    "customer account ann bad1", "customer backup ann bad2", "pay ann",
    "customer backup ann down2", "pay ann", "customer account bob down3",
    "customer backup bob bob4", "pay bob", "customer show ann", "report ledger",
], first=3)

# ============================================================== change 4: payment limit

sc("c4_rent_limit", BASE + [
    "customer add lea low1", "rent lea drill 5", "rent lea drill 3", "rent lea saw 6",
    "rent lea saw 7", "report ledger",
], first=4)

sc("c4_rent_limit_backup", BASE + [
    "customer add lea low1 lea2", "rent lea drill 5", "customer add max low3 low4",
    "rent max drill 5", "customer add nia bad5 low5", "rent nia drill 5",
    "customer add ola low6 bad6", "rent ola drill 5", "report ledger",
], first=4)

sc("c4_rent_limit_main_unavailable_backup", BASE + [
    "customer add lea low1 down2", "rent lea drill 5", "report open",
], first=4)

sc("c4_extend_limit", BASE + [
    "customer add lea low1", "rent lea drill 3", "extend r1 5", "extend r1 3",
    "customer backup lea lea2", "extend r1 5", "report ledger",
], first=4)

sc("c4_pay_partial", BASE + [
    "customer add lea low1", "rent lea drill 3", "day 8", "return r1", "pay lea",
    "customer show lea", "pay lea", "pay lea", "report ledger", "report revenue",
], first=4)

sc("c4_pay_partial_from_backup", BASE + [
    "customer add lea bad1 low2", "rent lea drill 3", "day 8", "return r1", "pay lea",
    "report ledger",
], first=4)

sc("c4_pay_limit_backup_pays_all", BASE + [
    "customer add lea low1 lea2", "rent lea drill 3", "day 8", "return r1", "pay lea",
    "report ledger",
], first=4)

sc("c4_pay_partial_twice", BASE + [
    "customer add lea low1", "rent lea saw 2", "rent lea drill 2", "day 4",
    "lost r1", "return r2", "pay lea", "pay lea", "pay lea", "pay lea", "customer show lea",
], first=4)

sc("c4_limit_boundary_and_refund", BASE + [
    "customer add lea low1", "category add lift 2500", "item add t1 lift", "rent lea lift 2",
    "extend r1 1", "cancel r1", "report ledger",
], first=4)

sc("c4_extend_limit_changes_nothing", BASE + [
    "customer add lea low1", "rent lea drill 2", "extend r1 4", "report open",
    "report ledger", "extend r1 2", "report open",
], first=4)

# ============================================================== change 5: late fee charged at return

sc("c5_return_late_charged", BASE + [
    "rent ann drill 2", "day 6", "return r1", "customer show ann", "report ledger",
    "report revenue", "rent ann saw 1",
], first=5)

sc("c5_return_late_fails_to_balance", BASE + [
    "rent ann drill 2", "rent bob drill 2", "customer account ann bad1",
    "customer account bob down1", "day 6", "return r1", "return r2", "report customers",
    "report ledger",
], first=5)

sc("c5_return_late_from_backup", BASE + [
    "rent ann drill 2", "customer backup ann ann2", "customer account ann bad1", "day 6",
    "return r1 damaged", "report ledger", "customer show ann",
], first=5)

sc("c5_return_late_limit_whole_to_balance", BASE + [
    "customer add lea low1", "customer add max low2 max2", "rent lea drill 2",
    "rent max drill 2", "day 6", "return r1", "return r2", "report customers",
    "report ledger",
], first=5)

sc("c5_grace_no_call", BASE + [
    "rent ann drill 2", "day 4", "return r1", "customer show ann", "rent ann drill 1",
    "day 6", "return r2", "report ledger",
], first=5)

sc("c5_on_time_no_call", BASE + [
    "rent ann drill 2", "day 3", "return r1", "report ledger",
], first=5)

sc("c5_lost_still_to_balance", BASE + [
    "rent ann drill 1", "day 5", "lost r1", "customer show ann", "report ledger",
], first=5)

sc("c5_owing_customer_still_charged", BASE + [
    "rent ann saw 1", "rent ann drill 1", "lost r1", "day 4", "return r2",
    "customer show ann", "report revenue",
], first=5)

sc("c5_revenue_all_lines", BASE + [
    "customer add cat bad1", "rent ann drill 1", "rent bob saw 1", "rent ann ladder 3",
    "extend r3 1", "rent bob drill 1", "cancel r4", "customer account bob bad2", "day 5",
    "return r1", "return r2", "customer account bob bob3", "pay bob", "report revenue",
    "report ledger",
], first=5)

# ============================================================== change 6: debtors report

sc("c6_no_debtors", BASE + [
    "report debtors", "rent ann drill 2", "day 3", "report debtors", "return r1",
    "report debtors", "report debtors now",
], first=6)

sc("c6_mix", BASE + [
    "day 2", "customer add cy cy1", "customer add dan dan1", "item add d3 drill",
    "item add s2 saw", "rent ann drill 1", "rent bob drill 1", "rent cy saw 2",
    "rent dan saw 9", "customer account ann bad1", "day 5", "return r1",
    "lost r3", "report debtors", "customer account ann ann2", "pay ann", "day 8",
    "report debtors",
], first=6)

sc("c6_accrued_rule", BASE + [
    "item add d3 drill", "rent bob drill 1", "day 3", "return r1", "rent ann drill 1",
    "rent bob drill 1", "day 6", "report debtors", "report open",
], first=6)

sc("c6_last_paid_partial", BASE + [
    "customer add lea low1", "rent lea drill 3", "day 8", "return r1", "day 9", "pay lea",
    "report debtors", "day 11", "pay lea", "report debtors",
], first=6)

sc("c6_charges_are_not_payments", BASE + [
    "rent ann drill 2", "rent ann saw 1", "day 6", "return r1", "lost r2",
    "report debtors", "report ledger",
], first=6)

sc("c6_lost_only", BASE + [
    "rent ann saw 2", "lost r1", "waive ann 16000", "report debtors",
], first=6)

sc("c6_overdue_only", BASE + [
    "customer add cy cy1", "rent cy ladder 1", "day 4", "report debtors", "pay cy",
    "report debtors", "return r1", "report debtors",
], first=6)

sc("c6_since_and_totals", BASE + [
    "day 3", "customer add cy bad3", "customer add dan dan4", "day 4",
    "customer add eve eve5", "rent dan drill 1", "rent eve saw 1", "rent ann ladder 1",
    "customer account dan bad4", "customer account eve bad5", "day 9", "return r1",
    "return r2", "report debtors", "waive dan 9000", "report debtors",
], first=6)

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
            if b < 6:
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
    # The visible copies leave out "first"/"last": they would tell which
    # behaviour the later changes alter.
    visible = [{"name": e["name"], "steps": e["steps"]}
               for e in per_stage[0] if e["name"] in VISIBLE]
    assert len(visible) == len(VISIBLE)
    dump(os.path.join(HERE, "visible", "stage0.json"), visible)
    for k in STAGES:
        new = sum(1 for e in per_stage[k] if e.get("first", 0) == k)
        print("stage %d: %d scenarios (%d new at this stage)" % (k, len(per_stage[k]), new))


if __name__ == "__main__":
    main()
