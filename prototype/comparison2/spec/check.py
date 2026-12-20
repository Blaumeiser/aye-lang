"""Check the scenarios against the references.

1. Every reference (stage0.py .. stage6.py) passes every scenario of its stage.
2. The visible scenarios are stage-0 scenarios, unchanged.
3. Each change is noticed: the reference of stage k-1 fails some scenario of
   stage k.
4. Each place a change reaches is noticed: for every feature in
   core.FEATURES, the reference of that feature's stage (and of stage 6) with
   just that feature left out fails some scenario. This is what makes a change
   made in only some of the places fail.
"""

import importlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "reference"))
from fake import Fake  # noqa: E402
import core  # noqa: E402

STAGES = range(7)


def load(path):
    with open(os.path.join(HERE, path)) as f:
        return json.load(f)


def failures(make, stage, scenarios):
    bad = []
    for sc in scenarios:
        fake = Fake(stage)
        svc = make(fake)
        for i, st in enumerate(sc["steps"]):
            out = svc.handle(st["in"])
            calls = fake.take_calls()
            if out != st["out"] or calls != st["calls"]:
                bad.append("%s step %d" % (sc["name"], i + 1))
                break
    return bad


BASE = [
    "category add drill 1500", "category add saw 800", "category add ladder 333",
    "item add d1 drill", "item add d2 drill", "item add s1 saw", "item add l1 ladder",
    "customer add ann ann1", "customer add bob bob1",
]


def check_examples():
    """The transcripts in changes/K.md must be what the stage K reference does."""
    ok = True
    for k in range(1, 7):
        with open(os.path.join(HERE, "changes", "%d.md" % k)) as f:
            text = f.read()
        blocks = text.split("```")[1::2]
        n = 0
        for block in blocks:
            lines = [l for l in block.split("\n") if l.strip()]
            if not lines or not lines[0].startswith("> "):
                continue
            n += 1
            fake = Fake(k)
            svc = core.Service(k, fake)
            for line in BASE:
                svc.handle(line)
            fake.take_calls()
            got = []
            for line in lines:
                if line.startswith("> "):
                    cmd = line[2:]
                    got.append(line)
                    out = svc.handle(cmd)
                    got += ["  [%s]" % c for c in fake.take_calls()]
                    got += out.split("\n")
            if got != lines:
                ok = False
                print("changes/%d.md example %d differs from the reference:" % (k, n))
                for a, b in zip(lines, got):
                    if a != b:
                        print("   doc: %s\n   ref: %s" % (a, b))
                        break
        print("changes/%d.md: %d example transcripts checked" % (k, n))
    return ok


def main():
    ok = True
    per_stage = {k: load("scenarios/stage%d.json" % k) for k in STAGES}

    for k in STAGES:
        ref = importlib.import_module("stage%d" % k)
        bad = failures(ref.new_service, k, per_stage[k])
        names = [s["name"] for s in per_stage[k]]
        if len(names) != len(set(names)):
            ok = False
            print("stage %d: duplicate scenario names" % k)
        for s in per_stage[k]:
            if not s.get("first", 0) <= k <= s.get("last", 6):
                ok = False
                print("stage %d: %s outside its stages" % (k, s["name"]))
        print("stage %d: reference passes %d of %d scenarios" % (
            k, len(per_stage[k]) - len(bad), len(per_stage[k])))
        if bad:
            ok = False
            print("  failing:", ", ".join(bad))

    visible = load("visible/stage0.json")
    hidden0 = {s["name"]: s for s in per_stage[0]}
    for s in visible:
        h = hidden0.get(s["name"])
        if h is None or h["steps"] != s["steps"] or set(s) != {"name", "steps"}:
            ok = False
            print("visible scenario %s is not a stage 0 scenario" % s["name"])
    print("visible: %d scenarios" % len(visible))

    for k in range(1, 7):
        prev = importlib.import_module("stage%d" % (k - 1))
        bad = failures(prev.new_service, k, per_stage[k])
        print("change %d: the stage %d reference fails %d of the %d stage %d scenarios" % (
            k, k - 1, len(bad), len(per_stage[k]), k))
        if not bad:
            ok = False

    print("places (feature left out -> scenarios failing at its stage / at stage 6):")
    for feat, what in core.FEATURES.items():
        k = int(feat[0])
        counts = []
        for stage in sorted({k, 6}):
            make = lambda fake, stage=stage: core.Service(stage, fake, off={feat})
            counts.append(len(failures(make, stage, per_stage[stage])))
        flag = "" if all(counts) else "   <-- NOT NOTICED"
        if not all(counts):
            ok = False
        print("  %-22s %3s / %3s  %s%s" % (feat, counts[0], counts[-1], what, flag))

    ok = check_examples() and ok
    print("ALL OK" if ok else "PROBLEMS FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
