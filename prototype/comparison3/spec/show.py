"""Print scenarios of a stage as transcripts: python3 show.py STAGE [name-substring ...]"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
k = int(sys.argv[1]); pats = sys.argv[2:]
for e in json.load(open(os.path.join(HERE, "scenarios", "stage%d.json" % k))):
    if pats and not any(p in e["name"] for p in pats):
        continue
    print("=== %s (first %s last %s)" % (e["name"], e.get("first", 0), e.get("last", 4)))
    base = ["category add drill 1500","category add saw 800","category add ladder 333","item add d1 drill","item add d2 drill","item add s1 saw","item add l1 ladder","customer add ann ann1","customer add bob bob1"]
    steps = e["steps"]
    if [s["in"] for s in steps[:9]] == base:
        print("  (BASE)"); steps = steps[9:]
    for st in steps:
        print("> " + st["in"])
        for c in st["calls"]:
            print("    [%s]" % c)
        for l in st["out"].split("\n"):
            print("  " + l)
