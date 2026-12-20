"""Lexer and parser for Aye. The grammar is read from section 3.5 of DESIGN.md, not copied here."""
import re

PUNCT = ["..=", "=>", "->", "==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "..", "+", "-", "*", "/",
         "=", "<", ">", "!", "?", ".", ",", ":", "|", "(", ")", "[", "]", "{", "}"]
FOREIGN = ["===", "!==", "??", "++", "--", "::", "%", "^", "~", "`", "'"]
BINARY = {"==", "!=", "<=", ">=", "&&", "||", "+=", "-=", "*=", "..", "..=", "+", "-", "*", "/", "=", "<", ">", "|", "=>", "->"}
KW_CAN_END = {"break", "continue", "return", "true", "false", "none"}


class SyntaxErr(Exception):
    pass


class Tok:
    __slots__ = ("k", "t", "line", "subs")

    def __init__(self, k, t, line, subs=None):
        self.k, self.t, self.line, self.subs = k, t, line, subs

    def __repr__(self):
        return f"{self.t!r}"


class Node:
    """A grammar rule that matched. `kids` holds nested Nodes and Toks in source order."""
    __slots__ = ("rule", "kids", "line")

    def __init__(self, rule, kids, line):
        self.rule, self.kids, self.line = rule, kids, line

    def nodes(self, rule=None):
        return [k for k in self.kids if isinstance(k, Node) and (rule is None or k.rule == rule)]

    def node(self, rule):
        xs = self.nodes(rule)
        return xs[0] if xs else None

    def toks(self, kind=None):
        return [k for k in self.kids if isinstance(k, Tok) and (kind is None or k.k == kind)]

    def has(self, text):
        return any(isinstance(k, Tok) and k.t == text for k in self.kids)

    def text(self):
        return "".join(k.text() if isinstance(k, Node) else k.t for k in self.kids)


def _scan_string(src, i, line, raw):
    q = '"""' if src.startswith('"""', i) else '"'
    j, subs = i + len(q), []
    while True:
        if j >= len(src):
            raise SyntaxErr(f"line {line}: E0102 unterminated string")
        if src.startswith(q, j):
            return j + len(q), subs
        c = src[j]
        if c == "\n" and q == '"':
            raise SyntaxErr(f"line {line}: E0102 line break in a single-line string")
        if c == "\\" and not raw:
            if src[j + 1] not in 'ntr"\\$u':
                raise SyntaxErr(f"line {line}: E0102 unknown escape")
            j += 2
            continue
        if src.startswith("${", j) and not raw:
            depth, k = 1, j + 2
            while depth:
                if k >= len(src):
                    raise SyntaxErr(f"line {line}: E0102 unterminated interpolation")
                if src[k] == '"':
                    k, _ = _scan_string(src, k, line, False)
                    continue
                depth += (src[k] == "{") - (src[k] == "}")
                k += 1
            subs.append(src[j + 2:k - 1])
            j = k
            continue
        j += 1


_TAG = re.compile(r'(sql|re)(?=")')
_NUM = re.compile(r"0x[0-9a-fA-F_]+|0b[01_]+|\d[\d_]*(?:\.\d[\d_]*(?:e[+-]?\d+)?)?")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def lex(src, keywords):
    raw, i, line = [], 0, 1
    while i < len(src):
        c = src[i]
        if c == "\n":
            raw.append(Tok("NL", "\n", line)); line += 1; i += 1; continue
        if c in " \t":
            i += 1; continue
        if src.startswith("//", i):
            while i < len(src) and src[i] != "\n":
                i += 1
            continue
        m = _TAG.match(src, i)
        if m or c == '"':
            tag = m.group(1) if m else ""
            end, subs = _scan_string(src, i + len(tag), line, tag == "re")
            raw.append(Tok("TSTRING" if tag else "STRING", src[i:end], line, subs))
            line += src.count("\n", i, end); i = end; continue
        m = _NUM.match(src, i)
        if m:
            end, kind = m.end(), "FLOAT" if "." in m.group() else "INT"
            unit = _WORD.match(src, end)
            if unit:
                if unit.group() in ("ms", "s", "m", "h", "d"): kind = "DURATION"
                elif unit.group() in ("kb", "mb", "gb", "kib", "mib", "gib"): kind = "SIZE"
                else: raise SyntaxErr(f"line {line}: E0102 unknown number suffix {unit.group()!r}")
                end = unit.end()
            raw.append(Tok(kind, src[i:end], line)); i = end; continue
        m = _WORD.match(src, i)
        if m:
            w = m.group()
            if w in keywords: k = "KEYWORD"
            elif re.fullmatch(r"[a-z_][a-z0-9_]*", w): k = "LNAME"
            elif re.fullmatch(r"[A-Z]|[A-Z][A-Za-z0-9]*[a-z][A-Za-z0-9]*", w): k = "UNAME"
            elif re.fullmatch(r"[A-Z][A-Z0-9_]+", w): k = "CNAME"
            else: raise SyntaxErr(f"line {line}: E0104 {w!r} fits no name class")
            raw.append(Tok(k, w, line)); i = m.end(); continue
        bad = next((p for p in FOREIGN if src.startswith(p, i)), None)
        if bad or (c == "&" and not src.startswith("&&", i)) or c == ";":
            raise SyntaxErr(f"line {line}: E0101 Aye has no {bad or c!r}")
        p = next((p for p in PUNCT if src.startswith(p, i)), None)
        if not p:
            raise SyntaxErr(f"line {line}: E0101 unexpected {c!r}")
        raw.append(Tok("P", p, line)); i += len(p)
    return _line_breaks(raw, line)


def _line_breaks(raw, line):
    """Section 3.4: decide which line breaks end a statement."""
    for a, t in enumerate(raw):          # a keyword after `.` or before `:` is a name
        if t.k == "KEYWORD" and ((a and raw[a - 1].t == ".") or (a + 1 < len(raw) and raw[a + 1].t == ":")):
            t.k = "KWNAME"
    out, stack = [], []
    for ix, t in enumerate(raw):
        if t.k != "NL":
            if t.k == "P" and t.t in "([{": stack.append(t.t)
            if t.k == "P" and t.t in ")]}":
                if not stack: raise SyntaxErr(f"line {t.line}: E0101 unbalanced {t.t}")
                stack.pop()
            out.append(t); continue
        if not out or out[-1].k == "NL" or (stack and stack[-1] in "(["):
            continue
        p = out[-1]
        if p.k == "P" and ((p.t in BINARY and p.t != ">") or p.t in {",", ":", ".", "!", "(", "[", "{"}): continue
        if p.k == "KEYWORD" and p.t not in KW_CAN_END: continue
        n = next((x for x in raw[ix + 1:] if x.k != "NL"), None)
        if n and ((n.k == "P" and (n.t in {")", "]", "}", ",", "."} or (n.t in BINARY and n.t != "-")))
                  or (n.k == "KEYWORD" and n.t == "else")): continue
        if n and n.k == "P" and n.t == "-": raise SyntaxErr(f"line {n.line}: E0103 a line starts with '-'")
        out.append(Tok("NL", "\n", t.line))
    out.append(Tok("EOF", "", line))
    return out


def _read_peg(text):
    toks = re.findall(r'"[^"]*"|<-|[A-Za-z_]+|[/?*+()&!]', text)
    starts = [i for i in range(len(toks) - 1) if toks[i + 1] == "<-"]
    rules = {}
    for n, s in enumerate(starts):
        body, pos = toks[s + 2:starts[n + 1] if n + 1 < len(starts) else len(toks)], [0]

        def alt():
            xs = [seq()]
            while pos[0] < len(body) and body[pos[0]] == "/":
                pos[0] += 1; xs.append(seq())
            return xs[0] if len(xs) == 1 else ("alt", xs)

        def seq():
            xs = []
            while pos[0] < len(body) and body[pos[0]] not in ("/", ")"): xs.append(post())
            return ("seq", xs)

        def post():
            t = body[pos[0]]; pos[0] += 1
            if t in ("&", "!"): return (t, post())
            if t == "(":
                x = alt(); assert body[pos[0]] == ")"; pos[0] += 1
            elif t[0] == '"': x = ("lit", t[1:-1])
            else: x = ("tok", t) if t.isupper() else ("rule", t)
            while pos[0] < len(body) and body[pos[0]] in ("?", "*", "+"):
                x = (body[pos[0]], x); pos[0] += 1
            return x
        rules[toks[s]] = alt()
    return rules


class Grammar:
    def __init__(self, design):
        self.keywords = set(re.search(r"\*\*Keywords:\*\* `([^`]+)`", design).group(1).split())
        self.rules = _read_peg(re.search(r"```peg\n(.*?)```", design, re.S).group(1))

    def parse(self, src, start="file", line=1):
        """start: 'file', or the rule (or rules) that each line of a fragment may match. line: where src begins."""
        toks = lex(src, self.keywords)
        for t in toks: t.line += line - 1
        nl = ("?", ("tok", "NL"))
        one = ("alt", [("rule", r) for r in ([start] if isinstance(start, str) else start)])
        goal = ("rule", "file") if start == "file" else \
            ("seq", [nl, one, ("*", ("seq", [("tok", "NL"), one])), nl, ("tok", "EOF")])
        self._t, self._memo, self._far, self._want = toks, {}, 0, set()
        r = self._m(goal, 0)
        if r is None:
            t = toks[self._far]
            raise SyntaxErr(f"line {t.line}: E0101 at {t.t!r}, expected {', '.join(sorted(self._want)[:6])}")
        kids = r[1]
        for t in toks:
            if t.subs: t.subs = [self._sub(s, t.line) for s in t.subs]
        return kids[0] if start == "file" else Node("list", [k for k in kids if isinstance(k, Node)], 1)

    def _sub(self, src, line):
        """Parses the code inside ${..}, which begins on `line`."""
        saved = self._t, self._memo, self._far, self._want
        node = self.parse(src, "expr", line).kids[0]
        self._t, self._memo, self._far, self._want = saved
        return node

    def _fail(self, i, what):
        if i > self._far: self._far, self._want = i, set()
        if i == self._far: self._want.add(what)

    def _m(self, x, i):
        k, t = x[0], self._t
        if k == "lit":
            if t[i].t == x[1] and t[i].k not in ("STRING", "TSTRING", "KWNAME"): return i + 1, [t[i]]
            return self._fail(i, repr(x[1]))
        if k == "tok":
            if t[i].k == x[1] or (x[1] == "KEYWORD" and t[i].k == "KWNAME"): return i + 1, [t[i]]
            return self._fail(i, x[1])
        if k == "rule":
            key = (x[1], i)
            if key not in self._memo:
                r = self._m(self.rules[x[1]], i)
                self._memo[key] = None if r is None else (r[0], [Node(x[1], r[1], t[i].line)])
            return self._memo[key]
        if k == "seq":
            out = []
            for y in x[1]:
                r = self._m(y, i)
                if r is None: return None
                i = r[0]; out += r[1]
            return i, out
        if k == "alt":
            for y in x[1]:
                r = self._m(y, i)
                if r is not None: return r
            return None
        if k == "?":
            return self._m(x[1], i) or (i, [])
        if k in "*+":
            out, n = [], 0
            while (r := self._m(x[1], i)) and r[0] != i:
                i = r[0]; out += r[1]; n += 1
            return None if k == "+" and not n else (i, out)
        ok = self._m(x[1], i) is not None
        return (i, []) if ok == (k == "&") else None


def code_blocks(design):
    """Yields (line, section, source) for every ```aye block."""
    for m in re.finditer(r"^```aye\n(.*?)^```", design, re.S | re.M):
        heads = re.findall(r"^#{2,3} (?:(\d+(?:\.\d+)?)|(Appendix \w))", design[:m.start()], re.M)
        yield design.count("\n", 0, m.start()) + 2, "".join(heads[-1]), m.group(1)
