# Comparison: six changes in Aye and in TypeScript

Section 13.2 of the design names the main risk: agents may write worse code in a language they were not trained on, and Aye bets that later changes are cheaper and safer anyway. This folder holds a first test of that bet. It was planned for five runs per language and stopped after one each, for the reason given below.

## Method

The plan in `PLAN.md` was written before any result.

1. A fresh agent that knew nothing about Aye wrote `spec/`: a back-office service for a shop (14 text commands, stock, orders, discounts, an outside payment system), six change requests that build on each other, Python references for each stage, and scenarios generated from them. `tools/verify.py` confirms that the references reproduce every scenario.
2. Two more agents wrote the starting programs in `start/`, one per language, from `SPEC.md` and the 10 visible scenarios. Both pass all 41 hidden scenarios of stage 0: Aye 406 lines, TypeScript 411.
3. Two fresh agents of the same model (Claude Opus 5.5) each took one starting program and received the change requests one at a time through `./next`, with `./check` and `./test`. The instructions were the same apart from the language. The Aye agent also had the guide of Appendix A and `aye show` and `aye find`. After each change, the program was tested with the hidden scenarios of that stage, old and new.

`tools/make_ws.sh aye <name> start/office.aye` sets up such a workspace; `python3 tools/grade.py pilots/aye` grades the handed-in programs. The TypeScript side needs `bun` and `tsc` (`TSC=` overrides the command).

## Results

| | Aye | TypeScript |
|---|---|---|
| Hidden scenarios passed after changes 1 to 6 | 56, 69, 83, 93, 109, 121: all | 56, 69, 83, 93, 109, 121: all |
| Output tokens | 53,488 | 53,605 |
| New input tokens | 132,325 | 130,152 |
| Input read from cache | 4.30 million | 4.32 million |
| Tool calls | 48 | 56 |
| Failed `./check` runs | 0 | 1 |
| Library lookups | 17 | none available |
| Time | 7.6 minutes | 7.4 minutes |
| Program after the last change | 719 lines | 729 lines |

`pilots/` holds the program after each change and the scenarios each agent added for itself.

## What it means

- An agent that knew Aye only from a two-page guide maintained a 700-line program as safely and as cheaply as in TypeScript. In this run, the cost of an unfamiliar language was near zero.
- It says nothing about whether Aye is better. Both reached the ceiling, so the plan's rule applies: on safety, no difference was found. Cost was the same within a few percent, which one run per language cannot tell apart from chance.
- More runs of the same task would most likely give the same result, so the remaining eight were not run. A useful next test needs changes that break more, to a larger program spread over several files, where seeing only part of the code matters.

## What the agents found unclear

- Both chose the same reading where the change requests left room: a payment made entirely with store credit resets the count of declined payments, and a return that gives back nothing still shows `given back 0`. The hidden scenarios agreed.
- The Aye agent did not find `while`, `break` or `continue` in the guide, and noticed that `x == none` is accepted although the guide said an optional must be unwrapped before `==`. The rule is that an optional can be compared with another optional or `none`, not with a plain value. Both points are now in the guide.
- Both noted that `./test` lists at most five failures.

## Limits

One run per language, one program of one file, one model. The author of Aye built the tools and the Aye tools are a prototype. The TypeScript agent could rely on everything it knows; the Aye agent had only the guide. The spec writer was told nothing about Aye, but did know that implementations in several languages would follow.
