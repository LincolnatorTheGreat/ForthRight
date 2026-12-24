# One Abstract HAL Machine: a Study (2026-12-20)

**Status:** §1–10 (the one-run checker) were adopted on 2026-12-21 (architecture-review.md D1, option c): one run checks every law, and the earlier checkers remain only as test oracles until the run matches them. §11–17 were explored and mostly agreed on 2026-12-20, each marked in its heading. §18–24 record decisions made on 2026-12-20 and 2026-12-21, each marked where it is still only proposed. Written after step 3 of the walker (walker-design.md §12); step 4, memory rules, is paused until D1 is decided.

**The proposal in one line:** every checker becomes one run of the program on the HAL abstract machine (hal-underlayer-spec §3), with nodes in place of numbers. Each law is a check on that one run, not a separate pass with its own picture of the machine.

---

## 1. Why: dependencies that pile up

Each law was built as its own pass, each with its own model of the machine:

| Checker | Its model of the machine |
|---|---|
| Stack effects (`law1.hal`) | a depth counter |
| Max stack depth (`law2.fs`) | a depth counter with a minimum |
| Termination (`law3.fs`), Value ranges (the walker) | a list of value nodes for each stack, plus A |
| Memory safety (planned) | a table of regions |
| Arenas | special cases added to each of the above |

The problems in the walker plan all come from these models disagreeing:

- **Arenas** need stack peaks, which only the Max stack depth checker has.
- **A memory map in the walker** must stay off the stack areas. The walker's stacks are a list, but the real stacks are memory, and every push writes a cell with no store operation in sight.
- **Calls** need to know what a callee writes (footprints), planned for Memory safety.
- **Formula contracts** wait for the proof kernel (Functional correctness).
- **law3.fs** can't retire until inline parts exist in the walker.

Each fix needed a result from another checker. That is the chicken-and-egg pileup.

## 2. The idea

A Forth word is a function from machine state to machine state, and a program is those functions composed. Checking a word is running it on a different kind of value: a **node**, which records how a value was made (`tag a b`) and what range it can have. The walker already does this for the data stack.

The step is to do it for the **whole** HAL machine, exactly as hal-underlayer-spec §3 defines it:

| HAL state | Real machine (RISC-V port) | In the checker |
|---|---|---|
| `W` (top of stack) | x4 | the top of the stack window (below) |
| `PSP` | x3 | a node: the entry PSP plus a constant offset, in cells |
| `RSP` | x2 | a node, the same way |
| `A` | x5 | a node (as now) |
| data memory | RAM | a map from address node to value node, plus the region rules |
| emission log | RAM, read only | read only, as now |

**What `dup` becomes.** On the real machine, `dup` stores W at PSP − 4 and moves PSP. In the checker it is the same: write W's node into the cell at offset −1 below PSP, then PSP's offset goes down by 1. `+` reads the cell at PSP, adds it to W, and moves PSP up. Nothing is special about the stack: it's memory addressed through a register, and a check on PSP is a check on a register value.

## 3. The abstract state, in memory

Per word, the checker keeps:

```
registers     W PSP RSP A        4 node numbers
PSP, RSP      base node + offset  the base is the register at entry
stack window  cells at offsets from PSP's base: node numbers, a direct table
return window the same for RSP
memory map    (address node, value node) pairs, trailed
nodes         as now: tag a b lo hi tz, interned
```

**Stack cells don't go through the general map.** PSP is always "entry PSP + a known constant", because every HAL operation moves it by a fixed amount. So stack cell k is entry `+ 4k`, and its node sits at index k of a small table: one add and one load, the same cost as today's stack list. Only real `@ !` addresses go through the memory map.

**The memory map** is keyed by address node:
- `p @` twice gives the same value node, even when p's value is unknown.
- A store through node q drops every entry whose address range may overlap q's, except q's own.
- An address that may fall in a stack's region is checked against the stack window instead (or refused: open question 3).

## 4. One table for every operation

Today the facts about each HAL operation are written separately in four places:
- hal_model.py, its meaning;
- law1.hal, its stack effect;
- the walker's category table;
- range_check.py, its precondition.

**Proposal:** one table, as data in HAL source. Per opcode:
- cells it pops and pushes, and the same for the return stack;
- its precondition kind: shift amount, divisor, flag, cell-aligned, 16-bit aligned, address in a writable region;
- its memory effect: none, fetch cell, store cell, fetch byte, and so on;
- whether it moves A, and by how much.

The translator, the checker and each port's emitter proofs read the same table. It is checked once, exhaustively for the small cases, against hal_model.py. This is the only thing that moves *into* HAL.

## 5. Each law as a check on the one run

| Law | Check |
|---|---|
| **Stack effects** | At every exit, PSP is entry + the same constant on every path, and likewise RSP. The highest cell above the entry PSP that is read gives the number of inputs. Reading past the declared inputs is underflow. |
| **Max stack depth** | PSP's lowest offset, including each callee's lowest offset from its summary. For the return stack, the same with RSP. |
| **Value ranges** | the operation table's preconditions, checked on node ranges (as now). |
| **Termination** | the measure checks at jumps back and self-calls (as now, walker-design §12). |
| **Memory safety** | every address node lies in a region the word may write or read. A store that only *might* hit memory with a rule becomes a recorded claim. |
| **Arenas** | `D Sx` exchanges the PSP node with the memory cell at D, a constant. While switched in, PSP's base is the value loaded from D, whose range comes from D's memory rule. Overflow and underflow are "PSP stays inside D's rule", the same check as Max stack depth on a different base. No re-entry: the summary lists the arenas a word enters. |
| **A-register discipline** | A at every exit is the entry node, for `a:keep` (as now). |
| **Constant time** (later) | a secret bit on each node: never into a `U` flag, an address, a shift amount or a variable-time operation. |

## 6. Call summaries: one record per word

A call applies the callee's summary to the caller's state. One record holds everything the laws need:

- inputs read, and outputs as ranges, or as formula nodes once formulas are used;
- PSP and RSP change, and their lowest offsets;
- A kept, or A's range;
- memory written: one "may store" bit first, regions later;
- arenas entered;
- the Termination fields (walker-design §12) and whether it finishes.

Words are checked callees first, so a summary exists before any caller needs it. The record is what goes into the word's certificate in the Merkle DAG (merkle.md). The dependency tree you started from is the order of checking, and each node of that tree carries one record.

## 7. Contracts as formulas

A contract `[ a b + ]` is a node expression over the word's input nodes. Using it at a call site means building the same expression from the caller's argument nodes, which is what interning already does: no substitution engine is needed. The proof kernel (Functional correctness) is still needed to *prove* what ranges can't, for example that a loop keeps a formula invariant. It is not needed to *use* a formula, so formulas stop waiting on it.

## 8. Speed

Only the checker's speed is at stake. The checked program's code is unchanged: each HAL operation is still a short native routine with a fixed effect.

Inside the checker, stack operations cost a direct table access (§3), the same as now. The general map is only for `@ !`, which also cost something today, since they read the region rules. Joins at inline-part merges cover the stack window, A and the memory map: more than today's stack-only join, but the same rule.

## 9. What moves where

- **Into HAL:** the operation table (§4). Nothing else.
- **Out of the checker set:** law1.hal, law2.fs, law3.fs and parts.fs fold into the one run, once it matches them.
  - law1.hal also has a second role: a checker with no Python in it, low in the trust chain. Whether the first build of the walker can stand on Stack effects from the one run alone, or needs law1.hal (or a small replacement in HALforth) to check the walker's own build first, is open question 1.
- **Unchanged:**
  - the HAL seed, the translator and HALforth (bootstrapping, not checking);
  - the emission log;
  - the declaration table and term store;
  - arcs.fs;
  - the walker's nodes, interning, trail and facts.

## 10. Migration order

Every step keeps the current checkers as oracles, as the walker was built. Nothing is removed until the new run matches it on the cross-checks.

1. **The operation table**, checked against hal_model.py.
2. **PSP and RSP as nodes with stack windows** in the walker. Cross-check Stack effects against stack_check.py and law1.hal, and Max stack depth against depth_check.py and law2.fs.
3. **Memory:**
   - regions, the memory map keyed by address node, the "may store" bit;
   - memdecl.fs, the program-wide checks on starting values;
   - cross-check against range_check.py.
4. **Inline parts**, joining the whole state. Retire law3.fs and parts.fs.
5. **Formula contracts used by building nodes** (§7).
6. **Arenas as the exchange operation**, with the final ForthRight recompile.
7. **Retire law1.hal and law2.fs**, subject to open question 1.

Steps 2 and 3 replace the step 4 that was paused. Step 6 is where arenas become first-class, with no special cases.

## 10a. How the checker is structured (decided 2026-12-21)

Three layers of checking each other, all within the one run (D1):
1. **Producer and verifier.** The producer runs each word, infers ranges, finds measures and builds the summary; it is untrusted and may be large. The verifier re-checks the summary and its witnesses in one straight pass, never searching; it is small and is the only trusted part. A producer bug can only make the verifier reject. This is the witness principle (foundation review R1) applied to the whole checker, and Metamath Zero's split (§12).
2. **Redundancy at the boundaries,** where cheap: stack depth from PSP's node offsets and from the operation table's push and pop counts, compared; range arithmetic against brute force at small widths; the operation table against the HAL model, exhaustively for small cases (the per-port emitter proofs use the same table, so they are independent evidence for it).
3. **Law modules over a shared run,** as pipeline stages. A law module reads what the run recorded and cannot change it, so a bug in one law cannot corrupt another.

The trusted checker is then the verifier plus the operation table: what formal verification must cover.

## 11. law1.hal as a small symbolic root (proposed 2026-12-20; set aside by D1, 2026-12-21)

Most HAL operations are pure functions of the stack:
- **Shuffles** (`" _ % O Sn { } Sr`) only copy or move cells.
- **Arithmetic, logic and compares** compute new cells from their inputs, and touch nothing else.
- **Only a few** touch state outside the two stacks: memory, A, input and output, the `T` operations, `Sx` and `X`.

A word is a composition of operations, so its effect can be composed the same way, and law1.hal can do it with a limited symbolic representation instead of a depth counter.

**A slot map.** A word's effect is a list, one entry per output cell:
- "input j", meaning passed through unchanged; or
- "made here", meaning a new value. With an opcode and the entries it came from, this is a small node, as in the walker.

The return stack gets the same kind of list.

**Composition.** Following a call means substituting: each entry of the callee's map that says "input j" is replaced by the caller's entry j. That's one table lookup per slot. Shuffles compose exactly, so `swap swap` is the identity and `over over` is two copies.

**What it gives, from the bottom of the chain, in HAL, with no Python:**
- the exact stack effect: the list's length, and the highest input it reads;
- which inputs a word passes through untouched. This is what `a:keep`-style checks and the Termination measure look for ("slot p is input p made smaller");
- the shape of pure words, as small trees the one-run checker can start from, instead of rebuilding them.

**The op table (§4) then says, per operation:** its slot map (for shuffles), or "k inputs to m new values, opcode n" (for pure operations), or "touches state: kind". That single description drives law1.hal, the translator's emitter table (native-bootstrap.md) and the one-run checker. It's also the most direct form of "simplify and generalize the core HAL": the core is a set of functions on cells, plus a short list of operations with outside effects.

## 12. What Metamath and Metamath Zero suggest (noted 2026-12-20)

Metamath is the smallest serious proof kernel, so it is the yardstick for how little machinery functional representation needs.

- **One rule: substitution.** Every Metamath proof step replaces variables with expressions. A proof is an RPN sequence of labels run on a stack: each label pops its hypotheses, finds the substitution that matches them, and pushes its conclusion with the substitution applied. That is a Forth word call: pop the inputs, push the outputs. The same step is §6's "apply the callee's summary to the caller's state", and §7's formula contracts.
- **Floating hypotheses are typed input names.** A Metamath `$f` statement says "variable ph is a wff". A Forthright declaration's input names (`n:..8`) play the same part: they name the slots and say what may go in them. Essential hypotheses (`$e`) are the preconditions a call must meet.
- **Metamath Zero (Mario Carneiro) changes two things that matter here:**
  - **Trees, not strings.** Metamath's expressions are strings of symbols. MM0's are terms on a heap, so matching is a pointer comparison. That is the walker's node store, interned: `tag a b`, one node per distinct term.
  - **A binary proof format run as opcodes.** The verifier is a small stack machine with a term heap and a unify stack, and checks in linear time. The C verifier was about 730 lines when presented in 2019. Proofs are produced by untrusted tools and only *checked* by the small kernel: the same split as Forthright's witness tool (untrusted) and law checkers (trusted).
- **For Forthright:**
  - The proof kernel (Functional correctness) need not be a separate machine. It can be the one-run checker's own operations: the node store as the term heap, call-summary application as the substitution step, and a certificate as an RPN stream of steps over the term store.
  - The checker then *is* a Metamath-style verifier whose axioms are the HAL operation table (§4).
  - MM0's further goal, a verifier proven correct down to the machine code, is the same goal as the per-port emitter proofs.

Sources: Metamath (Wikipedia); Carneiro, "Metamath Zero: The Cartesian Theorem Prover" (arXiv 1910.10703) and FoMM 2020 slides; mmverify.py (Levien, Wheeler).

## 13. A pure word is its own formula (noted 2026-12-20)

For a pure word, the declared formula is the body with the stack shuffling taken out:

```
: hyp2 ([ a b -- c ])  dup * swap dup * + ;      the word
                       [ a a * b b * + ]          its formula
```

The body routes values by stack position (`dup swap over`); the formula routes them by name. **Running the word symbolically turns positions into names.**
1. `dup` copies "input b".
2. `*` makes (`*` b b).
3. `swap` brings "input a" up.
4. `dup *` makes (`*` a a).
5. `+` makes (`+` (`*` a a) (`*` b b)): the formula.

That is the slot map of §11 with full trees.

**Consequences:**
1. **A pure word's formula is derived, never declared.** Declaring it again would store one fact twice.
2. **A declared formula is a specification:** worth writing only where it differs from the body, as `[ a 2 * ]` for a body using `1 lshift`.
   - If the two intern to the same node, they are equal: one comparison.
   - Otherwise equality needs a proof: the proof kernel's job, the Metamath step of §12.
3. **Formulas can name words.** `[ x y avg ]` is `avg`'s derived tree with x and y substituted. The formula language needs no operator list of its own: it is pure Forthright over named inputs. The term store's operator table (decl-table §13) goes away.
4. **One structure.** The term store, the walker's nodes and law1.hal's slot-map nodes are the same thing: declarations, derived formulas and the proof kernel's terms all live in it. This argues for full trees in law1.hal rather than one level.
5. **Where body and formula really differ is where declarations matter:**
   - loops and recursion, where a closed form is a claim needing a measure and a proof;
   - memory, A and I/O, where the formula must name what it reads and writes;
   - ranges and rules, which aren't formulas at all.
6. **Arithmetic is modulo 2^32.** A derived tree means exactly what the HAL operations do: `a 2 *` wraps. Laws and specifications written over these trees must use the same arithmetic, or say where they assume no wrap.
7. **Paths.** A word with `U` has one tree per path. Its formula is a choice between them, the way `C?` (select) is: a node keyed by the path's condition tree.
8. **Size.** Trees are DAGs through interning: `x x * x *` shares x. A formula's size is the number of distinct subterms, not the size of its written-out expression.

## 14. Arenas first, for the checkers' own data (proposed 2026-12-20)

**Arenas become the one way to allocate,** from the start; checking them (overflow, underflow, descriptor cells) comes later. Every structure is an arena plus indexes into it. That's Goose's relative references, an offset from a named pool's base.

**Goose's rule, as Forthright sees it:** a Goose data stack holds at most one resizable value, always on top, so growing it never moves anything and freeing is one store to the top. Below a mark, items are fixed and addressed by index; above it, one item grows; freeing stores the mark back.

| Structure | Today | As an arena |
|---|---|---|
| HAL data space | bump pointer `dp`; HALforth's `unlink` gives back the newest entry | the first arena |
| HALforth's dictionary | linked list in data space, crit-bit nodes beside each entry | a dictionary arena |
| Walker nodes | a table released to a mark after each word | the scratch arena (below) |
| The trail | pushed and popped to a mark at each `U` | its own arena |
| Summaries | a fixed table, sized by a first pass | append-only, one record per word, indexed by word number |
| Term store (declared formulas) | append-only | the formula arena (below) |

This replaces the hand-placed addresses (`$20000`, `$50000`, `$57400`…) and the walker's per-program layout pass.

**Two arenas for formulas, copied on finish:**
- **The formula arena** only grows, for the whole program. It holds every word's derived formula (§13) and every declared one, interned, so equal terms from different words are one node.
- **The scratch arena** is used while one word is checked: its nodes, ranges, facts. It is freed with one store at the word's end.
- **At the end of a word,** the trees its summary keeps (outputs, memory writes) are copied from scratch into the formula arena, then the scratch is freed. The copy goes bottom-up from each root. Each scratch node copied gets the index of its copy written into it, a forwarding cell, so shared subterms are copied once. Each copy is interned in the formula arena, so a term another word already made is found, not duplicated. The cost is the size of the kept trees, not of everything the word computed.
- This is Goose's rule exactly: the formula arena's top is its one growing item; the scratch arena is freed whole.

## 15. State as formulas (proposed 2026-12-20)

**Memory is one more input and output of a word.** A word that touches state is still a function:

```
( stack inputs, M, A, In )  ->  ( stack outputs, M', A', In', Out' )
```

- **A store** makes a new memory: `v a !` gives `M' = (store M a v)`.
- **A fetch** is a node: `a @` gives `(load M a)`.
- **Two rules simplify them** (McCarthy's theory of arrays):
  - `(load (store M a v) a)` is v;
  - `(load (store M a v) b)` is `(load M b)` when a and b are shown to differ.
- **I/O:** `Ik` gives `(head In)` and `In' = (tail In)`; `Ie` gives `Out' = (snoc Out c)`.
- **A** is one more input and output, as the walker already treats it.

```
: bump ([ p -- ]) dup @ 1 + swap ! ;
  M' = (store M p (+ (load M p) 1))
```

**What follows:**
- **Footprints are part of the summary:** the write set is the addresses in M′'s stores; the read set is the addresses of its loads.
- **Calls compose by substitution:** the caller's M goes into the callee's M′.
- **"a and b differ" is decided by what already exists:** the same node, disjoint ranges, separate memory rules or arenas. Undecided means less precise, never unsound, unless a law needs it, when it is an obligation.
- **Laws on state are invariants:** a word keeps a law if the law for M implies it for M′, M′ substituted. A word that never stores to what a law reads passes through the two rules at no cost.

**Limits:**
- Loops that store build an unbounded chain: they need an invariant over M, checked at the jump back.
- `X` needs typed execution tokens (Typed execution tokens).
- Arenas and `Sx` move a stack into M: the hardest case, last.

**Being explored (2026-12-20):**
1. **Other models of memory** before choosing this one: separate regions, handles instead of addresses, device memory as streams.
2. **Conditionals in formulas:** select nodes, path trees, Factor-style combinators.
3. **Precision for enormous trees without a size limit:** keep a tree only where a law or declaration mentions it; or treat calls as opaque until a law needs to look inside.

## 16. Memory models, layered (proposed 2026-12-20)

M is the floor, not a fallback: any library can build its own structures directly on M and pays for it in proofs. The layers above it are disciplines that make proofs cheap.

**Regions and handles need no new run-time form.** They are shapes the checker reads in the address formula it already builds:

```
i 4 * table + @        address tree: (+ table (* i 4))
```

- **The region** is the base: `table`, a declared region.
- **The handle** is the offset, index i. Its bound is i < the region's size, or < an arena's top.
- **At run time** it is still an ordinary `@`. Goose's relative references are this shape made into syntax.

**The regions already exist:** memory rules (`@first..last:rule`), arenas, `VARIABLE`s (one cell), `BUFFER:`s.

**In the formula model (§15):**
1. Each region is its own value: `R_table`, `R_pos`, `R_a1`. M holds only what no region covers.
2. A store whose address is base + offset for a known region updates only that region: `R_table' = (store R_table i v)`. Every other region is unchanged with nothing to prove: the frame rule, by construction.
3. Inside a region the two array rules work on indexes. i ≠ j is decided by ranges or interning; fixed fields at constant offsets compare as constants.
4. An address that can't be placed in one region falls back to M: `(store M a v)`. A law about any region it could touch then needs a proof. Precision is lost, never soundness.
5. A word's summary lists the regions it writes: its footprint. Laws attach to regions, so a law is untouched by every word whose footprint avoids what it reads.

**Pointers stored in memory** need one more declaration: "the cells of `nodes` hold indexes into `nodes`" (`@nodes: -> nodes`). This is the relational invariant from the Memory safety requirements, made concrete as index-typed cells. Without it a loaded value is a number, and using it as an address falls back to M.

**Devices:** a declared device region makes `@` and `!` events on its own stream, `(head In_uart)` and `Out_uart'`. Two reads are two values; writes keep their order. This is where the parked "device regions" item lands.

| Layer | What it is | Cost |
|---|---|---|
| Devices | declared regions read and written as streams | a declaration |
| Regions + handles | memory rules, arenas, variables, buffers; addresses base + index | a declaration; footprint and frame free |
| Index-typed cells | "cells of R hold indexes into S" | a declaration; linked structures become cheap |
| M | everything else, for any library's own structures | proofs, for any law it may touch |

## 17. Conditionals are selects over calls (proposed 2026-12-20)

A `U` is a conditional tail jump: it chooses between two continuations, the word it jumps to and the rest of this word. So it is a select over two calls:

```
c Ufoo rest...    ->    (select c (the rest, on s) (call foo s))
```

`select` is `C?`'s operation; conditionals need no node of their own.
- **Joins:** two branches meet by continuing into the same word k: `(call k (f s))` and `(call k (g s))` factor to `(call k (select c (f s) (g s)))`. The select inside the call is the φ node (Factor's stack checker builds the same with `datastack-phi`).
- **Loops** are a call to the word itself; the Termination measure makes the recursion well-founded.
- **Size:** calls are opaque until unfolded, so a word with many `U`s is a small tree of selects over call nodes; paths multiply only when a proof unfolds them.
- **One bit stays:** a select from a `U` takes a branch; a `C?` select doesn't. For Constant time, a secret may decide a `C?` but never a `U`, so the node remembers which it came from.

**The whole formula language, then:**
- input names and constants;
- HAL's pure operations, `select` among them;
- call nodes;
- load and store on region values;
- the stream nodes for I/O.

## 18. Execution tokens, and what a word's hash covers (2026-12-20)

**Options looked at for calling a word by value (`X`):**
- **A,** typed by stack effect only;
- **B,** typed by a contract: a declared summary that many words can meet;
- **C,** an index into a declared, never-written table of words: exact, an n-way select over calls;
- **D,** compile-time quotations as in Factor.

**Not adopted: D.** It's ForthRight's existing helper-word and inline-part system spelt Factor's way, with no compelling advantage.

**Adopted: C, tables** (2026-12-20). They're a common structure, especially on embedded devices.
- `table: commands stop go turn` declares a region of word addresses, filled when the program is built and never stored to.
- At `i cells commands + @ X` the checker knows the word is one of the listed ones. It checks them like the branches of an IF: the same stack effect, the union of their footprints, every law for each, and the formula a select over the calls.

**Tables, decided (2026-12-20): a table is a word.**

```
table: commands ([ x i -- y ])  stop go turn  ;table
values: crc-tab ([ i -- v ])  $00000000 $77073096 ...  ;values
```

- **`table:` … `;table`** defines a word that takes the index from the top of the stack, loads cell i of its private, never-written region and calls that word. The entries' stack effect is the table's declaration minus the index: here each entry is `( x -- y )`.
- **`values:` … `;values`** defines a pure word, i to the i-th constant: its formula is a select over constants keyed by i.
- **Two keywords on purpose:** `table:` entries are words only, `values:` entries numbers only. The programmer chooses the representation; the compiler never swaps one for the other. A `values:` table is a bare lookup (index, load, one cell per entry); a `table:` dispatches (load, call). What is written is what is compiled.
- **The index's rule** is set at the terminator from the count of entries: `0..n-1`. A rule written in the declaration must lie within it.
- **The declaration is required,** as for every word, at least the stack effect, so a wrong entry is reported at the table. Ranges, footprint and formula are optional and checked when given.
- **Callers use the exact entries:** a select over the calls keyed by i, narrowed by i's range, a plain call when i is constant. The hash is the derived summary (rule 2), built from the entries'.
- **Entries must agree** on stack effect, return-stack balance and A behaviour, like branches.
- **No recursion through a table:** with no forward references, every entry exists before its table. A state machine loops in a driver, where the Termination measure goes, or re-dispatches through a `defer:`.
- **Constant time:** the table's select is a branch, like `U`, so a secret index is refused.
- **Memory safety:** the region holds machine addresses, part of the program image, logged as references, and must be proven never written.

**B, contracts (designed 2026-12-20):** a contract is a declaration with no body.
- **Syntax:** Forth's `DEFER`/`IS`. `defer: handler ([ ev:0..9 -- ok:0..1 | writes R_log may-end ])` makes one cell holding a word; `' w IS handler` checks w's summary meets the declaration, the same check every word gets against its own; a call applies the declaration.
- **What a call assumes:** outputs within their rules, only the listed regions written, the termination class, laws listed as kept.
- **Formulas:** a contract may include one (`[ x 3 * ]`), and then every installed word must compute it, so calls are exact again.
- **Hashing:** callers depend on the contract's hash; swapping the installed word re-checks only the `IS`.
- **One rule for all cells:** tables, defers and index-typed cells are all declarations of what a cell may hold, checked at every store and assumed at every load.
- **How `X` is checked (decided 2026-12-21, architecture-review.md D5):** no new HAL operation. `X` is accepted when its operand's node is a load from a declared table region or a `defer:` cell, and refused otherwise. Recognition goes by how the value was made, not by the shape of the code.
- **New declaration words:** `writes R` (a footprint) and `keeps L` (laws kept), both needed for laws on state anyway.

**What a word's hash covers (preferred: rule 2).** Callers are checked against their callees' derived summaries, so a word's Merkle hash must cover exactly that summary:
- the formula, interned;
- the footprint;
- the ranges;
- the termination class.

A new body with the same summary gets the same hash and needs no caller re-checked. That lets libraries be exchanged. A declaration is what the programmer promises; the check is that the summary meets it.

**The alternative still being weighed:** hashing only the declarations of pure words. Rule 2 is preferred partly because a contract (B) is then just a declared summary, so the same mechanism serves execution tokens.

**Two hashes per word (decided 2026-12-21, architecture-review.md D2):**
- **Interface hash I(w):** the hash of w's summary, in canonical form (equal summaries serialize to identical bytes; formulas are serialized by structure, never by node index). Callers depend on it.
- **Code hash C(w):** the hash of w's own HAL record, with each callee referenced by its **interface** hash. The verifier checks w from exactly this (its body and its callees' summaries), so certificates are keyed by C(w). Merkle.md's planned "early cutoff" is the same idea.
- **A callee whose body changes but whose summary doesn't leaves every caller untouched.**
- **What runs is pinned separately:** an image hash over every word's body, plus each port's native-code record.
- **"Same interface hash" means equal as far as the laws can see.** For pure words the summary holds the exact formula; for words with loops or state it holds ranges and footprints, so two different behaviours can share it while every caller's proofs stay valid.
- **Pinning:** `import sha256 @<hash>` pins the interface hash by default, so any implementation with the same summaries is accepted. An explicit form pins exact code by code hash.

## 19. Modules (2026-12-20)

**Builds on forth-design §9, decided 2026-11-23:**
- prefixed imports: `import sha256`, `import sha256 as h`, with words referred to as `sha256:round`;
- exports marked, everything else hidden;
- a library's identity is the hash of its exports;
- pinning with `import sha256 @<hash>`;
- shared dependencies compiled once;
- the host feeds library source into the input stream.

**Added now:**
1. **A module is also the unit of ownership.** Only a module's own words may write its regions, enforced by the footprint check. Encapsulation becomes a checked fact.
2. **Its hash covers the derived summaries of its exported words** (rule 2, §18). The internals can change freely while the exports keep their summaries.
3. **Arenas:** each module has a dictionary arena, a code arena and its data regions. They grow while it is compiled and are frozen at its end. Modules stack in load order.
4. **Every word is in a module; there are no global words** (decided 2026-12-20). The top level is an implicit module, `main`, which the interactive session adds to; the HAL level (tr.hal, HALforth) is one implicit kernel module.
   - **Why:** global words, even pure ones, are rebound in a shared dictionary while other code compiles. A redefinition arriving in the middle of another series of definitions would rebind a name some of them use. With modules there is no shared namespace to rebind, which interrupts and multithreading need.
   - **Ownership is total:** every region has exactly one owner, so two contexts can never write the same region.
4a. **Definition numbers (leaning, 2026-12-22):** numbered per module, with each module numbered in the order it was added to the build; a cross-module reference is (module number, local definition number). Each module's log is then self-contained and relocatable, which suits streaming and caching. Today numbering is one global counter.
5. **Releasing internals when a module is frozen** (decided 2026-12-21; size-feasibility.md §3). Once a module is frozen and certified, later code can only call its exports. So the summaries and dictionary entries of its internal words are released: the exports' summaries and names are slid down to the base of the module's summary and dictionary arenas (one owner, so the slide is safe, as for the growable hash table), and the counters reset to just above them. This is what lets a small microcontroller hold a whole system's summaries while checking.
6. **Unloading is newest-first, Forth's FORGET:** each of the module's arenas back to its mark, one store each.
   - **No dangling references, by construction:** a module can only import modules loaded before it, since there are no forward references.
   - **Replacing a module in the middle** means reloading what is above it. Rule-2 hashing makes that cheap: unchanged modules reuse their cached builds and certificates.
   - **Hot-swapping on a live system** works at two scales. One word inside a thread is swapped through `defer:`: load the new version on top, switch with `IS`, which checks the contract, and leave the old one in place until it can be released. A whole build is swapped by a context switch at the thread's loop boundary, with the old branch released whole (§20, Hot swap).
   - To be revisited if a use case needs any-order unloading. That would need dependency counts and a way to handle the hole: leave it, reuse it as a heap, or move code with call tables. All are against the design so far.

## 20. Concurrency (2026-12-21)

This section gives the final design. It was reached in steps (a free-running Kahn level first, then the dataflow model below); the decision log keeps the history.

### Threads, channels and the dataflow model

- **A thread is a context:** its own pair of stack arenas, and its own branch of modules above a shared base (a cactus stack). Contexts share no writable memory; every cell has exactly one owner.
- **Threads talk only through channels,** ring arenas with one writer and one reader (see "One arena primitive" below). The channel graph is fixed between loads: threads and channels are created when a module loads and removed when it unloads.
- **Each thread is declared paced or free.** The kind belongs to the build, not the thread (§21).
- **Paced threads follow the dataflow model:**
  - each iteration receives exactly one message from every input channel and sends exactly one to every output channel; a message may be "absent" (present flag 0). The walker checks this on every path, like a stack effect;
  - every cycle in the channel graph contains a delay: a channel that starts with one message, written at load. Removing those channels must leave the graph without cycles (a topological sort), and each ring holds at least its initial messages + 1;
  - **these two rules prove there is no deadlock,** read deadlock or capacity deadlock, by the marked-graph theorem (Commoner et al., 1971): such a network is live exactly when every directed cycle holds a token, a ring's free space counting as tokens on a backward edge;
  - results are deterministic: the same inputs give the same outputs, whatever the timing.
- **Free threads** may `recv` in any order, wait on several channels at once and take the first (select), test a channel without waiting (`head tail <>`), and use timeouts by also waiting on the timer counter.
  - **They keep** freedom from data races, and Memory safety, Value ranges and Termination per word: all of these come from ownership, not scheduling.
  - **They lose** determinism (recordable for replay) and proved deadlock freedom (cycle warnings only).
  - **Cost:** one kernel primitive (sleep until any of these channels has a message; publishing already knows the single reader to wake), a per-thread flag, and the boundary rule below. The walker's balance check and the graph check skip free threads. A module's summary records whether it has free threads, so a build can require none.
- **The zone is the thread, not the word:** words are sequential and deterministic everywhere.

### Islands

- **An island is a group of paced threads that all also read the timer channel,** so each runs one iteration per tick. Channels inside it start with one message, which gives Lustre's one-tick delay (`pre`): written in tick n, read in tick n+1. A value can never depend on itself within a tick, so **no causality check is needed,** and no barrier is needed either.
- **Within an island, "select" is ordinary code:** test the present flags and pick with `C?`.
- **Nothing inside a tick may wait,** so a tick stays bounded.

### Crossings: where nondeterminism enters

Every channel between rates that differ, between a paced and a free thread, or from a device, is a **crossing**, chosen explicitly per channel:
- **in:** `recv` waits for exactly one value (deterministic, paced by the producer); `sample` takes a value if present, else "absent" (timing-dependent, treated like an interrupt: an outside input, recordable for replay);
- **out:** a blocking send, or a latest-value mailbox ("last is best"), a cell overwritten each tick that never stalls the writer but may lose intermediate values; toward a free thread, a mailbox or a ring that drops when full.

To a paced thread, a free thread looks like a device. **Nondeterminism enters only through** `sample`, mailboxes, device latches and free threads.

**Guideline: pacing.** All threads in a connected paced network run at the same average rate, so each network has one pacing source, by default a timer (a data input as pacer starves the other inputs when it goes quiet). Other inputs enter through adapter threads at crossings, one adapter for several inputs where memory is tight. Urgent inputs get their own network, paced by their interrupt. Costs: up to one period of latency, idle iterations, ring sizes set by worst-case arrival rate × period, and every `sample` result recorded for replay.

### Hot swap

- **A whole build is swapped only at a thread's loop boundary,** which is also the tick boundary. It is a context switch that never returns: the same save and load of W, PSP, RSP and A as an interrupt. With a context cell pointing at a block of saved registers, it is one store.
- **The trigger** is a "new build ready" message that the thread receives at its loop boundary, through `recv` or `sample`. The thread checks the build's certificate and stores to its context cell itself, so no memory is shared between contexts.
- **The new build is loaded on its own branch** above the shared base; after the swap the old branch is released whole.
- **A single word inside a thread** is swapped through `defer:` and `IS` instead (§18, §19).
- **Open:** how state is handed over (likely ring blocks owned below both branches).

### Interrupts (2026-12-21)

**Decided:**
1. **By default, the only code in interrupt context is the kernel's latch.** It reads the device, writes the interrupt's channel, marks the waiting thread ready, and returns. Its time is constant.
   - **The latch slots can be replaced by a library,** through a contract on each slot, like `defer:`. The proof obligation (it ends, has bounded time, and writes only its device region and its channel's write end) is the library's.
2. **A handler is an ordinary thread** blocked in `recv` on the interrupt's channel, with a priority. Scheduling is preemptive. This is safe anywhere, even mid-word, because threads share no writable memory and paced results don't depend on timing.
3. **An island's tick is a `recv` on a timer channel.** The port provides the timer through `p_timer` (item 5).

4. **Interrupt channel types:** three built in, all keeping one writer per cell.
   - **Ring:** when full, the new value is dropped and an overrun is counted; the thread can read the count.
   - **Mailbox:** one cell, overwritten ("last is best"). It is one cell because one store can't be half-done; a multi-cell mailbox would risk torn reads.
   - **Counter:** the latch increments a cell it alone writes; the reader subtracts its last-seen value, mod 2³².
   - **Libraries may add types.** A type is a latch-side word and a reader-side word over a declared region, with a contract; the proof is the library's. The three built-in types use the same mechanism, with no privileged path.
5. **The portable boundary is the port block.** New entries:
   - `p_save` and `p_load`: a context block of W, PSP, RSP, A, then a port-declared scratch area;
   - `p_irq_on`, `p_irq_off` and `p_irq_ack`, taking portable interrupt numbers that the port maps from its hardware causes;
   - `p_timer`, which arms the period;
   - `p_fence`.

   Latches, channels, the scheduler and ticks are portable HAL above the port block. A port without interrupts may poll its devices in the idle loop, with the same channel semantics.

### Time (2026-12-21)

**Decided:**
1. **The timing law is built later,** outside the trusted core: a word's worst-case time is the sum along its worst path, with each loop counted as its bound times the cost of one iteration. Three structural rules keep it possible from now on:
   - nothing inside a tick may wait;
   - every loop bound inside a tick must come out as a number (Termination plus Value ranges), not merely "ends";
   - the port block has a table of cycle costs per HAL operation, which may be empty at first. It is exact on simple in-order cores and an upper bound elsewhere.
2. **One base timer drives a counter channel, which is logical time.**
   - Each island has a period k and a deadline `next`; the scheduler wakes it when `next` ≤ count, then adds k to `next`, so it never drifts.
   - count − next ≥ k on waking means missed periods, counted like an overrun. That is the run-time check; the timing law is the proof.
3. **Two forms of multi-rate:**
   - **Sub-clocks inside one island,** with periods that are powers of two. A thread with period 2ⁿ runs when `count mask L& phase =`, where mask = 2ⁿ − 1: one AND and one compare, with no division. Rates nest, the pattern repeats every slowest period, and phases spread threads of the same rate across ticks. This is fully deterministic, with delayed channels; outputs hold between runs.
   - **Separate islands with independent periods,** joined by crossings (a mailbox or a ring). Their interaction goes through `sample`, so it is recorded nondeterminism.

### One arena primitive (2026-12-21)

**Decided:**
1. **Rings replace `send`/`give`.** Every channel, pool and pipeline is a ring arena: 2ⁿ elements of S bytes, with a chain of k counters. Each counter has one writer, only grows, and is read by the next stage; stage j owns the span between the previous counter and its own. Writing in place and then publishing with one store is the transfer; there are no handles to track. Pools that return blocks out of order are a library, which carries its own proof.
2. **Stack and ring arenas are one primitive:** memory plus a chain of counters, each with one owner, and each either **private** (no one else reads it; it moves up or down) or **published** (others read it; it only moves up).
   - Stack arena: one private counter over a fixed base. Data and return stacks: PSP and RSP.
   - Frozen arena: the counter published, never moving again.
   - Ring: published counters, wrapping. Only rings wrap; a stack's bound is proved, so no mask is written.
   - "Full" and "empty" for a ring are overflow and underflow for a stack.
   - **A counter may move down only while no other owner reads it.** This covers pops, resets and unloading.
3. **Two rules:**
   - **A structure forgets for free when it writes only at the top and points only down.**
   - **Threads branch only above frozen arenas.**
4. **Structures that write anywhere can still forget for free,** if every pointer they hold into a newer arena is checked against that arena's counter: a pointer at or above it reads as empty.
   - **Interning formulas** uses this: nodes in a stack arena (they only point down), plus a linear-probing table whose slots point up at nodes. Forgetting newest-first moves the node counter down and stale slots read as empty. This is safe because a survivor's probe path holds only older entries.
   - It can be shared with a `fence` before each slot store. It cannot be resized while shared, and only the newest entries may be forgotten.
5. **Maps:** two primitives, chosen explicitly.
   - **Fixed hash table:** size given up front, a flag when full, shareable once frozen. Interning sizes its table from the word's length (a word of n operations makes at most c·n nodes), so it can never fill. A full interning table must fail, never make a duplicate node, because "different address means different formula" would then be false.
   - **Crit-bit map:** grows at the top, never rehashes, ordered by key.
   - **A growable hash table is a library** built on fixed tables: the table alone in its own arena, referenced by one cell. To grow, build the bigger table above the old one, re-insert, slide it down to the arena's base, and store the new size. The arena needs room for both tables at once, and the table can't grow while shared.
6. **Modules and the dictionary:** each module has its own crit-bit tree, root cell and import map in its own arena, frozen with it. `unlink` is one store (the new node holds the old link). No newer module writes an older one. Freezing `main` ends a module; the console continues in a fresh implicit module that imports the previous one unprefixed.
7. **The one-run checker is a pipeline:** the compiler and each checker (decl, Value ranges, Termination, the walker) are stages working on the emission log in place, through a chain of counters. The log is kept or streamed, chosen per build (decided 2026-12-21, D3): kept, it is a frozen per-module arena that the chain never wraps; streamed, it is a ring whose cells are released once the last stage passes them, holding at least the largest group of a parent and its parts. Summaries, code hashes and certificates are kept either way.

### Built (2026-12-22): ring.fs

- **Rings:** `RING: name` from n, S and k makes N = 2ⁿ elements of S bytes with k stages. Counters count modulo 2N (decided 2026-12-22), so every value stays in 0..2N−1 and the laws need no wrapping arithmetic; the extra bit tells full from empty.
  - The descriptor is five constant cells (counter mask, index mask, S, the last counter's address, the elements' address) and the k counters, each under a memory rule written by `RING:`.
  - `ring-slot ( R j -- a )`, `ring-ready ( R j -- n )` for stages 1 and up, `ring-room ( R -- n )` for stage 0, and `ring-pass ( R j -- )`, one store.
  - They are inline only (`hal0-inline:`), so each use is checked in its caller, where ring and stage are literals and every address is known. A generic callable version can't pass Value ranges until instantiation exists.
- **Stack arenas:** `ARENA: name` from n, with `switch` (`Sx`) and `arena-lo`/`arena-hi`. The descriptor holds the pointer, then lo and hi as constants, so guards read the ends instead of hard-coding them.
- **Checked** (`test_ring.py`): 400 random operations on a two-stage ring and 400 on a three-stage pipeline match a queue through many wraps; the words using them pass Laws 1–4; out-of-range counter and descriptor stores are refused; guarded arena pushes and pops pass and an unguarded push is refused.
- **Not yet, for Memory safety:** only stage j passes counter j, only after `ring-ready`, and each stage touches only its own elements. No `fence` until the port block has `p_fence`. `RING:` and `ARENA:` themselves don't pass Termination, like `BUFFER:` (its fill loop has no witness).

### Variables by scope (decided 2026-12-22)

- **Module variables:** a `VARIABLE` is a region owned by its module (§19): only its words write it, and unexported ones can't be named elsewhere.
- **Thread-local variables:** `TVARIABLE x` gives each thread its own copy, in a thread-local area of its context block, sized at load (the channel graph is fixed between loads). `x` is the context base plus its offset, about two instructions; each copy has one owner, so there are no races. This lets modules with state (the checker, the interpreter) run in several threads at once.
- **No per-word locals,** as decided 2026-11-23: values within a word live on the stacks (with `r@` inside arms through `Sp`) and in A. Recursion keeps per-level state on the stacks.

## 21. Partiality and failure (2026-12-21)

**Layers:**
1. **Partial operations** (division by zero, shift ≥ 32, bad addresses, select flags) are proved absent by Value ranges; partiality appears only as preconditions in declarations. Stack depth and Termination likewise.
2. **Expected failures** (a miss, a parse error, a full fixed table).
3. **Resource limits:** proved, or reported as data (allocation flags, overrun and missed-period counts).
4. **Faults:** in checked code every software cause is proved absent (illegal instruction, bad address, stack overflow, hang; deadlines later). What remains is random hardware faults, the environment (a silent sensor is data: a freshness check), and unproved code. This matches the safety standards' split between systematic faults (closed here by proof) and random hardware faults.
5. **Load failures** are atomic: counters go back to their marks.

**Decided:**
- **Words that can fail:** a total word with a declared default, optionally also returning its flag: (a) `( x f )` where the caller must know; (f) total with a meaningful default; (e) a validity test plus a word whose precondition is validity, once path-sensitive ranges exist. How to integrate them simply is still open. "x used only where f was tested" can be a user-space law later.
- **Hardware faults are handled by a fault handler aware of them,** not by every thread. Rigour is pay-as-you-go: a toy controller must not be made to carry a flight controller's fault tolerance.
- **PMP (hardware memory protection) is not standard.** It can be added explicitly, as a port-specific library with extra HAL operations, possibly with a single window region at a time.

- **Integrating them needs no new syntax.** A library writes the (a) form once, e.g. `find? ( name -- xt f )`; the total form is `find? _`. The walker derives x = `(select f result default)`; a declaration may state the default. (e) is how a library builds (a): `valid?`, a precondition-taking `parse`, and `parse?` as a select over them. Because everything is total, chains run straight and combine flags at the end: `s1 parse? % s2 parse? % … L&`.
- **Two message states, present and absent.** A present flag is 0 or 1, so it drives `C?` directly (decision 8 of 2026-11-23); a third state would need a compare before every select. "Quiet" versus "dead" is a freshness check against logical time. Unproved producers encode failure in their own values at the crossing.
- **Faults use a fault latch slot,** replaceable by a library like the others. A fault is synchronous, so the slot's contract is that it never returns to the faulting context: it switches that context to a stand-in or a restart (a hot swap, so ownership never moves), halts with a code, or resets. The port's default records cause and PC, then resets (or halts during development).
- **`main` is a free thread by default.** Rigour is opted into by declaring threads paced.

- **A thread's kind belongs to its build, not to the thread.** Changing kind is a hot swap, checked at load. All three are allowed:
  - (A) `main` stays free, as the console, with paced threads declared by modules;
  - (B) `main` is hot-swapped into a paced build at its loop boundary (between console lines), checked with `main` in the graph; the console is gone until swapped back;
  - (C) the boot image chooses `main`'s first build, so a production image can start paced with no console at all.
  
  Going from free to paced requires the console's state to be frozen or dropped; a paced build never inherits unchecked state. Restart uses the same mechanism. **Locking out the console is a structural feature, useful for security.**
- **Hardware protection is chosen per build, by need** (decided 2026-12-21). Three levels, all through the explicit, port-specific PMP library:
  1. **None:** everything runs in machine mode. For toys and code that is all proved.
  2. **Unproved code only:** proved code may run in machine mode and call the kernel like any word; unproved code (free threads with weaker libraries, M-level code) runs in user mode under PMP.
  3. **Everything, as defence in depth against random hardware faults** (a space probe recovering from a bit flip): proved code runs under PMP too, so a flipped bit that sends a thread writing wildly is stopped by hardware. The proved ownership spans give the exact regions to load, at no extra work.
  
  A build's summary records its level, so a certificate states what protection it was built for. A level may also be set per thread where a port allows.

## 22. Numbers (2026-12-21)

**Sane floats are the first-class real numbers.** A sane float is a b-posit whose regime is bounded to 2 bits, with enough exponent bits that regime + exponent matches its IEEE counterpart's exponent field: the 32-bit one has a sign bit, 2 regime bits, 6 exponent bits and 23 fraction bits. Every field is fixed in size, and the posit identities hold: one zero, one NaR, one rounding mode, saturation instead of overflow, and ordering equal to signed-integer ordering.

**Decided:**
1. **Order operations are native and cost nothing:** `Cs`, `=`, two's-complement negation, integer absolute value, the NaR test. An interval of sane floats is an interval of integers, so Value ranges works unchanged for comparisons, signs and bounds.
2. **Arithmetic is a checked, portable library** in HAL integer operations, proved once to compute round(exact). It is first-class through its exported summaries (monotone in each argument, NaR-propagating, identities), which Value ranges uses: for x in [a, b] and y in [c, d], x ⊕ y lies in [a ⊕ c, b ⊕ d], as long as NaR is excluded. **Libraries may substitute port-specific assembly or extra HAL operations** for speed, accepted under rule 2 when their summaries match. The quire (exact accumulator) is part of the library.
3. **Float literals are converted by Forthright at compile time,** using the library, never by tr.hal.
4. **NaR is the declared default** for floats in the failure model: a float operation is a total word (f), and `NaR =` is its flag (a).

**Proposed: a symmetric signed integer library.** `1…0` (`$80000000`) is its failure value. Its range is −(2³¹−1)…2³¹−1, so negation and absolute value never overflow; overflow produces `1…0`, failure propagates, and integer and float code share one failure test (both sort lowest under `Cs`). It cannot be a property of cells in general: `$80000000` is a valid unsigned number, mask and address (RAM starts there on this port), and HAL arithmetic stays modular.

### Wide values and cell width (2026-12-21)

**Decided:**
- **Wide values are runs of cells, little-endian everywhere, with the low cell on top of the stack.** A spilled pair then sits in memory exactly as in a region. Forth's high-cell-on-top convention gives big-endian cell order in memory. Truncation is `nip`.
- **The 32-bit implementation is the standard, and is developed first** (its home is safety-critical embedded controllers):
  - a cell is 32 bits on every port, so proofs and module hashes are identical everywhere;
  - a two-cell run is bit for bit a 64-bit little-endian word, so a `d:2` is a 64-bit number on every port, and 64-bit ports may substitute native implementations of the wide library under rule 2;
  - HAL addresses are offsets from a per-context base, so each context sees up to 4 GB anywhere in a larger machine.
- **A native 64-bit runtime may exist later,** for less constrained machines, with 64-bit cells. It can run 32-bit threads inside it, so 32-bit code ports to 64-bit machines unchanged.
  - The width-specific parts of the checker (wraparound semantics, interval arithmetic) are libraries chosen per runtime; each runtime trusts its own.
  - A module's hash includes its cell width: 32-bit modules run everywhere, 64-bit modules only on the 64-bit runtime.
  - Messages between 32-bit and 64-bit threads cross for free: a run of two 32-bit cells is one 64-bit word.

- **Small widths (up to two cells) travel on the stack by value; larger ones stay in regions and are passed by address.** Stack values are never addressed (the top is a register). Callers supply destinations; libraries declare whether a destination may alias an input.
- **The HAL already has what wide arithmetic needs** (corrected 2026-12-21: an earlier version of this section proposed adding `Nh`, which was never needed). `Nm` (opcode 11, um*) is the exact widening multiply, and `Nc` (opcode 12, um+) gives the carry. In Forthright, `UM*` is `Nm`. It is exact (32×32 always fits in 64 bits), so its formula is the true product and it is monotone. Wide division is library code.
  - `Nm` returns `lo hi`, high cell on top, against the low-on-top rule above; so do `Nc` (`sum carry`) and `N/` (`rem quot`). Decided 2026-12-21 (D7): new opcodes give `Nm` and `Nc` their results low cell on top, and opcodes 11 and 12 are retired; `N/` keeps `rem quot`, since those are two separate results.
- **The checker treats declared wide values as single numbers** and understands arithmetic mod 2⁶⁴ as well as mod 2³². Formulas gain `pair`, `lo`, `hi`. Until the prover exists, wide library summaries are trusted statements. Interval multiply falls back to "any 64-bit value" when a product might exceed 2⁶⁴.

### Library operations (decided 2026-12-21, architecture-review.md D8)

- **A library operation is a word with a required portable HAL body and optional per-port native bodies** (a routine, and an inline template if wanted). The portable body is the meaning and runs on any port without a native version, so every program stays portable.
- **Nothing changes in the HAL, the translator, the log or the checker:** the laws check the portable body, callers use its summary, the log records a plain call, and hashes use the interface hash.
- **Trust:** a native body must be proved equivalent to its portable body, the same kind of proof as a port's emitter proofs. Until then it is trusted code: the build's summary and certificates list every unproven native body they rely on, and a build can refuse them.
- **Sane floats** use this for unpacking and packing fields, multiplying fractions, and renormalising after subtraction (where cancellation needs a leading-zero count).

## 23. Tags: light static types (2026-12-21)

Every word already has a declaration, so type checking is local: at each call, compare the stack's tags with the callee's declaration. There is no inference. (StrongForth is a precedent for a statically typed Forth.)

**Decided:**
1. **Tags on stack slots and region cells,** declared (`( a:addr n:u32 -- f:flag )`), carried by the walker beside ranges, checked locally per call, and **erased**: the code is identical with or without them. HAL operations have small tag rules (`addr u32 +` gives addr). Index-typed cells (§16) are tags on cells; a record field is a constant offset plus a tag.
2. **User-defined tags** (`tag: meters`) give meaning on top of a representation. Mixing them needs an explicit conversion word, or a visible zero-cost relabel (`as-meters`).
3. **Tag variables with named tag sets** (`max ( a:T b:T -- c:T )`, T ordered) give generic words with one copy of the code, since every value is a cell or a run of cells. Sane floats order like integers, so `max`, `min`, sorting and search are written once for both.

**Declaring tags (decided 2026-12-21, architecture-review.md D6):**
- **`TAG` and `RANGE` are separate words in one namespace.** `RANGE shift ([ 0..31 ])` is a set of values. `TAG meters ([ 0..$ffffffff ])` is a meaning plus its representation's range.
- **A range is compared by contents** (set inclusion); **a tag by name** (identity). Two tags with identical ranges are still different. That is the whole difference, and it lives only in the checker.
- **Items stay one token:** `x` (no tag, any value), `x:0..31` or `x:shift` (no tag, a range), `x:meters` (the tag and its range), `x:meters:..100` (the tag, narrowed).
- **Untagged accepts any tag,** subject to its range; a tagged parameter accepts only its tag. Plain code behaves as before; rigour is opt-in.
- **Built-in tags:** `u32`, `s32`, `addr`, `flag`, `char`, `sf32`. Exact arithmetic (§24) takes signedness from the tag; an untagged value reads as unsigned, as ranges do now.
- **Tags enter** at declared inputs and outputs, constants (`100 as-meters`), conversion words, and the visible relabel. **Arithmetic:** `meters meters +` and `meters 5 +` give meters (untagged literals adapt); `meters feet +` is refused; `meters meters *` gives an untagged value unless a rule declares the result, one family entry per combination wanted.

4. **Families are the one mechanism for code that differs by type.** A family is a closed table indexed by tag (`family: max  s32: smax  sf32: fmax ;family`), resolved at compile time by exact tag match, with no implicit conversions, and each resolution recorded in the log. A generic word is a family whose cases are made on request: `sf32 sort: fsort` instantiates the body, names it, and adds the sf32 case. A missing case is an error naming the fix.
5. **A case added by a module is visible only in that module, or by name** (`M:fsort`). The family's own module is frozen, so the case lives in the adding module's arena. Importing a module never changes what a call reaches. Identical instantiations share a hash and are compiled once.

6. **Variants (tagged unions) are a library** on families and tables. A variant set is a closed list of kinds numbered 0…n−1 in declared order (`variant: shape  circle square rect ;variant`); a value carries its kind as a tag cell, then its fields. Dispatch fetches the tag and calls through the family's table, the same table used at compile time when tags are known. The checker proves the tag is below n (so the table call is in range) and that the family has a case for every kind. The library adds `variant:`, constructors and the field layout; data from outside becomes a variant only through a parsing word that returns a flag.

## 24. Exact arithmetic by default (2026-12-21)

*Revised 2026-12-23: exactness applies to tagged values only; untagged values are machine words that wrap. See design-decisions.md, "Stage D: tags decide".*

- **`+`, `-` and `*` mean the exact result.** They compile to exactly the HAL operations (`+`, `-`, `N*`), with no run-time check; Value ranges must prove the result fits the result's tag. If it can't, the program is rejected, with the choices named: wrap on purpose, widen, or add a range precondition.
- **Wrapping is explicit:** `+%`, `-%`, `*%` (hashes, random number generators, cryptography).
- **Widening is explicit:** `UM*` (exact, 32×32 → 64), which is the HAL's `Nm`.
- **Saturating forms** are a library.
- Compared with other languages: C leaves signed overflow undefined, Rust checks only in debug builds and wraps in release, Zig and Swift check at run time. Here no unintended overflow happens in any build, at zero run-time cost, because the proof replaces the check. The cost is friction where Value ranges is not precise enough.

## 25. Open questions

1. ~~The trust chain at the bottom~~ **decided 2026-12-21 (D1):** no separate root checker. law1.hal would only re-check Stack effects, the law least likely to be wrong in the run, and says nothing about whether the checker checks correctly. Assurance comes from keeping the run small enough to verify formally, from differential testing against untrusted oracles, and from the checker checking itself.
2. ~~The operation table's form~~ **decided 2026-12-21 (checker-review.md P3):** a Forthright table built by defining words, read by the run, the formula reader and the port proofs, cross-checked against hal_model.py.
3. **Fetches inside a stack's region** through a computed address: refuse them, or read the stack window when the offset is known?
4. **How much of a callee's memory writes the summary records:** one bit first, then regions, then exact footprints with Memory safety?
5. **Where per-port scratch registers enter** (hal-underlayer-spec §9.5): probably only in the emitter proofs, not the one run.
