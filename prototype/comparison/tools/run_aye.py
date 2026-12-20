"""Runs scenarios against an Aye program: module shop.office with Payments, new_shop and execute."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
import grammar as G
from aye import Library, load
from interp import Cap, Ctx, Err, Fault, Interp, Rec, Unsupported


class Fake:
    def __init__(self): self.log, self.n, self.tries, self.accounts = [], 0, {}, {}

    def charge(self, args, ctx):
        acc, cents = args
        k = self.tries[acc] = self.tries.get(acc, 0) + 1
        if acc.startswith("bad"): r = "declined"
        elif acc == "down" or acc.startswith("flaky") and k % 2: r = "unavailable"
        else: self.n += 1; r = f"r{self.n}"; self.accounts[r] = acc
        self.log.append(f"charge {acc} {cents} -> {r}")
        return r if r[0] == "r" else Err(Rec("ChargeError." + r.capitalize(), {}))

    def refund(self, args, ctx):
        ref, cents = args
        bad = self.accounts.get(ref, "").startswith("stuck")
        self.log.append(f"refund {ref} {cents} -> {'unavailable' if bad else 'ok'}")
        return Err(Rec("RefundError.Unavailable", {})) if bad else None


def run(path, scenarios):
    lib = Library()
    try: c, _, _, diags, _ = load(lib, open(path).read())
    except G.SyntaxErr as e: return None, [f"does not parse: {e}"]
    real = [repr(d) for d in diags if d.code[0] != "N"]
    if real: return None, ["does not check:"] + real
    out = []
    for s in scenarios:
        fake, bad = Fake(), None
        caps = {"Payments": Cap("Payments", {"charge": fake.charge, "refund": fake.refund})}
        try:
            shop = Interp(c).run("new_shop")
            for i, st in enumerate(s["steps"]):
                before = len(fake.log)
                r = Interp(c).run("execute", [shop, st["in"]], caps)
                shop, got, calls = r.f["shop"], r.f["reply"], fake.log[before:]
                if got != st["out"] or calls != st["calls"]: bad = (i, st, got, calls); break
        except Fault as e: bad = (i, st, f"FAULT: {e}", fake.log[before:])
        except Unsupported as e: bad = (i, st, f"NOT RUN, the prototype lacks {e}", [])
        out.append((s["name"], bad))
    return out, []
