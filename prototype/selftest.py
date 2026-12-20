"""Tests of the checker itself: wrong programs must be rejected, and so must damaged versions of the samples."""
import re, sys, pathlib
import grammar as G
from run import Design, HERE


def rejects(d):
    bad = total = 0
    text = (HERE / "reject.aye").read_text()
    for code, src in re.findall(r"^// (ok|syntax|[EN]\d+)\n(.*?)(?=^// |\Z)", text, re.S | re.M):
        total += 1
        try: got = [x.code for x in d.check(src)[0].diags]
        except G.SyntaxErr as e: got = ["syntax", str(e)]
        if (code == "ok" and got) or (code != "ok" and code not in got):
            bad += 1; print(f"expected {code}, got {got or 'nothing'}:\n{src}")
    print(f"{total} hand-written programs, {bad} wrong verdicts")
    return bad


# (what is damaged, pattern to find, replacement)
MUTATIONS = [
    ("a `?` removed", r"\)\?", ")"),
    ("an error removed from a signature", r"(?<=! )\w+Error \| ", ""),
    ("an error removed from a signature", r" \| \w+Error(?=[^()]*(?:uses|\{))", ""),
    ("a capability removed from a signature", r"(?<=uses )\w+, ", ""),
    ("a capability removed from a signature", r"(?<=\w), (?:Net|State|Db)(?= \{)", ""),
    ("a `uses` clause removed", r" uses [A-Z]\w+(?:, \w+)*(?= \{)", ""),
    ("a capability added to a signature", r"(?<=uses )(?=\w+(?:, \w+)* \{)", "Fs, "),
    ("a match arm removed", r"\n +[A-Z_]\w*(?:\.\w+)?(?:\([^)]*\))?(?: as \w+)? => [^\n{]*,(?=\n)", ""),
    ("an integer replaced by a string", r"(?<=[ (])\d+(?=[\n,) ])", '"x"'),
    ("a named argument removed", r", (?!status)\w+: (?:\d+|\"\w*\")(?=\))", ""),
    ("a variable misspelt", r"(?<=[ (])(?:item|price_cents|rate|total|body|res)(?=[.,) ])", "wrong_name"),
]


def mutants(d):
    made, survived = 0, []
    for line, sec, src in d.blocks:
        if sec == "Appendix B": continue
        env = {"5.2": "outcomes", "Appendix A": "forms"}.get(sec)
        for what, pat, new in MUTATIONS:
            for m in re.finditer(pat, src):
                bad = src[:m.start()] + new + src[m.end():]
                before = src[src.rfind("\n", 0, m.start()) + 1:m.start()]
                if "//" in before or "sql" in before or before.lstrip().startswith("test"): continue
                if what.endswith("misspelt") and before.endswith("let ") or new == "Fs, " and "Fs" in src: continue   # still valid
                made += 1
                try: diags = d.check(bad, sec, env)[0].diags
                except G.SyntaxErr: continue
                if not diags: survived.append((line + src.count("\n", 0, m.start()), sec, what, (before + m.group()).strip()))
    for s in survived: print("survived: DESIGN.md:%d (section %s) %s: %s" % s)
    print(f"{made} damaged samples, {made - len(survived)} rejected")
    return len(survived)


# Programs of several modules (section 8.1): the sample in modules/ must pass, and each change below must give its code.
# (file, old text, new text, expected code, what it shows)
MODULE_CASES = [
    ("orders.aye", "let total = items.price_of(item, kind: kind)", "let total = money.percent(items.price_of(item, kind: kind), of: 100)", "E0204", "private function of another module"),
    ("orders.aye", "${cash.VAT_PERCENT}", "${cash.SECRET}", "E0204", "private constant of another module"),
    ("orders.aye", "${item.label()}", "${item.code()}", "E0204", "private method of another module"),
    ("orders.aye", "pub fn explain(e: cash.PayError) -> Str {", "pub fn explain(e: items.Box) -> Str { return \"\"\n}\n\nfn old(e: cash.PayError) -> Str {", "E0204", "private type of another module"),
    ("items.aye", "pub fn label(self: Item) -> Str", "pub fn boxed(b: Box) -> Int { b.size }\n\npub fn label(self: Item) -> Str", "E0206", "pub function shows a private type"),
    ("orders.aye", "use shop.items\n", "use shop.items\nuse shop.nothing\n", "E0205", "unknown module"),
    ("money.aye", "pub const VAT_PERCENT", "fn back() -> Int { items.price_of(items.Item(sku: \"x\", price: 1), kind: items.Kind.Plain) }\n\npub const VAT_PERCENT", "E0902", "import cycle"),
    ("orders.aye", "let total = items.price_of(item, kind: kind)", "let total = items.price_of(\"mug\", kind: kind)", "E0302", "wrong type across modules"),
    ("orders.aye", "-> Str ! cash.PayError uses cash.Bank {", "-> Str ! cash.PayError {", "E0610", "pub function lacks the capability of another module"),
    ("orders.aye", "items.price_of(item", "items.cost_of(item", "E0201", "no such function in the module"),
    ("orders.aye", "cash.PayError.Declined =>", "cash.PayError.Refused =>", "E0202", "no such variant across modules"),
    ("orders.aye", "    cash.PayError.Declined => \"declined\",\n", "", "E0304", "match across modules not exhaustive"),
    ("orders.aye", "use shop.items\n", "", "N12", "missing use is added"),
    ("orders.aye", "use shop.money as cash\n", "use shop.money as cash\nuse shop.items as goods\n", "N12", "unused use is removed"),
]
MODULE_EXTRA = {"money.aye": "\nconst SECRET: Int = 7\n", "items.aye": "\nfn code(self: Item) -> Str { self.sku }\n\nrecord Box { size: Int }\n"}


def modules():
    """Checks the sample program of several modules and the damaged copies of it. Returns the number of wrong verdicts."""
    import pathlib
    import aye
    from interp import Unsupported, run_examples
    lib, home = aye.Library(), HERE / "modules"
    base = {p.name: p.read_text() for p in sorted(home.glob("*.aye"))}

    def verdict(srcs):
        files = [(pathlib.Path(n), s, srcs.get(n[:-4] + ".test.aye")) for n, s in srcs.items() if not n.endswith(".test.aye")]
        c, per = aye.load_program(lib, files)
        codes = {d.code for nodes, more, d1, d2 in per.values() for d in d1 + d2}
        if not codes - {"N12", "N13"}:
            for nodes, more, _, _ in per.values():
                codes |= {d.code for d in run_examples(c, nodes)[1]}
                codes |= {"X0002" for _, r, _ in aye.run_tests(c, more) if r != "passed"}
        return codes

    wrong = 0
    got = verdict(base)
    if got: print(f"modules: the sample gives {sorted(got)}"); wrong += 1
    for f, old, new, code, what in MODULE_CASES:
        srcs = {n: s + MODULE_EXTRA.get(n, "") for n, s in base.items()}
        srcs[f] = srcs[f].replace(old, new, 1)
        got = verdict(srcs)
        if code not in got: print(f"modules: {what}: wanted {code}, got {sorted(got)}"); wrong += 1
    print(f"{len(MODULE_CASES) + 1} programs of several modules, {wrong} wrong verdicts")
    return wrong


def lookups():
    """`aye find` and `aye show` give what agents in the comparison searched for. Returns the number of misses."""
    import contextlib, io
    import aye
    def run(*a):
        out = io.StringIO()
        with contextlib.redirect_stdout(out): aye.main(list(a))
        return out.getvalue().splitlines()
    wanted = [(("find", "min"), "Int: min("), (("find", "loop"), "break leaves the loop"), (("find", "while"), "while n > 0"),
              (("show", "retry"), "when: ((E) -> Bool)? = .."), (("show", "timing"), "may call task.retry")]
    missed = [(a, w) for a, w in wanted if w not in (run(*a) or [""])[0]]
    for a, w in missed: print(f"lookup: aye {' '.join(a)} does not give {w!r} first")
    print(f"{len(wanted)} lookups, {len(wanted) - len(missed)} right")
    return len(missed)


if __name__ == "__main__":
    d = Design(sys.argv[1] if len(sys.argv) > 1 else HERE.parent / "DESIGN.md")
    sys.exit(1 if rejects(d) + mutants(d) + modules() + lookups() else 0)
