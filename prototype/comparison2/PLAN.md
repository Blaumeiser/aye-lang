# Second comparison of Aye and TypeScript: plan, written before any result

*Added afterwards:* the runs followed this plan. Before any program was written, the material was changed so that the tests supply the fake provider, and `interface/` was added; see README.md.

**Question.** The first comparison (`../comparison/`) could not separate the languages: one file of 700 lines, and every run of both languages passed everything. Does Aye make changes safer or cheaper when the program is spread over several modules, too large to reread whole, and each change reaches into several of them?

**Material.** An agent that is told nothing about Aye writes the specification of a service of about 1,500 lines, split into prescribed modules, six change requests that each must be made in several modules, Python references for each stage, and scenarios with expected results. The change requests are of kinds that occur in maintenance: an operation that gains a new way to fail, a new state that every place handling states must treat, data that changes shape, a shared rule that changes, an outside call needed where there was none, and a new report over existing data. Two further agents each write the starting program, one per language, with the prescribed modules. A starting program is used once it passes all hidden scenarios of stage 0.

**Runs.** Three per language with Claude Haiku 5.5, each a fresh agent. It gets the change requests one at a time through `./next` and cannot go back. Instructions, tools and limits are the same as in the first comparison, except that the program is a folder of files.

**Primary measures**
1. Safety: hidden scenarios failed after each change, and the number of changes after which any failed.
2. Cost: output tokens and total tokens per run.

**Secondary measures:** tool calls, failed checks, time, and for each failed scenario, whether it tests the change just made or behaviour that should have stayed the same.

**What would count for Aye:** fewer changes with failures at similar cost, or similar safety at lower cost. **Against:** the opposite. If both languages pass nearly everything again, the result on safety is "no difference found".

**Known limits.** Three runs per language detect only large differences. One program, one model family. The Aye tools are a prototype, and the author of Aye built the harness and the module checker.
