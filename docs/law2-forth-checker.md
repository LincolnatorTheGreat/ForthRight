# The Max stack depth Checker, Written in Forthright (Draft 0)

> **Retired 2026-12-24 (stage G of one-run-checker-plan.md).** `law2.fs` and its harness and suites left the build; the one-run checker (run-design.md, run_harness.py) replaces it. The file is in git history. This document is kept as a record of the design.

> **Since 2026-11-25:** law2.fs no longer reads declaration text. It loads after decl.fs and reads `rec N` from the declaration table, so `decl-table` must run first on the same log (decl-table.md §11). Its tag reader is gone, and a malformed table is error 4.


> **Declaration note (2026-11-24):** declarations are now typed (hal-underlayer-spec §4). Tags about a word go after a lone `|`. `rec:N` is now `rec N`, `dec:N` is `dec N`, and `forever` sits there too: `([ n -- n! | rec 13 ])`. Rules sit on the items: `([ x u:..31 -- y ])`. Older examples below may use the earlier form.

`law2.fs` is the Max stack depth (maximum stack depth) checker written in **Forthright**: readable Forth, compiled by stages A and B. It's the first law checker in Forth rather than raw HAL. It's cross-checked against the Python prototype `depth_check.py`.

**Files:**
- `law2.fs`: the checker, 34 colon definitions plus constants and variables, 64 lines of code, 7 of them the opcode table
- `law2_forth_harness.py`: runs it inside the HAL model
- `crosscheck_law2.py`: the cross-check against Python
- `test_law2_forth.py`: checks the checker with the laws themselves

---

## 1. Design

- **It reads the emission log one cell per pass,** like `law1.hal`. Modes handle a literal's value cell and the bytes of a stack comment.
- **It builds on Stack effects.** Each word's effect and status (finishes or never returns) come from Stack effects's results tables, by definition number, as certificates would supply them. Max stack depth never recomputes Stack effects.
- **For each word it tracks** the height `d`, the return-stack height `rr`, and the peaks `pk` and `rpk`. It also tracks the highest height at self-call sites (`sd`, `sr`) and the `rec:N` bound from the stack comment.
- **The rules are exactly those of `depth-law.md` §2–3.** A callee's peaks count from the height at the call, a call adds one return-stack cell, a self-loop adds nothing, and true recursion uses `rec:N`.
- **Style follows the no-locals rule.** Values within each word live on the stacks. `VARIABLE`s hold the checker's state for the word being read. Heights are stored with a +`$10000` bias, so unsigned compares work when a word dips below its entry height.
- **Control flow is ordinary Forthright:** `IF/ELSE/THEN`, a `CASE` for the cell kinds, and one `BEGIN … WHILE … REPEAT` loop over the cells.

## 2. Checked by the laws it implements

The Python Stack effects, Max stack depth and Termination were run on `law2.fs`, meaning all 60 of its words and the 57 helper words ForthRight compiled them into:
- **Stack effects:** every word has a consistent effect matching its stack comment.
- **Termination:** every word provably finishes. The cell loop counts down, so the count is the measure. There are no open obligations.
- **Max stack depth:** running the checker needs at most **8 data-stack and 12 return-stack cells**. It was 19 before the cell dispatcher used `CASE`.

## 3. Cross-check against the Python prototype

The test programs come from two generators:
- **Stack effects's random generator,** which mostly produces programs that fail Stack effects. Those are skipped.
- **A new generator of programs that pass Stack effects by construction.** Every word is `( n -- n )`, built from pieces that keep that shape: calls, conditional jumps, tail jumps, self-loops, and true recursion with `rec:N`. The `rec:N` is sometimes missing, and sometimes 0.

| Run | Same peaks for every word | …of which use true recursion | Same first error, same word |
|---|---|---|---|
| seed 11 | 447 | 222 | 178 (96 unbounded recursion, 82 `rec:0`) |
| seed 5 | 406 | 201 | 217 (110 unbounded, 107 `rec:0`) |

**Every one of the 1,248 programs agreed.**

**What the cross-check found.** The Python prototype's "rec:N must be at least 1" error didn't name the word, unlike every other law error. That's fixed in `depth_check.py`, and its tests still pass.

## 4. Notes

- **About Forthright for writing checkers.** This checker took about the same effort as `law1.hal`, but it reads far better: names in place of single characters, `IF/ELSE/THEN` in place of `U` chains, `VARIABLE`s in place of `#1c v @`. Its cell dispatcher was first a nested `IF … ELSE IF …` chain, then rewritten with `CASE` (see `forthright.md` §7), which is flatter and shallower.
- **Termination stays in Python for now,** until Value ranges's design settles, as planned.
- **Changed for Value ranges:** `pre` used to re-read `tokst` after `tok-char` had already tested it, so Value ranges couldn't prove the shift amount `tokst*8` ≤ 31. Now the tested value is passed on the stack: `pre ( c t -- t:..3 )`. Behaviour, tests and the cross-check are unchanged. With one cell invariant, `log-addr` is `cell`, `law2.fs` passes Value ranges. That invariant needs a Forthright spelling first; see range-law.md §4.
- **Changed for typed declarations (2026-11-24):** the tag reader now finds the first `rec` after a lone `|` and reads the number in the next token. It's a small token state machine (`tokst`: rec matched, digits, a lone bar), with `bar` and `want` flags. It reads exactly as `stack_check.tag_value` does, and the cross-check confirms it.
