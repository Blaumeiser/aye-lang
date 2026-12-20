# Third comparison: the same changes without tests to run. Plan, written before any result

*Added afterwards:* the runs followed this plan; see README.md.

**Question.** In both comparisons so far, every run in both languages passed every hidden scenario, partly because each agent could run scenarios and fix what failed. Does the language help when the only feedback is its own checker?

**Material and runs.** As in the second comparison: the same specification, change requests, starting programs and hidden scenarios; three fresh Claude Haiku 5.5 agents per language. The one difference: the workspace has no `./test`. The visible scenarios stay in the folder as examples. The instructions say that `./check` is the only tool, and that the program must not be run in any other way. `./check` does what each language's checker does: the TypeScript compiler in strict mode, and `aye check`, which also runs the `examples` blocks of Aye functions (section 6 of the design), because that is part of how Aye checks a program.

**Primary measures**
1. Safety: hidden scenarios failed after each change, and the number of changes after which any failed.
2. Cost: output tokens and total tokens per run.

**What would count for Aye:** fewer failed scenarios or fewer changes with failures. **Against:** the opposite. A difference of a few scenarios in one run is noise; with three runs per language only a clear and consistent difference counts.

**Known limits.** Aye's checker runs examples and TypeScript's compiler runs nothing, so this compares the two languages' checking as designed, not type systems alone. Agents may break the rule not to run the program; their transcripts are searched for it.
