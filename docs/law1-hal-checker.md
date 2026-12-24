# The Stack effects Checker, Written in HAL (Draft 1)

> **Retired 2026-12-24 (stage G of one-run-checker-plan.md).** `law1.hal` and its harness and suites left the build; the one-run checker (run-design.md, run_harness.py) replaces it. The file is in git history. This document is kept as a record of the design.

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

`law1.hal` is the Stack effects stack-effect checker written in HAL. It's the independent second implementation that the Python prototype (`stack_check.py`) is checked against, and the first step toward a trusted chain with no Python in it.

**Draft 1 reads the translator's emission log** (see `emission-log.md`) instead of HAL source text, and it **checks stack-comment declarations**.

**Files:**
- `law1.hal`: the checker
- `law1_hal_harness.py`: runs it inside the HAL model on a program's log
- `crosscheck_law1.py`: compares it with the Python prototype
- `law1_v0_text.hal`: the earlier draft that read source text, removed on 2026-12-21 (in git history); it was written in the old HAL alphabet, from before 2026-11-23.

---

## 1. What changed from draft 0

| | Draft 0 (read source text) | Draft 1 (reads the log) |
|---|---|---|
| Input | HAL characters | 32-bit log cells, one per pass |
| Text modes (literal, comment, name, J/U target) | needed | **gone**: the log is already decoded |
| `B … E` scopes | unsupported | **free**: references are definition numbers |
| Run-time words (`D C Z` `` ` ``), tick, `[ ]` | unsupported | **free**: they're ordinary log records |
| Declarations `( a b -- c )` | ignored | **parsed and checked** |
| Results indexed by | character | definition number |
| Size (logic, excluding blanks and comments) | 1,051 characters, 46 words | 1,503 characters, 59 words |
| Effect table | 556 characters | 448 characters (only simple characters needed now) |

Most of the growth is the declaration parser, about 430 characters. Removing the text modes roughly paid for supporting scopes, run-time words and tick.

## 2. Declarations, parsed exactly as the prototype does

The NOTE cell holds the stack comment's text verbatim. The checker reads it one byte at a time, four bytes per log cell, using the same rule as `parse_comment`:
- **The first two dashes in a row** separate inputs from outputs. They don't have to be a separate word: `a--b c` declares 1 input and 2 outputs.
- **Items** are runs of non-blank characters, and **every item counts**, typed or not (`x:u32`, `0..31`). A token that is a lone `|` ends the items: the tags after it aren't counted, and no dashes there count. (Before 2026-11-24, a name containing `:`, such as `rec:5`, was skipped instead.)
- **No `--` anywhere** means no declaration.

Then, as in the prototype:
- A **self-call** uses the declared effect.
- At the end of the word, the **declared net change** must match the body's (error 6).
- The **declared inputs** can't be fewer than the body needs (error 7).
- **Words that never return** ignore their declaration, again matching the prototype.

## 3. Checked by the laws it implements

Before use, the Python checkers were run on `law1.hal` draft 1 itself:
- **Stack effects:** every stack comment in the file is a correct declaration.
- **Max stack depth:** peak usage is 6 parameter-stack and 9 return-stack cells.
- **Termination:** every word provably finishes. The main loop does one pass per log cell, so the cell count is the measure. There are no open obligations.

## 4. Cross-check against the Python prototype

Random programs mixed definitions with 15 different stack-comment shapes (including `a--b c`, `---`, `a- -b`, `x:1 y -- z w:2`, and no `--` at all), `B … E` scopes with shadowing, run-time `D` words, `'c`, `[ … C ]`, calls, `J`/`U`, self-calls, `X` and `{ }`. Both checkers had to agree on **every word's effect** up to the first failing word, and on **which word fails first, and why**.

| Run | Programs checked | Agreed |
|---|---|---|
| seed 2026 | 1,302 | all |
| seed 99 | 2,608 | all |
| seed 7, mostly without declarations, so more programs pass | 2,609 | all |

Across the three runs:
- **882 programs passed completely.** That includes 202 with declarations, 90 with scopes, 181 with run-time words and 168 with a word that never returns.
- **Every error kind occurred and matched:**

| Error | Count |
|---|---|
| inconsistent exits | 89 |
| loop changes depth | 2,554 |
| self-call without declaration | 368 |
| `X` | 484 |
| declared net is wrong | 1,949 |
| declared too few inputs | 193 |

The other ~980 generated programs were rejected by the translator itself, for example with unbalanced `{ }`, so neither checker saw them.

## 5. Not supported yet

1. **`X`** is still refused, by both checkers, until typed execution tokens (Typed execution tokens).
2. **Max stack depth and Termination in HAL.** Max stack depth is next. Termination waits for Value ranges's design, as planned.
3. **`seeHAL` in HAL** would be a small program reusing this checker's cell-walking loop.

## 6. Change, 2026-11-23: opcodes and the new HAL alphabet

- **The effect table is indexed by opcode number**, matching the log, not by character.
- The source was converted to the new alphabet (over `O`, rshift `>`) with `hal_convert.py`, which follows the translator's grammar. Helper names `.` and `>` became `3` and `4`.
- After the change it still passes the Python Stack effects, Max stack depth and Termination on itself (peaks 6 and 9), and it agrees with the Python prototype on 2,612 more random programs (seeds 2026 and 99).

## 7. Change, 2026-11-24: prefix tables, two-character names, new opcodes

- **Respelled with `hal_prefix_convert.py`:** prefixed operations, and two-character word names (the old single lowercase names doubled: `v` → `vv`, `r` → `rr`). The harness now runs it as `addr ncells rr`.
- **Its effect table gained opcodes 43–51,** for the 9 new operations.
- **NAME2 log cells are skipped** as an unknown kind, with no code change.
- **Every word's content hash is identical** before and after the respelling (59 of 59), since hashes use opcodes, not spellings.
- **It agrees with the Python prototype** on random programs that use the new operations and names with any printable second character.
