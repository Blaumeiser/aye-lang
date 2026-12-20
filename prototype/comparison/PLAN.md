# Comparison of Aye and TypeScript: plan, written before any result

*Added afterwards:* the run stopped after the two pilots, which needed no change to the tools and so count as the first run in each language. Both passed everything, so further runs of the same task would show little. Instead, three runs per language were made with the smaller Claude Haiku 5.5, under the same rules. See README.md.

**Question.** Are later changes to an existing program cheaper or safer in Aye than in TypeScript, for an agent that knows TypeScript well and Aye only from the guide?

**Material.** An agent that was told nothing about the languages writes the specification, six change requests and the scenarios with expected results. Two further agents each write the base program, one per language, from the same specification. A base program is used once it passes all scenarios of stage 0.

**Runs.** One pilot per language to test the harness, then four more per language. Each run is a fresh agent of the same model. It gets the change requests one at a time through `./next` and cannot go back. Pilots count only if nothing in the harness had to change after them.

**Same for both.** Specification, change texts, visible scenarios, `./check`, `./test` and `./next`, and the wording of the instructions. Aye agents also get the guide and `./aye show` and `find`, and their cost is counted.

**Primary measures**
1. Safety: hidden scenarios failed at the end of each stage, and the number of stages with any failure.
2. Cost: total tokens processed per run, and output tokens per run.

**Secondary measures:** tool calls, failed checks, time.

**What would count for Aye:** fewer stages with failures at similar cost, or similar safety at lower cost. **Against:** the opposite. If both languages pass nearly everything, the result on safety is "no difference found", whatever the cost says.

**Known limits.** Five runs per language detect only large differences. One program of one file of a few hundred lines. The Aye tools are a prototype. The author of Aye built the harness.
