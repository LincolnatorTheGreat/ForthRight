# The Declaration Table (approved 2026-11-24)

Step 2 of the foundation review (R3). **One Forthright library reads every declaration in the emission log once and writes a table of fixed-size records into data memory.** Every checker on the system reads the table, never the text. The translator and compiler still copy declaration text without reading it.

All fields are 32-bit cells, little-endian, as everywhere else.

---

## 1. Where things are

| Table | What it holds |
|---|---|
| **word index** | one cell per definition number: the address of that word's record, or 0 if the word has no declaration |
| **word records** | one per declared word (§2) |
| **program-wide records** | the same format, one per declaration outside any definition, in log order |
| **range names** | one entry per `range` declaration: the name's address and length in the log, then its rule (§3) |

The library takes the log's address and a free region of data memory, and returns the four tables' addresses. Nothing else is shared between it and the checkers.

## 2. A record

```
+0   n-in     items left of --       (-1: no -- at all, e.g. a program-wide declaration)
+4   n-out    items right of --
+8   n-tags   entries after the |
+12  items:   (n-in + n-out) items, 4 cells each, in written order: a rule and a tag
     tags:    n-tags entries, 6 cells each
```

- **Items are in written order,** left to right, as the text reads. So the top of the stack at entry is input item `n-in - 1`. Checkers convert to "index from the top" themselves; the table doesn't pick a convention the text doesn't have.
- **Names are not stored.** They're for the reader, and the text is still in the log.
- **A plain name is stored as the rule "any value",** so every item has a rule and checkers have no special case.
- **An item's fourth cell is its tag** (stage D, 2026-12-23): 0 none, 1 `u32`, 2 `s32`, 3 `addr`, 4 `flag`, 5 `char`. Forms: `name`, `rule`, `name:rule`, `tag`, `name:tag`, `name:tag:rule`, `tag:rule`. The item's rule is the tag's own rule met with any rule written after it: `addr` is 0 up to the memory top (the model's 1 MB for now), `flag` 0..1, `char` 0..255, the others any value. Under `s32` a range is read as signed, so `x:s32:..100` runs from -2**31. A bare tag, or a tag first, has no name. Error 26: a middle part that isn't a tag. decl.fs reads tag names from the vocabulary `tag-names`.

## 3. A rule: 3 cells

```
+0  lo
+4  hi
+8  tz     low bits that must be zero (2 = a cell address)
```

- **The allowed values run from lo up to hi, counting upward and wrapping past $ffffffff to 0 if lo > hi.**
  - `0..31` → lo 0, hi 31.
  - `-128..+127` → lo $ffffff80, hi $7f. It wraps, so it holds $ffffff80..$ffffffff and 0..$7f: exactly the 256 signed values.
  - Any value → lo 0, hi $ffffffff, tz 0.
- **One interval per rule, wrapping or not.** This replaces the Python prototype's list of parts. A test is still a couple of unsigned compares: no wrap, `lo <= v <= hi`; wrap, `v >= lo or v <= hi`.
- **Signed or unsigned is gone from the table.** It only ever mattered for reading the bounds, and the parser has done that. Messages that print a rule print the declaration's own text.
- **A RANGE name is resolved by the parser** into its 3 cells. The checker no longer resolves names.
- **Rules joined in one RANGE** (`0..$ffffffff cell`) are intersected. **If the overlap of two wrapping intervals would be two separate pieces, it's an error.** It needs two wrapping signed ranges that overlap at both ends, which nobody writes on purpose.

## 4. A tag: 6 cells

```
+0  key    which tag (table below)
+4  a  +8 b  +12 c  +16 d  +20 e      arguments; unused ones are 0
```

| key | Tag | Arguments |
|---|---|---|
| 1 | `rec N` | a = N |
| 2 | `dec N` | a = N (1 = top of the stack at entry) |
| 3 | `forever` | — |
| 4 | `a:keep` | — |
| 5 | `part` | — |
| 6 | memory rule `@first..last:rule` (or `@addr:rule`, one cell) | a = start, b = end (exclusive: one past the last cell touched), c d e = the rule |
| 7 | starting value `@first..last:=v` | a = start, b = end, c = v |

- **6 cells is the size of the largest tag,** the memory rule. A fixed size means every checker walks the tags with one add.
- **An unknown keyword is an error,** not skipped. A tag nobody checks is a promise nobody keeps.
- **New tags are added by extending the library, not by editing it** (the base-plus-comfort rule): the keyword list is a vocabulary, the module `tag-words`, and each keyword is one row: `ROW: rec 1 , 1 ,`, its key (1–31) and whether it takes a number (since 2026-12-23; before, `1 1 KEYWORD rec` filled a table). Constant time's secrecy tag would be one line.
  - **The entry says what kind of argument the tag takes, not which word reads it.** Calling a reader through a stored address needs `X`, which Value ranges can't check until Typed execution tokens. A new kind of argument is a new arm in the library.

## 5. Order of work

1. **Pass 1:** read every program-wide `range` declaration, in log order, into the range-name table. A RANGE may use names defined before it; a name defined twice differently is an error.
2. **Pass 2:** read every other declaration, word and program-wide, into records. Any RANGE name can be used, wherever it's defined.
3. **On the first error, stop,** with the definition number and an error code. No partial table is handed to a checker.

## 6. Trust

The parser becomes part of every law's trusted base, so:

- **It's written in Forthright and passes Stack effects, Max stack depth, Termination and Value ranges itself.**
- **It has a Python reference** that builds the same table, cell for cell. The two are cross-checked on fuzzed declarations, the way law1.hal and law2.fs already are.
- **That cross-check breaks the circle:** the parser's own declarations are read by the parser, so a parser bug could make the laws pass the parser. The Python reference reads them independently.

## 7. Decided

1. **One number syntax everywhere: `$` hex, `#` decimal, no prefix decimal, and a sign first** (`-$80`, `+#127`). HAL's hex literal is now `$1f`, and `#` is reserved in HAL code, so it never means hex anywhere. Memory rules follow the same syntax: `@$2000..$200f:..9`.
2. **law1.hal keeps its own counter.** It only counts items on each side of `--` and stops at a lone `|`; it never reads ranges or tags. That lets Stack effects check the parser library before anything depends on it. Its counts are cross-checked against the table's.
3. **Grouping parts is a separate small library,** next to the parser, not part of it. It writes one parent cell per definition and checks that only a part's own group references it. The parser stays purely about declaration text. Both get a Python reference and a cross-check.

## 8. How it's written

**Small words, composed.** Each piece is one short word with one job: read a number, read a bound, read a range, intersect two rules, read an item, count a side, read one tag, write one record. Each is checked by the laws on its own. The parser is those words put together, not one large word with options. The tag readers are registered in a table, so a new law adds a keyword and its reader without changing the others.

## 9. Built (2026-11-24)

| File | What it is |
|---|---|
| `decl.fs` | the library, in Forthright: about 130 small words. Entry point `decl-table`. |
| `decl_table.py` | the reference, in Python, one function per step |
| `test_decl_table.py` | the reference's own tests, plus agreement with the parsers the checkers use today |
| `decl_forth_harness.py` | runs `decl.fs` inside the HAL model on any program's log |
| `crosscheck_decl.py` | Forthright vs reference, cell for cell: 300 random programs, one per error code, and the real programs |
| `test_decl_forth.py` | `decl.fs` passes Stack effects, Max stack depth, Termination and Value ranges itself, plus spot checks |

**Inputs and outputs** are variables the caller sets: `dt-log dt-n` (the log copy and its length in cells), `dt-index dt-recs dt-pw dt-rng` (where the four tables go). Results: the tables, and `dt-err dt-at`, the first error's code and the log cell of its declaration.

**Error codes:**

| Code | Meaning | Code | Meaning |
|---|---|---|---|
| 1 | a number can't be read | 10 | a memory rule needs `@address:rule` |
| 2 | a number is outside 32-bit values | 11 | a memory address that isn't a multiple of 4 |
| 3 | low bound above high bound | 12 | an empty memory region |
| 4 | not a range, `cell`, or a RANGE name | 13 | a second declaration for one word (the translator already prevents it) |
| 5 | rules with no value in common | 14 | `--` written inside another token |
| 6 | an overlap in two separate pieces | 15 | a second `--` |
| 7 | unknown tag | 16 | a RANGE defined twice, differently |
| 8 | the tag needs a number after it | 17 | a RANGE needs a name and at least one rule |
| 9 | a tag given twice | 18 | a memory rule among the stack items: it belongs after the bar |

**How it's written:**
- **Every loop counts a stack value down to zero,** tested with `dup WHILE`, because that's the shape Termination can prove finishes. Searches look at every entry and keep the first hit, instead of stopping early.
- **Text is read with the reader kit** (module `reader`; since 2026-12-23, before that one byte at a time). Each token goes to the handler for the current mode. Numbers are `rd-number`; keywords and formula operations are looked up with `rd-look` in the vocabularies `tag-words` and `formula-words`. A declaration is read in three passes: check `--` spelling and find the bar, then items and tags.
- **The log is read one cell at a time,** with a count of text cells still to skip.
- **A value saved with `>r` can't be read inside an `IF`,** because ForthRight makes each branch its own word (forthright.md §2a). Variables hold such values.
- **The overlap of two rules** uses the arc form directly: a value v is in a rule when `v - lo <= hi - lo`, unsigned. The reference's version is checked against brute-force sets on every pair of arcs of a 16-value circle.

**Results:**
- **The Forthright and Python tables agree, cell for cell,** on 300 random programs (94 valid, the rest covering 15 error codes), on one program per error code, and on law1.hal, ForthRight + law2.fs (3,662 cells), and ForthRight + decl.fs itself.
- **decl.fs passes Stack effects, Max stack depth, Termination and Value ranges** from `decl-table` down: 284 words, at most 11 data-stack and 42 return-stack cells. That leaves 182 stores to computed addresses for Memory safety.
- **The reference agrees with the parsers the checkers use today** (Stack effects's counts, Value ranges's rules) on law1.hal, ForthRight + law2.fs, and 400 random declarations.
- **Speed:** 36 million HAL steps for the 417 declarations of ForthRight + law2.fs, in the model.


## 10. Part grouping, built (2026-11-24)

The small library beside the parser (§7.3). It reads the table, not the text, so a part is whatever the table says has the tag `part` (key 5).

| File | What it is |
|---|---|
| `parts.fs` | Forthright, about 20 words. Entry point `part-table`; run `decl-table` first. |
| `parts.py` | the reference |
| `test_parts.py` | reference tests, and agreement with Value ranges's current grouping (`range_check.check_parts`) on 400 random programs |
| `crosscheck_parts.py` | Forthright vs reference, cell for cell: 300 random programs, plus ForthRight + law2.fs and ForthRight + decl.fs |

**Output:** `pt-parent`, one cell per definition: its parent's number, or its own when it isn't a part. A part's parent is the next definition in the log that isn't a part.

**Errors** (`pt-err`, and `pt-at`, the definition it's in):

| Code | Meaning |
|---|---|
| 1 | a part with no parent after it |
| 2 | a part used from outside its group (its parent and the parent's other parts) |
| 3 | a part's address taken, even inside its group, since `X` could then run it from anywhere |
| 4 | the declaration table is malformed: a record address that isn't a multiple of 4. decl.fs never writes one, so it means a bug or corrupted memory. |

**Error 4 is a run-time check that also tells Value ranges something.** A record address fetched from the index can't be shown to be aligned, because nothing about memory written at run time is known statically. So parts.fs tests it, reports error 4 if it fails, and on the other path clears the low two bits. That changes nothing there, since they're already 0, but it lets Value ranges see the address is a cell.

**Results:**
- Forthright and reference agree on every parent cell, or on the error and its definition: on 300 random programs (all three real error codes), ForthRight + law2.fs (73 parts) and ForthRight + decl.fs (170 parts).
- The reference agrees with Value ranges's grouping on 400 random programs.
- **decl.fs and parts.fs together pass Stack effects, Max stack depth, Termination and Value ranges:** 328 words. `part-table` needs at most 7 data-stack and 9 return-stack cells. That leaves 210 stores to computed addresses for Memory safety.


## 11. The checkers read the table (2026-11-25)

Step 2 is complete: no checker parses declaration text any more, except law1.hal's own small counter.

| Checker | Reads |
|---|---|
| Python Stack effects (`stack_check`) | each word's item counts |
| Python Max stack depth (`depth_check`) | `rec N` |
| Python Termination (`term_check`) | `forever`, `dec N`, `rec N` |
| Python Value ranges (`range_check`) | the rules on items, memory rules and starting values, RANGE names; part grouping from `parts.py` |
| `merkle.py` | the same, for Stack effects, Max stack depth and Termination |
| law2.fs | `rec N`, through decl.fs's reader words, with `decl-table` run first |
| law1.hal | its own lenient counter (by decision); cross-checked against the table |

**How the Python checkers get it.** `decl_table.Decls(prog)` parses a program view (its words and its program-wide declarations) with the same functions as the log-based table. Each law builds it once, or takes one passed in (Value ranges passes the whole program's to Stack effects and Termination). A malformed declaration is reported as the error of whichever law runs first, naming the word.

**Reader words for Forthright checkers** are now in decl.fs: `record ( k -- r )`, `tags ( r -- t n )`, `find-tag ( r key -- arg found )`. parts.fs and law2.fs use them. A record address that isn't a multiple of 4 sets `dt-bad`, which a checker reports as a malformed table (parts.fs error 4, law2.fs error 4).

**Changes in behaviour, all stricter:**
- Every law now refuses a malformed declaration. Before, Stack effects only counted items, so a RANGE name nobody defined, or `a--b`, passed it.
- A memory rule written among the stack items is error 18. Before, only Value ranges noticed.
- An item whose rule allows any value (such as a RANGE covering all 32 bits) is the same as a plain name: it is not an input contract.
- law2.fs and decl.fs are one program now: law2.fs loads after decl.fs, so it drops its own `+!` and `umax`, and its variable `cur` is `this`.

**Removed:** Value ranges's own parsers (`parse_contract`, `parse_ranges`, `parse_cells`, `check_parts`), and `tag_value` and `has_tag` from `stack_check`. `parse_comment` stays, only as the Python mirror of law1.hal's counter.

**Results:** every unit test passes. law1.hal agrees with the table on every count wherever the table accepts a declaration. law1.hal and law2.fs still pass Value ranges; law2.fs has 1 store site left for Memory safety, now with 14 regions it must not hit, since decl.fs's variables are part of the program.

## 12. Notation changes (2026-12-19)

- **A memory region is an inclusive range of byte addresses, `@first..last`,** written like a value range, so one notation covers values and regions. It covers every cell it touches, and may not wrap past zero (error 12). The old `@addr+len` put a small infix formula inside the notation, against the RPN standard for formulas; it is now error 19. `region_convert.py` (removed on 2026-12-21; in git history) rewrote old text; the table's records are unchanged, so no checker changed.
- **`dec` may name its input,** `([ x n:..9 -- y | dec n ])`, as well as give its position (1 = top). The top-most input of that name is meant; the table stores the position as before. Error 8 still covers a word that is neither a name nor a number.
- **`dec [ … ]` is reserved** (error 20) for measures written as RPN formulas over data, requirement 2 for Memory safety.

## 13. Formulas and the term store (decided and built 2026-12-20)

*Superseded 2026-12-24 (stage F5): the term store, the operator table and the parser are gone. The table only marks each formula, as start end -1 t (an item) or key start end t (a tag): the first byte after its `[`, its `]`, and the declaration's text. formula.fs reads it into the run's nodes; decl_table.py's `formulas()` is the reference. Errors 22, 23 and 2 for a formula now come from that pass; 25 is retired; 27 (an input named like a formula word) and 28 (no room in the run) are new. See design-decisions.md, 2026-12-24.*

**Notation** (Forth names, for readability):
1. A formula is `[ … ]`, tokens separated by spaces; `]` and `])` stay distinct.
2. Inside: input names, numbers (`$` hex, `#` decimal), and operations by their primitive names: `+ - * and or xor invert lshift rshift arshift = < u< select`. No stack shuffles: inputs are named, so a formula is a pure expression leaving one value. `0=` is written `0 =`.
3. Places: an output's value `f:[ … ]` (instead of a range on that item); a measure `dec [ … ]`; a condition on the inputs together, the tag `where [ … ]`.
4. Names are the inputs (the top-most of a name); `A` is the A register.
5. Reserved for Memory safety: `$addr @` inside a formula.

```
: bad? ([ n -- f:[ n 0 = n 100 u< 0 = or ] ]) dup 0 = swap 100 u< 0 = or ;
: copy ([ src dst n:..4096 -- | where [ src dst u< ] dec n ]) … ;
```

**Storage, option C:** records keep their fixed sizes, so reading item k is still one multiply and add. Formulas live in one **term store** beside the records: interned postfix nodes, `tag a b`, the walker's own layout (tags: 0 constant, 1 input k, 3 the A register, 16 + opcode an operation; 4 is reserved for memory). An item or a tag argument is either a range or a formula's root node. Chosen over a separate token area (a second, flat format to translate) and over variable-length records (no direct indexing, still flat formulas).

**Use comes with Functional correctness** (walker-design §9.7): substituting the arguments into a formula is the proof kernel library's job. Until then formulas are parsed and stored, and the walker reports that a declaration needs Functional correctness rather than ignoring it.

**Built (2026-12-20):**
- **decl_table.py and decl.fs** parse formulas into one shared term store (count, then 3 cells a node, at `dt-terms`, default `$6e000`), interned, in log order. An output formula item is `root 0 $ffffffff`; `dec [ … ]` is the tag key 11 (it still counts as `dec` for "given twice"); `where [ … ]` is key 10. `select` takes three operands: its node is `40 x pair`, where `pair` is a node `5 y f`.
- **Errors:** 21 a formula needs `]`; 22 not an input name, a number or an operation; 23 a formula must leave exactly one value (or holds more than 32 at once); 24 a formula where none may go (an input item, a memory rule, `A:`, `rec`, a tag position, or `where` without one); 25 the term store is full (680 nodes). Code 20 is retired.
- **Passes:** the pass that finds the bar and `--` skips a formula's insides, and reports a missing `]` (21) before a second `--` (15), as the reference does.
- **law1.hal** counts a formula as one item: the token that opens it counts, the tokens inside don't, and a `|` or `--` inside isn't the bar or the separator. Its Python mirror (`parse_comment`) does the same; a direct test runs law1.hal on declarations with formulas.
- **The checkers refuse formulas,** naming Functional correctness: term_check.py and law3.fs (error 17) for `dec [ … ]`; range_check.py for an output formula or `where`. Nothing is silently ignored.
- **Tests:** test_decl_table (unit cases for every new error, the node layouts, select's pair, law1.hal on formulas); crosscheck_decl now generates formulas, good and malformed, in items and tags, and compares every cell, the term store included; every error code agrees, 21–25 among them. decl.fs's own words still pass Stack effects, Max stack depth, Termination and Value ranges.
