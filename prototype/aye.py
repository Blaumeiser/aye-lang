"""A stand-in for the `aye` command, for trials with agents. It implements a small part of section 10.

usage: aye check [file.aye ..]     errors, automatic rewrites and examples
       aye test [file.aye ..]      also runs the `test` blocks that need no database
       aye show <name>             a library function, type, capability or module
       aye find "<words>"          searches the library
"""
import json, os, pathlib, sys, time, traceback
import check as C, grammar as G
from interp import Env, Ctx, Fault, Interp, Leave, Return, Unsupported, run_examples
from run import HERE, names

NAMES = {"E0201": "unknown-name", "E0202": "unknown-member", "E0203": "duplicate-name", "E0206": "private-in-public", "E0301": "missing-field",
         "E0302": "type-mismatch", "E0303": "cannot-infer", "E0304": "not-exhaustive", "E0305": "unused-value", "E0306": "missing-constraint",
         "E0307": "integer-division", "E0308": "wrong-argument", "E0309": "swapped-arguments", "E0312": "unreachable-arm", "E0401": "not-a-var",
         "E0402": "captures-var", "E0403": "not-storable", "E0405": "refined-update", "E0501": "unhandled-error", "E0502": "error-widened",
         "E0503": "not-fallible", "E0504": "not-an-error-type", "E0601": "effect-not-allowed", "E0602": "with-order", "E0610": "effect-widened",
         "E0701": "refinement-broken", "E0702": "impure-contract", "E0801": "crosses-branch", "E0904": "grant-missing", "X0001": "example-failed",
         "X0002": "test-failed"}


EXPLAIN = {
    "distinct": "type UserId = distinct Int   a type of its own; UserId.from(7) builds a value, id.value() gives the Int back",
    "regex": 're"^[a-z]+$"   a regular expression; used as text.matches(re"..") and text.find_all(re"..")',
    "timing": "Timing   results that depend on time; every capability except State includes it, so a function that uses Db or Payments may call task.retry and task.sleep; write Timing only when no such capability is listed",
    "state": "State   use of cells and channels; needs no grant",
    "duration": "100ms, 2s, 5m, 1h, 1d   a length of time",
    "sql": 'sql"select * from t where id = ${id}"   a query; ${..} becomes a parameter',
    "row": "Row   a record of plain fields, or one plain value, that a database row can be read into",
    "fails": "assert f() fails E.Variant(x)   what follows `fails` is a pattern: x binds a new name",
    "loop": "for x in items { .. }   while n > 0 { .. }   loops; break leaves the loop, continue goes to the next round",
}
for _w in ("while", "for", "break", "continue"): EXPLAIN[_w] = EXPLAIN["loop"]


def rank(rows, words):
    """Search hits, best first: a name that is the word, then a name that contains it as a word, then any text that does.
    Text that has the word only inside a longer word, as "min" in "Timing", is not a hit."""
    import re
    scored = []
    for i, (n, t) in enumerate(rows):
        parts = re.split(r"[.:]", n.lower())
        score = 0
        for w in words:
            if parts[-1] == w: score += 3
            elif w in parts or any(w in p.split("_") for p in parts): score += 2
            elif re.search(rf"(?<![a-z0-9_]){re.escape(w)}(?![a-z0-9_])", t.lower()): score += 1
        if score: scored.append((-score, i, t))
    return [t for _, _, t in sorted(scored)]


class Library:
    def __init__(self):
        self.text = (HERE.parent / "DESIGN.md").read_text()
        self.g = G.Grammar(self.text)
        self.world = C.load_std(self.g, self.text, (HERE / "prelude.aye").read_text()).w

    def entries(self):
        for m, fs in self.world.mods.items():
            for f, s in fs.items(): yield f"{m}.{f}", f"{m}.{C.describe(s)}"
        for (h, f), s in self.world.methods.items(): yield f"{h}.{f}", f"{h}: {C.describe(s)}"
        for c, i in self.world.caps.items():
            for f, s in i["ops"].items(): yield f"{c}.{f}", f"{c}.{C.describe(s)}"
        for t, i in self.world.types.items():
            if i["kind"] == "record": yield t, f"record {t} {{ {', '.join(f'{n}: {C.show(x)}' for n, x, _ in i['fields'])} }}"
            if i["kind"] == "enum":
                vs = (v + (f"({', '.join(f'{n}: {C.show(x)}' for n, x, _ in fs)})" if fs else "") for v, fs in i["variants"].items())
                yield t, f"enum {t} {{ {', '.join(vs)} }}"


def load(lib, main, test=None):
    """Checks one module, with its test file if there is one. Returns the checker, its nodes and the diagnostics."""
    w = lib.world.copy()
    c = C.Checker(w)
    nodes = lib.g.parse(main).nodes("item")
    clash = names(nodes) & (set(w.types) | set(w.caps))
    for n in clash: c.err("E0203", 1, f"{n} is a standard name")
    c.declare(nodes)
    if not [d for d in c.diags if d.code == "E0201"]: c.maintain(nodes)
    c.check_items(nodes); c.check_public(nodes)
    diags, c.diags, more = c.diags, [], []
    if test is not None:
        more = lib.g.parse(test).nodes("item")
        c.declare(more); c.maintain(more); c.check_items(more)
    return c, nodes, more, diags, c.diags


def run_tests(c, nodes):
    out = []
    for n in nodes:
        d = n.kids[-1]
        if d.rule != "test_decl": continue
        title, it = d.toks("STRING")[0].t, Interp(c)
        try:
            caps, ctx = {}, Ctx({}, frozenset())
            if d.node("cap_bindings"):
                b = d.node("cap_bindings")
                caps = {k.text(): it.ev(e, Env(), ctx) for k, e in zip(b.nodes("cap_name"), b.nodes("expr"))}
            try: it.block(d.node("block"), Env(), Ctx(caps, frozenset()))
            except Return: pass
            out.append((title, "passed", ""))
        except Fault as e: out.append((title, "failed", str(e)))
        except Leave as e: out.append((title, "failed", f"ended with the error {e.value!r}"))
        except Unsupported as e: out.append((title, "not run", f"this prototype cannot run {e}"))
    return out


def report(path, src, diags):
    lines, errors, seen = src.split("\n"), 0, set()
    for d in sorted(diags, key=lambda d: d.line):
        if d.code[0] == "N" or (d.code, d.line, d.msg) in seen: continue
        seen.add((d.code, d.line, d.msg)); errors += 1
        print(f"{errors} {d.code} {NAMES.get(d.code, '')}  {path}:{d.line}\n  {lines[d.line - 1].strip() if 0 < d.line <= len(lines) else ''}\n  {d.msg}")
    auto = sorted({(d.line, d.code, d.msg) for d in diags if d.code[0] == "N"})
    if auto: print("accepted and rewritten automatically, nothing to do:")
    for l, code, msg in auto: print(f"  {path}:{l} {code} {msg}")
    return errors


def check_files(paths, with_tests):
    lib, result = Library(), []
    for p in paths:
        if p.name.endswith(".test.aye"): continue
        src = p.read_text()
        tp = p.with_name(p.name[:-4] + ".test.aye")
        test = tp.read_text() if tp.exists() else None
        entry = {"file": p.name, "source": src, "test": test, "codes": [], "crash": None}
        result.append(entry)
        try: c, nodes, more, d1, d2 = load(lib, src, test)
        except G.SyntaxErr as e:
            where = p
            try: lib.g.parse(src); where = tp
            except G.SyntaxErr: pass
            line = int(str(e).split("line ")[1].split(":")[0])
            print(f"1 E0101 syntax  {where}:{line}\n  {where.read_text().split(chr(10))[line - 1].strip()}\n  {e}")
            entry["codes"].append(["E0101", line, str(e)]); continue
        except Exception:
            entry["crash"] = traceback.format_exc()
            print(f"{p}: the checker itself failed. This is not your fault; note it and carry on."); continue
        entry["codes"] = [[d.code, d.line, d.msg] for d in d1 + d2]
        bad = report(p, src, d1) + (report(tp, test, d2) if test is not None else 0)
        if bad: continue
        try: ran, wrong = run_examples(c, nodes)
        except Unsupported as e: print(f"{p}: examples not run, this prototype lacks {e}"); ran, wrong = 0, []
        entry["codes"] += [[d.code, d.line, d.msg] for d in wrong]
        report(p, src, wrong)
        if not wrong: print(f"{p}: ok, {ran} examples passed")
        if with_tests:
            for title, r, why in run_tests(c, more):
                print(f"  test {title}: {r}" + (f" ({why})" if why else ""))
                if r == "failed": entry["codes"].append(["X0002", 0, f"{title}: {why}"])
    return result


def main(argv):
    if not argv or argv[0] not in ("check", "test", "show", "find"): print(__doc__); return 2
    cmd, rest, log = argv[0], argv[1:], {"time": time.time(), "command": argv}
    if cmd in ("check", "test"):
        paths = [pathlib.Path(p) for p in rest] or sorted(pathlib.Path(".").glob("*.aye"))
        paths = [p.with_name(p.name[:-9] + ".aye") if p.name.endswith(".test.aye") else p for p in paths]
        log["files"] = check_files(list(dict.fromkeys(paths)), cmd == "test")
    else:
        words = " ".join(rest).lower().replace("std.", "").split()
        rows = [(n, t) for n, t in Library().entries()]
        hit = [t for n, t in rows if words and (n.lower() == words[0] or n.lower().startswith(words[0] + ".") or n.lower().endswith("." + words[0]))] if cmd == "show" else \
            rank(rows, words)
        hit = [EXPLAIN[w] for w in words if w in EXPLAIN] + hit
        print("\n".join(hit) or f"nothing found for {' '.join(rest)!r}")
        log["hits"] = len(hit)
    if os.environ.get("AYE_LOG"):
        with open(os.environ["AYE_LOG"], "a") as f: f.write(json.dumps(log) + "\n")
    return 1 if any(c[0][0] != "N" for e in log.get("files", []) for c in e["codes"]) else 0


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
