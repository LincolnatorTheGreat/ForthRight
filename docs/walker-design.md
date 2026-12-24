# The merged walker: Termination and Value ranges in one pass (design, 2026-12-19)

> **Retired 2026-12-24 (stage G of one-run-checker-plan.md).** `walker.fs`, with `arcs.fs`, and its harness and suites left the build; the one-run checker (run-design.md, run_harness.py) replaces it. The file is in git history. This document is kept as a record of the design.

One Forthright checker for Termination (Termination) and Value ranges (Value ranges), replacing law3.fs and, later, range_check.py. Written directly in Forthright (design-decisions, 2026-12-19). Its oracles: the soundness fuzzers, which run programs in the model; term_check.py and range_check.py frozen as a regression oracle (whatever they accept, the walker accepts); and hand cases.

## 1. Operations, by how often they happen

| Operation | How often | Served by |
|---|---|---|
| push, pop, dup, swap… on the symbolic stack | every operation | the stack array of node indices (as law3.fs) |
| make a term: fold constants, else intern | most operations | the term arena (as law3.fs) |
| compute a result's range from its operands' ranges | most operations | arc arithmetic (§3) |
| "same value?" | every narrowing, every join | node identity: one compare |
| narrow values on each side of a U | every U | facts from the flag's node, applied to node ranges on the trail (§4) |
| undo the jump side's narrowing | every U | the trail: mark and release |
| does a value meet a rule? | every call, store, jump back, exit | arc containment |
| which memory rules cover an address? | every fetch and store | the region table from the declaration table |
| is the measure smaller? (Termination) | every jump back, every self-call | the measure node's shape and its operand's lower bound |
| join the values at a word's or a part's exits | every exit | arc join, keeping a node when every exit has the same one |

## 2. Nodes carry ranges

A node is 6 cells: `tag a b` (the term, as in law3.fs) and `lo hi tz` (what is known about its value on the current path). Interning is on `tag a b` only, so a term has one node, and narrowing that node narrows every stack slot holding it, with no scan.

- **A new node's range** comes from its operands' current ranges (§3). Inputs get their range from the word's contract (or any value); unknown values from their source (a fetch: the rules covering the address).
- **Narrowing writes a node's range through the trail.** Ranges are the only mutable part of a node.
- **Narrowing goes one step through invertible operations:** narrowing `x + c` narrows `x`, and the same for `x - c`, `c - x` and invert. That's where `n 1 + 5 <` tells something about `n`.

## 3. Values are arcs

A range is an arc: `lo..hi` going up and wrapping past $ffffffff when lo > hi, plus `tz`, the low bits known to be zero; the same three cells as a rule in the declaration table. "Any value" is `0..$ffffffff`. An empty range is never stored: narrowing that would empty a range marks the path dead instead.

- **Exact mod 2³²:** add (when the widths fit), subtract, negate, invert. `a - b` no longer needs a ≥ b, and `-5..+5` is one arc.
- **Unsigned and signed views:** an arc that doesn't wrap is an unsigned interval; an arc that doesn't cross $7fffffff→$80000000 is a signed one. Compares are decided from the matching view; the bit operations use the unsigned view (or any value if it wraps), as range_check.py does today.
- **Containment** (does a value meet a rule?): offsets from the rule's lo; the value fits if it doesn't wrap relative to that point and ends within the rule's width.
- **Join:** the smaller of the two arcs that cover both. **Meet** (narrowing): when two arcs overlap in two pieces, the smaller of the two arcs, which contains both pieces: sound, and the case is rare.

Arc arithmetic is its own small library, `arcs.fs`, built and tested first, on scratch arc registers (`X Y` in, `Z` out) so no word juggles six stack items.

## 4. U tests, the trail, and Termination

At `U t` with flag node f:
1. **mark** the trail; apply the facts of `f = 0` (§4a); unless the path is dead, check the jump: the target's contract, or the invariant at a jump back; Termination's measure at a jump back; record an exit if the target returns here; **release**.
2. Apply the facts of `f ≠ 0`; if that empties a range, the path ends here.

**4a. Facts from a flag:** from its node: `a = b`, `a < b` (unsigned and signed), `g = 0` (the facts of g, inverted, one level), and the flag itself (0, or 1..$ffffffff). This is range_check.py's `facts` with node identity in place of ids.

**Termination is a lookup.** At a jump back or self-call, the measure input's slot must hold `m - c` (c ≥ 1 constant), `m >> c` (1..31) or `m & (m - 1)`, where m is the measure's input node, and m's current range must have lo ≥ c (or ≥ 1), read in the unsigned view. The guard patterns of term_check.py are all special cases of narrowing, so the walker accepts at least what it accepts.

## 5. Inline parts, walked in place

IF and CASE helpers (parts with no loop) are walked where they are called, with the caller's nodes. A part's U jumps to a sibling (an else-arm, the next CASE arm), so the walk branches inside a part. The walker keeps an explicit **branch stack**: at a U inside a part, it saves the stack slots and the trail mark, walks the jump side to the part's end (recording that exit), restores, and continues with the fall side. At the part's return, its exits are **joined**, a slot keeping its node if every exit has the same one, and the caller continues once. No recursion in the walker, so its own Termination is a counted loop over a step budget.

## 6. What it reads and writes

Reads, as law3.fs: the emission log, Stack effects's results, the declaration table (contracts, `A:` rules, tags, memory rules, starting values). Writes, per word: Termination's results as law3.fs; Value ranges's output ranges (`lo hi tz` per output); obligations as records; the first error and its word.

**Program-wide memory checks** (every rule has a starting value, starts don't conflict, starts are true in memory) are a separate small checker, `memdecl.fs`, run once per build.

## 7. Order of work

1. `arcs.fs`, tested against exact arithmetic. **Done** (§8).
2. Nodes with ranges, the trail, facts, narrowing; straight-line words and U. **Done** (§10).
2b. ← next
3. Termination folded in (law3.fs retired; its cross-checks move to the walker).
4. Memory rules, A, arenas.
5. Inline parts with the branch stack.
6. `memdecl.fs`; then switch merkle, the witness tool and the red-team harness to the walker.

## 8. arcs.fs, built (2026-12-19)

Every operation the walker needs: add, subtract, negate, invert (exact mod 2³²), multiply, and, or, xor, the three compares, the three shifts (constant or not), rotates, um+ um* u/mod (two results), join, meet (with emptiness), and keeps? (does a value meet a rule). They work on registers X and Y and write Z (and W), so no word juggles six stack items.

**test_arcs.py** (quick suite) runs each operation in arcs.fs on random arcs biased to the edges (0, the sign boundary, the top, wrapping arcs, single values, every value, alignments 0–3 and 32), then checks:
- **soundness:** for sampled members x of X and y of Y, ends included, the exact result is a member of Z (and W), arc and alignment;
- **exactness:** add, subtract, negate and invert on small arcs give exactly the image's arc, by brute force;
- **meet** holds every common member and is empty only when there is none; **join** holds both; **keeps?** equals arc inclusion (computed as "X misses everything outside Y") and is sound by brute force.

About 42,000 cases over eight seeds pass. arcs.fs's own 149 words pass Stack effects, Max stack depth, Termination and Value ranges.

**Found on the way:**
- `w!` and `rot`: the first is a primitive (16-bit store), the second doesn't exist; the registers' words are `x-get`, `z-set` and so on.
- "Every value" can be written as any rotated arc ($80000000..$7fffffff), which arithmetic produces; keeps? didn't see that it holds everything (safe, but imprecise). Fixed.
- For Value ranges, a value tested and then fetched again is a new value: `az-tz @ 32 u< IF 1 az-tz @ lshift` can't be shown safe, while `az-tz @ dup 32 u< IF 1 swap lshift` can. The merged walker's node identity is what will make such code provable as written (a fetch of an unchanged cell is the same node), once memory is tracked.

## 9. Decisions (2026-12-19/20)

1. **Memory values are nodes** in the first version: a trailed map from known cell addresses to nodes. A fetch from a mapped address gives the same node; a store updates the map; a store to an unknown address drops every entry it might hit; a call drops everything until Memory safety's footprints say what a callee writes. Arena descriptor knowledge is ordinary map entries. Declared device regions, once they exist, are never mapped.
2. **Facts from combined flags:** `a b and` ≠ 0 gives a ≠ 0 and b ≠ 0; `a b or` = 0 gives a = 0 and b = 0, for any values; each operand that is itself a test then gives its own facts, to a fixed depth. `and` = 0 and `or` ≠ 0 give nothing (a disjunction has no single range). Facts come only from tests built in the word or its inline parts; a predicate in another word returns a bare flag, so small predicates are written with `HAL:`. The limits only make the checker refuse, never accept wrongly.
3. **Interning by hash** with a generation number per slot (no clearing between words), the rule that a slot at or above the arena top reads as empty (safe: earlier nodes in a probe chain are older), and a compare of `tag a b` on every hit, so a bad hash costs only speed. **Refresh on hit:** a hit's range is met with one recomputed from its operands' current ranges, through the trail; if that empties it, the path is dead.
4. **Nodes made after a mark die at release,** with the arena top; an exit recorded on a jump side saves ranges, not pointers to such nodes.
5. **Inline-part frames:** a call pushes a join frame; a tail jump replaces the current frame (CASE arms); a U inside a part saves the stack, trail mark and arena top, walks the jump side, restores; at the join a slot keeps its node if every exit has it, and the deeper stack, A and the memory map get the join of their exit ranges.
6. **Falls out:** Termination's rec N obligations are discharged at each call site; algebraic identities (`x 0 +`, `x 1 *`, `x -1 and`) return x's node.
7. **Formulas use the term store** (decl-table.md §13): the walker's nodes have the same `tag a b` layout, plus range cells. **Using a formula is substitution, which belongs to the proof kernel library: formula use comes with Functional correctness.** Until then the table parses and stores formulas, and the walker answers "needs Functional correctness" for one rather than ignoring it.

## 10. The core, built (2026-12-20): walker.fs

Value ranges over one pass per word, on nodes that carry their ranges (arcs.fs): hash interning with generation stamps and refresh on hit; the trail; facts on each side of a U (`=`, `<`, signed `<`, `and` nonzero, `or` zero, a test against 0 as a negation), narrowing back through `x + c`, `x - c`, `c - x` and invert; constants from any single-value range; algebraic identities; calls checked against contracts and replaced by callee summaries; loops checked against their invariant at the jump back; output rules at every exit; A, `a:keep`. Refused with their own codes until their step: arenas (41), inline parts (42), formulas (39, Functional correctness).

**The jump side of a U never changes the stack:** it narrows ranges on the trail, checks the jump, and records an exit from the callee's summary; then the trail is undone. No saved stack copies.

**Tests:**
- `test_walker.py` (quick): 24 hand cases, each also run through the frozen range_check.py. Five are correct code the old Value ranges refuses: a wrapping range, subtraction below zero, one node built twice (a guard on `x 1 +` proves the later `x 1 +`), `and` facts, and `or` facts on a U's jump side. The walker's own 552 reachable words pass Stack effects, Max stack depth, Termination and Value ranges (441 stores left for Memory safety).
- `crosscheck_walker.py` (full) and `native_walker.py` (full, under QEMU): random programs, expressions with every value precondition and guards (combined flags among them), plus loops with invariants that hold or break. Three oracles: **regression** (whatever range_check.py accepts, the walker accepts), **soundness** (accepted words run in the model on inputs meeting their contracts, never breaking a value rule, results inside the walker's range), **precision** (output ranges never wider than the old ones). About 1,700 programs and 8,000 model runs over seven seeds here.

**Found on the way:**
- **arcs.fs's join was sound but useless:** it compared widths with its operands swapped and always answered "any value". test_arcs only checked that a join holds both arcs, so it passed. Fixed, and test_arcs now checks that join and meet are the *smallest* arcs (exact), not only sound.
- **The walker's um* / um+ / u/mod loaded dividend and divisor the wrong way round,** so it checked the dividend for zero. The model run caught it in the first 40 cases: the soundness oracle doing its job.
- Name clashes again (`slot`, `rslot`, `a-tag`, `after`, `walk`), all renamed in walker.fs.

**A regression found by native_walker (2026-12-20), and the fix.** One program in 20,000 was refused although the old Value ranges accepts it: the join of $fffffffc and $1f. Two arcs cover both values, $1f..$fffffffc and $fffffffc..$1f, and neither is always better; the smaller (wrapping) one became $fffffffd..$20 after `1 +`, which holds 0, so a divisor was refused. **Decision (the user's):** when both values go up without wrapping, their join is the unsigned hull, as plain unsigned ranges give; otherwise the smallest arc. Arcs are then never less precise than the old unsigned ranges, so this kind of regression can't recur. The cost: joins (IF branches, select, exits) of two non-wrapping values lose signed precision (-5..-1 with 0..5 gives any value); declared signed ranges, arithmetic and narrowing keep theirs. Carrying an unsigned range beside each arc remains the option if signed-heavy code needs more. test_arcs checks the hull rule; the failing program is a hand case in test_walker; its whole shard re-runs clean in the model.

## 11. Tables sized from the program (2026-12-20)

**Measured first:** each word's node bound is what its operations can make at most: one for most, two for two-result operations, three for a fetch through A that moves A, and for a call one per output plus one for A. Over ForthRight with every checker (479 words, inline parts counted into their parent): median 11, 90% 34, at most 202, plus the 65 fixed nodes. law1.hal: at most 75. The old fixed table held 4,096, about 15 times too many.

**Built:** before walking, the walker reads the log once and computes the largest bound. From one region, $20000 up to $50000, it lays out the summaries (one per word, from the declaration table's word count), the node table (largest bound + 65 + 16), the hash (the smallest power of two at least twice the node table, at least 256, and cleared), and gives the trail all the room left. A program that can't fit is refused up front (error 45). Node overflow can't happen: the table holds every word's bound.

**Arenas, and why not yet:** these tables are arenas in all but name (append, release to a mark), but what an arena would add here is checked bounds on indexed access, which is Memory safety's job. Index-from-P access and arena-backed tables move to that law.

**Memory rules, not yet:** the core doesn't read memory rules, so a fetch that a memory rule may cover is refused (error 46) rather than given any value, which made law1.hal fail with a misleading select-flag error. Memory comes in step 4.

## 12. Termination folded in (2026-12-20)

The walker now gives Termination's verdict, in the same summary (24 cells a word):
class, measure, rule, c, rec N, and what callers must respect.

- **Where the measure is checked.** At every jump back to the word's start and every call to itself, on the path that reaches it: the node in the `dec N` slot must be `m c -`, `m c rshift` or `m dup 1 - and` on input node m (in the node: tag 25, 35 or 30, with `a` the input's node and `b` a single-value node, or `m 1 -` for `and`). The check reads m's range *there*, after every U along the path has narrowed it. So `n 3 -` passes when a guard has shown `n 3 u<` is false (n at least 3), and the guard can be any test the facts understand, not just the forms law3.fs recognized.
- **Dead passes are left out.** A jump back or a call the ranges show can't happen isn't a pass. That can only make the result sharper: no rule at all, a larger c, a looser limit for callers. A dead call to a word that may not finish doesn't count either. The word's *shape*, whether it jumps or calls to itself anywhere, still decides whether it needs a witness (error 5), as before.
- **A constant is a range of one value.** Nodes whose range is a single value stay as their operation node (so `n 1 -` is still visibly a subtraction), and every reader takes the value from the range. Before this, a node whose range came out as one value was replaced by a literal node, which lost the structure Termination needs.
- **rec N with a subtraction rule** bounds the measure at entry by `N 1 - c *`. That bound must be on the word's own input rule (new error 47); then the existing input-rule check at every call site, the prompt included, does the rest. The call-site limit check (13) stays as a second line, though 47 makes it unreachable now.
- **`dec N` past the word's inputs** is refused (4) even when every pass is dead.

Checked by crosscheck_walker3.py on crosscheck_law3's generator (with some input rules bounded): whatever the old Termination and Value ranges accept, the walker accepts, with Termination results equal or sharper by the rule above; and words the walker says end are run in the model on inputs within their rules and must halt. 17 hand cases in test_walker.

law3.fs stays until inline parts exist (§5); then it goes.
