"""Scores one run: hidden scenarios per stage, and cost per stage from the transcript.
usage: score.py <aye|ts> <workspace name> [transcript]"""
import datetime, json, pathlib, subprocess, sys
C = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(C / "tools"))


def hidden(lang, program, stage):
    f = C / f"spec/scenarios/stage{stage}.json"
    if lang == "aye":
        from run_aye import run
        res, errs = run(program, json.loads(f.read_text()))
    else:
        p = subprocess.run(["bun", str(C / "tools/run_ts.ts"), str(program), str(f)], capture_output=True, text=True)
        line = next((l for l in p.stdout.split("\n") if l.startswith("@@")), None)
        res, errs = (json.loads(line[2:]), []) if line else (None, [p.stderr[-300:]])
    if res is None: return None, errs
    return (sum(1 for _, b in res if not b), len(res)), [(n, b) for n, b in res if b]


def usage(transcript):
    """[(time, new input, cache read, output, tool calls)] for each model answer, counted once."""
    seen = {}
    for l in open(transcript):
        try: m = json.loads(l)
        except ValueError: continue
        msg = m.get("message") or {}
        if m.get("type") != "assistant" or not msg.get("usage"): continue
        u, t = msg["usage"], datetime.datetime.fromisoformat(m["timestamp"].replace("Z", "+00:00")).timestamp()
        old = seen.get(msg["id"], (t, 0, 0, 0, 0))
        calls = sum(1 for b in msg.get("content", []) if isinstance(b, dict) and b.get("type") == "tool_use")
        seen[msg["id"]] = (old[0], u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0), u.get("cache_read_input_tokens", 0),
                           max(old[3], u.get("output_tokens", 0)), old[4] + calls)
    return sorted(seen.values())


def score(lang, name, transcript=None, verbose=True):
    st = json.loads((C / f"ws/{name}.state.json").read_text())
    nexts = [e["t"] for e in st["log"] if e["cmd"] == "next"]
    rows, use = [], usage(transcript) if transcript else []
    for k in range(1, 7):
        p = C / f"ws/{name}.stages/stage{k}.{lang}"
        if not p.exists(): rows.append({"stage": k, "result": "missing"}); continue
        res, bad = hidden(lang, p, k)
        a, b = nexts[k - 1], nexts[k]
        u = [x for x in use if a <= x[0] < b]
        log = [e for e in st["log"] if a <= e["t"] < b]
        rows.append({"stage": k, "result": res, "bad": bad, "lines": len(p.read_text().split("\n")), "seconds": round(b - a), "new": sum(x[1] for x in u), "cached": sum(x[2] for x in u),
                     "output": sum(x[3] for x in u), "calls": sum(x[4] for x in u), "checks": sum(e["cmd"] == "check" for e in log),
                     "failed_checks": sum(e["cmd"] == "check" and not e["ok"] for e in log), "tests": sum(e["cmd"] == "test" for e in log)})
    total = {k: sum(x[i] for x in use) for i, k in ((1, "new"), (2, "cached"), (3, "output"), (4, "calls"))}
    if verbose:
        for r in rows:
            print(name, {k: v for k, v in r.items() if k != "bad"})
            for n, b in (r.get("bad") or [])[:4]: print("    ", n, b)
        print(name, "whole run:", total)
    return rows, total


if __name__ == "__main__": score(*sys.argv[1:4])
