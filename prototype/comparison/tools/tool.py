"""The commands check, test and next for both languages. usage: tool.py <aye|ts> <workspace> <command> [args]"""
import json, os, pathlib, subprocess, sys, time
HERE = pathlib.Path(__file__).resolve().parent
AYE = HERE.parents[1] / "aye.py"
TSC = os.environ.get("TSC", "tsc")      # the TypeScript compiler; the runs used version 7.1.2
lang, ws, cmd, args = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3], sys.argv[4:]
prog = ws / ("office.aye" if lang == "aye" else "office.ts")
state = ws.parent / f"{ws.name}.state.json"; st = json.loads(state.read_text()) if state.exists() else {"stage": 0, "log": []}


def check():
    if lang == "aye": p = subprocess.run([sys.executable, str(AYE), "check", prog.name], cwd=ws, capture_output=True, text=True)
    else: p = subprocess.run([TSC, "--noEmit", "--strict", "--target", "es2022", "--module", "preserve", "--lib", "es2023", "--types", "", prog.name], cwd=ws, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip() or f"{prog.name}: ok"


def scenarios(path):
    data = json.loads(pathlib.Path(path).read_text())
    if lang == "aye":
        sys.path.insert(0, str(HERE)); from run_aye import run
        return run(prog, data)
    p = subprocess.run(["bun", str(HERE / "run_ts.ts"), str(prog), str(path)], capture_output=True, text=True, cwd=ws)
    line = next((l for l in p.stdout.split("\n") if l.startswith("@@")), None)
    return (json.loads(line[2:]), []) if line else (None, [(p.stderr or p.stdout)[-1500:]])


def show(res, errs):
    if res is None: return "\n".join(errs)
    out = []
    for name, bad in res:
        if bad:
            i, s, got, calls = bad
            out.append(f"FAILED {name}, step {i + 1}: {s['in']}\n  expected reply: {s['out']!r}\n  actual reply:   {got!r}\n  expected calls: {s['calls']}\n  actual calls:   {calls}")
    return "\n".join(out[:5] + ([f".. and {len(out) - 5} more"] if len(out) > 5 else []) + [f"{len(res) - len(out)} of {len(res)} scenarios passed"])


if __name__ == "__main__":
    entry = {"t": time.time(), "cmd": cmd, "stage": st["stage"]}
    if cmd == "check": code, text = check(); entry["ok"] = code == 0
    elif cmd == "test":
        r, e = scenarios(ws / (args[0] if args else "scenarios.json")); text = show(r, e)
        entry["ok"] = bool(r) and not any(b for _, b in r)
    elif cmd == "next":
        done = ws.parent / f"{ws.name}.stages"; done.mkdir(exist_ok=True)
        (done / f"stage{st['stage']}{prog.suffix}").write_text(prog.read_text())
        nxt = HERE.parent / "spec/changes" / f"{st['stage'] + 1}.md"
        if nxt.exists():
            st["stage"] += 1; text = f"Change request {st['stage']}\n\n{nxt.read_text()}"
            (ws / f"CHANGE-{st['stage']}.md").write_text(nxt.read_text())
        else: text = "There are no more change requests. You are done."
    else: text = __doc__
    st["log"].append(entry); state.write_text(json.dumps(st)); print(text)
    sys.exit(0 if entry.get("ok", True) else 1)   # the runs of December 2026 always ended with 0; the agents read the text
