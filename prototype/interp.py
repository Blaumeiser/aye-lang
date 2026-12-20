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


class Interp:
    """The switches weaken the mechanism of section 5.6, to show that the leak search notices.

    record:  function values record the restrictions in force (rule 2)
    inherit: those restrictions are in force while the function runs (second half of rule 3)
    by_kind: a restriction on Net also covers its copies, such as `capability Other = Net`
    """
    def __init__(self, checker, record=True, inherit=True, by_kind=True):
        self.c, self.w, self.record, self.inherit, self.by_kind = checker, checker.w, record, inherit, by_kind
        self.contacted, self.steps = [], 0

    # ---- entry points -------------------------------------------------------------------------

    def predicate(self, node, value):
        env = Env(); env.d["it"] = value
        return self.ev(node, env, Ctx({}, frozenset()))

    def fake_net(self):
        return Cap("Net", None)

    def run(self, name, args=(), caps=None):
        return self.call_named(self.w.fns[name], list(args), Ctx(dict(caps or {}), frozenset()))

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
            if len(pl.kids) > 1: raise Unsupported("assignment to a part")
            v, name = self.ev(s.node("expr"), env, ctx), pl.toks("LNAME")[0].t
            d = env.find(name).d
            d[name] = v if op == "=" else self.arith(op[0], d[name], v)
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
        elif s.rule == "assert_stmt" and not self.holds(s, env, ctx): raise Fault("assertion failed")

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
            if not h or not (isinstance(v, Err) or v is NONE): return v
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
                    ref = ("type", f"{k.t}.{m}") if f"{k.t}.{m}" in self.w.types else ("sig", self.w.mods[k.t][m], None)
                else: ref = ("sig", self.w.fns[k.t], None)
            elif k.k == "UNAME": ref = ("type", k.t)
            elif k.k == "CNAME": ref = ("v", self.ev(self.w.consts[k.t]["node"].node("expr"), Env(), ctx))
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
                if not isinstance(r, Err): break
            return r
        if name == "new" and "max" in a: return Cell(a["value"])
        if name == "net": return self.fake_net()
        if name == "parse":
            return int(a["text"]) if re.fullmatch(r"-?\d+", a["text"]) else Err(Rec("ParseError", {"expected": "an integer", "found": a["text"]}))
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
        if m == "ok": return v.f["value"] if v.name == "Result.Ok" else NONE
        if m == "name" and isinstance(v, Rec): return v.name.split(".")[-1]
        if m == "len": return len(v)
        if m == "is_empty": return not v
        if isinstance(v, str):
            if m == "split": return tuple(v.split(x[0]))
            if m == "take": return v[:x[0]]
            if m == "drop": return v[x[0]:]
            if m == "to_upper": return v.upper()
            if m == "to_lower": return v.lower()
            if m == "trim": return v.strip()
            if m == "matches": return re.search(x[0], v) is not None
            if m == "contains": return x[0] in v
        if isinstance(v, int):
            if m in ("div_floor", "div_trunc", "mod_floor") and x[0] == 0: raise Fault("division by zero")
            if m == "div_floor": return v // x[0]
            if m == "mod_floor": return v % x[0]
            if m == "to_decimal": return decimal.Decimal(v)
        if isinstance(v, decimal.Decimal) and m == "round_half_up": return int(v.to_integral_value(decimal.ROUND_HALF_UP))
        if isinstance(v, tuple):
            if m == "get": return v[x[0]] if 0 <= x[0] < len(v) else NONE
            if m == "first": return v[0] if v else NONE
            if m == "join": return x[0].join(v)
            if m == "concat": return v + x[0]
            if m == "enumerate": return tuple(Rec(None, {"index": i, "value": e}) for i, e in enumerate(v))
            if m in ("map", "filter"):
                out = []
                for e in v:
                    r = self.call_value(x[0], [e], ctx)
                    if isinstance(r, Err): return r
                    if m == "map": out.append(r)
                    elif r: out.append(e)
                return tuple(out)
            if m == "sum": return sum(v)
            if m == "push": env.find(var).d[var] = v + (x[0],); return None
        if isinstance(v, dict):
            if m == "get": return v.get(x[0], NONE)
            if m == "has": return x[0] in v
            if m == "with_entry": return {**v, x[0]: x[1]}
            if m == "insert": env.find(var).d[var] = {**v, x[0]: x[1]}; return None
        raise Unsupported(f".{m}")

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
            parts = re.split(r"\$\{[^}]*\}", t.t[q:-q])
            out = parts[0]
            for x in parts[1:]: out += str(self.ev(next(subs), env, ctx)) + x
            return out.replace("\\n", "\n").replace('\\"', '"')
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
            caps[c.text()] = v
            limits |= v.limits if self.by_kind else {(c.text(), h) for _, h in v.limits}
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
        full = ".".join(path)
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
