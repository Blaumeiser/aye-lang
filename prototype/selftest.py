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
    sys.exit(1 if rejects(d) + mutants(d) + lookups() else 0)
