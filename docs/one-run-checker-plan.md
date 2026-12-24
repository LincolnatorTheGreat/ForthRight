# The one-run checker: build plan (2026-12-23)

Status: plan, for approval. It puts the decided pieces in order: D1 option c (one run), §10a (producer and verifier, law modules over a shared run), P1–P5 (checker-review.md), the name-plus-row vocabulary entries, module 0, and per-module numbering (modules step 5, folded in here so the old checkers aren't rewritten twice).

## What it replaces

| Today | Size | Replaced by |
|---|---|---|
| law1.hal (Stack effects, in HAL) | | the run's stack step, from the operation table |
| law2.fs (Max stack depth) | | a law module over the run |
| law3.fs (Termination) | | a law module over the run |
| walker.fs (Value ranges, nodes) | about 23 KB | the run itself |
| decl.fs (declaration reader, formula parser, term store) | about 18 KB | the reader kit, a declaration vocabulary, a formula vocabulary |
| arcs.fs (wrapping ranges) | about 8 KB | plain intervals |

The Python checkers (stack_check, depth_check, term_check, range_check) and witness.py stay, as oracles and as the untrusted producer. They follow every format change.

## Stages

Each stage is tested on its own, and the old checkers keep running until the last stage.

**A. Modules in the log (revised and built 2026-12-23).** Definition numbers stay global and append-only: inside a run a number is only an address, and identity across runs is the content hash, where a reference is hashed as the callee's hash. What the log lacked was module structure, and that goes in as program-wide declarations through the existing `Tw`: `module` at MODULE, `end-module` at END-MODULE, `export` right after the definition it marks, `unload` at UNLOAD. Both declaration readers know the four keywords. No new opcode, no slots in the log, no converter. Later, the run can use the marks to compute module interface hashes, and to check that every reference crossing a module boundary goes to an export or out to an enclosing module.

**B. The operation table, as module 0's rows (first part built 2026-12-23).** A row of 32 bytes per opcode follows each HAL entry in forthright.fs: the entry that names it, data and return cells taken and given, and effect bits (memory read and write, A read and write, input, output, translator, control transfer, stack switch, return stack read in place). The range function and formula operator cells wait for stages E and F. test_ops.py checks every row against the model on 1,800 runs, recording the model's own accesses. Originally planned: One row per opcode, in Forthright, by a defining word: stack effect on both stacks, precondition, memory and A effect, range function, identities, formula operator, cost. Cross-checked against hal_model.py, exhaustively for small cases. The same rows are what each port's emitter proof reads.

**C. The reader kit, and the declaration and formula vocabularies.** *Kit built 2026-12-23 as the module `reader` (end of forthright.fs): `rd-span`, `rd-token`, `rd-tok`, `rd-number`, `rd-find`, `rd-blank?`, over a 4-cell context block. test_reader.py compares tokens and numbers with decl_table.py and checks the kit's words pass Laws 1-4 (all but `rd-find`, which waits on a witness for `cb-look`'s loop).* *Vocabularies and decl.fs moved onto the kit 2026-12-23: `ROW:`, `,` and `>row` in the core; decl.fs reads with the kit, and its keywords and formula operations are the vocabularies `tag-words` and `formula-words`. `cb-look` got its witness (fuel), so every kit word passes Laws 1-4. Stage C is done but for the formula reader, which moves to F.* The tokenizer over a span, number conversion and lookup in a given tree, each taking a context block. The declaration vocabulary is name-plus-row entries read by one action; the formula reader is a second small loop over the same words (P1). Cross-checked against decl_table.py, as decl.fs is now.

**D. Exact arithmetic and tags (§23, §24).** *Built 2026-12-23, revised: tags decide. Exactness applies to tagged values; untagged values wrap. Items carry a tag cell; both checkers enforce it.* `+ − *` must be proved not to wrap, or the word is refused; `+% −% *%` wrap explicitly; a tag gives a value's reading (signed or unsigned). This changes the language, so the compiler, the model, the Python range oracle and the existing tests move together. It comes before E because plain intervals rely on it.

**E. Plain intervals (P2),** *built 2026-12-23 as ivals.fs, biased intervals with a reading, cross-checked cell for cell against range_check; the walker stays on arcs until G.* replacing arcs: lo..hi in the tag's reading, plus alignment bits. Tested against brute force at small widths, as arcs are.

**F. The run (designed in run-design.md, approved 2026-12-24; done 2026-12-24, F1-F6).** One generic step per operation, driven by the table, over nodes kept in arenas released at each word's end (P4); interning sized per word; narrowing direct and back through ±c, c−x and invert, with a bounded worklist (P5). Law modules read what the run recorded: Stack effects, Max stack depth, Termination, Value ranges. Cross-checked against the Python oracles and against the old checkers on the same programs, until they agree everywhere.

**G. Retirement.** law1.hal, law2.fs, law3.fs, walker.fs, decl.fs's parser and arcs.fs leave the build, with their harnesses and the version 1 converter. *Done 2026-12-24: the five checkers, their harnesses and suites are gone; decl.fs's formula parser went in F5; the version 1 converter was never needed (logs stayed version 2's shape). Tests that used them now use the one-run checker. See design-decisions.md, 2026-12-24.*

## Questions

1. **The producer.** Inference lives in witness.py, in Python. It is untrusted, so it isn't in the trust chain, but a controller rebuilding and checking without Python would need a producer in Forth. Is a Forth producer part of this plan, or a later step once the verifier works?
2. **Order of D.** Exact arithmetic and tags change the language. Doing them before the run means the run is written once, for plain intervals. The alternative, the run first with today's ranges, gets the old checkers replaced sooner but writes the range functions twice.
3. **The converter.** No longer needed: stage A changed no log format.
