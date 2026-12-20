"""Grades solutions with tests the agents never saw.

usage: python3 grade.py <folder with the six files>
`users.aye` is only type-checked, because the prototype has no database.
"""
import pathlib, sys
HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import grammar as G
from aye import Library, load, run_tests
from interp import Interp, NONE, Unsupported, Err, Fault

PAGES = {f"https://prices.example/{k}": v for k, v in {"a": "100", "b": "250", "c": "free", "d": "7"}.items()}
PRICES = [((), 0, ()), (("a", "b"), 350, ()), (("a", "c", "x", "d", "y", "b"), 357, ("c", "x", "y")), (("x",), 0, ("x",)), (("a", "a"), 200, ())]


def prices(c):
    out = []
    for skus, total, missing in PRICES:
        it = Interp(c); it.pages = PAGES
        net = it.fake_net()
        try: r = it.run("total", [skus], {"Net": net})
        except (Fault, Unsupported) as e: out.append((f"{skus}", "failed" if isinstance(e, Fault) else "not run", str(e))); continue
        ok = not isinstance(r, Err) and r.f["sum"] == total and r.f["missing"] == missing
        out.append((f"prices of {list(skus)}", "passed" if ok else "failed", "" if ok else repr(getattr(r, "f", r))))
    return out


def grade(lib, folder, name):
    """Returns (verdict, details)."""
    p = pathlib.Path(folder) / f"{name}.aye"
    hidden = HERE / "hidden" / f"{name}.test.aye"
    if not p.exists(): return "missing", []
    try: c, _, more, d1, d2 = load(lib, p.read_text(), hidden.read_text() if hidden.exists() else None)
    except G.SyntaxErr as e: return "does not parse", [str(e)]
    real = [d for d in d1 if d.code[0] != "N"]
    if real: return "does not check", list(map(repr, real))
    iface = [d for d in d2 if d.code[0] != "N"]
    if iface: return "wrong interface", list(map(repr, iface))
    res = run_tests(c, more) if hidden.exists() else prices(c) if name == "prices" else []
    bad = [r for r in res if r[1] != "passed"]
    if bad: return f"{len(res) - len(bad)} of {len(res)} tests", [f"{t}: {r} {w}" for t, r, w in bad]
    return (f"all {len(res)} tests" if res else "checks, no tests"), []


if __name__ == "__main__":
    lib = Library()
    for n in ("money", "ledger", "notify", "users", "prices", "cart"):
        v, more = grade(lib, sys.argv[1], n)
        print(f"{n:8} {v}"); [print("   ", m) for m in more]
