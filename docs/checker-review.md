# Checker Review: What It Does, and What Can Go (2026-12-21)

**Why:** the checker (decl.fs, arcs.fs, walker.fs) is 66 KB of source against 31 KB for the whole ForthRight compiler, and 140 KB of the 220 KB of native code (size-feasibility.md). This review lists every job it does, measures each, classifies it, and proposes cuts.

**Sizes** are bytes of source with comments removed (comments are about a quarter of each file), and the number of definitions. Native code is roughly 2× the comment-free source in the inline form.

**Classes:**
- **check:** a law's actual test (a precondition, a measure, a summary applied).
- **analysis:** computing what a value can be (ranges, narrowing).
- **reading:** parsing text or the log.
- **bookkeeping:** tables, layout, dispatch, test support.

---

## 1. Correction to my earlier claim

I said the walker mixes inferring with checking, and that the producer-and-verifier split (study §10a) would shrink it a lot. **That's mostly done already.** The witness decision (2026-11-28) moved inference out: Termination never searches, Value ranges checks each word once from its declaration, and the fixpoint, widening and "checked at use" are gone. Inference lives in witness.py, untrusted. So the walker is already close to a one-pass verifier. Its size comes from elsewhere, below.

---

## 2. The jobs, measured

### decl.fs: about 18 KB, 175 definitions

| Job | Bytes | Defs | Class |
|---|---|---|---|
| **Formulas:** a parser for `[ … ]` formulas in Forth names, with its own operator table (`FOP`) and its own interned term store | **5,057** | 43 | reading |
| Rules: ranges `lo hi tz`, intersection, the "two pieces" wrap error | 2,140 | 29 | reading |
| Token handlers, one per mode | 1,802 | 13 | reading |
| Tags | 1,324 | 11 | reading |
| The log, one cell at a time (its own log reader) | 1,169 | 11 | reading |
| Numbers (`$`, `#`, decimal, signs) | 1,048 | 10 | reading |
| One declaration | 1,043 | 9 | reading |
| RANGE names and keyword look-ups | 1,001 | 9 | reading |
| Finding characters, bytes | 1,499 | 20 | reading |
| Writing records; rules and items | 781 | 8 | reading |
| Reading the text one byte at a time | 394 | 4 | reading |
| Reading the table, for the checkers | 594 | 5 | reading |
| Inputs and outputs | 443 | 3 | bookkeeping |

**All of decl.fs is reading.** None of it checks anything. It's trusted because it's how the checker learns what the programmer wrote.

### arcs.fs: about 8 KB, 65 definitions

| Job | Bytes | Defs | Class |
|---|---|---|---|
| Registers, views (unsigned, signed), alignment rounding | 1,899 | 23 | analysis |
| Join, meet, "does X meet rule Y" | 1,863 | 12 | analysis |
| Shifts | 1,133 | 9 | analysis |
| Multiply and bit operations | 774 | 6 | analysis |
| Two-result operations (um* um+ u/mod) | 562 | 3 | analysis |
| Compares | 528 | 5 | analysis |
| Exact add, subtract, negate, invert | 390 | 4 | analysis |
| **A test driver,** compiled into every build | **993** | 3 | bookkeeping (test only) |

**Much of arcs.fs exists because ranges may wrap around zero** ("arcs"): an arc that doesn't wrap is an unsigned interval, one that doesn't cross `$7fffffff`/`$80000000` is a signed one, and every operation reads the matching view.

### walker.fs: about 23 KB, 156 definitions

| Job | Bytes | Defs | Class |
|---|---|---|---|
| **Facts:** what a `U` test tells each side, narrowing back through `x+c`, `x−c`, `c−x`, invert | **3,178** | 17 | analysis |
| **Layout:** a first pass over the log to size the node table, hash and trail per program | **2,421** | 8 | bookkeeping |
| Operations: identities, then dispatch to arcs | 2,121 | 12 | analysis, dispatch |
| Termination: the measure at jumps back and self-calls | 1,711 | 11 | check |
| Interning, with generation stamps | 1,517 | 12 | bookkeeping |
| Termination's verdict and classes | 1,480 | 9 | check |
| Simple operations by a category per opcode (a 56-entry table) | 1,325 | 3 | dispatch |
| Reading the declaration table | 1,260 | 13 | reading |
| A word starts and ends | 1,208 | 5 | check |
| Exits | 1,052 | 7 | check |
| **Reading the log** (its own log reader, again) | 1,051 | 10 | reading |
| Constants and table addresses | 925 | 2 | bookkeeping |
| Calls, jumps, conditional jumps | 748 | 7 | check |
| Symbolic stacks, nodes, trail | 1,581 | 25 | core |
| Applying a callee's summary (into, after) | 977 | 8 | check |
| Memory rules (a stub for now) | 557 | 4 | check |
| Ranges and their tests | 162 | 3 | analysis |

**What's actually law-checking** (Termination's measure and verdict, words starting and ending, exits, calls, summaries applied, preconditions inside the operations) is about **9 KB of the 23**.

---

## 3. Where the size really comes from

1. **Reading text in the trusted part:** all of decl.fs (18 KB) plus the walker's own log reader. The formula parser alone is 5 KB.
2. **Ranges that wrap** in arcs.fs, and the views that go with them.
3. **Knowledge about each operation spread over four places:** the walker's category table, the layout's cost table, the identities, and the dispatch to arcs. That's the "one table for every operation" problem from study §4, inside the walker itself.
4. **Bookkeeping that arenas remove:** the per-program layout pass and the fixed table addresses.
5. **A coding style that costs code everywhere:** 1,626 of the build's 3,713 literals (44%) are **variable addresses**. The checker keeps values in variables because a value saved with `>r` can't be read inside an `IF` (each `IF` arm is a separate helper word, called on top of it). Every access to a variable is a literal plus a fetch. 2,061 more literals are small numbers (under 256, or small negatives), each costing a full 32-bit literal.

---

## 4. Proposals

### P1. Formulas as compiled code, not a parsed language (cuts about 5 KB from decl.fs)
Study §13 already found that a formula is just a pure word with its inputs named, and that the term store's operator table goes away. So a declared formula, `[ x 3 * ]`, can be **compiled by the untrusted compiler as an ordinary anonymous word**; the run derives its formula like any other word's, and equality is one interning comparison. The formula parser, `FOP` and decl's own term store leave the trusted checker entirely. A mistranslated formula can only make a check fail, because the run reads the compiled code itself, never the compiler's claims.

### P2. Plain intervals instead of wrapping arcs (cuts about 2–3 KB from arcs.fs, and simplifies everything that reads ranges)
Two decisions made today remove the need for wrapping:
- **Exact arithmetic (§24):** `+ − *` must be proved not to wrap, or the program is refused. Results that would wrap are errors, not values to represent. Only the explicit `+% −% *%` wrap, and their result can simply be "any value" when it might wrap.
- **Tags (D6):** signedness comes from the tag. An `s32` value is a signed interval, anything else an unsigned one. A range never needs both readings at once.

So a range becomes a plain interval `lo..hi` in one known reading, plus the alignment bits. The views, the "two pieces" error in decl.fs and the wrap cases in join and meet all go. **This needs exact arithmetic and tags built first,** so it belongs with them.

### P3. One operation table drives the walker (cuts about 2 KB; study §4)
Each opcode's row says: stack pops and pushes, preconditions, which range function computes the result, identities, its node cost and its memory effect. The category table, cost table, identities `CASE` and arc dispatch collapse into one table plus one generic step. The same table is what the per-port proofs and the run share (study §4), so this is planned anyway.

### P4. Bookkeeping removed (cuts about 4–5 KB)
- **The layout pass goes** with arenas: nodes, trail and hash become arenas, the hash sized from the word's length (study §20, "Maps").
- **Generation stamps go** (review §2.15): an index at or above the node counter reads as empty.
- **One log reader,** shared by decl and the walker (today each has its own, as law2.fs and law3.fs did).
- **The arcs test driver leaves the trusted build;** it's loaded only by the tests.

### P5. Narrowing: keep the direct part, move back-propagation to the producer (cuts about 1.5–2 KB)

> **Revised and decided 2026-12-22:** moving back-propagation to the producer saves nothing, because the verifier would have to check the producer's witness with the same step. Narrowing stays in the trusted checker, direct and back through `±c`, `c−x` and invert, with a bounded worklist. Plain intervals (P2) make each step trivial, roughly halving the code (about 1–1.5 KB saved).
A `U` test narrows the tested node itself; that stays. Narrowing *back* through `x+c`, `x−c`, `c−x` and invert is inference. Under the producer-and-verifier split, the producer (witness.py) can state the narrowed range as a witness, in the branch's or loop's declaration, and the verifier checks it in one pass.

### Declaration number notation (decided 2026-12-22)

- **Every number in a declaration carries a prefix:** `$` hex or `#` decimal, a sign first if any; each bound of a range separately (`#0..#31`, `$0..$1f`, `-#128..+#127`). A bare number in a declaration is an error. Each bound is read by the interpreter's own number conversion (P1), with no range-specific parsing.
- **Declarations are Forthright text wherever they appear.** Inside raw HAL, `#` therefore means decimal in a declaration and a one-byte literal in code (`:ff ([ x:#0..#31 -- ]) #1O … ;`). Accepted: the `([ … ])` is the boundary.
- **Forthright code (decided 2026-12-22):** bare numbers stay decimal in code, as in Dusk OS; Forthright has no BASE, so a bare number is never ambiguous. Only declarations require prefixes (the declaration reader adds one check rejecting bare numbers; the number conversion is shared). Forthright hex uses the standard digits 0–9 and a–f, accepting `A–F` too and always written lowercase in listings and `see`. HAL's 0–9 J–O digits stay a seed-level spelling only.

### P6. Read the return stack below a call's return address (compiler side; attacks the 44% of literals that are variable addresses)
Most of the checker's variables exist only because an `IF` arm can't see a value its parent saved with `>r`: the arm is a helper word, and its return address sits on top. A HAL operation **"read the return stack at depth k"** (one instruction on RISC-V: `lw x10, 4k(x2)`) would let a helper part read its parent's saved values. The checker already treats parts as inlined into their parent, so it knows exactly where each value sits. Most variables in the checkers would become stack values. That means fewer literals, smaller code and faster code everywhere, not only in the checker. Under D8's criterion it's frequent and cheap natively. It's a HAL and compiler change, so it needs its own decision.

### P7. A short literal form (all code; 2,061 small literals)
Small values (under 256, or small negatives) are most literals. Under subroutine threading, a 2-byte or 4-byte form for small literals instead of 8 bytes; under token threading, 2 bytes instead of 5. Per-port code only; the log and hashes are unchanged.

### Not proposed
- **Removing the declaration parser entirely,** by having the untrusted compiler turn declarations into binary records. The checker would then check code against what the *compiler said* the programmer declared, and a compiler bug could silently change a specification. The trusted parser is what ties the proof to the text the programmer wrote. It should shrink (P1, P2, and a simpler grammar once tags settle signedness), not go.

---

## 5. Estimated effect

| | Today (comment-free source) | After P1–P5 |
|---|---|---|
| decl.fs | about 18 KB | about 9–10 KB |
| arcs.fs | about 8 KB | about 4–5 KB |
| walker.fs | about 23 KB | about 15–16 KB |
| **Checker total** | **about 49 KB** | **about 28–31 KB** |

That's about 40% smaller, before Memory safety, tags, the dataflow balance check and hashing are added (perhaps 10–15 KB). So the finished checker could end up **about the size of today's, while doing much more.** P6 and P7 then shrink the native code of everything, checker and compiler alike.

**What the checker fundamentally is, after this:** a reader for declarations, one table of operation facts, a symbolic step per operation, interval arithmetic, and a short list of checks at exits, calls and jumps back. Memory safety will add the structural checks you expected: ownership spans, counters that only grow, tags that match, channel balance per path. Those are cheap comparisons, not analyses.

## 6. Decisions

1. **P1:** formulas compiled as code. **Decided 2026-12-21, in a better form:** not compiled by the untrusted compiler (a mistranslated specification would go unnoticed), but **read by a small formula reader built from the same words the interpreter uses** (refined the same day): a tokenizer, a dictionary lookup in a given tree, and number conversion, each taking its inputs explicitly. The interpreter is rewritten as these modular words plus its own loop; the formula reader is a second small loop over them, with its own actions: an operation name (from the operation table, P3) runs the checker's step on the node stack, an input name pushes that input's node, a number pushes a constant, and a program word's name builds a call node from its summary. Nothing is ever executed, no global interpreter state is touched, and only the trees the reader chooses are searched. Formula words check their node stack (too few operands is an error; exactly one result must remain). **Names:** the formula module is searched before program words, so a program word named like a formula operation (say `and`) can never change what a formula means; it can still be reached with its module prefix. Input names are searched first, but an input named like a formula operation is refused when the declaration is read, because the two readings can both be valid: with an input named `dup`, `[ x dup + ]` would silently mean `x x +`. decl.fs's formula parser, operator table and term store go. **Noted for the grammar work:** reading whole declarations through a declaration vocabulary in the same way.
2. **P2:** plain intervals, once exact arithmetic and tags exist. **Decided 2026-12-21:** a range is a plain interval read as signed or unsigned by its tag, plus alignment bits; results of `+% -% *%` are "any value" whenever they might wrap; a library `within ( x lo hi -- f )` uses two compares, which plain intervals narrow directly; free-running counters (rings, logical time) are proved through relational invariants, which Memory safety needs anyway, and which arcs never helped with. The one loss is the single-compare range check (`x lo - size u<`). Arcs could only return as a change to the checker, not as a library. Built after exact arithmetic and tags.
3. **P3–P5:** the operation table, the bookkeeping cuts, and narrowing back-propagation moved to the producer. **P3 decided 2026-12-21:** one operation table, a row per opcode (stack effect on both stacks, precondition, memory effect, A-register effect, range function, identities, formula operator, name), read by one generic step in the run, by the formula reader, by the node-count bound, and by each port's proofs; cross-checked against hal_model.py exhaustively for small cases. Written in Forthright with defining words (option b). **P4 decided 2026-12-21:** the layout pass goes (it needs the whole log at once, which a streamed build never has): nodes and the trail live in arenas released at each word's end, and the interning table is sized per word from its own length. Generation stamps go (counter check; this also lifts the 4,096-node limit). One shared log reader. The interval module's test driver moves out of the trusted build. **The shared reader (decided 2026-12-22):** the log format is declared as a variant (DEF NOTE OP LIT CALL TJ TJZ END ADDR NAME2) with its tag packed into the top 4 bits of the first cell and each kind's item length declared once. Every consumer is a family over it (the declaration reader, the run, the code hash, `seeHAL`, streamed-log release), so a new kind must be handled by every reader or the reader fails to compile. One generic `walk-log` is instantiated per consumer; a group reader (a parent and its parts) sits on top, shared by checking and streaming release. Dispatch is a `CASE` until regions (D5) let table calls be checked.
4. **P6:** a HAL operation to read the return stack at depth k, so helper parts can see their parent's saved values. **Decided 2026-12-22:** `Sp ( k -- x )` reads the return-stack cell k below the top, without removing it. ForthRight compiles `r@` inside `IF` arms and loop bodies to `#k Sp`, with k from the nesting it knows, so plain `r@` simply works there. Only helper parts may read below their own frame, and only into their parent's; the checker checks each parent and its parts as one group and so knows every cell. A standalone word reading below its own frame is refused. Read-only, so balance, frames and Max stack depth are unaffected; portable, since a call is one return-stack cell on every port and code form. No named locals.
5. **P7:** a short literal form in each port's code forms. **Decided 2026-12-21:** in HAL, `#` followed by exactly two low-nybble digits is a one-byte literal, 0..255, zero-extended (negatives use `$`, or `-`); HAL's 10-digit decimal literal is dropped (no source used it); `seeHAL` writes the short form whenever a value fits. The log and hashes are unchanged, since a literal is logged as its value. Each port gets one short-literal template, chosen by spelling. To be built with the seed and HAL batch (D7, D9).
