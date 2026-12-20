# Prototype checker

A small checker for the type, error and effect rules in [DESIGN.md](../DESIGN.md). It tests the design, and is not the start of a compiler. It needs Python 3.10 or later and nothing else.

```
python3 run.py          # check every Aye sample in DESIGN.md and run its examples
python3 selftest.py     # check that wrong programs are rejected, modules work together, and lookups work
python3 leaks.py ../DESIGN.md 10000 1     # 10,000 random programs with seed 1
```

| File | Contents |
|---|---|
| `grammar.py` | Lexer and parser. Reads the grammar from section 3.5 of DESIGN.md. |
| `check.py` | Types, errors, effects, storability, exhaustiveness (sections 4 and 5). Reads the standard declarations from Appendix B. |
| `interp.py` | Evaluator for pure code, capabilities, narrowing and cells. |
| `leaks.py` | Searches for functions that escape a narrowed block without its restrictions (section 5.6). |
| `selftest.py`, `reject.aye` | Wrong programs with the error code each must produce, and automatic damage to the samples. |
| `modules/` | A program of three modules with a test. `selftest.py` checks it and 14 damaged copies of it. |
| `prelude.aye` | Signatures for library functions that section 9.1 only names. |
| `aye.py` | A stand-in for the `aye` command with `check`, `test`, `show` and `find`. With more than one file, it checks them as one program. |
| `trial/` | Six tasks, hidden tests, and the results of a [first trial with agents](trial/README.md). |
| `comparison/` | Six changes to the same service in Aye and in TypeScript, with [the result](comparison/README.md). |
| `comparison2/` | The same for a service of eight modules, with and without tests to run, with [the result](comparison2/README.md). |
| `comparison3/` | Four changes to that service that tempt a break of its module rules, with [the result](comparison3/README.md). |
| `stubs.aye` | Declarations that fragments in DESIGN.md mention without showing them. |

## What the leak search does

Each random program creates a function inside `with Net = Net.only("a.example")`, wraps it in up to four layers, gets it out of the block, and calls it where the full `Net` is in force. The permitted host must be reached and the other host must not. The same programs also run with parts of the mechanism switched off, to show that the search can find leaks.

A search can find leaks but cannot prove that there are none. It covers only the ways of wrapping and calling that `leaks.py` knows, and only `Net`.

## Not covered

- **Runtime:** scheduling, cancellation, deadlocks, memory limits, replay, failure reports, SQL, HTTP and JSON. `par` runs its branches one after another, and `within` never times out.
- **Modules:** a program's modules must differ in the last part of their names, so `shop.items` and `billing.items` cannot both be used. A module that is named without a `use` line is noted (`N12`), as is a `use` that nothing needs.
- **Rules:** packages, grants, permitted SQL statements and recursive types (`E0310`, `E0311`, `E0703`, `E09xx` except `E0902` and the test part of `E0904`).
- **Automatic rewrites:** `N09`, `N12`, `N13` and `N14` are recognised. The others are not implemented.
- **Operators:** `E0307` is reported for `/`. `%` is rejected by the lexer.
