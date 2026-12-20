# Trial: can an agent write Aye from the guide alone?

```
python3 grade.py reference                     # my own solutions, which must pass
python3 grade.py runs/2026-12-20/a1/final      # one agent's programs
```

`tasks/` holds what the agents were given, together with the guide from Appendix A and `../aye.py` as the `aye` command. `hidden/` holds the tests they did not see. `runs/` holds their first drafts and final programs.

## Run of 20 December 2026

Three fresh Claude agents (Claude Opus 5.5) worked separately on the same six tasks. Each wrote all six programs before its first check.

| | Agent 1 | Agent 2 | Agent 3 |
|---|---|---|---|
| Drafts accepted at the first check | 2 of 6 | 2 of 6 | 3 of 6 |
| Errors in the drafts | 6 | 7 | 7 |
| of these, a missing `_` in `else _ { .. }` | 6 | 7 | 4 |
| Programs accepted in the end | 6 | 6 | 6 |
| Final programs passing all hidden tests (of 5) | 4 | 4 | 4 |
| Library lookups before the first check | 71 | 75 | 69 |

- With only the missing `_` added, 17 of the 18 drafts would have been accepted. The last one built a distinct value with `AccountId(1)`; the guide did not show `AccountId.from(1)`.
- The failed test is the same for all three: an address that occurs twice should get one mail. The task said "one mail to each address, even if the address occurs twice", and all three sent two. I count it as failed, but the sentence can be misread, and the mistake has nothing to do with Aye.
- `users.aye` has no tests, because the prototype has no database. I read the three versions and found no errors.
- All three found the same bug in the evaluator: on a call returning `T? ! E`, `else e` also ran when the call succeeded with `none`. It is fixed, and section 5.2 now states the rule.
- The logs show no access to files outside each agent's folder. A crash did show them a few lines of the evaluator's source.

## What this does not show

Three agents and six small programs are a small sample. There was no comparison with another language, and only one task changed existing code. The guide was corrected after the run, and the corrected version has not been tried.
