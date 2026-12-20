"""Reference implementation of the tool hire service, for every stage.

Service(stage, fake) behaves as SPEC.md after change `stage` (0 = SPEC.md as it
is, 1..4 = after changes/1.md .. changes/4.md). `off` is a set of feature names
(see FEATURES) to leave out or to get wrong in a plausible way; check.py uses it
to build careless variants that apply a change in only some places, or read it
differently, and makes sure that some scenario notices each of them. The real
references (stage0.py .. stage4.py) never pass `off`.

This is one program on purpose (it is a reference for replies and calls, not an
example of the module rules of SPEC.md section 3).
"""

import re

NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}\Z")
NUM_RE = re.compile(r"[0-9]{1,6}\Z")
NUMBER_SLOTS = ("DAY", "RATE", "DAYS", "AMOUNT")
GROUPS = ("category", "item", "customer", "report")
LAST = 4

# Each feature is one place a change reaches, or one point of its reading.
# The first character is the stage of the change.
FEATURES = {
    "1.rent": "rent charges a regular the regular price",
    "1.extend": "extend charges a regular the regular extension price",
    "1.quote": "quote with a customer gives a regular the regular price",
    "1.ext_formula": "a regular's extension is the difference of two regular prices",
    "1.extend_now": "regular status for extend is decided at the extend, not at the rent",
    "1.ontime_only": "late returns do not count toward regular",
    "1.due_day": "a return on the due day is on time",
    "1.damaged": "damaged returns on time count toward regular",
    "1.after_week": "the regular discount is taken from the price after the weekly discount",
    "1.quote_order": "quote checks the category before the customer",
    "2.rent": "rent refuses a closed customer",
    "2.rent_order": "rent checks closed right after the customer exists",
    "2.account": "customer account refuses a closed customer",
    "2.account_order": "customer account refuses a closed customer before verifying",
    "2.open": "customer close refuses a customer with open rentals",
    "2.owes": "customer close refuses a customer who owes",
    "2.close_order": "customer close checks open rentals before the balance",
    "2.show": "customer show marks a closed customer",
    "2.report_customers": "report customers marks a closed customer",
    "2.reopen_verify": "customer reopen verifies the account",
    "3.rent": "rent prefers the item of the customer's last rental of the category",
    "3.any_state": "the last rental counts whatever its state (cancelled too)",
    "3.most_recent_only": "only the most recent rental's item is tried",
    "3.swapped": "after a swap, the rental's current item is the one preferred",
    "3.own": "only the customer's own rentals count",
    "3.swap_plain": "swap still takes the first available item",
    "4.waive": "waive refuses a customer with an overdue rental",
    "4.order": "the overdue check comes before the balance check",
    "4.due_day": "a rental on its due day is not overdue for waive",
    "4.lowest": "the error names the lowest-numbered overdue rental",
    "4.own": "only the customer's own rentals count",
}


class Err(Exception):
    pass


def price(rate, days):
    """Price of a rental of `days` days at `rate` per day (SPEC.md section 6)."""
    total = rate * days
    if days >= 7:
        total -= total // 10
    return total


class Service:
    def __init__(self, stage, bank, off=()):
        self.S = stage
        self.bank = bank
        self.off = set(off)
        assert all(f in FEATURES for f in self.off)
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
            ("customer add", ["NAME", "ACCOUNT"], self.c_cust_add),
            ("customer account", ["NAME", "ACCOUNT"], self.c_cust_account),
            ("customer show", ["NAME"], self.r_show),
            ("rent", ["CUSTOMER", "CATEGORY", "DAYS"], self.c_rent),
            ("extend", ["RENTAL", "DAYS"], self.c_extend),
            ("return", ["RENTAL", "[damaged]"], self.c_return),
            ("swap", ["RENTAL"], self.c_swap),
            ("cancel", ["RENTAL"], self.c_cancel),
            ("pay", ["CUSTOMER"], self.c_pay),
            ("waive", ["CUSTOMER", "AMOUNT"], self.c_waive),
            ("quote", ["CATEGORY", "DAYS", "[CUSTOMER]"] if self.S >= 1
             else ["CATEGORY", "DAYS"], self.c_quote),
            ("report items", [], self.r_items),
            ("report open", [], self.r_open),
            ("report categories", [], self.r_categories),
            ("report customers", [], self.r_customers),
            ("report revenue", [], self.r_revenue),
            ("report ledger", [], self.r_ledger),
        ]
        if self.S >= 2:
            t.append(("customer close", ["NAME"], self.c_cust_close))
            t.append(("customer reopen", ["NAME"], self.c_cust_reopen))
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

    def first_available(self, cat):
        for it in self.items.values():
            if it["cat"] == cat and it["state"] == "available":
                return it
        return None

    def rentals_of(self, name):
        return [r for r in self.rentals.values() if r["cust"] == name]

    def overdue(self, r):
        return r["state"] == "open" and self.day > r["due"]

    def num(self, r):
        return int(r["id"][1:])

    # ------------------------------------------------------------------ change 1

    def is_regular(self, name):
        if self.S < 1:
            return False
        n = 0
        for r in self.rentals_of(name):
            if r["state"] != "returned":
                continue
            if r["damaged"] and not self.on("1.damaged"):
                continue
            if self.on("1.ontime_only"):
                limit = r["due"] if self.on("1.due_day") else r["due"] - 1
                if r["closed"] > limit:
                    continue
            n += 1
        return n >= 3

    def cprice(self, rate, days, regular, feat):
        p = price(rate, days)
        if regular and self.on(feat):
            if self.on("1.after_week"):
                p -= p // 20
            else:
                p -= rate * days // 20
        return p

    # ------------------------------------------------------------------ change 3

    def pick_for(self, name, cat):
        """The item rent hands out to customer `name` from category `cat`."""
        if self.on("3.rent"):
            pool = [r for r in self.rentals.values() if r["cat"] == cat
                    and (r["cust"] == name or not self.on("3.own"))
                    and (r["state"] == "returned" or self.on("3.any_state"))]
            pool.sort(key=self.num, reverse=True)
            if self.on("3.most_recent_only"):
                pool = pool[:1]
            for r in pool:
                code = r["item"] if self.on("3.swapped") else r["orig"]
                if self.items[code]["state"] == "available":
                    return self.items[code]
        return self.first_available(cat)

    # ------------------------------------------------------------------ billing

    def charge(self, c, amount):
        acc = c["account"]
        res = self.bank.charge(acc, amount)
        if res == "declined":
            raise Err("payment declined")
        if res == "unavailable":
            raise Err("payment service unavailable")
        return acc

    def record(self, op, c, acc, amount, purpose):
        self.ledger.append(dict(op=op, cust=c["name"], account=acc, amount=amount,
                                purpose=purpose))

    def verify(self, acc):
        res = self.bank.verify(acc)
        if res == "invalid":
            raise Err("account %s invalid" % acc)
        if res == "unavailable":
            raise Err("payment service unavailable")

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
        if it["state"] not in ("available", "repair"):
            raise Err("item %s is %s" % (code, it["state"]))
        it["state"] = "retired"
        return "item %s retired" % code

    def c_cust_add(self, name, acc):
        if name in self.custs:
            raise Err("customer %s exists" % name)
        self.verify(acc)
        self.custs[name] = dict(name=name, account=acc, balance=0, since=self.day,
                                closed=False)
        return "customer %s added" % name

    def c_cust_account(self, name, acc):
        c = self.cust(name)
        if c["closed"] and self.on("2.account") and self.on("2.account_order"):
            raise Err("customer %s is closed" % name)
        self.verify(acc)
        if c["closed"] and self.on("2.account"):
            raise Err("customer %s is closed" % name)
        c["account"] = acc
        return "customer %s account %s" % (name, acc)

    def c_cust_close(self, name):
        c = self.cust(name)
        if c["closed"]:
            raise Err("customer %s is closed" % name)
        n_open = sum(1 for r in self.rentals_of(name) if r["state"] == "open")
        checks = [
            (self.on("2.open") and n_open > 0,
             "customer %s has %d open rentals" % (name, n_open)),
            (self.on("2.owes") and c["balance"] > 0,
             "customer %s owes %d" % (name, c["balance"])),
        ]
        if not self.on("2.close_order"):
            checks.reverse()
        for bad, msg in checks:
            if bad:
                raise Err(msg)
        c["closed"] = True
        return "customer %s closed" % name

    def c_cust_reopen(self, name):
        c = self.cust(name)
        if not c["closed"]:
            raise Err("customer %s is not closed" % name)
        if self.on("2.reopen_verify"):
            self.verify(c["account"])
        c["closed"] = False
        return "customer %s reopened" % name

    def c_rent(self, name, cat, days):
        c = self.cust(name)
        closed = c["closed"] and self.on("2.rent")
        if closed and self.on("2.rent_order"):
            raise Err("customer %s is closed" % name)
        if cat not in self.cats:
            raise Err("unknown category " + cat)
        if closed:
            raise Err("customer %s is closed" % name)
        if c["balance"] > 0:
            raise Err("customer %s owes %d" % (name, c["balance"]))
        if sum(1 for r in self.rentals_of(name) if r["state"] == "open") >= 3:
            raise Err("customer %s has 3 open rentals" % name)
        it = self.pick_for(name, cat)
        if it is None:
            raise Err("no %s available" % cat)
        rate = self.cats[cat]
        regular = self.is_regular(name)
        amount = self.cprice(rate, days, regular, "1.rent")
        acc = self.charge(c, amount)
        rid = "r%d" % (len(self.rentals) + 1)
        self.rentals[rid] = dict(id=rid, cust=name, cat=cat, item=it["code"], orig=it["code"],
                                 rate=rate, start=self.day, due=self.day + days,
                                 state="open", closed=None, damaged=False, paid=amount,
                                 rent_account=acc, regular_at_rent=regular)
        self.record("charge", c, acc, amount, "rent " + rid)
        it["state"] = "rented"
        it["rental"] = rid
        return "rented %s %s to %s until day %d for %d" % (
            rid, it["code"], name, self.day + days, amount)

    def c_extend(self, rid, days):
        r = self.rental(rid)
        self.need_open(r)
        if self.day > r["due"]:
            raise Err("rental %s is overdue" % rid)
        c = self.custs[r["cust"]]
        if c["balance"] > 0:
            raise Err("customer %s owes %d" % (c["name"], c["balance"]))
        if self.on("1.extend_now"):
            regular = self.is_regular(c["name"])
        else:
            regular = r["regular_at_rent"]
        total = r["due"] - r["start"]
        amount = (self.cprice(r["rate"], total + days, regular, "1.extend")
                  - self.cprice(r["rate"], total, regular, "1.extend"))
        if regular and self.on("1.extend") and not self.on("1.ext_formula"):
            # careless variant: 5 % off the ordinary extension price
            plain = price(r["rate"], total + days) - price(r["rate"], total)
            amount = plain - plain // 20
        acc = self.charge(c, amount)
        r["due"] += days
        r["paid"] += amount
        self.record("charge", c, acc, amount, "extend " + rid)
        return "extended %s until day %d for %d" % (rid, r["due"], amount)

    def c_return(self, rid, damaged=False):
        r = self.rental(rid)
        self.need_open(r)
        c = self.custs[r["cust"]]
        late = self.day - r["due"]
        lines = []
        if late > 0:
            fee = late * r["rate"] * 3 // 2
            c["balance"] += fee
            lines.append("late %d days fee %d added to balance" % (late, fee))
        r["state"] = "returned"
        r["closed"] = self.day
        r["damaged"] = damaged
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
        new = None
        if not self.on("3.swap_plain") and self.S >= 3:
            # careless variant: swap also prefers the item of the customer's most
            # recent other rental of the category
            others = [x for x in self.rentals_of(r["cust"])
                      if x["cat"] == r["cat"] and x["id"] != rid]
            if others:
                last = max(others, key=self.num)
                if self.items[last["item"]]["state"] == "available":
                    new = self.items[last["item"]]
        if new is None:
            new = self.first_available(r["cat"])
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
        if self.bank.refund(acc, r["paid"]) != "ok":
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
        acc = self.charge(c, amount)
        c["balance"] = 0
        self.record("charge", c, acc, amount, "pay")
        return "paid %d by %s" % (amount, name)

    def c_waive(self, name, amount):
        c = self.cust(name)
        checks = []
        if self.on("4.waive"):
            rs = [r for r in self.rentals.values()
                  if (r["cust"] == name or not self.on("4.own")) and r["state"] == "open"
                  and (self.day > r["due"] or (self.day == r["due"] and not self.on("4.due_day")))]
            if rs:
                pick = (min if self.on("4.lowest") else max)(rs, key=self.num)
                checks.append("customer %s has overdue rental %s" % (name, pick["id"]))
        if amount > c["balance"]:
            msg = "customer %s owes only %d" % (name, c["balance"])
            if self.on("4.order") or self.S < 4:
                checks.append(msg)
            else:
                checks.insert(0, msg)
        if checks:
            raise Err(checks[0])
        c["balance"] -= amount
        self.waived += amount
        return "waived %d for %s balance %d" % (amount, name, c["balance"])

    def c_quote(self, cat, days, name=None):
        if self.on("1.quote_order"):
            if cat not in self.cats:
                raise Err("unknown category " + cat)
        if name is not None:
            self.cust(name)
        if cat not in self.cats:
            raise Err("unknown category " + cat)
        if name is None:
            return "quote %s %d days %d" % (cat, days, price(self.cats[cat], days))
        p = self.cprice(self.cats[cat], days, self.is_regular(name), "1.quote")
        return "quote %s %d days %d for %s" % (cat, days, p, name)

    # ------------------------------------------------------------------ reports

    def r_show(self, name):
        c = self.cust(name)
        head = "customer %s account %s balance %d" % (name, c["account"], c["balance"])
        if c["closed"] and self.on("2.show"):
            head += " closed"
        out = [head]
        for r in self.rentals_of(name):
            s = "%s %s %s day %d due %d" % (r["id"], r["cat"], r["item"], r["start"], r["due"])
            if r["state"] == "open":
                if self.overdue(r):
                    late = self.day - r["due"]
                    s += " overdue %d fee %d" % (late, late * r["rate"] * 3 // 2)
                else:
                    s += " open"
            elif r["state"] == "returned":
                s += " returned day %d" % r["closed"]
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
            if it["state"] == "rented":
                s += " " + it["rental"]
            out.append(s)
        return "\n".join(out)

    def r_open(self):
        rs = [r for r in self.rentals.values() if r["state"] == "open"]
        if not rs:
            return "no open rentals"
        rs.sort(key=lambda r: (r["due"], self.num(r)))
        out = []
        for r in rs:
            s = "%s %s %s %s due %d" % (r["id"], r["cust"], r["cat"], r["item"], r["due"])
            if self.overdue(r):
                late = self.day - r["due"]
                s += " overdue %d fee %d" % (late, late * r["rate"] * 3 // 2)
            out.append(s)
        return "\n".join(out)

    def r_categories(self):
        if not self.cats:
            return "no categories"
        out = []
        for cat, rate in self.cats.items():
            its = [it for it in self.items.values() if it["cat"] == cat]
            n = lambda st: sum(1 for it in its if it["state"] == st)
            out.append("%s rate %d items %d available %d rented %d repair %d retired %d" % (
                cat, rate, len(its), n("available"), n("rented"), n("repair"), n("retired")))
        return "\n".join(out)

    def r_customers(self):
        if not self.custs:
            return "no customers"
        out = []
        for c in self.custs.values():
            n_open = sum(1 for r in self.rentals_of(c["name"]) if r["state"] == "open")
            s = "%s account %s open %d balance %d" % (c["name"], c["account"], n_open,
                                                     c["balance"])
            if c["closed"] and self.on("2.report_customers"):
                s += " closed"
            out.append(s)
        return "\n".join(out)

    def r_revenue(self):
        def total(op, kind):
            return sum(e["amount"] for e in self.ledger
                       if e["op"] == op and e["purpose"].split(" ")[0] == kind)
        rent, extend = total("charge", "rent"), total("charge", "extend")
        pay, refund = total("charge", "pay"), total("refund", "cancel")
        return "\n".join([
            "rent %d" % rent, "extend %d" % extend, "pay %d" % pay, "refund %d" % refund,
            "waived %d" % self.waived, "net %d" % (rent + extend + pay - refund),
            "owed %d" % sum(c["balance"] for c in self.custs.values())])

    def r_ledger(self):
        if not self.ledger:
            return "no entries"
        return "\n".join("%d %s %s %s %d %s" % (i + 1, e["op"], e["cust"], e["account"],
                                                e["amount"], e["purpose"])
                         for i, e in enumerate(self.ledger))
