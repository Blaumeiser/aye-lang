# Comparison: six changes in Aye and in TypeScript

Section 13.2 of the design names the main risk: agents may write worse code in a language they were not trained on, and Aye bets that later changes are cheaper and safer anyway. This folder holds a first test of that bet, in two rounds: one run per language with Claude Opus 5.5, then three per language with the smaller Claude Haiku 5.5.

## Method

The plan in `PLAN.md` was written before any result.

1. A fresh agent that knew nothing about Aye wrote `spec/`: a back-office service for a shop (14 text commands, stock, orders, discounts, an outside payment system), six change requests that build on each other, Python references for each stage, and scenarios generated from them. `tools/verify.py` confirms that the references reproduce every scenario.
2. Two more agents wrote the starting programs in `start/`, one per language, from `SPEC.md` and the 10 visible scenarios. Both pass all 41 hidden scenarios of stage 0: Aye 406 lines, TypeScript 411.
3. Each run is a fresh agent that takes one starting program and receives the change requests one at a time through `./next`, with `./check` and `./test`. The instructions are the same apart from the language. An Aye agent also has the guide of Appendix A and `aye show` and `aye find`. After each change, the program is tested with the hidden scenarios of that stage, old and new.

`tools/make_ws.sh aye <name> start/office.aye` sets up such a workspace; `python3 tools/grade.py pilots/aye` grades the handed-in programs of a run. The TypeScript side needs `bun` and `tsc` (`TSC=` overrides the command).

## Results

Every run, in both languages and with both models, passed every hidden scenario after every change: 56, 69, 83, 93, 109 and 121 scenarios.

**Opus 5.5, one run per language** (`pilots/`)

| | Aye | TypeScript |
|---|---|---|
| Output tokens | 53,488 | 53,605 |
| New input tokens | 132,325 | 130,152 |
| Input read from cache | 4.30 million | 4.32 million |
| Tool calls | 48 | 56 |
| Failed `./check` runs | 0 | 1 |
| Library lookups | 17 | none available |
| Time | 7.6 minutes | 7.4 minutes |
| Program after the last change | 719 lines | 729 lines |

**Haiku 5.5, three runs per language** (`haiku/`), each run's figure in the order 1, 2, 3

| | Aye | TypeScript |
|---|---|---|
| Output tokens | 99,081 · 107,482 · 103,454 (mean 103,339) | 94,628 · 95,016 · 90,288 (mean 93,311) |
| New input tokens | 164,673 · 184,809 · 171,567 (mean 173,683) | 165,543 · 163,531 · 160,043 (mean 163,039) |
| Input read from cache | 3.92 · 6.91 · 4.20 million | 5.41 · 5.22 · 5.32 million |
| Tool calls | 52 · 120 · 41 | 96 · 99 · 105 |
| Failed `./check` runs | 0 · 2 · 2 | 1 · 2 · 3 |
| Library lookups | 2 · 15 · 4 | none available |
| Time | 7.0 · 8.2 · 7.7 minutes | 7.3 · 6.9 · 6.7 minutes |
| Program after the last change | 722 · 714 · 719 lines | 726 · 707 · 705 lines |

`pilots/` and `haiku/` hold the program after each change and the scenarios each agent added for itself.

## What it means

- **Safety: no difference found.** Every run of both languages reached the ceiling, so the plan's rule applies. The task does not separate the languages, even with the smaller model.
- **Cost: Aye was the same for Opus and somewhat dearer for Haiku.** Every Haiku run in Aye wrote more output than every Haiku run in TypeScript, about 11% more on average. With three runs each, so clean a split comes about by chance one time in ten, so this is a weak signal, not a result. It fits the risk the design names: an unfamiliar language costs a smaller model more.
- **Tool calls** were fewer in two of three Haiku runs in Aye, but one Aye run needed 120, so they show nothing either way.
- An agent that knew Aye only from a two-page guide kept a 700-line program correct through six changes, with both models. The cost of the unfamiliar language was zero to about 11% of output.
- More runs of this task would show little more. A useful next test needs changes that break more, to a larger program in several files, where seeing only part of the code matters.

## What the agents found unclear

- Where the change requests left room, the runs mostly chose the same reading: a payment made entirely with store credit resets the count of declined payments, and a return that gives back nothing still shows `given back 0`. The hidden scenarios agreed. Two Haiku agents read a declined payment as a change of state, against the rule that an error changes nothing; that reading produced the same replies.
- The Opus Aye agent did not find `while`, `break` or `continue` in the guide, and noticed that `x == none` is accepted although the guide said an optional must be unwrapped before `==`. All three Haiku Aye agents read the guide's `Timing` rule backwards, as "`Timing` cannot be combined with another capability", and wrote retries by hand instead of calling `task.retry`. `aye find "min"` listed `Int.min` last, behind text that merely contained "min", so one agent wrote its own; `aye find "loop"` found nothing; `aye show` printed the optional function type of `task.retry` without brackets. All of these are now fixed, and `selftest.py` checks the lookups.
- Several agents noted that `./test` lists only the first failing step of each scenario, and at most five scenarios.

## Limits

Seven runs per language at most, one program of one file, two models of one family. The author of Aye built the tools, and the Aye tools are a prototype. The TypeScript agents could rely on everything they know; the Aye agents had only the guide. The spec writer was told nothing about Aye, but did know that implementations in several languages would follow. Three Haiku agents broke the rule to stay in their folder: one listed the names of the tools folder, and two saved backup copies of their own program one folder up. None of them read hidden scenarios or changed anything the grading uses.
