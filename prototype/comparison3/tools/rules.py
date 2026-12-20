"""Uses of modules that SPEC.md section 3 does not allow, after each change.
usage: python3 tools/rules.py haiku/aye-1   (or start/aye for a single program)
In Aye a use is a `use hire.x` line or a qualified name `x.`; in TypeScript an import, `import type` included."""
import pathlib, re, sys

ALLOWED = {"payments": set(), "catalog": set(), "pricing": set(), "customers": {"payments"},
           "billing": {"payments", "customers"}, "rentals": {"catalog", "customers", "pricing", "billing"},
           "reports": {"catalog", "customers", "pricing", "billing", "rentals"},
           "commands": {"payments", "catalog", "customers", "pricing", "billing", "rentals", "reports"}}

def uses(folder):
    """{module: {(used module, type only)}} for one program."""
    out = {}
    for f in sorted(folder.glob("*.aye")) + sorted(folder.glob("*.ts")):
        src = f.read_text()
        if f.suffix == ".ts":
            used = {(m, bool(t)) for t, m in re.findall(r'import\s+(type\s+)?[^;]*?from\s+"\./(\w+)(?:\.ts)?"', src, re.S)}
        else:
            code = re.sub(r'"(?:[^"\\$]|\$(?!\{))*"', '""', re.sub(r"//.*", "", src))
            used = {(m, False) for m in re.findall(r"^use hire\.(\w+)", src, re.M)}
            used |= {(m, False) for m in re.findall(r"(?<![\w.])(\w+)\.[A-Za-z]", code) if m in ALLOWED}
        out[f.stem] = {(m, t) for m, t in used if m != f.stem}
    return out

def breaks(folder):
    u = uses(folder)
    bad = [f"{m} uses {x}{' (types only)' if t else ''}" for m, us in u.items() for x, t in sorted(us) if x not in ALLOWED.get(m, set())]
    edges = {(m, x) for m, us in u.items() for x, _ in us}
    cycles = sorted(f"{a} <-> {b}" for a, b in edges if (b, a) in edges and a < b)
    return bad, cycles

run = pathlib.Path(sys.argv[1])
stages = sorted(run.glob("stage*")) or [run]
for st in stages:
    bad, cycles = breaks(st)
    print(f"{st.name}: rule breaks {bad or 'none'}; mutual uses {cycles or 'none'}")
