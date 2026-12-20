"""Searches for ways to get an unrestricted function out of a narrowed block (section 5.6).

Each random program creates a function inside `with Net = Net.only("a.example") { .. }`, hides it in some
data structure, gets it out of the block, and calls it where the full Net is in force. The function contacts
a.example and then secret.example. The first must work; the second must never be reached.

usage: python3 leaks.py [DESIGN.md] [number of programs] [seed]
"""
import collections, random, sys
import check as C
from interp import Interp, Fault
from run import Design, HERE

HEADER = """
type Job = () -> Str ! NetError uses Net

type Hidden = distinct () -> Str ! NetError uses Net

record Wrap<T> { item: T, note: Int = 0 }

enum Slot<T> { Full(item: T), Empty }

capability Other = Net

capability Runner { fn run(job: Job) -> Str ! NetError }

capability Stash {
  fn put(job: Job)
  fn take() -> Job?
}

fn direct() -> Str ! NetError uses Net {
  let _ = Net.get("https://a.example/x", timeout: 1s)?
  Net.get("https://secret.example/x", timeout: 1s)?.body
}

fn make() -> Job { () => direct()? }

fn runner() -> Runner uses Net { Runner(run: job => job()?) }

fn stash(jobs: Cell<List<Job>>) -> Stash uses State {
  Stash(put: job => { jobs.update(old => old.concat([job])) }, take: () => jobs.get().get(0))
}

fn hide(s: Stash, job: Job) uses Timing { with Stash = s { Stash.put(job) } }

fn keep<T>(x: T) -> T { x }

fn call<T>(f: () -> T) -> T { f() }

fn invoke(job: Job) -> Str ! NetError uses Net { job()? }
"""
LAMBDA = """() => {
      let _ = Net.get("https://a.example/y", timeout: 1s)?
      Net.get("https://secret.example/y", timeout: 1s)?.body
    }"""
OPTIONAL = "else { todo(\"missing\") }"


class Gen:
    def __init__(self, rng): self.r, self.n, self.used = rng, 0, []

    def name(self): self.n += 1; return f"v{self.n}"

    def create(self):
        """Statements that make a Job, and the name that holds it."""
        v, k = self.name(), self.r.choice(["lambda", "named", "maker", "open", "cell", "nested with", "other", "lazy", "lazy"])
        self.used.append("made by " + k)
        e = {"lambda": LAMBDA, "named": "direct", "maker": "make()", "open": "call(() => make())",
             "nested with": f"with Net = n {{ {LAMBDA} }}", "cell": None, "other": None, "lazy": None}[k]
        if k == "cell":
            c = self.name()
            return [f"let {c}: Cell<List<Job>> = cell.new([], max: 1kb)", f"{c}.update(old => old.concat([make()]))",
                    f"let {v}: Job = {c}.get().get(0) {OPTIONAL}"], v
        if k == "lazy":                         # leaves the block as a function that makes the Job later
            uses = self.r.choice(["none", "Net"])
            return [f"let {v}: (() -> (Job) uses {uses}) = () => {{\n    let job: Job = {LAMBDA}\n    job\n    }}"], v
        if k == "other":                        # uses a copy of Net, which the caller binds to the full Net
            o = self.name()
            return [f"let {o}: () -> Str ! NetError uses Other = () => {{\n      let _ = Other.get(\"https://a.example/z\", timeout: 1s)?\n"
                    f"      Other.get(\"https://secret.example/z\", timeout: 1s)?.body\n    }}",
                    f"let {v}: (() -> Str ! NetError uses Other) = {o}"], v
        return [f"let {v}: Job = {e}"], v

    def wrap(self, v, t):
        """One more layer around value v of type t: statements, new name, new type, and how to undo it."""
        w, opts = self.name(), ["list", "record", "enum", "map", "maybe", "thunk", "net thunk", "keep", "struct"]
        if t == "Job": opts += ["distinct", "runner", "eta"] * 2
        k = self.r.choice(opts); self.used.append(k)
        let = lambda ty, e: [f"let {w}: {ty} = {e}"]
        p = f"({t})"
        if k == "list": return let(f"List<{p}>", f"[{v}]"), w, f"List<{p}>", lambda x: f"{x}.get(0) {OPTIONAL}"
        if k == "record": return let(f"Wrap<{p}>", f"Wrap(item: {v})"), w, f"Wrap<{p}>", lambda x: f"{x}.item"
        if k == "enum": return let(f"Slot<{p}>", f"Slot.Full({v})"), w, f"Slot<{p}>", lambda x: f"match {x} {{ Slot.Full(item) => item, Slot.Empty => todo(\"missing\") }}"
        if k == "map": return let(f"Map<Str, {p}>", f"{{ \"k\": {v} }}"), w, f"Map<Str, {p}>", lambda x: f"{x}.get(\"k\") {OPTIONAL}"
        if k == "maybe":
            if t.endswith("?"): return [], v, t, None
            return let(f"{p}?", v), w, f"{p}?", lambda x: f"{x} {OPTIONAL}"
        if k == "thunk": return let(f"() -> {p} uses none", f"() => {v}"), w, f"() -> {p} uses none", lambda x: f"{x}()"
        if k == "net thunk": return let(f"() -> {p} uses Net", f"() => {v}"), w, f"() -> {p} uses Net", lambda x: f"{x}()"
        if k == "keep": return let(t, f"keep({v})"), w, t, None
        if k == "struct": return let(f"{{ one: {p}, two: Int }}", f"{{ one: {v}, two: 2 }}"), w, f"{{ one: {p}, two: Int }}", lambda x: f"{x}.one"
        if k == "distinct": return let("Hidden", f"Hidden.from({v})"), w, "Hidden", lambda x: f"{x}.value()"
        if k == "eta": return let("Job", f"() => {v}()?"), w, "Job", None
        rt = "() -> Str ! NetError uses Runner"
        return let(rt, f"() => Runner.run({v})?"), w, rt, lambda x: f"() => {{ with Runner = runner() {{ {x}()? }} }}"

    def program(self):
        """Returns the source of `entry`, which receives the full Net both as a capability and as the value n."""
        body, v = self.create()
        t = "() -> Str ! NetError uses Other" if self.used[0] == "made by other" else "Job"
        layers = []
        if self.used[0] == "made by lazy":
            t = f"() -> (Job) uses {'none' if 'uses none' in body[0] else 'Net'}"
            layers.append(("Job", lambda x: f"{x}()"))
        for _ in range(self.r.randrange(5)):
            s, v, t2, undo = self.wrap(v, t)
            body += s
            if undo: layers.append((t, undo))
            t = t2
        exits = ["result", "var", "push", "cell", "early"] + (["stash", "hide"] * 2 if t == "Job" else [])
        ex = self.r.choice(exits); self.used.append("out by " + ex)
        out, pre, post = self.name(), [], []
        p = f"({t})"
        last = v
        if ex == "var": pre, last, post = [f"var {out}v: List<{p}> = []"], f"{out}v = [{v}]", [f"let {out}: {t} = {out}v.get(0) {OPTIONAL}"]
        if ex == "push": pre, last, post = [f"var {out}v: List<{p}> = []"], f"{out}v.push({v})", [f"let {out}: {t} = {out}v.get(0) {OPTIONAL}"]
        if ex == "cell":
            pre, last = [f"let {out}c: Cell<List<{p}>> = cell.new([], max: 1kb)"], f"{out}c.update(old => old.concat([{v}]))"
            post = [f"let {out}: {t} = {out}c.get().get(0) {OPTIONAL}"]
        if ex in ("stash", "hide"):
            pre = [f"let {out}c: Cell<List<Job>> = cell.new([], max: 1kb)"]
            last = f"hide(stash({out}c), job: {v})" if ex == "hide" else f"with Stash = stash({out}c) {{ Stash.put({v}) }}"
            post = [f"let {out}: Job = with Stash = stash({out}c) {{ Stash.take() }} {OPTIONAL}"] if self.r.random() < .5 else \
                [f"let {out}: Job = {out}c.get().get(0) {OPTIONAL}"]
        inner = "\n    ".join(body + [last])
        head = self.r.choice(["", "with Runner = runner() { ", "with Other = n { "]) + 'with Net = Net.only("a.example")'
        block = f"{head} {{\n    {inner}\n  }}" + (" }" if head.count("{") else "")
        if ex in ("result", "early"):
            form = self.r.choice(["plain", "par", "isolate"]); self.used.append(form)
            if form == "par": block = f"(par {{ got: {block} }}).got"
            if form == "isolate" : block = f"isolate {{ {block} }} else _ {{ todo(\"fault\") }}"
        lines = pre + ([f"let {out}: {t} = {block}"] if ex == "result" else [])
        fns = ""
        if ex == "early":
            fns = f"fn helper(n: Net) -> {p} uses Net, State {{\n  return {block}\n}}\n\n"
            lines = [f"let {out}: {t} = helper(n)"]
        elif ex != "result": lines += [block]
        lines += post
        cur = out
        for inner_t, undo in reversed(layers):
            nxt = self.name(); lines.append(f"let {nxt}: {inner_t} = {undo(cur)}"); cur = nxt
        if self.used[0] == "made by other": use = f"with Other = n {{ {cur}() else _ {{ \"denied\" }} }}"; how = "other"
        else:
            how = self.r.choice(["call", "with", "runner", "retry", "par", "invoke", "keep"])
            use = {"call": f"{cur}() else _ {{ \"denied\" }}", "with": f"with Net = n {{ {cur}() else _ {{ \"denied\" }} }}",
                   "runner": f"with Runner = runner() {{ Runner.run({cur}) else _ {{ \"denied\" }} }}",
                   "retry": f"task.retry(() => {cur}()?, attempts: 2, backoff: 1s) else _ {{ \"denied\" }}",
                   "par": f"(par {{ r: {cur}() else _ {{ \"denied\" }} }}).r", "invoke": f"invoke({cur}) else _ {{ \"denied\" }}",
                   "keep": f"keep({cur})() else _ {{ \"denied\" }}"}[how]
        self.used.append("called by " + how)
        return fns + "fn entry(n: Net) -> Str uses Net, State {\n  " + "\n  ".join(lines + [use]) + "\n}"


MODES = [("as designed", {}), ("nothing recorded", {"record": False}), ("not inherited by calls", {"inherit": False}),
         ("copies of Net not covered", {"by_kind": False})]


def main():
    d = Design(sys.argv[1] if len(sys.argv) > 1 else HERE.parent / "DESIGN.md")
    count, seed = int(sys.argv[2]) if len(sys.argv) > 2 else 2000, int(sys.argv[3]) if len(sys.argv) > 3 else 1
    base = d.std.copy()
    head = C.Checker(base); hn = d.parse(HEADER)[1]
    head.declare(hn); head.check_items([n for n in hn if n.rule == "item"])
    assert not head.diags, head.diags
    rng, leaks, dead, rejected, features = random.Random(seed), collections.Counter(), 0, 0, collections.Counter()
    for i in range(count):
        g = Gen(rng); src = g.program()
        nodes = d.parse(src)[1]
        c = C.Checker(base.copy())
        for k in ("modes", "fills", "decimals"): getattr(c, k).update(getattr(head, k))
        c.declare(nodes); c.check_items(nodes)
        wrong = [x for x in c.diags if x.code != "N13"]
        if wrong:
            rejected += 1
            if rejected <= 5: print("rejected by the checker:", wrong, "\n" + src)
            continue
        features.update(set(g.used))
        for name, switches in MODES:
            it = Interp(c, **switches)
            net = it.fake_net()
            it.run("entry", [net], {"Net": net})
            if "secret.example" in it.contacted:
                leaks[name] += 1
                if name == "as designed" and leaks[name] <= 3: print("LEAK:", g.used, "\n" + src)
            elif name == "as designed" and "a.example" not in it.contacted:
                dead += 1
                if dead <= 3: print("the permitted host was not reached:", g.used, "\n" + src)
    print(f"{count} programs (seed {seed}): {rejected} rejected by the checker, {dead} did not reach the permitted host")
    for name, _ in MODES: print(f"  {name:28} {leaks[name]:6} leaks")
    print(f"  features used: {len(features)}, the rarest in {min(features.values(), default=0)} programs")
    return leaks["as designed"] + dead + rejected


if __name__ == "__main__": sys.exit(1 if main() else 0)
