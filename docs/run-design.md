# Stage F: the run, design (2026-12-23)

Status: approved 2026-12-24, with the answers in §5. F1 done 2026-12-24 (module `logs`, `gr-span`, crosscheck_logs.py). F2 done 2026-12-24 (rows +24/+28, run.fs's nodes and step, test_run.py). F3 (a–d: special cases, control, contracts, memory) done 2026-12-24. F4 (Stack effects, Max stack depth and Termination as law modules; Value ranges' program-wide part) done 2026-12-24. F5 (the formula reader, formula.fs; formulas still refused as needing Law 8) done 2026-12-24. F6 (run_harness.py, crosscheck_run.py, native_run.py) done 2026-12-24. Stage G (the old checkers retired) done 2026-12-24. The decision audit's fixes (one run with the laws as hooks, arenas, starting values against the image, interning by counter, narrowing back) done 2026-12-24. Stage F of one-run-checker-plan.md. It builds on what stages A–E made: the log's module marks (A), the operation rows (B), the reader kit and vocabularies (C), tags and exact arithmetic (D), and plain intervals, `ivals.fs` (E). It follows decisions P1–P5 (checker-review.md §6) and the producer/verifier split (§10a).

## 1. What the run is

**One pass over each word, from its declaration.** The run reads a word's operations in order, as walker.fs does now. It keeps a stack of value **nodes**: each node is an operation and its operands, plus an interval from ivals.fs. The word's inputs are nodes made from its declared rules. At the end it has, for every exit:
- the output nodes and their intervals;
- what A holds;
- how deep each stack went;
- what each loop-back carried.

**Law modules read what the run recorded.** They don't walk the code themselves. Each law is a few words called at fixed events, and one pass serves every law:

| Event | Stack effects | Max stack depth | Termination | Value ranges |
|---|---|---|---|---|
| word start | | | the measure's start value | inputs from contracts |
| each operation | counts from the row | depth from the row | | preconditions, exactness |
| a call | the callee's effect | the callee's peak | the callee finishes | arguments meet the callee's contract |
| a loop-back | balance | | the measure went down | the contract holds again |
| an exit | balance | | | outputs meet the contract |
| word end | the word's effect | its peak | its verdict | its summary |

The hooks are **compiled-in calls, not vectors.** An `execute` can't be checked until Law 6 and regions, so the run calls each law's words directly, as decided for the shared reader (P4). Adding a law means adding its calls to those hook words.

**Groups:** a parent and its parts (IF branches, CASE arms, loop passes) are run as one group, as range_check does, so a test the caller made still narrows inside the part.

## 2. The pieces

| Piece | What it does | Built from |
|---|---|---|
| Log reader | One `walk-log` over the log's kinds, and a group reader on top that hands the run a parent with its parts | the variant declared once (P4); replaces law2/law3/walker's own readers |
| Operation rows | +24: the ivals word for the range (e.g. `iv-add`). +28: the precondition kind: none, shift ≤ 31, divisor ≥ 1, flag 0..1, cell-aligned address | the rows from stage B, whose +24 and +28 were reserved for this |
| Nodes | (op, a, b, interval), interned per word so equal expressions are one node; the interning table is sized from the word's length | an arena per word, released at the word's end (P4); no layout pass, no generation stamps |
| The step | Generic for every pure operation: pop by the row's counts, check the precondition, compute the interval with the row's ivals word, intern, push | the row table: one step, not a CASE per opcode |
| Special operations | Calls (by summary, or a part run inline), tail jumps and loop-backs, `U` tests, the return stack, A, memory fetches and stores, `Sx` | named cases; the shrinking set the table can't describe |
| Narrowing | At a `U` test: the tested node directly, and back through `x+c`, `x−c`, `c−x` and `invert`, with a bounded worklist | ivals.fs; P5 as revised 2026-12-22 |
| Formula reader | A declared formula (an output formula, a `dec [ … ]` measure) is read with the reader kit: an operation's name runs the step on the node stack, an input's name pushes its node, a number a constant, and a word's name a call node | P1 as decided: nothing executed, only the run's own trees searched |
| Law modules | The four laws' hook words, in their own modules | §1 |

**What's left out:** memory rules beyond today's (Law 5, Memory safety), `X` execute (Law 6), and `Sx` beyond today's checks. These are refused, or carried as obligations, exactly as now.

## 3. How it is tested

- **Against the Python oracles:** the run must agree with stack_check, depth_check, term_check and range_check. That means the same verdict per law, the same summaries, and, for Value ranges, the same intervals cell for cell, since ivals.fs already matches range_check exactly. This runs on the existing fuzz corpora and the cross-check programs. Any disagreement either fails the test or appears as a named, documented category.
- **Against the old checkers,** law1.hal, law2.fs, law3.fs and walker.fs, on the same programs, until stage G retires them. The run may accept what arcs refused, or the reverse, where plain intervals and arcs differ. Each such case is listed.
- **On itself:** the run's own words pass Laws 1–4, checked by the oracles, as every trusted library does now.
- **Natively:** the run on RISC-V agrees with the model on a batch, as native_walker does now.

## 4. Build order

Each step is tested before the next. The old checkers keep running throughout.

1. **F1, the log reader and group reader.** They must give the same words and parts as program.py on every program the fuzzers make.
2. **F2, the rows' +24 and +28, and the step for pure operations.** Straight-line words must agree with range_check's summaries.
3. **F3, control:** `U` tests and narrowing, tail jumps, loop-backs with contracts as invariants, calls by summary, and parts run inline.
4. **F4, the law modules:** Stack effects and Max stack depth from the rows, Termination (measures, `rec`, `forever`, `may-end`), and Value ranges (contracts, preconditions, exactness by tag).
5. **F5, the formula reader,** and with it output formulas and `dec [ … ]` measures. decl.fs's formula parser, operator table and term store then go. *Built 2026-12-24 as reader only (decided that day): formulas are read into the run's nodes and checked for form, and every checker still refuses using one as needing Law 8. Checking output formulas by node equality (with commutative operands in a fixed order, as decided the same day) and formula measures come with Law 8.*
6. **F6, the cross-check suites:** crosscheck_run against the oracles and against the old checkers, and native_run.

Then stage G retires law1.hal, law2.fs, law3.fs, walker.fs, arcs.fs and decl.fs's parser.

## 5. Questions

1. **How close the run must be to range_check.** I propose exact agreement on verdicts and summaries, with each difference named and justified, since ivals.fs already matches range_check cell for cell. The alternative, "sound, and at least as precise," is looser and harder to test.
2. **The producer.** witness.py stays the untrusted producer, in Python, as decided ("a later step, but soon"). The run is only the verifier. A Forth producer comes after F.
3. **Size.** The walker's real law-checking was about 9 KB of its 23 (checker-review §2). With the table, ivals.fs and the removed bookkeeping, I'd expect the run to be about 10–12 KB plus ivals.fs's 10.7 KB, against the 23 + 14 + 18 KB of walker.fs, arcs.fs and decl.fs today. That's a guess; F2 will show the real rate.

**Answers (2026-12-24):**
1. Exact agreement with range_check on verdicts and summaries, each difference named and justified.
2. witness.py stays the producer for now, but moving off Python is wanted soon: the Python model and oracles are what make a test run slow. Once the native path carries the checking, local models (Muse Glimmer 1.5 at hundreds of tokens per second over 3 slots, Qwen 4 35B at about 130) can red-team the system at high speed and volume.
3. Size is not a goal yet. Once a verified compiler exists, each new compiler is checked by the last one against the laws, and size can be worked on then.
