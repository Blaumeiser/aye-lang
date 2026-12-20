"""Runs scenarios against a program in either language, with the fake of FAKE.md, the same at every stage.
run(lang, folder, scenarios, stage) -> ([(name, None | (step index, step, reply, calls))], problems)"""
import json, pathlib, subprocess, sys
HERE = pathlib.Path(__file__).resolve().parent
PROTO = HERE.parents[1]
LIMIT_FROM = None   # the charge limit of the second comparison never applies in this series


def fake_result(op, account, cents, stage):
    """The result of FAKE.md: ("ok",), ("declined",), ("limit", 5000), ..."""
    if op == "verify":
        return ("invalid",) if account.startswith("void") else ("unavailable",) if account.startswith("off") else ("ok",)
    if op == "charge":
        if account.startswith(("off", "down")): return ("unavailable",)
        if account.startswith(("void", "bad")): return ("declined",)
        if LIMIT_FROM is not None and stage >= LIMIT_FROM and account.startswith("low") and cents > 5000: return ("limit", 5000)
        return ("ok",)
    return ("unavailable",) if account.startswith(("off", "down", "stuck")) else ("ok",)


def record(op, account, cents):
    return f"verify {account}" if op == "verify" else f"{op} {account} {cents}"


def run(lang, folder, scenarios, stage=0):
    return run_aye(folder, scenarios, stage) if lang == "aye" else run_ts(folder, scenarios, stage)


def run_ts(folder, scenarios, stage):
    with open(folder / ".scenarios.json", "w") as f: json.dump(scenarios, f)
    try:
        p = subprocess.run(["bun", str(HERE / "run_ts.ts"), str((folder / "commands.ts").resolve()), str(folder / ".scenarios.json"), str(stage)],
                           capture_output=True, text=True, timeout=600)
    finally: (folder / ".scenarios.json").unlink(missing_ok=True)
    line = next((l for l in p.stdout.split("\n") if l.startswith("@@")), None)
    return (json.loads(line[2:]), []) if line else (None, [(p.stderr or p.stdout)[-1500:]])


def run_aye(folder, scenarios, stage):
    sys.path.insert(0, str(PROTO))
    import grammar as G
    from aye import Library, load_program
    from interp import Cap, Err, Fault, Interp, Rec, Unsupported
    files = []
    for p in sorted(folder.rglob("*.aye")):
        if p.name.endswith(".test.aye"): continue
        t = p.with_name(p.name[:-4] + ".test.aye")
        files.append((p, p.read_text(), t.read_text() if t.exists() else None))
    try: c, per = load_program(Library(), files)
    except G.SyntaxErr as e: return None, [f"does not parse: {e}"]
    real = [f"{p.name}: {d!r}" for p, (_, _, d1, d2) in per.items() for d in d1 + d2 if d.code[0] != "N"]
    if real: return None, ["does not check:"] + real
    cap = "payments.Provider"
    if cap not in c.w.caps: return None, ["no capability Provider in module hire.payments"]

    def failure(op, result):
        """The variant of the operation's error type for a failed result, found by name."""
        errs = sorted(c.w.caps[cap]["ops"][op].errs)
        for e in errs:
            for v, fields in c.w.types.get(e, {}).get("variants", {}).items():
                if v.lower() == result[0]:
                    return Rec(f"{e}.{v}", {fields[0][0]: result[1]} if fields and len(result) > 1 else {})
        raise Fault(f"the error type of {op} has no variant for the result {result[0]!r}")

    out = []
    for s in scenarios:
        log, bad, i, st, before = [], None, 0, None, 0

        def op(name):
            def call(args, ctx):
                account, cents = (args[0], args[1] if len(args) > 1 else None)
                log.append(record(name, account, cents))
                r = fake_result(name, account, cents, stage)
                return None if r[0] == "ok" else Err(failure(name, r))
            return call
        caps = {cap: Cap(cap, {n: op(n) for n in ("verify", "charge", "refund")})}
        try:
            service = Interp(c).run("new_service", module="commands")
            for i, st in enumerate(s["steps"]):
                before = len(log)
                r = Interp(c).run("execute", [service, st["in"]], caps, module="commands")
                service, got, calls = r.f["service"], r.f["reply"], log[before:]
                if got != st["out"] or calls != st["calls"]: bad = (i, st, got, calls); break
        except Fault as e: bad = (i, st, f"FAULT: {e}", log[before:])
        except Unsupported as e: bad = (i, st, f"NOT RUN, the prototype lacks {e}", [])
        except RecursionError: bad = (i, st, "FAULT: recursion too deep", log[before:])
        out.append((s["name"], bad))
    return out, []
