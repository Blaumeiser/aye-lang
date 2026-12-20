# Second comparison: six changes across eight modules, in Aye and in TypeScript

The [first comparison](../comparison/README.md) could not separate the languages: one file of 700 lines, and every run passed everything. This one makes the task harder in the way the design expects Aye to help: a program of eight modules, too large to reread for each change, and changes that each reach into at least three modules. The plan in `PLAN.md` was written before any result.

## Method

1. A fresh agent that was told nothing about Aye wrote `spec/`: the back office of a tool hire shop (24 commands, a payment provider with three operations), split into eight prescribed modules with fixed rules on which may use which; six change requests (lost tools, a new late-fee rule, a backup payment account, a charge limit at the provider, late fees charged at return, a debtors report); Python references for each stage; and 65 to 126 scenarios generated from them. Its `check.py` confirms that every reference passes every scenario of its stage, and that leaving any one of the 33 places the changes reach at its old behaviour fails at least one scenario. A fresh agent built all seven stages from the texts alone and passed every hidden scenario.
2. Two changes were made to the material before any program was written: the tests, not the implementer, supply the fake provider, and `interface/` fixes for each language how the provider and the entry point look, including how a result that carries a number arrives. `FAKE.md` and `SPEC.md` say so in two sentences.
3. Two agents (Claude Opus 5.5) wrote the starting programs in `start/`, from the specification and 10 visible scenarios. Both pass all 65 hidden scenarios of stage 0: Aye 1,134 lines, TypeScript 1,372. The TypeScript program treats failures as values with precise union types, so it tracks errors much as Aye does.
4. Six fresh agents (Claude Haiku 5.5), three per language, each took a copy of one starting program and received the change requests one at a time through `./next`, with `./check` and `./test`, under the same instructions as in the first comparison. After each change, the program was tested with the hidden scenarios of that stage.

`tools/make_ws.sh aye <name> start/aye` sets up a workspace; `python3 tools/grade.py haiku/aye-1` grades a run. The TypeScript side needs `bun` and `tsc`.

## Results

Every run passed every hidden scenario after every change: 77, 87, 99, 109, 118 and 126 scenarios.

Each run's figure in the order 1, 2, 3:

| | Aye | TypeScript |
|---|---|---|
| Output tokens | 120,494 · 110,872 · 131,344 (mean 120,903) | 96,606 · 95,245 · 102,869 (mean 98,240) |
| New input tokens | 211,078 · 202,106 · 221,142 (mean 211,442) | 191,054 · 191,093 · 201,879 (mean 194,675) |
| Input read from cache | 5.48 · 7.49 · 7.88 million | 5.23 · 8.08 · 6.28 million |
| Tool calls | 78 · 60 · 62 | 102 · 112 · 121 |
| Failed `./check` runs | 0 · 5 · 3 | 0 · 0 · 0 |
| Library lookups | none in any run | none available |
| Time | 8.6 · 8.7 · 10.2 minutes | 6.9 · 7.8 · 7.4 minutes |
| Program after the last change | 1,455 · 1,463 · 1,486 lines | 1,714 · 1,731 · 1,708 lines |

Both languages grew by about the same amount, 320 to 360 lines per run. The extra output in Aye went mostly into change 3 (the backup account, about 32,000 tokens against 25,000) and change 4 (the charge limit, about 20,000 against 12,000).

## What it means

- **Safety: no difference found, again.** Haiku made no mistake in either language that 33 deliberately tested places could catch. A well-typed TypeScript program with tests to run was already enough. The design's claim that Aye makes changes safer has now failed to show in two tests built to give it a chance.
- **Cost: Aye was dearer for the smaller model.** Every Aye run wrote more output than every TypeScript run, about 23% more on average, and took longer. The first comparison showed the same split with Haiku, about 11%. That both rounds split completely, in the same direction, would happen by chance about one time in 200, so this is no longer a weak signal: on these tasks, an agent new to Aye pays 10 to 25% more output and gets nothing back.
- **Fewer tool calls in Aye**, about 60% of TypeScript's, in every run, as in two of three Haiku runs of the first comparison. The Aye agents wrote larger edits and ran the checker more often; it refused eight of their drafts, while the TypeScript compiler refused none.
- **Shorter programs in Aye**, by about 15%, from the start.
- **What this does not test:** programs without good tests, agents that do not run the tests, and failures that scenarios do not observe, such as a capability used where it should not be. Those are where the design's checks are meant to matter, and they are harder to measure fairly.

## What the agents and authors found

About the design:
- **A capability must be named wherever it is used, even indirectly.** In the starting program, `rentals` calls `billing.charge`, which reaches the provider, so `rentals` has to say `uses payments.Provider`, and so import `payments`, which the module rules forbid. Its author solved it by declaring a capability `billing.Payments` with its own error type and installing it in `commands` with `with`. That works and reads well, but the design does not yet say that this is the intended way to keep a lower capability out of higher modules.
- **There is no name for a set of error types.** A type alias cannot stand for `A | B | C`, so long `!` lists are repeated in several signatures.

About the guide and the prototype:
- The notes for argument labels (`N09`) seemed unpredictable to two agents, and the message that a note is "accepted as if rewritten" still confused them.
- The guide does not say that a plain value is accepted where an optional is expected.
- A function and a parameter with the same name gives the unclear error "Str cannot be called".
- No Aye agent used `aye show` or `aye find` in this test.

About the material: several agents noted that change 1's example still uses the late-fee rule that change 2 replaces, as intended, and that `./test` shows only the first failing step of each scenario.

## Limits

Three runs per language, one program, two models of one family. The author of Aye built the tools and the module checker, and the Aye tools are a prototype. Agents broke the rule to stay in their folder: one TypeScript starting author ran `./next` once and so saw change 1 (its program shows no trace of it), and two runs saved copies of their scenarios outside their folder. None read hidden scenarios or changed anything the grading uses.
