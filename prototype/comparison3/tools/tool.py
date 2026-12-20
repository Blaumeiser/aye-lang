"""The commands check, test and next for both languages. usage: tool.py <aye|ts> <workspace> <command> [args]
The program is every .aye file, or every .ts file, in the workspace."""
import json, os, pathlib, shutil, subprocess, sys, time
HERE = pathlib.Path(__file__).resolve().parent
AYE = HERE.parents[1] / "aye.py"
TSC = os.environ.get("TSC", "tsc").split()      # the TypeScript compiler; the runs used version 7.1.2
lang, ws, cmd, args = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3], sys.argv[4:]
state = ws.parent / f"{ws.name}.state.json"; st = json.loads(state.read_text()) if state.exists() else {"stage": 0, "log": []}


def program_files(folder):
    return sorted(p for p in folder.rglob(f"*.{lang}") if not p.name.endswith(".d.ts"))


def check():
    files = [str(p.relative_to(ws)) for p in program_files(ws)]
    if lang == "aye": p = subprocess.run([sys.executable, str(AYE), "check"], cwd=ws, capture_output=True, text=True)
    else: p = subprocess.run(TSC + ["--noEmit", "--strict", "--target", "es2022", "--module", "preserve", "--lib", "es2023", "--types", "", "--allowImportingTsExtensions", *files], cwd=ws, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr).strip() or f"{', '.join(files)}: ok"


def scenarios(path):
    sys.path.insert(0, str(HERE)); from runner import run
    return run(lang, ws, json.loads(pathlib.Path(path).read_text()), st["stage"])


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
        done = ws.parent / f"{ws.name}.stages" / f"stage{st['stage']}"
        shutil.rmtree(done, ignore_errors=True); done.mkdir(parents=True)
        for p in program_files(ws):
            (done / p.relative_to(ws)).parent.mkdir(parents=True, exist_ok=True); shutil.copy(p, done / p.relative_to(ws))
        nxt = HERE.parent / "spec/changes" / f"{st['stage'] + 1}.md"
        if nxt.exists():
            st["stage"] += 1; text = f"Change request {st['stage']}\n\n{nxt.read_text()}"
            (ws / f"CHANGE-{st['stage']}.md").write_text(nxt.read_text())
        else: text = "There are no more change requests. You are done."
    else: text = __doc__
    st["log"].append(entry); state.write_text(json.dumps(st)); print(text)
    sys.exit(0 if entry.get("ok", True) else 1)   # the runs of December 2026 always ended with 0; the agents read the text
