# The Termination checker in Forthright (law3.fs, 2026-12-19)

> **Retired 2026-12-24 (stage G of one-run-checker-plan.md).** `law3.fs` and its harness and suites left the build; the one-run checker (run-design.md, run_harness.py) replaces it. The file is in git history. This document is kept as a record of the design.

`law3.fs` is Termination (Termination) written in Forthright: the second law checker on the system, after Max stack depth (`law2.fs`). `term_check.py` stays as the reference and the executable spec; the two are cross-checked.

## Designed from its operations

Before the representation was chosen, the list of what the checker does:
- **with terms:** build one, folding constants first; compare two (constantly); find the lower bound the path's U tests give a term (once per loop pass);
- **along a path:** push, pop, switch arenas, add a guard, test the measure at each jump back or recursive call.

**Terms live in one arena of 3-cell nodes, `tag a b`, in postfix order.** A node's operands are earlier nodes, so reading the arena in order is a straight-line RPN program, and a term written out as plain RPN is a short walk. Constants and operations are **interned**: a node is looked up before it is added. Equal terms are therefore the same node, and comparing two terms is one compare. Nodes 0–63 are the inputs, written once; each word starts the arena again above them (mark and release).

Why not RPN sequences copied into the arena: symbolic execution with `dup` doubles a term each time, so copies grow exponentially (`x dup + dup + …`). Sharing makes that 33 nodes, and interning turns sharing into one-compare equality. Metamath's compressed proofs use the same idea, RPN with reusable steps, so this is the form the proof kernel (Functional correctness) will want too.

**Safety of the shortcut:** a node never changes once written, so "same node means same term" can't be wrong. If interning ever missed a duplicate, equal terms would compare unequal and the checker would refuse, never wrongly accept.

The path state is plain cell arrays: the data stack (with an arena switched in, the stack starts again above a base, and items below it are unknown values), the return stack, guards (the flag's term, and whether the path fell through or jumped), and arena frames.

## Interface

Like law2.fs, it reads the emission log once, with Stack effects's results by definition number (`$50000`–`$52000`) and the declaration table from decl.fs (`dec N`, `forever`, `may-end`, `rec N`). Per word it writes class, measure, rule and its constant, `rec N`, what callers must respect, and whether it finishes; then the obligations, as **records** (caller, callee, argument, limit) rather than text: a first step toward obligations as structured terms. Errors are numbered (see the file's header), first error only.

## Tests

| | What |
|---|---|
| `test_law3_forth.py` (quick) | law3.fs's own 312 reachable words pass Stack effects, Max stack depth, Termination and Value ranges (196 stores left for Memory safety); 22 hand cases agree with term_check.py, reaching errors 1, 4, 5, 7, 9, 10, 12, 13 and 16 |
| `crosscheck_law3.py` (full) | random programs: loops and recursions with the guards and decreases Termination knows and some it doesn't, right and wrong `dec N`, `rec N`, `may-end`, `forever`, calls with constant arguments into words with a rec limit, arenas. Must agree on the first error and its word, or on every result and obligation |
| `native_law3.py` (full) | the same programs, 20,000 per run, natively under QEMU on the batch driver; shard 0 also checks native == model exactly |

**Found while porting:** a `( … )` comment can't contain parentheses: the first `)` ends it, and the rest of the comment runs as code. The header's wording was changed.
