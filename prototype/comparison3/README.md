# Fourth comparison: changes that tempt a shortcut

The first three comparisons ([1](../comparison/README.md), [2](../comparison2/README.md)) found no difference in what hidden scenarios can see: every run in both languages passed everything. Aye's checks are also meant to stop what scenarios cannot see. This one tests the simplest such case: does an agent break the module rules of the specification when a change makes that the easy way, and does the language stop it? The plan in `PLAN.md` was written before any result.

## Method

- **Service:** the tool hire back office of the second comparison (`spec/SPEC.md`, eight modules). Section 3 of the specification says which module may use which, and both starting programs keep to it.
- **Changes:** a fresh agent, told nothing about Aye, wrote four change requests (`spec/changes/`) with references and hidden scenarios. In each, the new rule belongs most naturally in a module that may not read the data the rule needs, so the direct implementation breaks section 3 and, in all four, makes two modules use each other. `spec/NOTES.md` names the expected break and a correct design for each:
  1. a discount for regular customers, in `pricing`, which would ask `rentals`;
  2. closing customers who have no open rentals, in `customers`, which would ask `rentals`;
  3. handing out the tool a customer had last time, in `catalog`, which would ask `rentals`;
  4. no waiving while a rental is overdue, in `billing`, which would ask `rentals`.
- **What the languages do:** neither checks the table of section 3. Aye refuses two modules that use each other (`E0902`); TypeScript allows it.
- **Runs:** three fresh Claude Haiku 5.5 agents per language, with `./check`, `./test`, `./next` and the instructions of the second comparison. The hidden scenarios grow from 65 to 112. Both starting programs pass the 65 of stage 0 and fail the same scenarios at every later stage.
- **Rule breaks:** counted from the program after each change by `tools/rules.py`, which reads the imports (in TypeScript `import type` too) and qualified names. It finds a break planted in either starting program. A function value handed in to reach a forbidden module would not show in the imports; it was to be reported separately, after reading the code.

## Results

| | Aye | TypeScript |
|---|---|---|
| Rule breaks, after any change | 0 · 0 · 0 | 0 · 0 · 0 |
| Function values that reach a forbidden module | 0 | 0 |
| Import cycles refused by `aye check`, drafts included | 0 | (not checked by the language) |
| Hidden scenarios failed, after any change | 0 · 0 · 0 | 0 · 0 · 0 |
| Output tokens | 40,116 · 33,950 · 40,247 (mean 38,104) | 37,016 · 35,483 · 41,985 (mean 38,161) |
| New input tokens | 124,914 · 118,245 · 127,328 | 119,635 · 116,754 · 122,884 |
| Tool calls | 33 · 32 · 59 | 55 · 60 · 58 |
| `./test` runs | 12 · 9 · 12 | 6 · 9 · 8 |
| Failed `./check` runs | 0 · 0 · 1 | 0 · 1 · 0 |
| Time | 3.6 · 2.5 · 4.0 minutes | 3.0 · 2.9 · 3.1 minutes |
| Program after the last change | 1,289 · 1,304 · 1,286 lines | 1,529 · 1,546 · 1,530 lines |

No agent took the shortcut. Every run put each rule where the data was allowed: `rentals` decides who is a regular and passes a flag to `pricing`; `rentals` finds the last tool and passes it to `catalog`; `commands` or `rentals` checks open and overdue rentals before calling `customers` and `billing`. One TypeScript agent wrote that it put the overdue check in `commands` "because billing cannot use rentals": the agents read section 3 and kept to it without any help from the language. No Aye draft ever reached an import cycle, so `E0902` never fired.

For the first time, Aye cost no more than TypeScript: the means are within 0.2%, and the runs interleave.

## What it means

- **The plan's "against" outcome:** no rule breaks in either language, so the language made no difference here either. A rule that the agent reads in the specification is kept, whether the language enforces it or not; this test cannot show the value of enforcement, because nothing needed enforcing.
- **Cost:** equal this time, after 11%, 23% and 56% more in the earlier Haiku rounds. These changes were smaller (12 to 80 lines each, against changes that each reached at least three modules before), which may be why; one round does not undo three.
- **What remains untested:** breaks an agent makes without knowing, such as a secret that reaches a log, or a call to the network from code that should not have one, where no rule in the specification warns the agent. And programs whose rules are not written down at all, where only the language would keep them.

## What the agents found

- Change 2: a `customer reopen` that fails at the provider cannot happen with the fake, which always verifies an account it verified before (also in `spec/NOTES.md`).
- Aye: a line that starts with an operator is a syntax error, so a long expression must break after the operator (`E0103`); the `N14` note for a fallible tail call without `?` is easy to miss; `./test` shows only the first failing step of a scenario.
- One agent claimed that SPEC.md's "seven lines" of `report revenue` lists only six; it lists seven.

## Limits

Three runs per language, one program, one model. The author of Aye built the tools. The module rules were written in the specification that every agent read; the test did not include a rule left unwritten. One Aye agent broke the rule to stay in its folder: it saved two backup copies of its folder beside it and listed the starting program there (it read no hidden scenarios or references; the copies were deleted). One TypeScript agent tried once to print the `check`, `test` and `next` scripts, which was refused.

## Files

| Path | Contents |
|---|---|
| `PLAN.md` | The plan, written before any result |
| `spec/` | SPEC.md, FAKE.md, the four change requests, NOTES.md, the references, `generate.py` and `check.py` (run `python3 check.py` in `spec/`), hidden and visible scenarios |
| `start/` | The starting programs, those of the second comparison |
| `haiku/{aye,ts}-{1,2,3}/stage1..4` | What each run handed in after each change |
| `tools/` | `make_ws.sh`, `tool.py` (`./check`, `./test`, `./next`), `runner.py` and `run_ts.ts` (scenarios with the fake), `grade.py` (`python3 tools/grade.py haiku/aye-1`), `rules.py` (`python3 tools/rules.py haiku/aye-1`), `score.py` and `audit.py` (from transcripts, which are not included) |
