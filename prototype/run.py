"""Runs the checker over DESIGN.md: every `aye` block must parse, type-check and pass its examples.

usage: python3 run.py [DESIGN.md]
"""
import sys, pathlib, re
import grammar as G, check as C

HERE = pathlib.Path(__file__).parent
# Names that the two loose statement fragments take from their surroundings.
FRAGMENT_ENV = """
fn outcomes(sku: Str, to: Currency)
fn forms(text: Str, mail: Str, prices: List<Int>, users: List<User>, by_id: Map<Int, User>, skus: List<Str>)
"""


def names(nodes):
    out = set()
    for n in nodes:
        d = n.kids[-1] if n.rule == "item" else n
        s = d.node("signature").node("op_sig") if d.rule == "fn_decl" else d.node("op_sig") if d.rule == "signature" else d
        if d.rule != "test_decl": out.add(next(t.t for t in s.toks() if t.k in ("UNAME", "LNAME", "CNAME")))
    return out


def declare_over(world, nodes, checker):
    """Declares nodes into world; they replace earlier declarations with the same name."""
    for table in (world.types, world.caps, world.fns, world.consts):
        for n in names(nodes): table.pop(n, None)
    checker.declare(nodes)


class Design:
    def __init__(self, path):
        self.text = pathlib.Path(path).read_text()
        self.g = G.Grammar(self.text)
        std = C.load_std(self.g, self.text, (HERE / "prelude.aye").read_text())
        self.std, self.std_diags = std.w, std.diags
        self.blocks = list(G.code_blocks(self.text))
        self.stubs = self.g.parse((HERE / "stubs.aye").read_text(), ("item", "signature")).kids

    def parse(self, src):
        if src.lstrip().startswith("module"): return "items", self.g.parse(src).nodes("item")
        try: return "items", self.g.parse(src, ("item", "signature")).kids
        except G.SyntaxErr as e:
            try: return "stmts", self.g.parse(src, "stmt").kids
            except G.SyntaxErr: raise e

    def world_for(self, section):
        """The standard library plus the module that a fragment belongs to."""
        w = self.std.copy()
        c = C.Checker(w)
        home = "Appendix A" if section == "Appendix A" else "2"
        src = next(s for _, sec, s in self.blocks if sec == home)
        nodes = self.parse(src)[1]
        have = names(nodes)
        c.declare(nodes + [n for n in self.stubs if not names([n]) & have])
        return w

    def check(self, src, section="2", env=None):
        kind, nodes = self.parse(src)
        w = self.world_for(section)
        c = C.Checker(w)
        if kind == "items":
            declare_over(w, nodes, c)
            c.check_items([n for n in nodes if n.rule == "item"])
            if "pub fn" in src and not src.lstrip().startswith("module"): c.check_public([n for n in nodes if n.rule == "item"])
            elif src.lstrip().startswith("module"): c.check_public(nodes)
        else:
            params = []
            if env:
                sig = next(n for n in self.g.parse(FRAGMENT_ENV, "signature").kids if names([n]) == {env})
                params = [(n, t) for n, t, _ in c.sig(sig, True, sig).params]
            c.check_stmts(nodes, params)
        return c, nodes


def main():
    d = Design(sys.argv[1] if len(sys.argv) > 1 else HERE.parent / "DESIGN.md")
    bad, checked, examples = 0, 0, 0
    for x in d.std_diags: print("standard library:", x); bad += 1
    for line, sec, src in d.blocks:
        if sec == "Appendix B": continue
        try: c, nodes = d.check(src, sec, {"5.2": "outcomes", "Appendix A": "forms"}.get(sec))
        except G.SyntaxErr as e: print(f"line {line} (section {sec}): {e}"); bad += 1; continue
        checked += 1
        for x in c.diags:
            print(f"DESIGN.md:{line + x.line - 1} (section {sec}): {x.code} {x.msg}"); bad += 1
        try: from interp import run_examples
        except ImportError: continue
        n, wrong = run_examples(c, nodes)
        examples += n
        for x in wrong: print(f"DESIGN.md:{line + x.line - 1} (section {sec}): {x.code} {x.msg}"); bad += 1
    print(f"{checked} blocks checked, {examples} examples run, {bad} problems")
    return bad


if __name__ == "__main__": sys.exit(1 if main() else 0)
