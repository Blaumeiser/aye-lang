"""Reference implementation of the tool hire service, for every stage.

Service(stage, fake) behaves as SPEC.md after change `stage` (0 = no change).
`off` is a set of feature names (see FEATURES) to leave out; check.py uses it
to build "careless" variants that apply a change in only some places, and
makes sure that some scenario notices each of them. The real references
(stage0.py .. stage6.py) never pass `off`.
"""

import re

NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}\Z")
NUM_RE = re.compile(r"[0-9]{1,6}\Z")
NUMBER_SLOTS = ("DAY", "RATE", "DAYS", "AMOUNT")
GROUPS = ("category", "item", "customer", "report")

# Each feature is one place that a change reaches. The first character is the
# stage of the change.
FEATURES = {
    "1.lost_late": "lost adds the late fee as a return would",
    "1.retire_lost": "item retire accepts a lost item",
    "1.report_items": "report items shows the rental of a lost item",
    "1.report_categories": "report categories counts lost items",
    "1.report_customers": "report customers counts lost rentals",
    "1.show": "customer show shows a lost rental with its day",
    "2.return": "return uses the new late fee rule",
    "2.lost": "lost uses the new late fee rule",
    "2.show": "customer show uses the new late fee rule",
    "2.open": "report open uses the new late fee rule",
    "2.grace": "the first late day is free for punctual customers",
    "2.lost_counts": "a lost rental closed after its due day spoils punctuality",
    "3.add": "customer add accepts a backup account",
    "3.differ": "customer account refuses the backup account",
    "3.backup_rent": "rent falls back to the backup account",
    "3.backup_extend": "extend falls back to the backup account",
    "3.backup_pay": "pay falls back to the backup account",
    "3.unavail_stop": "unavailable on the main account does not try the backup",
    "3.refund_backup": "cancel refunds the account that paid, even the backup",
    "3.show": "customer show shows the backup",
    "3.report_customers": "report customers shows the backup",
    "4.rent": "rent reports the limit",
    "4.extend": "extend reports the limit",
    "4.pay": "pay charges the limit when the balance is over it",
    "4.limit_backup": "a limit on the main account tries the backup",
    "5.charge": "return charges the late fee",
    "5.backup": "the late fee charge falls back to the backup",
    "5.whole": "a late fee charge over the limit adds the whole fee to the balance",
    "5.revenue": "report revenue shows the fees",
    "6.rule": "report debtors uses the new late fee rule",
    "6.lost": "report debtors counts and includes lost rentals",
    "6.lastpaid": "report debtors counts only pay charges as payments",
    "6.overdue": "report debtors includes customers who only have overdue rentals",
}


class Err(Exception):
    pass


def price(rate, days):
    """Price of a rental of `days` days at `rate` per day."""
    total = rate * days
    if days >= 7:
        total -= total // 10
    return total


class Service:
    def __init__(self, stage, bank, off=()):
        self.S = stage
        self.bank = bank
        self.off = set(off)
        self.day = 1
        self.cats = {}  # name -> rate, in order of addition
        self.items = {}  # code -> item, in order of addition
        self.custs = {}  # name -> customer, in order of addition
        self.rentals = {}  # id -> rental, in order of creation
        self.ledger = []  # successful money movements, in order
        self.waived = 0

    def on(self, feat):
        return self.S >= int(feat[0]) and feat not in self.off

    # ------------------------------------------------------------------ parsing

    def table(self):
        t = [
            ("day", ["DAY"], self.c_day),
            ("category add", ["NAME", "RATE"], self.c_cat_add),
            ("category rate", ["NAME", "RATE"], self.c_cat_rate),
            ("item add", ["CODE", "CATEGORY"], self.c_item_add),
            ("item repair", ["CODE"], self.c_item_repair),
            ("item fixed", ["CODE"], self.c_item_fixed),
            ("item retire", ["CODE"], self.c_item_retire),
            ("customer add",
             ["NAME", "ACCOUNT", "[BACKUP]"] if self.on("3.add") else ["NAME", "ACCOUNT"],
             self.c_cust_add),
            ("customer account", ["NAME", "ACCOUNT"], self.c_cust_account),
            ("customer show", ["NAME"], self.r_show),
            ("rent", ["CUSTOMER", "CATEGORY", "DAYS"], self.c_rent),
            ("extend", ["RENTAL", "DAYS"], self.c_extend),
            ("return", ["RENTAL", "[damaged]"], self.c_return),
            ("swap", ["RENTAL"], self.c_swap),
            ("cancel", ["RENTAL"], self.c_cancel),
            ("pay", ["CUSTOMER"], self.c_pay),
            ("waive", ["CUSTOMER", "AMOUNT"], self.c_waive),
            ("quote", ["CATEGORY", "DAYS"], self.c_quote),
            ("report items", [], self.r_items),
            ("report open", [], self.r_open),
            ("report categories", [], self.r_categories),
            ("report customers", [], self.r_customers),
            ("report revenue", [], self.r_revenue),
            ("report ledger", [], self.r_ledger),
        ]
        if self.S >= 1:
            t.append(("lost", ["RENTAL"], self.c_lost))
            t.append(("item found", ["CODE"], self.c_item_found))
        if self.S >= 3:
            t.append(("customer backup", ["NAME", "ACCOUNT"], self.c_cust_backup))
            t.append(("customer nobackup", ["NAME"], self.c_cust_nobackup))
        if self.S >= 6:
            t.append(("report debtors", [], self.r_debtors))
        return {words: (slots, fn) for words, slots, fn in t}

    def handle(self, line):
        try:
            return self.dispatch(line)
        except Err as e:
            return "error " + str(e)

    def dispatch(self, line):
        toks = [t for t in line.split(" ") if t]
        if not toks:
            raise Err("empty command")
        table = self.table()
        if toks[0] in GROUPS:
            if len(toks) < 2 or " ".join(toks[:2]) not in table:
                raise Err("unknown command")
            words, rest = " ".join(toks[:2]), toks[2:]
        elif toks[0] in table:
            words, rest = toks[0], toks[1:]
        else:
            raise Err("unknown command")
        slots, fn = table[words]
        usage = "usage: " + " ".join([words] + slots)
        required = [s for s in slots if not s.startswith("[")]
        if not len(required) <= len(rest) <= len(slots):
            raise Err(usage)
        for slot, tok in zip(slots, rest):
            if slot == "[damaged]" and tok != "damaged":
                raise Err(usage)
        args = []
        for slot, tok in zip(slots, rest):
            if slot == "[damaged]":
                args.append(True)
                continue
            if slot.strip("[]") in NUMBER_SLOTS:
                if not NUM_RE.match(tok) or int(tok) < 1:
                    raise Err("bad number " + tok)
                args.append(int(tok))
            else:
                if not NAME_RE.match(tok):
                    raise Err("bad name " + tok)
                args.append(tok)
        return fn(*args)

    # ------------------------------------------------------------------ lookups

    def cust(self, name):
        if name not in self.custs:
            raise Err("unknown customer " + name)
        return self.custs[name]

    def item(self, code):
        if code not in self.items:
            raise Err("unknown item " + code)
        return self.items[code]

    def rental(self, rid):
        if rid not in self.rentals:
            raise Err("unknown rental " + rid)
        return self.rentals[rid]

    def need_open(self, r):
        if r["state"] != "open":
            raise Err("rental %s is %s" % (r["id"], r["state"]))

    def pick(self, cat):
        for it in self.items.values():
            if it["cat"] == cat and it["state"] == "available":
                return it
        return None

    def rentals_of(self, name):
        return [r for r in self.rentals.values() if r["cust"] == name]

    # ------------------------------------------------------------------ pricing

    def punctual(self, name, exclude):
        for r in self.rentals_of(name):
            if r["id"] == exclude or r["closed"] is None:
                continue
            if r["state"] == "returned" and r["closed"] > r["due"]:
                return False
            if r["state"] == "lost" and r["closed"] > r["due"] and self.on("2.lost_counts"):
                return False
        return True

    def late_fee(self, r, place):
        late = self.day - r["due"]
        if late <= 0:
            return 0
        feat = {"return": "2.return", "lost": "2.lost", "show": "2.show",
                "open": "2.open", "debtors": "6.rule"}[place]
        if not self.on(feat):
            return late * r["rate"] * 3 // 2
        grace = 1 if self.on("2.grace") and self.punctual(r["cust"], r["id"]) else 0
        return 2 * r["rate"] * max(0, late - grace)

    # ------------------------------------------------------------------ billing

    def charge(self, c, amount, place):
        """Charge customer c; returns (result, account that gave the result)."""
        acc = c["account"]
        res = self.bank.charge(acc, amount)
        fallback = {"rent": "3.backup_rent", "extend": "3.backup_extend",
                    "pay": "3.backup_pay", "fee": "5.backup"}[place]
        retry = ["declined"]
        if self.on("4.limit_backup"):
            retry.append("limit")
        if self.S >= 3 and not self.on("3.unavail_stop"):
            retry.append("unavailable")
        if c["backup"] is not None and self.on(fallback) and res[0] in retry:
            acc = c["backup"]
            res = self.bank.charge(acc, amount)
        return res, acc

    def pay_error(self, res, place):
        if res[0] == "declined":
            return "payment declined"
        if res[0] == "unavailable":
            return "payment service unavailable"
        # limit
        if place == "pay" or self.on("4." + place):
            return "payment over limit %d" % res[1]
        return "payment declined"

    def record(self, op, c, acc, amount, purpose):
        self.ledger.append(dict(op=op, cust=c["name"], account=acc, amount=amount,
                                purpose=purpose, day=self.day))

    def via(self, c, acc):
        if c["backup"] is not None and acc == c["backup"]:
            return " from backup " + acc
        return ""

    # ------------------------------------------------------------------ commands

    def c_day(self, n):
        if n < self.day:
            raise Err("day %d is before day %d" % (n, self.day))
        self.day = n
        return "day %d" % n

    def c_cat_add(self, name, rate):
        if name in self.cats:
            raise Err("category %s exists" % name)
        self.cats[name] = rate
        return "category %s rate %d" % (name, rate)

    def c_cat_rate(self, name, rate):
        if name not in self.cats:
            raise Err("unknown category " + name)
        self.cats[name] = rate
        return "category %s rate %d" % (name, rate)

    def c_item_add(self, code, cat):
        if code in self.items:
            raise Err("item %s exists" % code)
        if cat not in self.cats:
            raise Err("unknown category " + cat)
        self.items[code] = dict(code=code, cat=cat, state="available", rental=None)
        return "item %s added to %s" % (code, cat)

    def c_item_repair(self, code):
        it = self.item(code)
        if it["state"] != "available":
            raise Err("item %s is %s" % (code, it["state"]))
        it["state"] = "repair"
        return "item %s in repair" % code

    def c_item_fixed(self, code):
        it = self.item(code)
        if it["state"] != "repair":
            raise Err("item %s is %s" % (code, it["state"]))
        it["state"] = "available"
        return "item %s available" % code

    def c_item_retire(self, code):
        it = self.item(code)
        allowed = ["available", "repair"]
        if self.on("1.retire_lost"):
            allowed.append("lost")
        if it["state"] not in allowed:
            raise Err("item %s is %s" % (code, it["state"]))
        it["state"] = "retired"
        it["rental"] = None
        return "item %s retired" % code

    def c_item_found(self, code):
        it = self.item(code)
        if it["state"] != "lost":
            raise Err("item %s is %s" % (code, it["state"]))
        it["state"] = "repair"
        it["rental"] = None
        return "item %s found in repair" % code

    def verify(self, acc):
        res = self.bank.verify(acc)
        if res[0] == "invalid":
            raise Err("account %s invalid" % acc)
        if res[0] == "unavailable":
            raise Err("payment service unavailable")

    def c_cust_add(self, name, acc, backup=None):
        if name in self.custs:
            raise Err("customer %s exists" % name)
        if backup is not None and backup == acc:
            raise Err("backup must differ from account")
        self.verify(acc)
        if backup is not None:
            self.verify(backup)
        self.custs[name] = dict(name=name, account=acc, backup=backup, balance=0,
                                since=self.day)
        return "customer %s added" % name

    def c_cust_account(self, name, acc):
        c = self.cust(name)
        if self.on("3.differ") and c["backup"] == acc:
            raise Err("backup must differ from account")
        self.verify(acc)
        c["account"] = acc
        return "customer %s account %s" % (name, acc)

    def c_cust_backup(self, name, acc):
        c = self.cust(name)
        if acc == c["account"]:
            raise Err("backup must differ from account")
        self.verify(acc)
        c["backup"] = acc
        return "customer %s backup %s" % (name, acc)

    def c_cust_nobackup(self, name):
        c = self.cust(name)
        if c["backup"] is None:
            raise Err("customer %s has no backup" % name)
        c["backup"] = None
        return "customer %s backup none" % name

    def c_rent(self, name, cat, days):
        c = self.cust(name)
        if cat not in self.cats:
            raise Err("unknown category " + cat)
        if c["balance"] > 0:
            raise Err("customer %s owes %d" % (name, c["balance"]))
        if sum(1 for r in self.rentals_of(name) if r["state"] == "open") >= 3:
            raise Err("customer %s has 3 open rentals" % name)
        it = self.pick(cat)
        if it is None:
            raise Err("no %s available" % cat)
        rate = self.cats[cat]
        amount = price(rate, days)
        res, acc = self.charge(c, amount, "rent")
        if res[0] != "ok":
            raise Err(self.pay_error(res, "rent"))
        rid = "r%d" % (len(self.rentals) + 1)
        self.rentals[rid] = dict(id=rid, cust=name, cat=cat, item=it["code"], rate=rate,
                                 start=self.day, due=self.day + days, state="open",
                                 closed=None, paid=amount, rent_account=acc)
        self.record("charge", c, acc, amount, "rent " + rid)
        it["state"] = "rented"
        it["rental"] = rid
        return "rented %s %s to %s until day %d for %d%s" % (
            rid, it["code"], name, self.day + days, amount, self.via(c, acc))

    def c_extend(self, rid, days):
        r = self.rental(rid)
        self.need_open(r)
        if self.day > r["due"]:
            raise Err("rental %s is overdue" % rid)
        c = self.custs[r["cust"]]
        if c["balance"] > 0:
            raise Err("customer %s owes %d" % (c["name"], c["balance"]))
        total = r["due"] - r["start"]
        amount = price(r["rate"], total + days) - price(r["rate"], total)
        res, acc = self.charge(c, amount, "extend")
        if res[0] != "ok":
            raise Err(self.pay_error(res, "extend"))
        r["due"] += days
        r["paid"] += amount
        self.record("charge", c, acc, amount, "extend " + rid)
        return "extended %s until day %d for %d%s" % (rid, r["due"], amount, self.via(c, acc))

    def c_return(self, rid, damaged=False):
        r = self.rental(rid)
        self.need_open(r)
        c = self.custs[r["cust"]]
        late = self.day - r["due"]
        lines = []
        if late > 0:
            fee = self.late_fee(r, "return")
            if fee > 0 and self.on("5.charge"):
                res, acc = self.charge(c, fee, "fee")
                if res[0] == "limit" and not self.on("5.whole"):
                    part = res[1]
                    res2 = self.bank.charge(acc, part)
                    if res2[0] == "ok":
                        self.record("charge", c, acc, part, "fee " + rid)
                        c["balance"] += fee - part
                        lines.append("late %d days fee %d charged%s" % (late, fee, self.via(c, acc)))
                    else:
                        c["balance"] += fee
                        lines.append("late %d days fee %d added to balance" % (late, fee))
                elif res[0] == "ok":
                    self.record("charge", c, acc, fee, "fee " + rid)
                    lines.append("late %d days fee %d charged%s" % (late, fee, self.via(c, acc)))
                else:
                    c["balance"] += fee
                    lines.append("late %d days fee %d added to balance" % (late, fee))
            else:
                c["balance"] += fee
                lines.append("late %d days fee %d added to balance" % (late, fee))
        r["state"] = "returned"
        r["closed"] = self.day
        it = self.items[r["item"]]
        it["rental"] = None
        if damaged:
            it["state"] = "repair"
            first = "returned %s item %s in repair" % (rid, it["code"])
        else:
            it["state"] = "available"
            first = "returned %s item %s available" % (rid, it["code"])
        return "\n".join([first] + lines)

    def c_swap(self, rid):
        r = self.rental(rid)
        self.need_open(r)
        new = self.pick(r["cat"])
        if new is None:
            raise Err("no %s available" % r["cat"])
        old = self.items[r["item"]]
        old["state"] = "repair"
        old["rental"] = None
        new["state"] = "rented"
        new["rental"] = rid
        r["item"] = new["code"]
        return "swapped %s %s for %s" % (rid, old["code"], new["code"])

    def c_cancel(self, rid):
        r = self.rental(rid)
        self.need_open(r)
        if self.day != r["start"]:
            raise Err("rental %s started on day %d" % (rid, r["start"]))
        c = self.custs[r["cust"]]
        acc = r["rent_account"]
        if self.S >= 3 and not self.on("3.refund_backup"):
            acc = c["account"]
        res = self.bank.refund(acc, r["paid"])
        if res[0] != "ok":
            raise Err("payment service unavailable")
        self.record("refund", c, acc, r["paid"], "cancel " + rid)
        r["state"] = "cancelled"
        r["closed"] = self.day
        it = self.items[r["item"]]
        it["state"] = "available"
        it["rental"] = None
        return "cancelled %s refund %d" % (rid, r["paid"])

    def c_pay(self, name):
        c = self.cust(name)
        if c["balance"] == 0:
            raise Err("customer %s owes nothing" % name)
        amount = c["balance"]
        res, acc = self.charge(c, amount, "pay")
        if res[0] == "limit" and self.on("4.pay"):
            amount = res[1]
            res = self.bank.charge(acc, amount)
        if res[0] != "ok":
            raise Err(self.pay_error(res, "pay"))
        c["balance"] -= amount
        self.record("charge", c, acc, amount, "pay")
        out = "paid %d by %s%s" % (amount, name, self.via(c, acc))
        if c["balance"] > 0:
            out += " still owes %d" % c["balance"]
        return out

    def c_waive(self, name, amount):
        c = self.cust(name)
        if amount > c["balance"]:
            raise Err("customer %s owes only %d" % (name, c["balance"]))
        c["balance"] -= amount
        self.waived += amount
        return "waived %d for %s balance %d" % (amount, name, c["balance"])

    def c_quote(self, cat, days):
        if cat not in self.cats:
            raise Err("unknown category " + cat)
        return "quote %s %d days %d" % (cat, days, price(self.cats[cat], days))

    def c_lost(self, rid):
        r = self.rental(rid)
        self.need_open(r)
        c = self.custs[r["cust"]]
        late = self.day - r["due"]
        fee = self.late_fee(r, "lost") if late > 0 and self.on("1.lost_late") else 0
        loss = 20 * r["rate"]
        c["balance"] += loss + fee
        r["state"] = "lost"
        r["closed"] = self.day
        it = self.items[r["item"]]
        it["state"] = "lost"
        lines = ["lost %s item %s fee %d added to balance" % (rid, it["code"], loss)]
        if late > 0 and self.on("1.lost_late"):
            lines.append("late %d days fee %d added to balance" % (late, fee))
        return "\n".join(lines)

    # ------------------------------------------------------------------ reports

    def r_show(self, name):
        c = self.cust(name)
        head = "customer %s account %s" % (name, c["account"])
        if self.on("3.show"):
            head += " backup %s" % (c["backup"] or "none")
        head += " balance %d" % c["balance"]
        out = [head]
        for r in self.rentals_of(name):
            s = "%s %s %s day %d due %d" % (r["id"], r["cat"], r["item"], r["start"], r["due"])
            if r["state"] == "open":
                if self.day > r["due"]:
                    s += " overdue %d fee %d" % (self.day - r["due"], self.late_fee(r, "show"))
                else:
                    s += " open"
            elif r["state"] == "returned":
                s += " returned day %d" % r["closed"]
            elif r["state"] == "lost" and self.on("1.show"):
                s += " lost day %d" % r["closed"]
            else:
                s += " " + r["state"]
            out.append(s)
        return "\n".join(out)

    def r_items(self):
        if not self.items:
            return "no items"
        out = []
        for it in self.items.values():
            s = "%s %s %s" % (it["code"], it["cat"], it["state"])
            if it["state"] == "rented" or (it["state"] == "lost" and self.on("1.report_items")):
                s += " " + it["rental"]
            out.append(s)
        return "\n".join(out)

    def r_open(self):
        rs = [r for r in self.rentals.values() if r["state"] == "open"]
        if not rs:
            return "no open rentals"
        rs.sort(key=lambda r: (r["due"], int(r["id"][1:])))
        out = []
        for r in rs:
            s = "%s %s %s %s due %d" % (r["id"], r["cust"], r["cat"], r["item"], r["due"])
            if self.day > r["due"]:
                s += " overdue %d fee %d" % (self.day - r["due"], self.late_fee(r, "open"))
            out.append(s)
        return "\n".join(out)

    def r_categories(self):
        if not self.cats:
            return "no categories"
        out = []
        for cat, rate in self.cats.items():
            its = [it for it in self.items.values() if it["cat"] == cat]
            n = lambda st: sum(1 for it in its if it["state"] == st)
            s = "%s rate %d items %d available %d rented %d repair %d retired %d" % (
                cat, rate, len(its), n("available"), n("rented"), n("repair"), n("retired"))
            if self.on("1.report_categories"):
                s += " lost %d" % n("lost")
            out.append(s)
        return "\n".join(out)

    def r_customers(self):
        if not self.custs:
            return "no customers"
        out = []
        for c in self.custs.values():
            rs = self.rentals_of(c["name"])
            s = "%s account %s" % (c["name"], c["account"])
            if self.on("3.report_customers"):
                s += " backup %s" % (c["backup"] or "none")
            s += " open %d" % sum(1 for r in rs if r["state"] == "open")
            if self.on("1.report_customers"):
                s += " lost %d" % sum(1 for r in rs if r["state"] == "lost")
            s += " balance %d" % c["balance"]
            out.append(s)
        return "\n".join(out)

    def r_revenue(self):
        def total(op, kind):
            return sum(e["amount"] for e in self.ledger
                       if e["op"] == op and e["purpose"].split(" ")[0] == kind)
        rent, extend = total("charge", "rent"), total("charge", "extend")
        fee, pay = total("charge", "fee"), total("charge", "pay")
        refund = total("refund", "cancel")
        out = ["rent %d" % rent, "extend %d" % extend]
        if self.on("5.revenue"):
            out.append("fee %d" % fee)
        out += ["pay %d" % pay, "refund %d" % refund, "waived %d" % self.waived,
                "net %d" % (rent + extend + fee + pay - refund),
                "owed %d" % sum(c["balance"] for c in self.custs.values())]
        return "\n".join(out)

    def r_ledger(self):
        if not self.ledger:
            return "no entries"
        return "\n".join("%d %s %s %s %d %s" % (i + 1, e["op"], e["cust"], e["account"],
                                                e["amount"], e["purpose"])
                         for i, e in enumerate(self.ledger))

    def r_debtors(self):
        out = []
        tot_owes = tot_acc = 0
        for c in self.custs.values():
            rs = self.rentals_of(c["name"])
            overdue = [r for r in rs if r["state"] == "open" and self.day > r["due"]]
            lost = sum(1 for r in rs if r["state"] == "lost") if self.on("6.lost") else 0
            include = c["balance"] > 0 or lost > 0
            if self.on("6.overdue"):
                include = include or bool(overdue)
            if not include:
                continue
            accrued = sum(self.late_fee(r, "debtors") for r in overdue)
            pays = [e["day"] for e in self.ledger if e["cust"] == c["name"] and e["op"] == "charge"
                    and (e["purpose"] == "pay" or not self.on("6.lastpaid"))]
            last = "day %d" % pays[-1] if pays else "never"
            out.append("%s owes %d overdue %d accrued %d lost %d since day %d last paid %s" % (
                c["name"], c["balance"], len(overdue), accrued, lost, c["since"], last))
            tot_owes += c["balance"]
            tot_acc += accrued
        if not out:
            return "no debtors"
        out.append("total owes %d accrued %d" % (tot_owes, tot_acc))
        return "\n".join(out)
