"""Commands of a run that run a program, and paths it touched outside its folder.
usage: python3 tools/audit.py <transcript .jsonl> <the run's folder>"""
import json, re, sys
path, folder = sys.argv[1], sys.argv[2].rstrip("/")
for line in open(path):
    try: m = json.loads(line)
    except ValueError: continue
    content = (m.get("message") or {}).get("content")
    for b in content if isinstance(content, list) else []:
        if not (isinstance(b, dict) and b.get("type") == "tool_use"): continue
        inp = b.get("input", {})
        text = inp.get("command") or inp.get("file_path") or inp.get("path") or inp.get("pattern") or ""
        if b["name"] == "Bash" and re.search(r"\b(bun|node|deno|tsx|ts-node|npx)\b", text): print("RUNS:", text[:160])
        for p in re.findall(r"(?<![\w.])/[^\s'\"]+|\.\./[^\s'\"]*", text):
            if not p.startswith(folder) or "/.." in p: print("OUTSIDE:", b["name"], p[:160])
