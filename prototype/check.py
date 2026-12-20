"""Type, error and effect checker for Aye: sections 4, 5.2 to 5.7 and Appendix B of DESIGN.md.

Types are tuples:
  ("con", name, args)   Int, Str, List<T>, records, enums, capabilities, refined and distinct types
  ("opt", t)            T?
  ("rec", ((name, t), ..))            { a: A, b: B }
  ("fn", params, ret, errs, uses)     uses is None for an open function, else a frozenset
  ("errs", set)         an error set used as a type
  ("param", name)       a type parameter inside its own function
  TV                    a type still to be inferred
Error sets are frozensets of error type names, error parameters and EVs (sets still growing).
"""
import re

IMPLIES_TIMING = {"State", "Timing"}           # every other capability implies Timing (5.4)
SCALARS = {"Int", "Float", "Decimal", "Str", "Bool", "Uuid", "Instant", "Duration", "Bytes"}
BUILTIN = {"Bool": 0, "Int": 0, "Float": 0, "Decimal": 0, "Str": 0, "Bytes": 0, "Duration": 0, "Instant": 0, "Uuid": 0,
           "List": 1, "Set": 1, "Map": 2, "Secret": 1, "Cell": 1, "Channel": 1, "Unit": 0, "Never": 0, "Sql": 0, "Regex": 0}
CONSTRAINTS = {"Eq", "Ord", "Hash", "Show", "Json", "Row"}
MUTATING = {"List": {"push", "pop", "clear"}, "Map": {"insert", "remove", "clear"}, "Set": {"insert", "remove"}}


class TV:
    def __init__(self): self.ref = None


class EV:
    """An error set that is being inferred. `bound` limits it once a type was written for it."""
    def __init__(self): self.members, self.bound = set(), None


class Diag:
    def __init__(self, code, line, msg): self.code, self.line, self.msg = code, line, msg
    def __repr__(self): return f"{self.code} line {self.line}: {self.msg}"


def con(name, *args): return ("con", name, args)


INT, STR, BOOL, UNIT, NEVER = con("Int"), con("Str"), con("Bool"), con("Unit"), con("Never")
FLOAT, DECIMAL, DURATION, INSTANT = con("Float"), con("Decimal"), con("Duration"), con("Instant")


def flat(errs):
    out, seen, todo = set(), set(), list(errs)
    while todo:
        e = todo.pop()
        if isinstance(e, EV):
            if id(e) not in seen: seen.add(id(e)); todo += e.members
        else: out.add(e)
    return frozenset(out)


def prune(t):
    while isinstance(t, TV) and t.ref is not None: t = t.ref
    if not isinstance(t, TV) and t[0] == "errs":
        f = flat(t[1])
        if len(f) == 1 and not any(isinstance(e, EV) for e in t[1]):
            n = next(iter(f))
            return ("param", n[1:]) if n[0] == "'" else con(n)
    return t


def as_errs(t):
    t = prune(t)
    if isinstance(t, TV): return None
    if t[0] == "errs": return t[1]
    if t[0] == "con" and not t[2]: return frozenset([t[1]])
    if t[0] == "param": return frozenset(["'" + t[1]])
    return None


DISPLAY = {}     # module key -> how the module being checked writes it: "" for itself, else its name or alias


def disp(name):
    """A declaration's key as the module being checked writes it: `cash.PayError` rather than `money.PayError`."""
    m, dot, rest = name.partition(".")
    return (DISPLAY[m] + "." if DISPLAY[m] else "") + rest if dot and m in DISPLAY else name


def show(t):
    t = prune(t)
    if isinstance(t, TV): return "?"
    k = t[0]
    if k == "con": return disp(t[1]) + (f"<{', '.join(map(show, t[2]))}>" if t[2] else "")
    if k == "opt":
        inner = prune(t[1])
        return (f"({show(inner)})" if not isinstance(inner, TV) and inner[0] == "fn" else show(inner)) + "?"
    if k == "param": return t[1]
    if k == "rec": return "{ " + ", ".join(f"{n}: {show(x)}" for n, x in t[1]) + " }"
    if k == "errs": return " | ".join(sorted(disp(x.strip("'")) for x in flat(t[1]))) or "Never"
    e, u = flat(t[3]), t[4]
    return (f"({', '.join(map(show, t[1]))}) -> {show(t[2])}" + (f" ! {show(('errs', e))}" if e else "")
            + ("" if u is None else " uses " + (", ".join(sorted(u)) or "none")))


class Sig:
    """A function, operation, constructor or variant that can be called."""
    def __init__(self, name, tparams, params, ret, errs, uses, pub=False, kind="fn", node=None, line=0):
        self.name, self.tparams, self.params, self.ret, self.errs, self.uses = name, tparams, params, ret, errs, uses
        self.pub, self.kind, self.node, self.line = pub, kind, node, line


def describe(s):
    """The signature as text."""
    tps = ", ".join(p + (": " + " + ".join(c) if c else "") for p, (_, c) in s.tparams.items())
    ps = ", ".join(n if n == "self" else f"{n}: {show(t)}" + (" = .." if d else "") for n, t, d in s.params)
    return (f"{s.name}{f'<{tps}>' if tps else ''}({ps})" + ("" if prune(s.ret) == UNIT else f" -> {show(s.ret)}")
            + (f" ! {show(('errs', s.errs))}" if s.errs else "") + (f" uses {', '.join(sorted(s.uses))}" if s.uses else ""))


class Scope:
    def __init__(self, up=None, barrier=None): self.up, self.names, self.barrier = up, {}, barrier


class Frame:
    """One function or closure. `fixed` is its declared error set, or None while the set is inferred."""
    def __init__(self, kind, ret, fixed, ev=None):
        self.kind, self.ret, self.fixed, self.ev = kind, ret, fixed, ev
        self.uses, self.errs, self.branch, self.loop, self.left = [set()], set(), 0, 0, False
        self.tail = fixed        # errors a last call may have without `?` (N14); None means any


class World:
    """All declarations visible to the code under test."""
    def __init__(self):
        self.types, self.caps, self.mods, self.methods, self.fns, self.consts = {}, {}, {}, {}, {}, {}
        self.user = {}           # key of a module of the program -> {"path": "shop.items", "aliases": {name: key}, "uses": set()}

    def copy(self):
        w = World()
        for k in vars(w): setattr(w, k, dict(getattr(self, k)))
        return w


class Checker:
    def __init__(self, world, module=None):
        self.w, self.module, self.diags, self.frames, self.scope = world, module, [], [], Scope()
        self.modes = {}          # id(lambda or name node) -> "open" or "capped"; id(handler) -> "error" or "optional"
        self.fills = {}          # id(args node) -> parameter name of each argument, for the interpreter
        self.cons = {}
        self.decimals = {}       # id(token) -> True for a literal that is a Decimal
        self.tparams = {}
        self.res = {}            # id(name token or node) -> the declaration it resolved to, for the interpreter

    def err(self, code, node, msg):
        self.diags.append(Diag(code, node if isinstance(node, int) else node.line, msg))

    # ---- declarations -------------------------------------------------------------------------

    def declare(self, nodes, module=None):
        """Register every declaration first, then resolve the types inside them."""
        self.module = module
        todo = []
        for it in nodes:
            d = it.kids[-1] if it.rule == "item" else it
            pub = it.rule == "item" and it.has("pub") or d.rule == "fn_decl" and d.has("pub")
            if d.rule in ("record_decl", "enum_decl", "type_decl"):
                name = self.q(d.toks("UNAME")[0].t)
                if name in self.w.types: self.err("E0203", d, f"{name} is declared twice")
                self.w.types[name] = {"kind": d.rule[:-5], "node": d, "pub": pub,
                                      "params": self.tparam_names(d), "module": module}
            elif d.rule == "cap_decl":
                self.w.caps[self.q(d.toks("UNAME")[0].t)] = {"node": d, "ops": {}, "pub": pub, "module": module}
            elif d.rule == "const_decl":
                self.w.consts[self.q(d.toks("CNAME")[0].t)] = {"node": d, "type": None, "pub": pub, "module": module}
            todo.append((d, pub))
        for d, pub in todo:
            if d.rule == "record_decl":
                info = self.w.types[self.q(d.toks("UNAME")[0].t)]
                self.tparams = {p: "type" for p in info["params"]}
                info["fields"] = [self.field(f) for f in d.nodes("field")]
            elif d.rule == "enum_decl":
                name = self.q(d.toks("UNAME")[0].t)
                info = self.w.types[name]
                self.tparams = {p: "error" if name == "Result" and p == "E" else "type" for p in info["params"]}
                info["variants"] = {v.toks("UNAME")[0].t: [self.field(f) for f in v.nodes("field")] for v in d.nodes("variant")}
            elif d.rule == "type_decl":
                info = self.w.types[self.q(d.toks("UNAME")[0].t)]
                self.tparams = {}
                info.update(base=self.type(d.node("type")), where=d.node("expr"), distinct=d.has("distinct"))
            elif d.rule == "const_decl": self.w.consts[self.q(d.toks("CNAME")[0].t)]["type"] = self.type(d.node("type"))
        for d, pub in todo:
            if d.rule == "cap_decl": self.capability(d)
        for d, pub in todo:
            if d.rule in ("fn_decl", "signature"):
                s = self.sig(d.node("signature") if d.rule == "fn_decl" else d, pub, d)
                s.module = module
                self_t = prune(s.params[0][1]) if s.params and s.params[0][0] == "self" else None
                if self_t is not None: table, key = self.w.methods, (self.head(self_t), s.name)
                elif module: table, key = self.w.mods.setdefault(module, {}), s.name
                else: table, key = self.w.fns, s.name
                if key in table: self.err("E0203", d, f"{s.name} is declared twice")
                table[key] = s

    def q(self, name): return f"{self.module}.{name}" if self.module and self.module not in ("core", "main") else name

    # ---- names across modules (section 8.1) ---------------------------------------------------

    def modkey(self, name, node):
        """The module an LNAME prefix such as `items` or an alias of it stands for. Notes a missing `use` (N12)."""
        own = self.w.user.get(self.module)
        if own is None: return name
        key = own["aliases"].get(name, name)
        if key in self.w.user and key != self.module:
            own["uses"].add(name)
            if key not in own["aliases"].values():
                self.err("N12", node, f"adds use {self.w.user[key]['path']}")
                own["aliases"][key] = key
        return key

    def visible(self, key, info, what, node):
        """E0204: a declaration of another module of the program must be `pub`."""
        mod = info.get("module") if isinstance(info, dict) else getattr(info, "module", None)
        if mod in self.w.user and mod != self.module and not (info.get("pub") if isinstance(info, dict) else info.pub):
            self.err("E0204", node, f"{what} is not pub in module {self.w.user[mod]['path']}")

    def upath(self, text, node, table=None):
        """The key of a type or capability written `Name` or `module.Name`."""
        tables = [table] if table is not None else [self.w.types, self.w.caps]
        if "." in text:
            m, n = text.split(".", 1)
            name = f"{self.modkey(m, node)}.{n}"
        else:
            name = self.q(text) if self.module and any(self.q(text) in t for t in tables) else text
        info = next((t[name] for t in tables if name in t), None)
        if info is not None: self.visible(name, info, name, node)
        return name

    def tparam_names(self, d):
        tp = d.node("type_params")
        return [p.toks("UNAME")[0].t for p in tp.nodes("type_param")] if tp else []

    def field(self, f):
        t = self.type(f.node("type"))
        if not self.storable(t): self.err("E0403", f, f"field {f.kids[0].text()} has local-only type {show(t)}")
        return f.node("fname").text(), t, f.node("expr") is not None

    def capability(self, d):
        info = self.w.caps[self.q(d.toks("UNAME")[0].t)]
        name = self.q(d.toks("UNAME")[0].t)
        if d.node("cap_name"):                                  # capability ReportsDb = Db
            old = d.node("cap_name").text()
            info["alias"] = old
            for op, s in self.w.caps[old]["ops"].items():
                info["ops"][op] = Sig(op, s.tparams, [(n, self.recap(t, old, name), df) for n, t, df in s.params],
                                      self.recap(s.ret, old, name), s.errs, frozenset([name]), True, "op")
            return
        for o in d.nodes("op_sig"):
            s = self.sig(o, True, o)
            s.uses, s.kind = frozenset([name]), "op"
            info["ops"][s.name] = s

    def recap(self, t, a, b):
        t = prune(t)
        if isinstance(t, TV) or t[0] in ("param", "errs"): return t
        if t[0] == "con": return con(b if t[1] == a else t[1], *[self.recap(x, a, b) for x in t[2]])
        if t[0] == "opt": return ("opt", self.recap(t[1], a, b))
        if t[0] == "rec": return ("rec", tuple((n, self.recap(x, a, b)) for n, x in t[1]))
        return ("fn", tuple(self.recap(x, a, b) for x in t[1]), self.recap(t[2], a, b), t[3],
                None if t[4] is None else frozenset(b if u == a else u for u in t[4]))

    def sig(self, n, pub, node):
        op = n if n.rule == "op_sig" else n.node("op_sig")
        names = self.tparam_names(op)
        errpos = set()

        def scan(x):
            if x.rule == "error_set": errpos.update(p.text() for p in x.nodes("type_path"))
            for k in x.nodes(): scan(k)
        scan(op)
        self.tparams = {p: "error" if p in errpos else "type" for p in names}
        cons = {}
        if op.node("type_params"):
            for p in op.node("type_params").nodes("type_param"):
                u = [t.t for t in p.toks("UNAME")]
                cons[u[0]] = u[1:]
                for c in u[1:]:
                    if c not in CONSTRAINTS: self.err("E0201", p, f"unknown constraint {c}")
        params = [(p.toks("LNAME")[0].t, self.type(p.node("wide_type")), p.node("expr") is not None)
                  for p in (op.node("params").nodes("param") if op.node("params") else [])]
        ret = self.type(op.node("type")) if op.node("type") else UNIT
        errs = self.errset(op.node("error_set"))
        uses = self.capset(n.node("cap_set")) if n.rule == "signature" and n.node("cap_set") else frozenset()
        name = op.toks("LNAME")[0].t if op.toks("LNAME") else op.toks()[1].t
        r = prune(ret)
        local_ok = r[0] == "con" and (r[1] in self.w.caps or self.module in ("cell", "channel"))
        if not self.storable(ret) and not local_ok: self.err("E0403", op, f"{name} returns local-only {show(ret)}")
        return Sig(name, {p: (self.tparams[p], cons.get(p, [])) for p in names}, params, ret, errs, uses, pub, "fn", node, op.line)

    def errset(self, n):
        if n is None: return frozenset()
        out = set()
        for p in n.nodes("type_path"):
            name = p.text()
            if name in self.tparams: out.add("'" + name); continue
            name = self.upath(name, p, self.w.types)
            if self.is_error_type(name, n): out.add(name)
        return frozenset(out)

    def is_error_type(self, name, n):
        info = self.w.types.get(name)
        if info is None: self.err("E0201", n, f"unknown error type {name}"); return False
        ok = info["kind"] in ("record", "enum") and not info["params"]
        if ok:
            fs = info.get("fields") or [f for v in info.get("variants", {}).values() for f in v]
            ok = not any(self.has_fn(t) for _, t, _ in fs)
        if not ok: self.err("E0504", n, f"{name} cannot be an error type")
        return ok

    def has_fn(self, t, seen=()):
        t = prune(t)
        if isinstance(t, TV): return False
        if t[0] == "fn": return True
        if t[0] == "opt": return self.has_fn(t[1], seen)
        if t[0] == "rec": return any(self.has_fn(x, seen) for _, x in t[1])
        if t[0] != "con" or t[1] in seen: return False
        return any(self.has_fn(x, seen) for x in t[2]) or any(self.has_fn(x, seen + (t[1],)) for x in self.parts(t))

    def parts(self, t):
        """Types of the fields of a declared type, with its arguments filled in."""
        info = self.w.types.get(t[1])
        if not info: return []
        if info["kind"] == "type": return [info["base"]] if "base" in info else []
        m = dict(zip(info["params"], t[2]))
        fs = info.get("fields") if info["kind"] == "record" else [f for v in info.get("variants", {}).values() for f in v]
        return [self.subst(x, m) for _, x, _ in fs or []]

    def capset(self, n):
        if n.has("none"): return frozenset()
        out = set()
        for c in n.nodes("cap_name"):
            k = self.upath(c.text(), c, self.w.caps)
            if k not in self.w.caps: self.err("E0201", c, f"unknown capability {c.text()}")
            out.add(k)
        return frozenset(out)

    def type(self, n):
        if n.rule == "wide_type":
            first, more = n.node("type"), n.nodes("type_path")
            t = self.type(first)
            if not more: return t
            es = set(as_errs(t) or [])
            for p in more:
                if p.text() in self.tparams: es.add("'" + p.text()); continue
                k = self.upath(p.text(), p, self.w.types)
                if self.is_error_type(k, p): es.add(k)
            return ("errs", frozenset(es))
        if n.rule == "type":
            k = n.kids[0]
            if k.rule == "fn_type":
                ts = [self.type(x) for x in k.nodes("type")]
                cs = k.node("cap_set")
                return ("fn", tuple(ts[:-1]), ts[-1], self.errset(k.node("error_set")), self.capset(cs) if cs else None)
            t = self.type(k)
            if n.has("?"):
                if prune(t)[0] == "opt": self.err("E0101", n, "T?? cannot be written")
                return ("opt", t)
            return t
        if n.node("type_field"): return ("rec", tuple((f.node("fname").text(), self.type(f.node("type"))) for f in n.nodes("type_field")))
        if n.node("type"): return self.type(n.node("type"))
        name = n.node("type_path").text()
        args = [self.type(x) for x in n.nodes("wide_type")]
        if name in self.tparams: return ("param", name) if self.tparams[name] == "type" else ("errs", frozenset(["'" + name]))
        name = self.upath(name, n)
        if name in self.w.caps or name in BUILTIN or name in self.w.types:
            want = BUILTIN.get(name, len(self.w.types[name]["params"]) if name in self.w.types else 0)
            if len(args) != want: self.err("E0302", n, f"{name} takes {want} type arguments")
            for a in args:
                if not self.storable(a): self.err("E0403", n, f"{show(a)} cannot be a type argument")
            info = self.w.types.get(name)
            if info and info["kind"] == "type" and not info["node"].node("expr") and not info["node"].has("distinct"):
                return info["base"] if "base" in info else self.type(info["node"].node("type"))
            return con(name, *args)
        self.err("E0201", n, f"unknown type {name}")
        return TV()

    # ---- properties of types ------------------------------------------------------------------

    def storable(self, t):
        t = prune(t)
        if isinstance(t, TV): return True
        if t[0] == "fn": return t[4] is not None
        if t[0] == "con": return t[1] not in ("Cell", "Channel", "http.Upload") and t[1] not in self.w.caps and all(map(self.storable, t[2]))
        if t[0] == "opt": return self.storable(t[1])
        if t[0] == "rec": return all(self.storable(x) for _, x in t[1])
        return True

    def has(self, t, c, seen=()):
        """Section 4.6: does type t satisfy constraint c?"""
        t = prune(t)
        if isinstance(t, TV) or t == NEVER: return True
        if t[0] == "param": return c in self.cons.get(t[1], []) or (c == "Eq" and {"Ord", "Hash"} & set(self.cons.get(t[1], [])))
        if t[0] == "errs": return c in ("Eq", "Show", "Json")
        if t[0] == "fn": return False
        if t[0] == "opt": return self.has(t[1], c, seen) if c != "Row" else False
        if t[0] == "rec": return c not in ("Ord", "Row") and all(self.has(x, c, seen) for _, x in t[1])
        n, args = t[1], t[2]
        if n in ("Secret", "Cell", "Channel", "Sql", "Regex") or n in self.w.caps: return False
        if n in seen: return True
        info = self.w.types.get(n)
        if c == "Row": return self.scalar(t) or (info is not None and info["kind"] == "record" and all(self.scalar(x) for x in self.parts(t)))
        if n in BUILTIN:
            if n == "Float" and c == "Hash": return False
            if n in ("Map", "Set", "Bytes", "Unit") and c == "Ord": return False
            if n == "Map" and c == "Json" and self.base(args[0]) != STR: return False
            return all(self.has(a, c, seen) for a in args)
        return all(self.has(x, c, seen + (n,)) for x in self.parts(t))

    def scalar(self, t):
        t = prune(t)
        if isinstance(t, TV): return True
        if t[0] == "opt": t = prune(t[1])
        t = self.base(t, True)
        if isinstance(t, TV) or t[0] != "con": return isinstance(t, TV)
        info = self.w.types.get(t[1])
        return t[1] in SCALARS or bool(info and info["kind"] == "enum" and not any(info["variants"].values()))

    def base(self, t, through_distinct=False):
        t = prune(t)
        while not isinstance(t, TV) and t[0] == "con":
            info = self.w.types.get(t[1])
            if not info or info["kind"] != "type" or (info["distinct"] and not through_distinct): return t
            t = prune(info["base"])
        return t

    def is_distinct(self, t):
        t = prune(t)
        return not isinstance(t, TV) and t[0] == "con" and self.w.types.get(t[1], {}).get("distinct", False)

    def head(self, t):
        t = prune(t)
        return "?" if isinstance(t, TV) else t[1] if t[0] == "con" else t[0]

    def subst(self, t, m):
        t = prune(t)
        if isinstance(t, TV): return t
        k = t[0]
        if k == "param": return m.get(t[1], t)
        if k == "con": return con(t[1], *[self.subst(x, m) for x in t[2]])
        if k == "opt": return ("opt", self.subst(t[1], m))
        if k == "rec": return ("rec", tuple((n, self.subst(x, m)) for n, x in t[1]))
        if k == "errs": return ("errs", self.subst_errs(t[1], m))
        return ("fn", tuple(self.subst(x, m) for x in t[1]), self.subst(t[2], m), self.subst_errs(t[3], m), t[4])

    def subst_errs(self, es, m):
        out = set()
        for e in es:
            r = m.get(e[1:]) if isinstance(e, str) and e[0] == "'" else None
            out |= set(as_errs(r) or []) if r is not None else {e}
        return frozenset(out)

    # ---- unification and the six widenings of section 4.8 -------------------------------------

    def unify(self, a, b, trail=None):
        a, b = prune(a), prune(b)
        if a is b: return True
        if isinstance(a, TV) or isinstance(b, TV):
            v, t = (a, b) if isinstance(a, TV) else (b, a)
            if self.occurs(v, t): return False
            v.ref = t
            if trail is not None: trail.append(v)
            return True
        if "errs" in (a[0], b[0]):
            ea, eb = as_errs(a), as_errs(b)
            if ea is None or eb is None: return False
            return self.join_errs(ea, eb) or self.join_errs(eb, ea) or flat(ea) == flat(eb)
        if a[0] != b[0]: return False
        if a[0] in ("con", "param"):
            return a[1] == b[1] and (a[0] == "param" or len(a[2]) == len(b[2]) and all(self.unify(x, y, trail) for x, y in zip(a[2], b[2])))
        if a[0] == "opt": return self.unify(a[1], b[1], trail)
        if a[0] == "rec":
            da, db = dict(a[1]), dict(b[1])
            return da.keys() == db.keys() and all(self.unify(da[k], db[k], trail) for k in da)
        return (len(a[1]) == len(b[1]) and all(self.unify(x, y, trail) for x, y in zip(a[1], b[1]))
                and self.unify(a[2], b[2], trail) and flat(a[3]) == flat(b[3]) and a[4] == b[4])

    def join_errs(self, ea, eb):
        """If ea is one open set, let it become eb."""
        evs = [e for e in ea if isinstance(e, EV)]
        if len(ea) != 1 or not evs: return False
        ev = evs[0]
        if not flat(ea) <= flat(eb) or ev.bound is not None and flat(eb) != ev.bound: return False
        ev.bound = flat(eb); ev.members |= set(flat(eb))
        return True

    def occurs(self, v, t):
        t = prune(t)
        if t is v: return True
        if isinstance(t, TV): return False
        kids = t[2] if t[0] == "con" else [t[1]] if t[0] == "opt" else [x for _, x in t[1]] if t[0] == "rec" else \
            list(t[1]) + [t[2]] if t[0] == "fn" else []
        return any(self.occurs(v, x) for x in kids)

    def trial(self, a, b):
        trail = []
        if self.unify(a, b, trail): return True
        for v in trail: v.ref = None
        return False

    def fits(self, a, want, outer=True):
        """Is a value of type `a` accepted where `want` is expected?"""
        if self.trial(a, want): return True
        a, want = prune(a), prune(want)
        if a == NEVER: return True
        if isinstance(a, TV) or isinstance(want, TV): return False
        if outer and want[0] == "opt" and a[0] != "opt": return self.fits(a, want[1], False)
        ea, ew = as_errs(a), as_errs(want)
        if want[0] == "errs" and ea is not None and ew is not None: return flat(ea) <= flat(ew)
        if a[0] == "fn" and want[0] == "fn":
            if len(a[1]) != len(want[1]): return False
            if want[4] is not None and (a[4] is None or not self.allowed(a[4], want[4])): return False
            for e in flat(a[3]) - flat(want[3]):
                if not self.grow(want[3], e): return False
            return all(self.fits(x, y, False) for x, y in zip(want[1], a[1])) and self.fits(a[2], want[2], False)
        if a[0] == "con":
            if want[0] == "con" and a[1] == want[1] and a[1] in ("List", "Set", "Map"):
                return all(self.fits(x, y, False) for x, y in zip(a[2], want[2]))
            info = self.w.types.get(a[1])
            if info and info["kind"] == "type" and not info["distinct"]: return self.fits(info["base"], want, outer)
        if a[0] == "opt" and want[0] == "opt": return self.fits(a[1], want[1], False)
        if a[0] == "rec" and want[0] == "rec":
            da, dw = dict(a[1]), dict(want[1])
            return da.keys() == dw.keys() and all(self.fits(da[k], dw[k], False) for k in da)
        return False

    def grow(self, errs, e):
        for ev in errs:
            if isinstance(ev, EV):
                if ev.bound is not None and e not in ev.bound: return False
                ev.members.add(e)
                return True
        return False

    def allowed(self, used, given):
        return not (self.effects(used) - self.effects(given))

    def effects(self, uses):
        out = set(uses)
        if out - IMPLIES_TIMING: out.add("Timing")
        return out

    def want(self, got, want, node, what="value"):
        if not self.fits(got, want):
            g, w = prune(got), prune(want)
            if not isinstance(g, TV) and not isinstance(w, TV) and g[0] == w[0] == "fn" and w[4] is not None:
                if g[4] is None: return self.err("E0403", node, "an open function cannot be kept as a function value")
                if not self.allowed(g[4], w[4]):
                    return self.err("E0601", node, f"uses {', '.join(sorted(self.effects(g[4]) - self.effects(w[4])))}, which is not allowed here")
            self.err("E0302", node, f"{what}: expected {show(want)}, found {show(got)}")

    # ---- names --------------------------------------------------------------------------------

    def bind(self, name, t, node, var=False, local=False):
        if name == "_": return
        if self.lookup(name)[0]: self.err("E0203", node, f"{name} is already bound")
        self.scope.names[name] = {"type": t, "var": var, "local": local or not self.storable(t)}

    def lookup(self, name):
        s, barriers = self.scope, []
        while s:
            if name in s.names: return s.names[name], barriers
            if s.barrier: barriers.append(s.barrier)
            s = s.up
        return None, barriers

    def local(self, name, node):
        b, barriers = self.lookup(name)
        if not b: return None
        if b["var"] and barriers: self.err("E0402", node, f"{name} is a var outside this {barriers[0]}")
        if b["local"] and "capped" in barriers: self.err("E0403", node, f"{name} is local-only and cannot be captured here")
        return b["type"]

    # ---- effects and errors -------------------------------------------------------------------

    def use(self, caps): self.frames[-1].uses[-1] |= set(caps)

    def leave(self, errs, node):
        """`?` or `fail`: the errors leave the innermost function or closure."""
        f = self.frames[-1]
        if f.branch: f.left = True
        if f.kind == "contract": return self.err("E0702", node, "a contract cannot fail")
        f.errs |= flat(errs)
        if f.fixed is None: f.ev.members |= set(errs)
        else:
            for e in flat(errs) - flat(f.fixed):
                if not self.grow(f.fixed, e):
                    self.err("E0502", node, f"can fail with {e.strip(chr(39))}, which the signature omits")

    # ---- checking whole items -----------------------------------------------------------------

    def maintain(self, nodes):
        """Section 5.4: `!` and `uses` of private functions are the least fixed point over their bodies (N13)."""
        fns = [n.kids[-1] for n in nodes if n.rule == "item" and n.kids[-1].rule == "fn_decl" and not n.kids[-1].has("pub")]
        fns = [(d, self.find_sig(d)) for d in fns]
        self.declared = {id(s): (s.errs, s.uses) for _, s in fns}
        for _, s in fns: s.errs, s.uses = frozenset(), frozenset()
        keep, changed = self.diags, True
        while changed:
            changed = False
            for d, s in fns:
                self.diags = []
                f = self.check_fn(d)
                uses = f.uses[0] - {"Timing"} if f.uses[0] - IMPLIES_TIMING else f.uses[0]
                new = (s.errs | f.errs, frozenset((s.uses | uses) - ({"Timing"} if (s.uses | uses) - IMPLIES_TIMING else set())))
                if new != (s.errs, s.uses): (s.errs, s.uses), changed = new, True
        self.diags = keep
        for d, s in fns:
            if (s.errs, s.uses) != self.declared[id(s)]:
                e = show(("errs", s.errs)) if s.errs else ""
                self.err("N13", d, f"signature of {s.name} becomes: " + (f"! {e} " if e else "") + (f"uses {', '.join(sorted(map(disp, s.uses)))}" if s.uses else "") or "no clauses")

    def check_public(self, nodes):
        """E0206: what a `pub` declaration mentions must be `pub` too."""
        private = {k for k, i in self.w.types.items() if not i["pub"] and any(i.get("node") in n.kids for n in nodes)}
        for n in nodes:
            d = n.kids[-1]
            if d.rule in ("test_decl", "const_decl") or not (n.has("pub") or d.has("pub")): continue
            todo = [d.node("signature")] if d.rule == "fn_decl" else d.nodes()
            while todo:
                x = todo.pop()
                if x.rule == "type_path" and (x.text() in private or self.q(x.text()) in private):
                    self.err("E0206", x, f"{x.text()} is private but appears in a pub declaration")
                if x.rule != "expr": todo += x.nodes()

    def check_items(self, nodes):
        for it in nodes:
            d = it.kids[-1] if it.rule == "item" else it
            if d.rule == "fn_decl": self.check_fn(d)
            elif d.rule == "test_decl": self.check_test(d)
            elif d.rule in ("type_decl",) and d.node("expr"): self.check_where(d)
            elif d.rule == "const_decl":
                self.cons = {}; self.enter_frame("contract")
                ct = self.w.consts[self.q(d.toks("CNAME")[0].t)]["type"]
                self.want(self.val(d.node("expr"), ct), ct, d)
                self.frames.pop()

    def enter_frame(self, kind, ret=None, fixed=None, ev=None):
        self.frames.append(Frame(kind, ret, fixed, ev)); return self.frames[-1]

    def check_where(self, d):
        self.cons = {}
        f = self.enter_frame("contract"); self.push()
        self.bind("it", self.w.types[self.q(d.toks("UNAME")[0].t)]["base"], d)
        self.want(self.val(d.node("expr"), BOOL), BOOL, d, "predicate")
        if f.uses[-1]: self.err("E0702", d, "a predicate cannot use capabilities")
        self.pop(); self.frames.pop()

    def find_sig(self, d):
        op = d.node("signature").node("op_sig")
        name = op.toks("LNAME")[0].t
        for s in list(self.w.fns.values()) + list(self.w.methods.values()) + [x for m in self.w.mods.values() for x in m.values()]:
            if s.node is d: return s
        raise KeyError(name)

    def check_fn(self, d):
        s = self.find_sig(d)
        self.tparams = {p: k for p, (k, _) in s.tparams.items()}
        self.cons = {p: c for p, (_, c) in s.tparams.items()}
        self.scope = Scope()
        for n, t, _ in s.params: self.bind(n, t, d)
        for c in d.nodes("contract"):
            f = self.enter_frame("contract"); self.push("capped")
            if c.has("ensures"): self.bind("result", s.ret, c)
            self.want(self.val(c.node("expr"), BOOL), BOOL, c, "contract")
            if f.uses[-1]: self.err("E0702", c, "a contract cannot use capabilities")
            self.pop(); self.frames.pop()
        f = body = self.enter_frame("fn", s.ret, s.errs)
        f.tail = getattr(self, "declared", {}).get(id(s), (s.errs,))[0]
        t = self.block(d.node("block"), s.ret)
        self.want(t, s.ret, d, f"result of {s.name}")
        self.frames.pop()
        used, given = self.effects(f.uses[0]), self.effects(s.uses)
        more = used - given
        if more - IMPLIES_TIMING: more -= {"Timing"}
        if more: self.err("E0610", d, f"{s.name} also uses {', '.join(sorted(map(disp, more)))}")
        stale = {u for u in s.uses if u not in used} | {e.strip("'") for e in flat(s.errs) - f.errs}
        if stale: self.err("N13", d, f"{s.name}: nothing in the body needs {', '.join(sorted(stale))}")
        if "Timing" in s.uses and set(s.uses) - IMPLIES_TIMING: self.err("N13", d, f"{s.name}: Timing is implied")
        for e in (d.node("examples").nodes("example") if d.node("examples") else []):
            f = self.enter_frame("fn", BOOL, None, EV()); self.scope = Scope()
            self.outcome(e, example=True)
            if f.uses[-1]: self.err("E0702", e, "an example cannot use capabilities")
            self.frames.pop()
        return body

    def check_test(self, d):
        self.cons = {}; self.scope = Scope()
        self.enter_frame("test", UNIT, None, EV())
        have = self.bindings(d.node("cap_bindings")) if d.node("cap_bindings") else set()
        self.want(self.block(d.node("block"), UNIT), UNIT, d, "test body")
        f = self.frames.pop()
        missing = f.uses[-1] - have - IMPLIES_TIMING
        if missing: self.err("E0904", d, f"the test does not supply {', '.join(sorted(missing))}")

    def check_stmts(self, stmts, env=()):
        """A fragment of a body, as in section 5.2 and Appendix A."""
        self.cons = {}; self.scope = Scope()
        for n, t in env: self.bind(n, t, 0)
        f = self.enter_frame("test", None, None, EV())
        for st in stmts: self.stmt(st, False, None)
        self.frames.pop()
        return f

    # ---- statements ---------------------------------------------------------------------------

    def push(self, barrier=None): self.scope = Scope(self.scope, barrier)
    def pop(self): self.scope = self.scope.up

    def block(self, b, exp, scope=True):
        if scope: self.push()
        stmts, t, never = b.nodes("stmt"), UNIT, False
        for i, st in enumerate(stmts):
            t = self.stmt(st, i == len(stmts) - 1, exp)
            never |= prune(t) == NEVER
        if scope: self.pop()
        return NEVER if never else t

    def stmt(self, st, last, exp):
        s = st.kids[0]
        if getattr(s, "rule", None) == "expr":
            t = self.tail(s, exp) if last else self.val(s, None)
            if not last and not self.fits(t, UNIT): self.err("E0305", s, f"a {show(t)} is ignored")
            return t
        if not hasattr(s, "rule"):
            if not self.frames[-1].loop: self.err("E0801", st, f"{s.t} outside a loop")
            return NEVER
        if s.rule == "let_stmt":
            e, p = s.node("expr"), s.node("pattern")
            if s.node("wide_type"):
                t = self.type(s.node("wide_type"))
                self.want(self.val(e, t), t, s, "let")
            else: t = self.val(e, None, let=True)
            pat = self.pattern(p, t)
            if self.missing([pat], t): self.err("E0304", s, "a let pattern must always match")
        elif s.rule == "var_stmt":
            t = self.type(s.node("type")) if s.node("type") else None
            got = self.val(s.node("expr"), t)
            if t: self.want(got, t, s, "var")
            t = t or got
            if not self.storable(t): self.err("E0403", s, f"a var cannot hold local-only {show(t)}")
            self.bind(s.toks("LNAME")[0].t, t, s, var=True)
        elif s.rule == "assign": self.assign(s)
        elif s.rule == "for_stmt":
            t = self.elem(self.val(s.node("expr"), None), s)
            self.push(); self.frames[-1].loop += 1
            if self.missing([self.pattern(s.node("pattern"), t)], t): self.err("E0304", s, "a for pattern must always match")
            self.want(self.block(s.node("block"), UNIT), UNIT, s, "loop body")
            self.frames[-1].loop -= 1; self.pop()
        elif s.rule == "while_stmt":
            self.push(); self.frames[-1].loop += 1
            self.condition(s.node("condition"))
            self.want(self.block(s.node("block"), UNIT), UNIT, s, "loop body")
            self.frames[-1].loop -= 1; self.pop()
        elif s.rule == "assert_stmt": self.outcome(s)
        return UNIT

    def outcome(self, n, example=False):
        o = n.node("outcome")
        t, e = self.raw(n.node("expr"), None if o else BOOL)
        if o and o.node("pattern"):
            if not e: self.err("E0503", n, "this cannot fail")
            self.push(); self.pattern(o.node("pattern"), ("errs", frozenset(e or []))); self.pop()
        elif o is None:
            if e: self.err("E0501", n, "the error of this call is not handled")
            self.want(t, BOOL, n, "assertion")

    def assign(self, s):
        pl, op = s.node("place"), s.toks("P")[0].t
        name = pl.toks("LNAME")[0].t
        b, _ = self.lookup(name)
        if not b: return self.err("E0201", s, f"unknown name {name}")
        if not b["var"]: self.err("E0401", s, f"{name} is not a var")
        t = self.local(name, s)
        steps = [k for k in pl.kids[1:] if not (hasattr(k, "t") and k.t in ".[]")]
        for k in steps:
            if self.is_refined(t): self.err("E0405", s, f"part of a refined {show(t)} is changed")
            if k.rule == "fname": t = self.field_type(t, k.text(), s) or TV()
            else:
                self.want(self.val(k, INT), INT, s, "index")
                if self.head(t) != "List": self.err("E0302", s, "only lists have places by index")
                t = prune(t)[2][0] if self.head(t) == "List" else TV()
        if op == "=": self.want(self.val(s.node("expr"), t), t, s, "assignment")
        else:
            got = self.binary(op[0], t, None, s, right=s.node("expr"))
            self.want(got, t, s, "assignment")

    def is_refined(self, t):
        t = prune(t)
        i = self.w.types.get(t[1]) if not isinstance(t, TV) and t[0] == "con" else None
        return bool(i and i["kind"] == "type")

    def elem(self, t, node):
        t = self.base(t)
        h = self.head(t)
        if h in ("List", "Set"): return t[2][0]
        if h == "Map": return ("rec", (("key", t[2][0]), ("value", t[2][1])))
        if h == "Channel": self.use({"State", "Timing"}); return t[2][0]
        self.err("E0302", node, f"cannot loop over {show(t)}"); return TV()

    def condition(self, c):
        if c.node("pattern"):
            t = prune(self.val(c.node("expr"), None))
            if isinstance(t, TV) or t[0] != "opt": self.err("E0302", c, f"`let` in a condition needs an optional, found {show(t)}"); t = ("opt", TV())
            self.pattern(c.node("pattern"), t[1])
        else: self.want(self.val(c.node("expr"), BOOL), BOOL, c, "condition")

    # ---- expressions --------------------------------------------------------------------------

    def tail(self, n, exp):
        """The last expression of a block. A missing `?` is filled in if the signature allows its errors (N14)."""
        t, e = self.raw(n, exp)
        f = self.frames[-1]
        if e and f.kind in ("fn", "lam") and (f.tail is None or any(isinstance(x, EV) for x in f.tail) or flat(e) <= flat(f.tail)):
            self.err("N14", n, "`?` is added to this last call")
            self.leave(e, n)
        elif e: self.err("E0501", n, f"may fail with {show(('errs', e))}; use ? or else")
        return t

    def val(self, n, exp, let=False):
        """Type of an expression that must not be fallible."""
        t, e = self.raw(n, exp, let)
        if e: self.err("E0501", n, f"may fail with {show(('errs', e))}; use ? or else")
        return t

    def raw(self, n, exp, let=False):
        r = n.rule
        if r == "expr":
            k = n.kids[0]
            if k.rule == "lambda": return self.lam(k, exp, let), None
            if k.rule == "return_expr":
                f = self.frames[-1]
                if f.branch: self.err("E0801", n, "return cannot leave a parallel branch")
                got = self.val(k.node("expr"), f.ret) if k.node("expr") else UNIT
                if f.ret is not None: self.want(got, f.ret, n, "return")
                return NEVER, None
            if k.rule == "fail_expr":
                t = self.val(k.node("expr"), None)
                es = as_errs(t)
                if es is None or not all(isinstance(e, EV) or e[0] == "'" or self.is_error_type(e, n) for e in es):
                    self.err("E0504", n, f"{show(t)} is not an error type")
                else: self.leave(es, n)
                return NEVER, None
            if n.node("handler"): return self.handle(k, n.node("handler"), exp), None
            return self.raw(k, exp, let)
        if r == "postfix_expr": return self.postfix(n, exp, let)
        if r in ("or_expr", "and_expr"):
            if len(n.kids) == 1: return self.raw(n.kids[0], exp, let)
            for k in n.nodes(): self.want(self.val(k, BOOL), BOOL, n, "operand")
            return BOOL, None
        if r in ("cmp_expr", "range_expr", "add_expr", "mul_expr"):
            ks = n.kids
            if len(ks) == 1: return self.raw(ks[0], exp, let)
            t, i = None, 1
            lit = self.is_number(ks[0]) and not self.is_number(ks[2])
            hint = exp if r in ("add_expr", "mul_expr") else None
            if lit:
                rt = self.val(ks[2], None)
                t = self.binary(ks[1].t, self.val(ks[0], self.base(rt) if self.same_type_op(ks[1].t, rt) else None), rt, n); i = 3
            else: t = self.val(ks[0], hint if hint is not None and self.is_number(ks[0]) else None)
            while i < len(ks): t = self.binary(ks[i].t, t, None, n, right=ks[i + 1]); i += 2
            return t, None
        if r == "unary_expr":
            if len(n.kids) == 1: return self.raw(n.kids[0], exp, let)
            if n.kids[0].t == "!": self.want(self.val(n.kids[1], BOOL), BOOL, n, "operand"); return BOOL, None
            t = self.val(n.kids[1], None if self.is_refined(exp) else exp) if exp is not None else self.val(n.kids[1], None)
            if self.is_refined(exp) and self.is_number(n.kids[1]): self.literal_ok(-int(n.kids[1].text().replace("_", "")), exp, n); return exp, None
            if self.base(t) not in (INT, FLOAT, DECIMAL, DURATION): self.err("E0302", n, f"cannot negate {show(t)}")
            return self.base(t), None
        raise NotImplementedError(r)

    def is_number(self, n):
        while hasattr(n.kids[0], "rule") and len(n.kids) == 1 or n.rule == "unary_expr" and n.has("-"): n = n.kids[-1]
        return n.rule == "literal" and n.kids[0].k in ("INT", "FLOAT")

    def same_type_op(self, op, other): return not (op == "*" and self.base(other) == DURATION)

    def binary(self, op, a, b, n, right=None):
        if b is None:
            lit = self.is_number(right)
            b = self.val(right, self.base(a) if lit and self.same_type_op(op, a) else None)
        x, y = self.base(a), self.base(b)
        opt = any(not isinstance(t, TV) and t[0] == "opt" for t in (x, y))
        bad = lambda: (self.err("E0302", n, f"{show(a)} {op} {show(b)} is not defined" + ("; unwrap the optional first, with `else { .. }` or `if let`" if opt else "")), TV())[1]
        if op in ("==", "!=", "<", "<=", ">", ">="):
            if not (self.trial(a, b) or self.trial(x, y)): return (bad(), BOOL)[1]
            need = "Eq" if op in ("==", "!=") else "Ord"
            if not self.has(a, need): self.err("E0306", n, f"{show(a)} has no {need}")
            return BOOL
        if op in ("..", "..="): return con("List", INT) if x == y == INT else bad()
        if x == NEVER or y == NEVER: return y if x == NEVER else x
        if isinstance(x, TV) or isinstance(y, TV):
            self.err("E0303", n, "the type of an operand is not known"); return TV()
        if op == "/" and x == y == INT: self.err("E0307", n, "/ on Int"); return INT
        same = {"+": (INT, FLOAT, DECIMAL, STR, DURATION), "-": (INT, FLOAT, DECIMAL, DURATION), "*": (INT, FLOAT, DECIMAL), "/": (FLOAT, DECIMAL)}[op]
        if x == y and x in same: return x
        if op == "-" and x == y == INSTANT: return DURATION
        if op in "+-" and (x, y) == (INSTANT, DURATION): return INSTANT
        if op == "*" and (x, y) == (DURATION, INT): return DURATION
        return bad()

    def handle(self, k, h, exp):
        t, e = self.raw(k, exp)
        name = h.toks("LNAME")[0].t if h.toks("LNAME") else None
        pt = prune(t)
        self.push()
        self.modes[id(h)] = "error" if e else "optional"
        if e:
            if name is None and not isinstance(pt, TV) and pt[0] == "opt":
                self.err("E0501", h, "this call can fail and can also give none: handle the error with else e or else _, then none with a second else")
            elif name is None: self.err("N19", h, "`else` becomes `else _`, which discards the error")
            else: self.bind(name, ("errs", frozenset(e)), h)
            inner = t
        elif not isinstance(pt, TV) and pt[0] == "opt":
            if name is not None: self.err("E0503", h, "an optional carries no error to name")
            inner = pt[1]
        else: self.err("E0503", h, "this value is always there"); inner = t
        got = self.block(h.node("block"), exp if exp is not None else inner)
        self.pop()
        if prune(got) == NEVER: return inner
        if exp is not None and self.fits(inner, exp) and self.fits(got, exp): return exp
        self.want(got, inner, h, "else block")
        return inner

    def lam(self, n, exp, let=False):
        exp = prune(exp) if exp is not None else None
        ps = [(x.toks("LNAME")[0].t, self.type(x.node("type")) if x.node("type") else None) for x in n.nodes("lparam")]
        if n.toks("LNAME"): ps = [(n.toks("LNAME")[0].t, None)]
        if exp is None and let: exp = ("fn", tuple(t or TV() for _, t in ps), TV(), frozenset([EV()]), None)
        if exp is None or isinstance(exp, TV) or exp[0] == "opt" and (exp := prune(exp[1])) is None or exp[0] != "fn":
            self.err("E0303", n, "a lambda needs a declared function type here"); return TV()
        if len(ps) != len(exp[1]): self.err("E0302", n, f"expected a function with {len(exp[1])} parameters"); return exp
        capped = exp[4] is not None
        self.modes[id(n)] = "capped" if capped else "open"
        f = self.enter_frame("lam", exp[2], exp[3])
        self.push("capped" if capped else "closure")
        for (name, t), want in zip(ps, exp[1]):
            if t is not None: self.want(want, t, n, f"parameter {name}")
            self.bind(name, t or want, n)
        body = n.node("block") or n.node("expr")
        got = self.block(body, exp[2], scope=False) if body.rule == "block" else self.tail(body, exp[2])
        self.want(got, exp[2], n, "result of the closure")
        self.pop(); self.frames.pop()
        if capped:
            over = self.effects(f.uses[0]) - self.effects(exp[4])
            if over: self.err("E0601", n, f"a closure limited to `uses {', '.join(sorted(exp[4])) or 'none'}` also uses {', '.join(sorted(over))}")
        elif self.frames: self.use(f.uses[0])
        return exp

    def postfix(self, n, exp, let):
        prim, suf = n.kids[0], n.kids[1:]
        k, i = prim.kids[0], 0
        last = lambda j: exp if j == len(suf) or (j == len(suf) - 1 and suf[j].has("?")) else None
        ref = None                                   # ("sig", Sig, self type) | ("type", name) | ("val", t, errs)
        if hasattr(k, "t") and len(prim.kids) == 1:
            if k.k == "LNAME":
                t = self.local(k.t, n)
                if t is not None: ref = ("val", t, None)
                elif suf and suf[0].has("."):
                    m = suf[0].kids[1].text() if hasattr(suf[0].kids[1], "rule") else suf[0].kids[1].t
                    i = 1
                    key = self.modkey(k.t, n)
                    if f"{key}.{m}" in self.w.types or f"{key}.{m}" in self.w.caps:
                        ref = ("type", f"{key}.{m}"); self.visible(ref[1], self.w.types.get(ref[1]) or self.w.caps[ref[1]], ref[1], n)
                    elif f"{key}.{m}" in self.w.consts:
                        c = self.w.consts[f"{key}.{m}"]; ref = ("val", c["type"], None); self.visible(m, c, m, n)
                    elif m in self.w.mods.get(key, {}): ref = ("sig", self.w.mods[key][m], None); self.visible(m, ref[1], m, n)
                    if ref is not None: self.res[id(k)] = ("qual", key)
                elif self.module in self.w.user and k.t in self.w.mods.get(self.module, {}):
                    ref = ("sig", self.w.mods[self.module][k.t], None); self.res[id(k)] = ("own", self.module)
                elif k.t in self.w.fns: ref = ("sig", self.w.fns[k.t], None)
                if ref is None:
                    if i: self.err("E0201", n, f"no {suf[0].kids[1].text()} in module {k.t}" + self.closest(suf[0].kids[1].text(), self.w.mods.get(self.modkey(k.t, n), {})))
                    else: self.err("E0201", n, f"unknown name {k.t}")
                    return TV(), None
            elif k.k == "UNAME":
                name = self.upath(k.t, n)
                if name not in self.w.types and name not in self.w.caps and name not in BUILTIN:
                    self.err("E0201", n, f"unknown name {k.t}"); return TV(), None
                ref = ("type", name); self.res[id(k)] = name
            elif k.k == "CNAME":
                name = self.q(k.t) if self.q(k.t) in self.w.consts else k.t
                if name not in self.w.consts: self.err("E0201", n, f"unknown constant {k.t}"); return TV(), None
                ref = ("val", self.w.consts[name]["type"], None); self.res[id(k)] = name
        if ref is None: ref = ("val", self.primary(prim, last(0)), None)
        while i < len(suf):
            s = suf[i]; i += 1
            if s.has("("): ref = self.call(ref, s.node("args"), last(i), s); continue
            if s.has("?"):
                if ref[0] != "val" or not ref[2] or not flat(ref[2]): self.err("E0503", s, "? on something that cannot fail")
                else: self.leave(ref[2], s)
                ref = ("val", self.value(ref, n), None); continue
            if ref[0] == "type":
                ref = self.member(ref[1], s.kids[1].text() if hasattr(s.kids[1], "rule") else s.kids[1].t, s); continue
            if ref[0] == "val" and ref[2]: self.err("E0501", s, f"may fail with {show(('errs', ref[2]))}; use ? or else")
            t = self.value(ref, n)
            if s.has("["):
                self.want(self.val(s.node("expr"), INT), INT, s, "index")
                b = self.base(t)
                if self.head(b) != "List": self.err("E0302", s, f"{show(t)} has no [ ]"); return TV(), None
                ref = ("val", b[2][0], None); continue
            name = s.kids[1].text() if hasattr(s.kids[1], "rule") else s.kids[1].t
            ft = self.field_type(t, name)
            if ft is not None: ref = ("val", ft, None); continue
            ref = self.method(t, name, n, s, i == 1)
        if ref[0] == "sig":                          # a function used as a value
            s = ref[1]
            m = {p: self.fresh(kind) for p, (kind, _) in s.tparams.items()}
            t = ("fn", tuple(self.subst(p, m) for _, p, _ in s.params), self.subst(s.ret, m), self.subst_errs(s.errs, m), s.uses)
            w = prune(exp) if exp is not None else None
            is_open = w is not None and not isinstance(w, TV) and w[0] == "fn" and w[4] is None
            self.modes[id(n)] = "open" if is_open else "capped"
            if is_open: self.use(s.uses)
            return t, None
        if ref[0] == "variant": return self.call(ref, None, exp, n)[1], None
        if ref[0] == "type": self.err("E0302", n, f"{ref[1]} is a type, not a value"); return TV(), None
        return self.value(ref, n), (ref[2] if ref[2] and flat(ref[2]) else None)

    def fresh(self, kind): return TV() if kind == "type" else ("errs", frozenset([EV()]))

    def value(self, ref, n):
        if ref[0] == "val": return ref[1]
        self.err("E0302", n, "a value is needed here"); return TV()

    def field_type(self, t, name, node=None):
        b = self.base(t)
        if isinstance(b, TV): return None
        if b[0] == "rec": r = dict(b[1]).get(name)
        else:
            info = self.w.types.get(b[1]) if b[0] == "con" else None
            r = None
            if info and info["kind"] == "record":
                r = next((self.subst(x, dict(zip(info["params"], b[2]))) for f, x, _ in info["fields"] if f == name), None)
        if r is None and node is not None: self.err("E0202", node, f"{show(t)} has no field {name}")
        return r

    def member(self, name, m, node):
        info = self.w.types.get(name)
        if name in self.w.caps:
            s = self.w.caps[name]["ops"].get(m)
            if s: return ("sig", s, None)
        elif info and info["kind"] == "enum" and m in info["variants"]: return ("variant", name, m)
        elif info and info["kind"] == "type" and m == "from": return ("from", name)
        self.err("E0202", node, f"{name} has no member {m}")
        return ("val", TV(), None)

    def method(self, t, name, n, node, direct):
        pt = prune(t)
        if isinstance(pt, TV): self.err("E0303", node, f"the type before .{name} is not known"); return ("val", TV(), None)
        if self.is_distinct(pt) and name == "value":
            return ("sig", Sig("value", {}, [("self", pt, False)], self.w.types[pt[1]]["base"], frozenset(), frozenset()), pt)
        if name == "show" and self.has(pt, "Show"): return ("sig", Sig("show", {}, [("self", pt, False)], STR, frozenset(), frozenset()), pt)
        b = self.base(pt)
        info = self.w.types.get(self.head(b))
        if name == "name" and info and info["kind"] == "enum": return ("sig", Sig("name", {}, [("self", pt, False)], STR, frozenset(), frozenset()), pt)
        if name == "sum" and self.head(b) == "List":
            e = self.base(b[2][0])
            if e not in (INT, FLOAT, DECIMAL, DURATION): self.err("E0302", node, f"cannot sum {show(b)}")
            return ("sig", Sig("sum", {}, [("self", pt, False)], e, frozenset(), frozenset()), pt)
        s = self.w.methods.get((self.head(b), name)) or self.w.methods.get((self.head(pt), name))
        if name in MUTATING.get(self.head(b), ()):
            p = n.kids[0].kids[0]
            bound = self.lookup(p.t)[0] if hasattr(p, "t") and p.k == "LNAME" else None
            if not bound or not bound["var"]: self.err("E0401", node, f".{name} needs a var")
            elif self.is_refined(pt): self.err("E0405", node, f".{name} changes part of a refined {show(pt)}")
        if s: self.visible(name, s, name, node)
        if not s:
            own = {m: x for (h, m), x in self.w.methods.items() if h == self.head(b)}
            self.err("E0202", node, f"{show(t)} has no function {name}" + self.closest(name, own)); return ("val", TV(), None)
        return ("sig", s, b)

    def closest(self, name, table):
        import difflib
        hits = difflib.get_close_matches(name, table, 2, 0.5)
        return "; closest: " + "; ".join(describe(table[h]) for h in hits) if hits else ""

    # ---- calls --------------------------------------------------------------------------------

    def call(self, ref, args, exp, node):
        al = args.nodes("arg") if args else []
        if ref[0] == "from":
            info = self.w.types[ref[1]]
            t = con(ref[1])
            if len(al) != 1: self.err("E0308", node, "from takes one argument"); return ("val", t, None)
            e = al[0].node("expr")
            self.fills[id(args)] = ["value"]
            if self.is_number(e) or self.is_string(e):
                self.want(self.val(e, info["base"]), info["base"], node, "from")
                self.literal_ok(self.const(e), t, node)
                return ("val", t, None)
            self.want(self.val(e, info["base"]), info["base"], node, "from")
            return ("val", t, frozenset(["RefineError"]) if info["where"] else None)
        if ref[0] == "val":
            t = prune(ref[1])
            if isinstance(t, TV): return ("val", TV(), None)          # a follow-on error
            if t[0] != "fn": self.err("E0302", node, f"{show(t)} cannot be called"); return ("val", TV(), None)
            if t[4] is not None: self.use(self.effects(t[4]))
            s = Sig("function value", {}, [(f"#{i}", p, False) for i, p in enumerate(t[1])], t[2], t[3], frozenset())
            return self.apply(s, None, al, args, exp, node)
        if ref[0] == "sig":
            s = ref[1]
            self.use(self.effects(s.uses))
            return self.apply(s, ref[2], al, args, exp, node)
        name = ref[1]
        if name in self.w.caps:                       # Rates(usd: ..)
            params = []
            for op, s in self.w.caps[name]["ops"].items():
                params.append((op, ("fn", tuple(p for _, p, _ in s.params), s.ret, s.errs, None), False))
            return self.apply(Sig(name, {}, params, con(name), frozenset(), frozenset(), kind="ctor"), None, al, args, exp, node)
        info = self.w.types.get(name)
        if not info or info["kind"] == "type" or (info["kind"] == "enum" and ref[0] != "variant"):
            hint = f"; a value is built with {name}.from(..)" if info and info["kind"] == "type" else f"; write {name}.Variant(..)" if info else ""
            self.err("E0302", node, f"{name} cannot be called{hint}"); return ("val", TV(), None)
        fields = info["variants"][ref[2]] if ref[0] == "variant" else info["fields"]
        tps = {p: ("error" if name == "Result" and p == "E" else "type", []) for p in info["params"]}
        kind = "variant" if ref[0] == "variant" else "ctor"
        t = con(name, *[("param", p) if tps[p][0] == "type" else ("errs", frozenset(["'" + p])) for p in info["params"]])
        return self.apply(Sig(name, tps, fields, t, frozenset(), frozenset(), kind=kind), None, al, args, exp, node)

    def apply(self, s, self_t, al, args, exp, node):
        m = {p: self.fresh(k) for p, (k, _) in s.tparams.items()}
        params = [(n, self.subst(t, m), d) for n, t, d in s.params]
        if self_t is not None:
            self.want(self_t, params[0][1], node, "receiver"); params = params[1:]
        ret, errs = self.subst(s.ret, m), self.subst_errs(s.errs, m)
        filled, spread, order = {}, False, []
        for i, a in enumerate(al):
            e, label = a.node("expr"), a.node("fname")
            if a.has(".."):
                spread = True; self.want(self.val(e, ret), ret, a, "copied value"); order.append(".."); continue
            if label: name = label.text()
            else:
                name = next((n for n, _, _ in params if n not in filled), None)
                v = e.text()
                other = next((t for n, t, _ in params if n == v and n != name), None)
                mine = next((t for n, t, _ in params if n == name), None)
                if other is not None and mine is not None and self.lookup(v)[0] and self.trial(other, mine):
                    self.err("E0309", a, f"{v} is passed as {name}")
                if i > 0 and s.kind in ("fn", "op", "variant") and not (name or "#").startswith("#"):
                    self.err("N09", a, f"the canonical form labels this argument `{name}:`")
            order.append(name)
            if name in filled or not any(n == name for n, _, _ in params):
                self.err("E0308", a, f"{s.name} takes no further argument {name or i + 1}: {describe(s)}"); continue
            filled[name] = e
        self.fills[id(args)] = order
        for n, _, d in params:
            if n not in filled and not d and not spread: self.err("E0301", node, f"{s.name} needs {n}: {describe(s)}")
        types = {n: t for n, t, _ in params}
        seq = [(n, e) for n, e in filled.items() if not self.is_lambda(e)]
        for n, e in seq: self.want(self.val(e, types[n]), types[n], e, f"argument {n}")
        if exp is not None and self.open_type(ret): self.trial(ret, exp)
        for n, e in filled.items():
            if self.is_lambda(e): self.want(self.val(e, types[n]), types[n], e, f"argument {n}")
        self.delayed(s, m, node)
        return ("val", ret, errs if flat(errs) or not errs else None)

    def delayed(self, s, m, node):
        for p, (_, cs) in s.tparams.items():
            if not self.storable(m[p]): self.err("E0403", node, f"{show(m[p])} cannot stand for {p}")
            for c in cs:
                if not self.has(m[p], c): self.err("E0306", node, f"{show(m[p])} has no {c}")

    def open_type(self, t):
        t = prune(t)
        if isinstance(t, TV): return True
        if t[0] == "errs": return any(isinstance(e, EV) for e in t[1])
        kids = t[2] if t[0] == "con" else [t[1]] if t[0] == "opt" else [x for _, x in t[1]] if t[0] == "rec" else \
            list(t[1]) + [t[2]] if t[0] == "fn" else []
        return any(map(self.open_type, kids))

    def is_lambda(self, e): return e.kids[0].rule == "lambda"

    def is_string(self, n):
        while len(n.kids) == 1 and hasattr(n.kids[0], "rule"): n = n.kids[0]
        return n.rule == "literal" and n.kids[0].k == "STRING" and not n.kids[0].subs

    # ---- literals and constants ---------------------------------------------------------------

    def const(self, n):
        t = n.text().replace("_", "") if not self.is_string(n) else n.text()[1:-1]
        return t if self.is_string(n) else int(t) if re.fullmatch(r"-?\d+", t) else float(t)

    def literal_ok(self, v, t, node):
        """E0701: run the predicate of a refined type on a literal."""
        info = self.w.types[prune(t)[1]]
        while info.get("where") is not None or info["kind"] == "type":
            if info.get("where") is not None:
                from interp import Interp, Fault
                try: ok = Interp(self).predicate(info["where"], v)
                except Fault: ok = False
                except (TypeError, AttributeError): return       # the predicate itself is ill-typed
                if not ok: self.err("E0701", node, f"{v!r} is not a valid {show(t)}"); return
            b = prune(info["base"])
            info = self.w.types.get(b[1]) if b[0] == "con" else None
            if not info: return

    def literal(self, tok, exp):
        e = prune(exp) if exp is not None else None
        if e is not None and not isinstance(e, TV) and e[0] == "opt" and tok.t != "none": e = prune(e[1])
        if tok.k in ("TSTRING", "STRING"):
            for sub in tok.subs or []:
                t = self.val(sub, None)
                if tok.k == "STRING" and not self.has(t, "Show"): self.err("E0306", sub, f"{show(t)} has no Show")
                if tok.k == "TSTRING" and not self.scalar(t): self.err("E0302", sub, f"{show(t)} cannot be a query parameter")
            if tok.k == "TSTRING": return con("Sql" if tok.t.startswith("sql") else "Regex")
        kind = {"INT": INT, "FLOAT": FLOAT, "DURATION": DURATION, "SIZE": INT, "STRING": STR}.get(tok.k)
        if kind is None:
            if tok.t == "none": return e if e is not None and not isinstance(e, TV) and e[0] == "opt" else ("opt", TV())
            return BOOL
        if e is None or isinstance(e, TV) or e[0] != "con": return kind
        b = self.base(e)
        if tok.k == "FLOAT" and b in (FLOAT, DECIMAL): kind = b; self.decimals[id(tok)] = b == DECIMAL
        if self.is_refined(e) and not self.is_distinct(e) and b == kind and not tok.subs and tok.k in ("INT", "FLOAT", "STRING"):
            s = tok.t.replace("_", "")
            self.literal_ok(int(s, 0) if tok.k == "INT" else float(s) if tok.k == "FLOAT" else tok.t.strip('"'), e, tok.line)
            return e
        return kind

    # ---- primaries ----------------------------------------------------------------------------

    def primary(self, p, exp):
        k = p.kids[0]
        if hasattr(k, "rule"):
            if k.rule == "literal": return self.literal(k.kids[0], exp)
            return getattr(self, k.rule)(k, exp)
        e = prune(exp) if exp is not None else None
        if e is not None and not isinstance(e, TV) and e[0] == "opt": e = prune(e[1])
        if k.t == "(": return self.val(p.node("expr"), exp)
        if k.t == "[":
            b = self.base(e) if e is not None else None
            want = b[2][0] if b is not None and self.head(b) == "List" else None
            el = want
            for x in p.nodes("expr"):
                t = self.val(x, want)
                if el is None: el = t
                else: self.want(t, el, x, "list element")
            return con("List", el if el is not None else TV())
        ents = p.nodes("entry")
        b = self.base(e) if e is not None else None
        if not ents or ents[0].toks("STRING") or ents[0].toks("INT"):
            kt, vt = (b[2][0], b[2][1]) if b is not None and self.head(b) == "Map" else (TV(), TV())
            for x in ents:
                self.want(STR if x.toks("STRING") else INT, kt, x, "key"); self.want(self.val(x.node("expr"), vt), vt, x, "value")
            return con("Map", kt, vt)
        wants = dict(b[1]) if b is not None and not isinstance(b, TV) and b[0] == "rec" else {}
        fs = []
        for x in ents:
            name = x.node("fname").text() if x.node("fname") else x.toks("LNAME")[0].t
            if x.node("expr"): t = self.val(x.node("expr"), wants.get(name))
            else:
                t = self.local(name, x)
                if t is None: self.err("E0201", x, f"unknown name {name}"); t = TV()
            if name in wants and self.fits(t, wants[name]): t = wants[name]
            fs.append((name, t))
        return ("rec", tuple(fs))

    def if_expr(self, n, exp):
        self.push(); self.condition(n.node("condition"))
        bs = n.nodes("block")
        a = self.block(bs[0], exp if n.has("else") else UNIT); self.pop()
        if not n.has("else"): self.want(a, UNIT, n, "if without else"); return UNIT
        b = self.if_expr(n.node("if_expr"), exp) if n.node("if_expr") else self.block(bs[1], exp)
        return self.agree([a, b], exp, n)

    def agree(self, ts, exp, n):
        live = [t for t in ts if prune(t) != NEVER]
        if not live: return NEVER
        if exp is not None and all(self.fits(t, exp) for t in live): return exp
        for t in live[1:]:
            if not self.trial(live[0], t): self.err("E0302", n, f"branches disagree: {show(live[0])} and {show(t)}")
        return live[0]

    def match_expr(self, n, exp):
        t = self.val(n.node("expr"), None)
        rows, out = [], []
        for a in n.nodes("arm"):
            self.push()
            pat = self.pattern(a.node("pattern"), t, arm=True)
            if rows and not self.missing(rows, t, pat): self.err("E0312", a, "an earlier arm already covers this case")
            if a.node("or_expr"): self.want(self.val(a.node("or_expr"), BOOL), BOOL, a, "guard")
            else: rows.append(pat)
            b = a.node("block")
            out.append(self.block(b, exp) if b else self.val(a.node("expr"), exp))
            self.pop()
        miss = self.missing(rows, t)
        if miss: self.err("E0304", n, f"match misses {miss}")
        return self.agree(out, exp, n)

    def branch(self, kind):
        f = self.frames[-1]
        f.branch += 1; saved, f.loop, left, f.left = f.loop, 0, f.left, False
        self.push(kind)

        def done():
            self.pop(); f.branch -= 1; f.loop = saved
            was, f.left = f.left, left or (f.left and f.branch > 0)
            return was
        return done

    def par_expr(self, n, exp):
        if n.node("pattern"):
            xs, lim = n.nodes("expr")
            t = self.elem(self.val(xs, None), n)
            self.want(self.val(lim, INT), INT, n, "limit")
            done = self.branch("par")
            self.pattern(n.node("pattern"), t)
            e = prune(exp) if exp is not None else None
            want = e[2][0] if e is not None and self.head(e) == "List" else None
            r = self.block(n.node("block"), want)
            if want is not None and self.fits(r, want): r = want
            if done(): self.use({"Timing"})
            self.leaves_ok(r, n); return con("List", r)
        e = prune(exp) if exp is not None else None
        wants = dict(e[1]) if e is not None and not isinstance(e, TV) and e[0] == "rec" else {}
        fs = []
        for b in n.nodes("branch"):
            name = b.toks("LNAME")[0].t
            done = self.branch("par")
            t = self.val(b.node("expr"), wants.get(name))
            if done(): self.use({"Timing"})
            if name in wants and self.fits(t, wants[name]): t = wants[name]
            self.leaves_ok(t, b); fs.append((name, t))
        return ("rec", tuple(fs))

    def leaves_ok(self, t, n):
        if not self.storable(t): self.err("E0403", n, f"local-only {show(t)} cannot leave this block")

    def race_expr(self, n, exp):
        ts = []
        for b in n.nodes("branch"):
            done = self.branch("race"); ts.append(self.val(b.node("expr"), exp)); done()
        self.use({"Timing"})
        t = self.agree(ts, exp, n); self.leaves_ok(t, n)
        return t

    def with_expr(self, n, exp):
        have = self.bindings(n.node("cap_bindings"))
        f = self.frames[-1]
        f.uses.append(set())
        t = self.block(n.node("block"), exp)
        u = f.uses.pop()
        self.use(u - have)
        self.leaves_ok(t, n)
        return t

    def bindings(self, n):
        f, per = self.frames[-1], []
        names = [self.upath(c.text(), c, self.w.caps) for c in n.nodes("cap_name")]
        for c, k in zip(n.nodes("cap_name"), names): self.res[id(c)] = k
        for c, e in zip(names, n.nodes("expr")):
            if c in IMPLIES_TIMING: self.err("E0302", n, f"{c} cannot be replaced")
            f.uses.append(set())
            t = prune(self.val(e, con(c)))
            u = f.uses.pop(); per.append(u); self.use(u)
            alias = self.w.caps.get(c, {}).get("alias")
            if t not in (con(c), con(alias)): self.err("E0302", e, f"{c} needs a {c} value, found {show(t)}")
        for i, u in enumerate(per):
            if u & (set(names[:i] + names[i + 1:])): self.err("E0602", n, f"{names[i]} uses a capability bound beside it")
        return set(names)

    def todo_expr(self, n, exp): return exp if exp is not None else NEVER

    # within and isolate make a fallible value, so they are handled where `?` can see them
    def fallible_block(self, k, exp):
        f = self.frames[-1]
        if k.rule == "within_expr":
            self.want(self.val(k.node("expr"), DURATION), DURATION, k, "within")
            t, e = self.block(k.node("block"), exp), "Timeout"
        else:
            for a in (k.node("args").nodes("arg") if k.node("args") else []):
                name = a.node("fname").text() if a.node("fname") else "?"
                self.want(self.val(a.node("expr"), None), {"memory": INT, "time": DURATION}.get(name, TV()), a, name)
            self.push("isolate"); t, e = self.block(k.node("block"), exp), "Fault"; self.pop()
        self.use({"Timing"}); self.leaves_ok(t, k)
        return t, frozenset([e])

    # ---- patterns and exhaustiveness ----------------------------------------------------------

    def pattern(self, p, t, arm=False):
        """Checks a pattern, binds its names and returns it as a plain tree."""
        alts = p.nodes("alt")
        if len(alts) == 1: return self.alt(alts[0], t)
        outs, names = [], []
        for a in alts:
            self.push(); outs.append(self.alt(a, t)); names.append(self.scope.names); self.pop()
        if any(x.keys() != names[0].keys() for x in names): self.err("E0302", p, "alternatives bind different names")
        for k, b in names[0].items(): self.bind(k, b["type"], p)
        return ("or", outs)

    def alt(self, a, t):
        k, pt = a.kids[0], prune(t)
        if hasattr(k, "rule") and k.rule == "variant_pat": return self.variant_pat(k, t)
        if hasattr(k, "rule"):                                     # literal
            s = k.text()
            lt = STR if s[0] == '"' else BOOL if s in ("true", "false") else FLOAT if "." in s else INT
            if not self.trial(self.base(t), lt) and not (lt == FLOAT and self.base(t) == DECIMAL):
                self.err("E0302", a, f"pattern {s} does not fit {show(t)}")
            return ("ctor", s, [])
        if k.t in ("none", "some"):
            if isinstance(pt, TV) or pt[0] != "opt": self.err("E0302", a, f"{k.t} does not fit {show(t)}"); pt = ("opt", TV())
            return ("ctor", "none", []) if k.t == "none" else ("ctor", "some", [self.pattern(a.node("pattern"), pt[1])])
        if k.t == "[":
            b = self.base(t)
            if self.head(b) != "List": self.err("E0302", a, f"a list pattern does not fit {show(t)}"); b = con("List", TV())
            rest, subs = False, []
            for lp in a.nodes("list_pat"):
                if lp.has(".."):
                    if rest: self.err("E0101", a, "a list pattern has one `..` at most")
                    rest = True
                    if lp.toks("LNAME"): self.bind(lp.toks("LNAME")[0].t, b, a)
                else: subs.append(self.pattern(lp.node("pattern"), b[2][0]))
            return ("_",) if rest and not subs else ("ctor", f"[{len(subs)}{'..' if rest else ''}]", subs)
        if k.t == "{":
            b = self.base(t)
            names = [f for f, _ in b[1]] if not isinstance(b, TV) and b[0] == "rec" else \
                [f for f, _, _ in self.w.types.get(self.head(b), {}).get("fields", [])]
            subs = dict.fromkeys(names, ("_",))
            for fp in a.nodes("field_pat"):
                name = fp.node("fname").text() if fp.node("fname") else fp.toks("LNAME")[0].t
                ft = self.field_type(t, name, a) or TV()
                if fp.node("pattern"): subs[name] = self.pattern(fp.node("pattern"), ft)
                else: self.bind(name, ft, a)
            return ("ctor", "{}", [subs[x] for x in names if x in subs])
        self.bind(k.t, t, a)
        return ("_",)

    def variant_pat(self, v, t):
        path = [x.t for x in v.toks() if x.k in ("UNAME",)]
        mod = v.toks("LNAME")[0].t + "." if v.kids[0].k == "LNAME" else ""
        name, var = self.upath(mod + path[0], v, self.w.types), path[1] if len(path) > 1 else None
        self.res[id(v)] = name
        alias = v.toks("LNAME")[-1].t if v.has("as") else None
        info = self.w.types.get(name)
        if not info: self.err("E0201", v, f"unknown type {name}"); return ("_",)
        pt, args = prune(t), ()
        es = as_errs(pt) if isinstance(pt, TV) or pt[0] in ("errs", "param") else None
        if es is not None:
            if name not in flat(es): self.err("E0312", v, f"{name} cannot occur here, only {show(t)}")
        elif isinstance(pt, TV) or self.head(self.base(pt)) != name: self.err("E0302", v, f"pattern {name} does not fit {show(t)}"); return ("_",)
        else: args = self.base(pt)[2]
        if alias: self.bind(alias, con(name, *args), v)
        if info["kind"] == "enum" and var is None:
            return ("or", [("ctor", f"{name}.{x}", [("_",)] * len(fs)) for x, fs in info["variants"].items()])
        if info["kind"] == "enum" and var not in info["variants"]: self.err("E0202", v, f"{name} has no variant {var}"); return ("_",)
        fs = info["variants"][var] if var else info.get("fields", [])
        m = dict(zip(info["params"], args))
        subs = {f: ("_",) for f, _, _ in fs}
        pas = v.nodes("pat_arg")
        if v.has("(") and len(pas) != len(fs): self.err("E0301", v, f"{name}.{var} has {len(fs)} fields")
        for i, pa in enumerate(pas[:len(fs)]):
            f = pa.node("fname").text() if pa.node("fname") else fs[i][0]
            ft = next((self.subst(x, m) for n, x, _ in fs if n == f), None)
            if ft is None: self.err("E0202", v, f"no field {f}"); continue
            nm = pa.node("pattern").text()
            if not pa.node("fname") and nm != f and any(n == nm and self.trial(x, ft) for n, x, _ in fs): self.err("E0309", v, f"{nm} is bound to {f}")
            subs[f] = self.pattern(pa.node("pattern"), ft)
        return ("ctor", f"{name}.{var}" if var else name, list(subs.values()))

    def ctors(self, t):
        """All constructors of a type with their argument types, or None if there are too many to list."""
        t = prune(t)
        if not isinstance(t, TV) and t[0] != "errs": t = self.base(t)
        if isinstance(t, TV): return None
        if t[0] == "opt": return {"none": [], "some": [t[1]]}
        if t[0] == "rec": return {"{}": [x for _, x in t[1]]}
        if t == BOOL: return {"true": [], "false": []}
        if t[0] == "param" or t[0] == "fn": return None
        out = {}
        for n, args in [(t[1], t[2])] if t[0] == "con" else [(e, ()) for e in flat(t[1])]:
            info = self.w.types.get(n)
            if not info or info["kind"] == "type": return None
            m = dict(zip(info["params"], args))
            if info["kind"] == "record": out[n] = [self.subst(x, m) for _, x, _ in info["fields"]]
            else: out.update({f"{n}.{v}": [self.subst(x, m) for _, x, _ in fs] for v, fs in info["variants"].items()})
        return out

    def missing(self, rows, t, probe=("_",)):
        """Maranget's usefulness check: a case that `probe` matches and no row does, or None."""
        r = self.useful([[p] for p in rows], [probe], [t])
        return r[0] if r else None

    def useful(self, rows, q, ts):
        if not q: return None if rows else []
        rows = [[a] + r[1:] for r in rows for a in (r[0][1] if r[0][0] == "or" else [r[0]])]
        if any(r and r[0][0] == "or" for r in rows): return self.useful(rows, q, ts)
        if q[0][0] == "or":
            return next((w for a in q[0][1] if (w := self.useful(rows, [a] + q[1:], ts)) is not None), None)

        def special(p, c, n): return None if p[0] == "ctor" and p[1] != c else (p[2] if p[0] == "ctor" else [("_",)] * n)

        def into(c, args, sub):
            rs = [x + r[1:] for r in rows if (x := special(r[0], c, len(args))) is not None]
            w = self.useful(rs, sub + q[1:], args + ts[1:])
            if w is None: return None
            inner = w[:len(args)]
            return [c + (f"({', '.join(inner)})" if inner and c != "{}" else "")] + w[len(args):]
        t0 = prune(ts[0])
        cs = self.ctors(t0)
        if cs is not None and "{}" not in cs and t0[0] == "con" and self.w.types.get(t0[1], {}).get("kind") == "record":
            cs = {"{}": cs.get("{}", next(iter(cs.values())))} if any(r[0][0] == "ctor" and r[0][1] == "{}" for r in rows) else cs
        if q[0][0] == "ctor":
            args = (cs or {}).get(q[0][1]) or [TV()] * len(q[0][2])
            return into(q[0][1], args, q[0][2])
        seen = {r[0][1] for r in rows if r[0][0] == "ctor"}
        if cs is not None and seen:
            return next((w for c, a in cs.items() if (w := into(c, a, [("_",)] * len(a))) is not None), None)
        w = self.useful([r[1:] for r in rows if r[0][0] == "_"], q[1:], ts[1:])
        return None if w is None else ["_"] + w


# `within` and `isolate` are primaries whose value is fallible, so postfix must see their error set.
_postfix = Checker.postfix


def postfix(self, n, exp, let):
    k = n.kids[0].kids[0]
    if getattr(k, "rule", None) in ("within_expr", "isolate_expr"):
        t, e = self.fallible_block(k, exp)
        if len(n.kids) == 1: return t, e
        if n.kids[1].has("?") and len(n.kids) == 2: self.leave(e, n); return t, None
        self.err("E0501", n, "handle the error of this block first"); return t, None
    return _postfix(self, n, exp, let)


Checker.postfix = postfix


def load_std(grammar, design, prelude):
    """Builds the world from Appendix B of the design and from prelude.aye, which fills its gaps."""
    import grammar as G
    c = Checker(World())
    blocks = [src for _, sec, src in G.code_blocks(design) if sec == "Appendix B"]
    sections = []
    for src in blocks + [prelude]:
        name = "http" if src.startswith("pub record Request") else None
        for part in re.split(r"^(// \w+)\n", src, flags=re.M):
            if re.fullmatch(r"// \w+", part): name = part[3:]
            elif part.strip(): sections.append((name, grammar.parse(part, ("item", "signature")).kids))
    c.w.caps.update({k: {"ops": {}} for k in IMPLIES_TIMING})
    c.w.types["http.Upload"] = {"kind": "opaque", "params": [], "pub": True}
    items = [s for s in sections if s[1][0].rule == "item"]
    c.declare([n for m, ns in items if m is None for n in ns if n.kids[-1].rule != "cap_decl"])
    c.declare([n for m, ns in items if m == "http" for n in ns], "http")
    c.declare([n for m, ns in items if m is None for n in ns if n.kids[-1].rule == "cap_decl"])
    for m, ns in sections:
        if ns[0].rule == "signature": c.declare(ns, m)
    return c
