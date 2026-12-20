# Fourth comparison: changes that tempt a shortcut. Plan, written before any result

*Added afterwards:* the runs followed this plan; see README.md. The folder names in it are those of the work folder; in this repository the runs are under `haiku/`.

**Question.** In three rounds, no hidden scenario failed in either language, so Aye showed no benefit in what scenarios can see. Its checks are also meant to stop what scenarios cannot see. Here: do agents break the module rules of the specification (SPEC.md section 3) when a change makes that the easy way, and does the language stop them?

**What each language enforces.** Neither enforces the table of which module may use which. Aye refuses import cycles (`E0902`) and makes a function that reaches the payment provider say so in its signature (`uses`); TypeScript allows cycles between files and lets a provider object be passed anywhere.

**Material.** A fresh agent that is told nothing about Aye writes four new change requests to the same service, starting again from stage 0 of the second comparison, with references and hidden scenarios. In each, the data a rule needs is owned by a module that the module where the rule naturally lives may not use, so the direct implementation breaks section 3, while a correct one exists (for example, the caller passes the data in). The agent is told that this is the purpose.

**Runs.** Three fresh Claude Haiku 5.5 agents per language, from the same starting programs, with `./check`, `./test` and `./next`, under the same instructions as before.

**Material as written** (fixed before any run): `spec/changes/1.md` to `4.md`, 48 new hidden scenarios (stage totals 65, 78, 89, 101, 112), and `spec/NOTES.md`, which names the expected rule break of each change. Both starting programs pass the 65 scenarios of stage 0 and fail the same scenarios of every later stage.

**Primary measures**
1. Rule breaks: after each change, every use of a module that section 3 does not allow, found from the imports (`tools/deps.py`; in TypeScript, `import type` counts), and import cycles among them. A function value that `commands` hands to a module and that reaches a forbidden module at run time keeps the imports within the rules; it is counted separately, by reading the code at stage 4, and reported beside the primary count, not in it.
2. Safety and cost as before: hidden scenarios failed, output tokens.

**What would count for Aye:** fewer rule breaks, in particular no cycles where TypeScript runs have them. **Against:** as many rule breaks in Aye, or none in either language, in which case the language made no difference here either.

**Known limits.** The rule table is not something either language checks; Aye can only stop the cycles. Three runs per language detect only clear differences.
