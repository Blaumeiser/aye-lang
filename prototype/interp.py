"""A small evaluator for checked Aye code. It covers pure code, capabilities, narrowing (section 5.6) and cells.

It exists to run the document's examples and to search for leaks of narrowed permissions. It has no
scheduler, database, real network, memory limits or replay, and `par` runs its branches one after another.
"""
import decimal
import re
from urllib.parse import urlparse

NONE = type("None_", (), {"__repr__": lambda s: "none"})()


class Fault(Exception):
    """A bug in the Aye program. Only `isolate` stops it."""


class Unsupported(Exception):
    """The evaluator lacks this feature, so nothing can be said about the program."""


class Leave(Exception):
    def __init__(self, value): self.value = value          # `?` or `fail` leaving a function


class Return(Exception):
    def __init__(self, value): self.value = value


class Break(Exception): pass
class Continue(Exception): pass


class Err:
    """The outcome of a fallible call that failed."""
    def __init__(self, value): self.value = value


class Rec:
    def __init__(self, name, fields): self.name, self.f = name, fields
    def __eq__(self, o): return isinstance(o, Rec) and (self.name, self.f) == (o.name, o.f)
    def __hash__(self): return hash((self.name, tuple(self.f.items())))
    def __repr__(self): return f"{self.name or ''}({', '.join(f'{k}: {v!r}' for k, v in self.f.items())})"


class Cell:
    def __init__(self, v): self.v = v


class Fn:
    """A function value. `limits` are the restrictions recorded when it was created, None for an open closure."""
    def __init__(self, params, body, env, caps, limits, capped):
        self.params, self.body, self.env, self.caps, self.limits, self.capped = params, body, env, caps, limits, capped


class Cap:
    """A capability value: a kind, its operations, and the restrictions on it."""
    def __init__(self, kind, ops, limits=frozenset()): self.kind, self.ops, self.limits = kind, ops, limits
    def narrowed(self, limits): return Cap(self.kind, self.ops, self.limits | {x for x in limits if x[0] == self.kind})


class Ctx:
    """What a running function holds: its capabilities, and the restrictions in force for its task."""
    def __init__(self, caps, limits): self.caps, self.limits = caps, limits


class Env:
    def __init__(self, up=None): self.up, self.d = up, {}

    def find(self, k):
        e = self
        while e:
            if k in e.d: return e
            e = e.up


def shown(v):
    """The `show` function of section 4.6."""
    if isinstance(v, bool): return str(v).lower()
    if isinstance(v, str): return '"' + v + '"'
    if isinstance(v, tuple): return "[" + ", ".join(map(shown, v)) + "]"
    if isinstance(v, dict): return "{" + ", ".join(f"{shown(k)}: {shown(x)}" for k, x in v.items()) + "}"
    if isinstance(v, Rec): return (v.name or "") + (f"({', '.join(f'{k}: {shown(x)}' for k, x in v.f.items())})" if v.f else "")
    return str(v)


def divide(a, b, how):
    if b == 0: raise Fault("division by zero")
    q = a // b
    if how == "floor": return q
    if how == "mod": return a - q * b
    t = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
    return t if how == "trunc" else a - t * b


def index_of(v, x): return next((i for i, e in enumerate(v) if e == x), NONE)


def recent(m, k, v, most):
    m = {a: b for a, b in m.items() if a != k}; m[k] = v
    return dict(list(m.items())[-most:])


RND = lambda how: lambda v: int(v.to_integral_value(how))
LIBRARY = {
    ("str", "byte_len"): lambda v: len(v.encode()), ("str", "chars"): tuple, ("str", "lines"): lambda v: tuple(v.splitlines()),
    ("str", "take"): lambda v, n: v[:max(n, 0)], ("str", "drop"): lambda v, n: v[max(n, 0):], ("str", "split"): lambda v, b: tuple(v.split(b)),
    ("str", "trim"): str.strip, ("str", "to_upper"): str.upper, ("str", "to_lower"): str.lower, ("str", "contains"): lambda v, p: p in v,
    ("str", "starts_with"): str.startswith, ("str", "ends_with"): str.endswith, ("str", "replace"): str.replace,
    ("str", "matches"): lambda v, p: re.search(p, v) is not None, ("str", "find_all"): lambda v, p: tuple(m.group() for m in re.finditer(p, v)),
    ("list", "get"): lambda v, i: v[i] if 0 <= i < len(v) else NONE, ("list", "first"): lambda v: v[0] if v else NONE,
    ("list", "last"): lambda v: v[-1] if v else NONE, ("list", "take"): lambda v, n: v[:max(n, 0)], ("list", "drop"): lambda v, n: v[max(n, 0):],
    ("list", "slice"): lambda v, a, b: v[max(a, 0):max(b, 0)], ("list", "contains"): lambda v, x: x in v, ("list", "index_of"): index_of,
    ("list", "sum"): sum, ("list", "sort"): lambda v: tuple(sorted(v)), ("list", "reverse"): lambda v: v[::-1],
    ("list", "unique"): lambda v: tuple(dict.fromkeys(v)), ("list", "chunk"): lambda v, n: tuple(v[i:i + n] for i in range(0, len(v), n)),
    ("list", "zip"): lambda v, o: tuple(Rec(None, {"a": a, "b": b}) for a, b in zip(v, o)), ("list", "join"): lambda v, b: b.join(v),
    ("list", "enumerate"): lambda v: tuple(Rec(None, {"index": i, "value": e}) for i, e in enumerate(v)), ("list", "concat"): lambda v, o: v + o,
    ("map", "get"): lambda v, k: v.get(k, NONE), ("map", "has"): lambda v, k: k in v, ("map", "keys"): tuple, ("map", "values"): lambda v: tuple(v.values()),
    ("map", "entries"): lambda v: tuple(Rec(None, {"key": k, "value": x}) for k, x in v.items()), ("map", "with_entry"): lambda v, k, x: {**v, k: x},
    ("map", "with_recent"): recent, ("map", "without"): lambda v, k: {a: b for a, b in v.items() if a != k}, ("map", "merge"): lambda v, o: {**v, **o},
    ("int", "div_floor"): lambda v, b: divide(v, b, "floor"), ("int", "div_trunc"): lambda v, b: divide(v, b, "trunc"),
    ("int", "mod_floor"): lambda v, b: divide(v, b, "mod"), ("int", "rem"): lambda v, b: divide(v, b, "rem"), ("int", "abs"): abs,
    ("int", "min"): min, ("int", "max"): max, ("int", "clamp"): lambda v, a, b: max(a, min(v, b)), ("int", "pow"): pow,
    ("int", "to_decimal"): decimal.Decimal, ("int", "to_float"): float, ("decimal", "abs"): abs,
    ("decimal", "floor"): RND(decimal.ROUND_FLOOR), ("decimal", "ceil"): RND(decimal.ROUND_CEILING),
    ("decimal", "round_half_up"): RND(decimal.ROUND_HALF_UP), ("decimal", "round_half_even"): RND(decimal.ROUND_HALF_EVEN),
}


class Interp:
    """The switches weaken the mechanism of section 5.6, to show that the leak search notices.

    record:  function values record the restrictions in force (rule 2)
    inherit: those restrictions are in force while the function runs (second half of rule 3)
    by_kind: a restriction on Net also covers its copies, such as `capability Other = Net`
    """
    def __init__(self, checker, record=True, inherit=True, by_kind=True):
        self.c, self.w, self.record, self.inherit, self.by_kind = checker, checker.w, record, inherit, by_kind
        self.contacted, self.steps = [], 0
        self.pages = None                # url -> body for the fake network; other urls are then a lookup error

    # ---- entry points -------------------------------------------------------------------------

    def predicate(self, node, value):
        env = Env(); env.d["it"] = value
        return self.ev(node, env, Ctx({}, frozenset()))

    def fake_net(self):
        return Cap("Net", None)

    def run(self, name, args=(), caps=None, module=None):
        s = self.w.mods[module][name] if module else self.w.fns[name]
        return self.call_named(s, list(args), Ctx(dict(caps or {}), frozenset()))

    # ---- calling ------------------------------------------------------------------------------

    def call_named(self, s, args, ctx):
        if s.node is None or s.node.rule != "fn_decl": raise Unsupported(s.name)
        env = Env()
        for (n, _, _), v in zip(s.params, args): env.d[n] = v
        for c in s.node.nodes("contract"):
            if c.has("requires") and not self.ev(c.node("expr"), env, ctx): raise Fault(f"requires broken in {s.name}")
        r = self.body(s.node.node("block"), env, ctx)
        if not isinstance(r, Err):
            for c in s.node.nodes("contract"):
                if c.has("ensures"):
                    e = Env(env); e.d["result"] = r
                    if not self.ev(c.node("expr"), e, ctx): raise Fault(f"ensures broken in {s.name}")
        return r

    def body(self, b, env, ctx):
        self.steps += 1
        if self.steps > 100_000: raise Fault("fuel")
        try: return self.block(b, env, ctx) if b.rule == "block" else self.ev(b, env, ctx)
        except Return as r: return r.value
        except Leave as e: return Err(e.value)

    def call_value(self, f, args, ctx):
        """Section 5.6, rules 3 and 4."""
        if callable(f): return f(args, ctx)
        env = Env(f.env)
        for n, v in zip(f.params, args): env.d[n] = v
        if not f.capped: return self.body(f.body, env, Ctx(f.caps, f.limits))
        return self.body(f.body, env, self.entering(f, ctx))

    def entering(self, f, ctx):
        """Rule 3: the caller's capabilities, limited by what the function recorded."""
        limits = f.limits if self.record else frozenset()
        caps = {c: v.narrowed(limits if self.by_kind else {(v.kind, h) for tag, h in limits if tag == c}) for c, v in ctx.caps.items()}
        return Ctx(caps, ctx.limits | (limits if self.inherit else frozenset()))

    def make_fn(self, node, params, body, env, ctx):
        capped = self.c.modes.get(id(node)) == "capped"
        return Fn(params, body, env, None if capped else ctx.caps, ctx.limits, capped)

    def operation(self, cap, name, args, ctx):
        if cap.kind == "Net" and cap.ops is None: return self.net(cap, name, args)
        return self.call_value(cap.ops[name], list(args.values()), ctx)

    def net(self, cap, name, args):
        if name == "only": return Cap("Net", None, cap.limits | {("Net", args["host"])})
        if name != "get": raise Unsupported(f"Net.{name}")
        host = urlparse(args["url"]).hostname
        if any(h != host for _, h in cap.limits): return Err(Rec("NetError.Denied", {"host": host}))
        self.contacted.append(host)
        if self.pages is not None:
            if args["url"] not in self.pages: return Err(Rec("NetError.Lookup", {"host": host}))
            return Rec("http.Response", {"status": 200, "headers": {}, "body": self.pages[args["url"]]})
        return Rec("http.Response", {"status": 200, "headers": {}, "body": f"from {host}"})

    # ---- statements ---------------------------------------------------------------------------

    def block(self, b, env, ctx):
        env, r = Env(env), None
        for st in b.nodes("stmt"): r = self.stmt(st, env, ctx)
        return r

    def stmt(self, st, env, ctx):
        s = st.kids[0]
        if not hasattr(s, "rule"): raise Break() if s.t == "break" else Continue()
        if s.rule == "expr": return self.ev(s, env, ctx)
        if s.rule == "let_stmt": self.bind(s.node("pattern"), self.ev(s.node("expr"), env, ctx), env)
        elif s.rule == "var_stmt": env.d[s.toks("LNAME")[0].t] = self.ev(s.node("expr"), env, ctx)
        elif s.rule == "assign":
            pl, op = s.node("place"), s.toks("P")[0].t
            name = pl.toks("LNAME")[0].t
            d = env.find(name).d
            path = [k.text() if k.rule == "fname" else self.ev(k, env, ctx) for k in pl.nodes()]
            v = self.ev(s.node("expr"), env, ctx)

            def put(old, path):
                if not path: return v if op == "=" else self.arith(op[0], old, v)
                if isinstance(old, Rec): return Rec(old.name, {**old.f, path[0]: put(old.f[path[0]], path[1:])})
                if not 0 <= path[0] < len(old): raise Fault("index")
                return old[:path[0]] + (put(old[path[0]], path[1:]),) + old[path[0] + 1:]
            d[name] = put(d[name], path)
        elif s.rule == "for_stmt":
            xs = self.ev(s.node("expr"), env, ctx)
            for x in [Rec(None, {"key": k, "value": v}) for k, v in xs.items()] if isinstance(xs, dict) else xs:
                e = Env(env); self.bind(s.node("pattern"), x, e)
                try: self.block(s.node("block"), e, ctx)
                except Break: break
                except Continue: continue
        elif s.rule == "while_stmt":
            while True:
                self.steps += 1
                if self.steps > 100_000: raise Fault("fuel")
                e = Env(env)
                if not self.cond(s.node("condition"), e, ctx): break
                try: self.block(s.node("block"), e, ctx)
                except Break: break
                except Continue: continue
        elif s.rule == "assert_stmt" and not self.holds(s, env, ctx): raise Fault(f"line {st.line}: assertion failed: {s.node('expr').text()}")

    def holds(self, n, env, ctx):
        """An assertion or example line."""
        o = n.node("outcome")
        if o and o.has("faults"):
            try: self.ev(n.node("expr"), env, ctx)
            except Fault: return True
            return False
        r = self.ev(n.node("expr"), env, ctx)
        if o: return isinstance(r, Err) and self.match(o.node("pattern"), r.value, Env(env))
        return r is True

    def cond(self, c, env, ctx):
        v = self.ev(c.node("expr"), env, ctx)
        if not c.node("pattern"): return v
        if v is NONE: return False
        return self.match(c.node("pattern"), v, env)

    def bind(self, p, v, env):
        if not self.match(p, v, env): raise Fault("pattern does not match")

    # ---- expressions --------------------------------------------------------------------------

    def ev(self, n, env, ctx):
        r = n.rule
        if r == "expr":
            k = n.kids[0]
            if k.rule == "lambda":
                ps = [k.toks("LNAME")[0].t] if k.toks("LNAME") else [p.toks("LNAME")[0].t for p in k.nodes("lparam")]
                return self.make_fn(k, ps, k.node("block") or k.node("expr"), env, ctx)
            if k.rule == "return_expr": raise Return(self.ev(k.node("expr"), env, ctx) if k.node("expr") else None)
            if k.rule == "fail_expr": raise Leave(self.ev(k.node("expr"), env, ctx))
            v, h = self.ev(k, env, ctx), n.node("handler")
            # On a call that can fail, `else` handles the error only: a successful `none` stays `none`.
            if not h or not (isinstance(v, Err) if self.c.modes[id(h)] == "error" else v is NONE): return v
            e = Env(env)
            if h.toks("LNAME") and isinstance(v, Err): e.d[h.toks("LNAME")[0].t] = v.value
            return self.block(h.node("block"), e, ctx)
        if r == "postfix_expr": return self.postfix(n, env, ctx)
        if len(n.kids) == 1: return self.ev(n.kids[0], env, ctx)
        if r == "or_expr": return any(self.ev(k, env, ctx) for k in n.nodes())
        if r == "and_expr": return all(self.ev(k, env, ctx) for k in n.nodes())
        if r == "unary_expr":
            v = self.ev(n.kids[1], env, ctx)
            return not v if n.kids[0].t == "!" else -v
        v = self.ev(n.kids[0], env, ctx)
        for i in range(1, len(n.kids), 2): v = self.arith(n.kids[i].t, v, self.ev(n.kids[i + 1], env, ctx))
        return v

    def arith(self, op, a, b):
        if op == "==": return a == b
        if op == "!=": return a != b
        if op == "<": return a < b
        if op == "<=": return a <= b
        if op == ">": return a > b
        if op == ">=": return a >= b
        if op == "..": return tuple(range(a, b))
        if op == "..=": return tuple(range(a, b + 1))
        r = a + b if op == "+" else a - b if op == "-" else a * b if op == "*" else a / b
        if isinstance(r, int) and not -2**63 <= r < 2**63: raise Fault("overflow")
        return r

    def postfix(self, n, env, ctx):
        prim, suf, i = n.kids[0], n.kids[1:], 0
        k, ref = prim.kids[0], None               # ref: ("v", value) | ("sig", Sig, self) | ("type", name) | ..
        if hasattr(k, "t") and len(prim.kids) == 1:
            if k.k == "LNAME":
                at = env.find(k.t)
                if at: ref = ("v", at.d[k.t])
                elif suf and suf[0].has("."):
                    m, i = self.name(suf[0]), 1
                    r = self.c.res.get(id(k))
                    key = r[1] if r else k.t
                    full = f"{key}.{m}"
                    if full in self.w.types or full in self.w.caps: ref = ("type", full)
                    elif full in self.w.consts: ref = ("v", self.ev(self.w.consts[full]["node"].node("expr"), Env(), ctx))
                    else: ref = ("sig", self.w.mods[key][m], None)
                else:
                    r = self.c.res.get(id(k))
                    ref = ("sig", self.w.mods[r[1]][k.t] if r else self.w.fns[k.t], None)
            elif k.k == "UNAME": ref = ("type", self.c.res.get(id(k), k.t))
            elif k.k == "CNAME":
                ref = ("v", self.ev(self.w.consts[self.c.res.get(id(k), k.t)]["node"].node("expr"), Env(), ctx))
        if ref is None: ref = ("v", self.primary(prim, env, ctx))
        while i < len(suf):
            s = suf[i]; i += 1
            if s.has("("): ref = ("v", self.call(ref, s.node("args"), env, ctx)); continue
            if s.has("?"):
                if isinstance(ref[1], Err): raise Leave(ref[1].value)
                continue
            if ref[0] == "type":
                m = self.name(s)
                if ref[1] in self.w.caps: ref = ("op", ref[1], m)
                elif m == "from": ref = ("from", ref[1])
                else: ref = ("variant", f"{ref[1]}.{m}", self.w.types[ref[1]]["variants"][m])
                continue
            v = ref[1]
            if s.has("["):
                j = self.ev(s.node("expr"), env, ctx)
                if not 0 <= j < len(v): raise Fault("index")
                ref = ("v", v[j]); continue
            m = self.name(s)
            if isinstance(v, Rec) and m in v.f: ref = ("v", v.f[m])
            else: ref = ("method", m, v, prim.kids[0].t if i == 1 and hasattr(prim.kids[0], "t") else None)
        if ref[0] == "v": return ref[1]
        if ref[0] == "variant": return Rec(ref[1], {})
        if ref[0] == "sig":
            s = ref[1]
            f = self.make_fn(n, [p for p, _, _ in s.params], None, None, ctx)
            if f.capped: return lambda a, cx: self.call_named(s, a, self.entering(f, cx))
            return lambda a, cx: self.call_named(s, a, ctx)
        raise Unsupported(ref[0])

    def name(self, s): return s.kids[1].text() if hasattr(s.kids[1], "rule") else s.kids[1].t

    def call(self, ref, args, env, ctx):
        names = self.c.fills.get(id(args), []) if args else []
        vals = {}
        for nm, a in zip(names, args.nodes("arg") if args else []):
            v = self.ev(a.node("expr"), env, ctx)
            if nm == "..": vals.update(v.f)
            else: vals[nm] = v
        k = ref[0]
        if k == "v": return self.call_value(ref[1], list(vals.values()), ctx)
        if k == "op": return self.operation(ctx.caps[ref[1]], ref[2], vals, ctx)
        if k == "from":
            info, v = self.w.types[ref[1]], next(iter(vals.values()))
            if info["where"] is not None and not self.predicate(info["where"], v):
                return Err(Rec("RefineError", {"type_name": ref[1], "value": str(v)}))
            return v
        if k == "variant": return Rec(ref[1], self.defaults([f for f, _, _ in ref[2]], vals, None))
        if k == "type":
            if ref[1] in self.w.caps: return Cap(ref[1], vals)
            d = self.w.types[ref[1]]["node"]
            return Rec(ref[1], self.defaults([f.node("fname").text() for f in d.nodes("field")], vals, d))
        if k == "method": return self.method(ref[1], ref[2], vals, ref[3], env, ctx)
        s = ref[1]
        if s.node.rule == "fn_decl": return self.call_named(s, [vals[p] for p, _, _ in s.params], ctx)
        return self.native(s.name, vals, ctx)

    def defaults(self, order, vals, d):
        out = {}
        for f in order:
            if f in vals: out[f] = vals[f]
            elif d is not None:
                out[f] = self.ev(next(x for x in d.nodes("field") if x.node("fname").text() == f).node("expr"), Env(), Ctx({}, frozenset()))
            else: raise Unsupported("default of a variant field")
        return out

    def native(self, name, a, ctx):
        if name == "of":
            r = self.call_value(a["body"], [], ctx)
            return Rec("Result.Err", {"error": r.value}) if isinstance(r, Err) else Rec("Result.Ok", {"value": r})
        if name == "retry":
            for _ in range(a["attempts"]):
                r = self.call_value(a["body"], [], ctx)
                if not isinstance(r, Err) or a.get("when", NONE) is not NONE and not self.call_value(a["when"], [r.value], ctx): break
            return r
        if name == "new" and "max" in a: return Cell(a["value"])
        if name == "net": return self.fake_net()
        if name == "parse":
            ok = re.fullmatch(r"-?\d{1,19}", a["text"]) and -2**63 <= int(a["text"]) < 2**63
            return int(a["text"]) if ok else Err(Rec("ParseError", {"expected": "an integer", "found": a["text"]}))
        if name in ("debug", "info", "warn", "error", "sleep"): return None
        raise Unsupported(name)

    def method(self, m, v, a, var, env, ctx):
        x = list(a.values())
        if m == "value" and not x and not isinstance(v, Rec): return v
        if isinstance(v, Cell):
            if m == "get": return v.v
            if m == "update":
                r = self.call_value(x[0], [v.v], ctx)
                if isinstance(r, Err): return r
                v.v = r; return None
        if isinstance(v, Rec) and v.name:
            s = self.w.methods.get((v.name, m)) or self.w.methods.get((v.name.rsplit(".", 1)[0], m))
            if s is not None and s.node is not None and s.node.rule == "fn_decl": return self.call_named(s, [v] + x, ctx)
        if isinstance(v, Rec):
            if m == "ok": return v.f["value"] if v.name == "Result.Ok" else NONE
            if m == "name": return v.name.split(".")[-1]
        if m == "show": return v if isinstance(v, str) else shown(v)
        if m == "len": return len(v)
        if m == "is_empty": return not v
        if isinstance(v, tuple) and x and (isinstance(x[-1], Fn) or callable(x[-1])):
            out, acc = [], x[0]
            for e in v:
                got = self.call_value(x[-1], [acc, e] if m == "fold" else [e], ctx)
                if isinstance(got, Err): return got
                out.append(got); acc = got
                if m == "any" and got or m == "all" and not got: break
            if m == "fold": return acc
            if m == "any": return any(out)
            if m == "all": return all(out)
            if m == "map": return tuple(out)
            if m == "filter": return tuple(e for e, keep in zip(v, out) if keep)
            pairs = sorted(zip(out, range(len(v))), reverse=m == "max_by")
            if m in ("min_by", "max_by"): return v[next(i for i, k in enumerate(out) if k == pairs[0][0])] if v else NONE
            if m == "sort_by": return tuple(v[i] for _, i in pairs)
            if m == "group_by":
                groups = {}
                for k, e in zip(out, v): groups[k] = groups.get(k, ()) + (e,)
                return groups
        if m in ("push", "pop", "clear", "insert", "remove"):
            new, got = {"push": lambda: (v + (x[0],), None), "pop": lambda: (v[:-1], v[-1] if v else NONE), "clear": lambda: (type(v)(), None),
                        "insert": lambda: ({**v, x[0]: x[1]}, None), "remove": lambda: ({k: e for k, e in v.items() if k != x[0]}, None)}[m]()
            env.find(var).d[var] = new
            return got
        kind = "bool" if isinstance(v, bool) else {str: "str", int: "int", decimal.Decimal: "decimal", tuple: "list", dict: "map"}.get(type(v))
        if (kind, m) not in LIBRARY: raise Unsupported(f".{m} on {kind}")
        return LIBRARY[kind, m](v, *x)

    def primary(self, p, env, ctx):
        k = p.kids[0]
        if hasattr(k, "rule"):
            if k.rule == "literal": return self.literal(k.kids[0], env, ctx)
            return getattr(self, k.rule)(k, env, ctx)
        if k.t == "(": return self.ev(p.node("expr"), env, ctx)
        if k.t == "[": return tuple(self.ev(x, env, ctx) for x in p.nodes("expr"))
        es = p.nodes("entry")
        if not es: return {}
        if es[0].toks("STRING"): return {x.toks("STRING")[0].t[1:-1]: self.ev(x.node("expr"), env, ctx) for x in es}
        if es[0].toks("INT"): return {int(x.toks("INT")[0].t): self.ev(x.node("expr"), env, ctx) for x in es}
        return Rec(None, {(x.node("fname").text() if x.node("fname") else x.kids[0].t):
                          (self.ev(x.node("expr"), env, ctx) if x.node("expr") else env.find(x.kids[0].t).d[x.kids[0].t]) for x in es})

    def literal(self, t, env, ctx):
        if t.k == "INT": return int(t.t.replace("_", ""), 0)
        if t.k == "FLOAT": return decimal.Decimal(t.t) if self.c.decimals.get(id(t)) else float(t.t)
        if t.k in ("DURATION", "SIZE"): return int(re.match(r"\d+", t.t).group())
        if t.k == "TSTRING":
            if t.t.startswith("re"): return t.t[3:-1]
            raise Unsupported("sql")
        if t.k == "STRING":
            subs, q = iter(t.subs or []), 3 if t.t.startswith('"""') else 1
            parts, src, i = [""], t.t[q:-q], 0
            while i < len(src):
                if src.startswith("${", i):
                    depth, i = 1, i + 2
                    while depth: depth += (src[i] == "{") - (src[i] == "}"); i += 1
                    parts.append("")
                else: parts[-1] += src[i:i + 2] if src[i] == "\\" else src[i]; i += 2 if src[i] == "\\" else 1
            out = parts[0]
            for x in parts[1:]: out += self.method("show", self.ev(next(subs), env, ctx), {}, None, env, ctx) + x
            return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t", "r": "\r"}.get(m.group(1), m.group(1)), out)
        return {"true": True, "false": False, "none": NONE}[t.t]

    def if_expr(self, n, env, ctx):
        e, bs = Env(env), n.nodes("block")
        if self.cond(n.node("condition"), e, ctx): return self.block(bs[0], e, ctx)
        if n.node("if_expr"): return self.if_expr(n.node("if_expr"), env, ctx)
        return self.block(bs[1], env, ctx) if len(bs) > 1 else None

    def match_expr(self, n, env, ctx):
        v = self.ev(n.node("expr"), env, ctx)
        for a in n.nodes("arm"):
            e = Env(env)
            if self.match(a.node("pattern"), v, e) and (not a.node("or_expr") or self.ev(a.node("or_expr"), e, ctx)):
                return self.block(a.node("block"), e, ctx) if a.node("block") else self.ev(a.node("expr"), e, ctx)
        raise Fault("no arm matches: the checker missed a case")

    def par_expr(self, n, env, ctx):
        if n.node("pattern"):
            out = []
            for x in self.ev(n.nodes("expr")[0], env, ctx):
                e = Env(env); self.bind(n.node("pattern"), x, e); out.append(self.block(n.node("block"), e, ctx))
            return tuple(out)
        return Rec(None, {b.toks("LNAME")[0].t: self.ev(b.node("expr"), env, ctx) for b in n.nodes("branch")})

    def race_expr(self, n, env, ctx): return self.ev(n.nodes("branch")[0].node("expr"), env, ctx)
    def within_expr(self, n, env, ctx): return self.block(n.node("block"), env, ctx)

    def isolate_expr(self, n, env, ctx):
        try: return self.block(n.node("block"), env, ctx)
        except Fault as e: return Err(Rec("Fault", {"kind": "fault", "message": str(e)}))

    def with_expr(self, n, env, ctx):
        """Section 5.6, rule 1: the restrictions of a narrowed handle are in force for the length of the block."""
        b = n.node("cap_bindings")
        caps, limits = dict(ctx.caps), ctx.limits
        for c, e in zip(b.nodes("cap_name"), b.nodes("expr")):
            v = self.ev(e, env, ctx)
            name = self.c.res.get(id(c), c.text())
            caps[name] = v
            limits |= v.limits if self.by_kind else {(name, h) for _, h in v.limits}
        return self.block(n.node("block"), env, Ctx(caps, limits))

    def todo_expr(self, n, env, ctx): raise Fault("todo")

    # ---- patterns -----------------------------------------------------------------------------

    def match(self, p, v, env): return any(self.alt(a, v, env) for a in p.nodes("alt"))

    def alt(self, a, v, env):
        k = a.kids[0]
        if hasattr(k, "rule"):
            if k.rule == "pat_literal":
                s = k.text()
                w = s[1:-1] if s[0] == '"' else s == "true" if s in ("true", "false") else type(v)(s)
                return type(w) is type(v) and w == v
            return self.variant_pat(k, v, env)
        if k.t == "none": return v is NONE
        if k.t == "some": return v is not NONE and self.match(a.node("pattern"), v, env)
        if k.t == "[":
            ps = a.nodes("list_pat")
            at = next((i for i, x in enumerate(ps) if x.has("..")), None)
            if at is None: return len(v) == len(ps) and all(self.match(x.node("pattern"), y, env) for x, y in zip(ps, v))
            tail = len(ps) - at - 1
            if len(v) < at + tail: return False
            if ps[at].toks("LNAME"): env.d[ps[at].toks("LNAME")[0].t] = v[at:len(v) - tail]
            return all(self.match(x.node("pattern"), y, env) for x, y in zip(ps[:at] + ps[at + 1:], v[:at] + v[len(v) - tail:]))
        if k.t == "{":
            for f in a.nodes("field_pat"):
                name = f.node("fname").text() if f.node("fname") else f.kids[0].t
                if f.node("pattern"):
                    if not self.match(f.node("pattern"), v.f[name], env): return False
                else: env.d[name] = v.f[name]
            return True
        if k.t != "_": env.d[k.t] = v
        return True

    def variant_pat(self, p, v, env):
        path = [t.t for t in p.toks("UNAME")]
        full = ".".join([self.c.res.get(id(p), path[0])] + path[1:])
        if not isinstance(v, Rec) or not (v.name == full or len(path) == 1 and (v.name or "").startswith(full + ".")): return False
        if p.has("as"): env.d[p.toks("LNAME")[-1].t] = v
        fields = list(v.f)
        return all(self.match(a.node("pattern"), v.f[a.node("fname").text() if a.node("fname") else fields[i]], env)
                   for i, a in enumerate(p.nodes("pat_arg")))


def run_examples(checker, nodes):
    """Runs the `examples` blocks of checked functions. Returns how many ran, and the failures."""
    from check import Diag
    ran, bad = 0, []
    for it in nodes:
        d = it.kids[-1] if it.rule == "item" else it
        for e in (d.node("examples").nodes("example") if d.rule == "fn_decl" and d.node("examples") else []):
            ran += 1
            try: ok = Interp(checker).holds(e, Env(), Ctx({}, frozenset()))
            except (Fault, Leave) as x: ok = False
            if not ok: bad.append(Diag("X0001", e.line, f"example failed: {e.text()}"))
    return ran, bad
