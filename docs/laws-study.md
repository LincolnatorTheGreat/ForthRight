# Design study: which laws the proof checker needs (2026-12-01)

The question: what is the smallest set of laws that lets Functional correctness, the proof checker, work, and lets the system be extended for whatever a standard or an application asks? This revisits law-roadmap.md now that Stack effects, Max stack depth, Termination and Value ranges and witnesses exist.

It splits into three questions:
1. **What does a program need, to have exactly one meaning?** A proof is about a meaning. If the machine can do something the HAL semantics doesn't describe, a proof proves nothing.
2. **What does a proof need, to be built a word at a time?** Proofs must compose over the call graph the way certificates do, or they won't scale.
3. **What makes the set extensible?** How a new law, for a standard or an application, joins without touching the core.

## 0. The goal, restated by the user (2026-12-01)

The point of the project is **Bend's promise with a small trusted surface:** the programmer writes **laws**, statements about program state far simpler than the program, and code that could break one is refused. Example: *a character can't enter the vault room unless the vault key is in their inventory*, or *a character never clips through a wall*. The functional code (collision, AI, rendering) may be as complex as needed and need not be proven correct; the laws guarantee the state can never violate them.

**What a user law is, in machine terms:** a predicate over data-space cells the program owns. It can only become false at a **store** into a cell it reads. So checking it means:
- finding every store that could touch a guarded cell;
- showing each one keeps the law true, given that it held before (an inductive invariant).

If only a small gate word (`enter-room`, which tests the key first) writes `room`, that gate is all that needs proving.

**Laws as words (proposed):** a law is a short, straight-line Forthright word returning a flag, tagged `law`:
```
: vault-locked ([ -- f | law ])  room @ VAULT = 0=  keys @ VAULT-KEY and  or ;
```
- It's checked by Stack effects, Max stack depth, Termination and Value ranges like any word, and can be run as an assertion in tests.
- **Its read footprint is the guarded state,** taken from the word itself.

**The check:** at each store into a guarded cell, run the law word symbolically on the memory after the store, with the path's own tests (the `IF` that checked the key) and the law's previous truth as facts. That's the one-pass path scan of Termination and Value ranges. The gate pattern is decided automatically; anything else becomes an obligation for the proof kernel, which becomes the fallback, not the main tool.

**Kinds of user law, in rising difficulty:**
1. **Invariants:** a predicate on the state.
2. **Transitions:** a predicate on the old and new value at a store ("moves at most one cell, never into a wall").
3. **Per-element laws over a buffer:** the law takes an index, and a store to element i is checked against element i's clause.
4. Liveness ("the level can always be finished"): out of scope.

**This is what makes the base laws mandatory.** A user law is only as strong as the weakest way around it:
- a store to a computed address that lands on `room` bypasses the gate: Memory safety, with footprints to find every store that can touch a guarded cell;
- an interrupt handler writing `room`: the interference law;
- `X` or run-time compiled code: refused in checked code;
- running off a stack or buffer: Stack effects, Max stack depth and Value ranges.

So the base is everything in §1, and user laws (§2's contracts and frames, applied to state) are the purpose of Functional correctness, with full functional proofs as its fallback.

---

## 1. One meaning: every way a program can leave the HAL semantics

Going through the machine state, here's every way a running program can do something the abstract machine doesn't define, and what covers it.

| Way out of the semantics | Covered by | Status |
|---|---|---|
| Data or return stack underflow | Stack effects | built |
| Stack overflow (into whatever lies past the stack's memory) | Max stack depth, plus a per-port check that the peaks fit | built |
| A precondition on a value: shift ≤ 31, divisor ≠ 0, select flag 0 or 1, alignment | Value ranges | built |
| A load or store outside memory the program may use: code space, the log, the stacks, another word's buffer, the certificate table | **Memory safety** | not built |
| `X` running something with the wrong effect, or something unchecked | Typed execution tokens, **or keep `X` out of checked code** | refused today |
| **Memory changing underneath the program:** an interrupt handler, or a memory-mapped device register | **nothing yet** | missing |
| **Running code that was never checked:** a checked word that compiles a new word with `D`/`Z` and then runs it | **nothing yet** | missing |
| Recursion deeper than Max stack depth assumed | Termination's `rec N`, discharged by Value ranges | built |

**Not on the list, deliberately:**
- **Non-termination** doesn't make a meaning undefined: a loop that runs forever means "runs forever". Termination matters for proofs (it supplies induction, §2) and for recursion depth, not for the meaning itself. `may-end` and `forever` are honest, well-defined meanings.
- **Arithmetic wrap-around** is defined: every operation is modulo 2³². Whether wrapping is *wanted* is a question for a specification (Functional correctness), not a hole in the semantics.
- **Clobbering A** is defined: A is part of the machine state. And A's flow across calls is now computed, with `a:keep` checked (witnesses.md §9).
- **The translator halting on a full code space** is a defined outcome (it stops with an error code). A bound on runtime code growth would be a later resource law.

### Two gaps the roadmap doesn't have

**Interference: memory changed by something other than the program.** On an embedded controller this is everywhere: an interrupt handler updating a shared buffer, or a hardware register that changes by itself (a timer count, a status flag).
- **Value ranges already met this once.** `law2.fs` re-read a variable after testing it, and Value ranges rightly refused to assume the second read matched the first (range-law.md §5). That reasoning only holds if nothing else writes the variable. With interrupts, the assumption breaks for every variable a handler touches.
- **Proposal: a minimal interference law.** It has three parts:
  - **Shared regions are declared.** Memory a handler or a device can change gets a tag, for example `@$addr+$len:shared`. Every read of it gives a fresh unknown value (its declared rule still applies), and nothing is carried between two reads.
  - **Handlers are roots.** A handler is a named entry point. Max stack depth adds its peak stack use to the worst point of the code it can interrupt.
  - **Everything else is private.** A handler may store only into shared regions; that's checked by Memory safety.

**Staging: nothing runs before it's checked.** HAL can compile new words at run time (`D`, `C`, `Z`, the translator ops). ForthRight does this all the time, but ForthRight is the untrusted compiler, and only its output is checked. A *checked* program that compiles a word and then calls it would run code no checker saw.
- **Proposal: checked code may not use the translator operations at all.** Compiling is something done by the untrusted layer before checking. A program that really needs to generate code (a JIT, a loader) is a staged system: the generated code goes through the checkers before it can be reached. That's a later law, not part of the base.

### Typed execution tokens can leave the minimal set

`X` (execute a word from its address on the stack) is the only reason for Typed execution tokens. Checked code can already do without it:
- **Dispatch on a number** is `CASE`, which compiles to a flat chain of tail jumps (forthright.md §7).
- **Callbacks and jump tables** are the real users of `X`, and those can wait.

So the minimal base keeps `X` refused, and Typed execution tokens becomes an extension, added when a program genuinely needs code as data. The proof checker's own term dispatch can be a `CASE` on term tags.

**The minimal set for one meaning, then:** Stack effects, Max stack depth and Termination (for recursion depth), 4 and 5, plus the interference law, with `X` and the translator operations refused in checked code.

---

## 2. Proofs built a word at a time

The proofs of Functional correctness must compose the way certificates do: a proof about a word uses its callees' *specifications*, never their bodies. That's what keeps a change local, and what lets the Merkle store reuse proofs. Composition needs three things from the lower laws.

**(a) Contracts: what a word promises.** A Hoare-style pair: if the inputs satisfy the precondition, the outputs and the final state satisfy the postcondition.
- **We already have the weak form.** A declaration with rules (`([ a:cell n:..64 -- f:0..1 ])`) *is* a contract, checked by Value ranges.
- **Functional correctness generalises the rules from ranges to formulas,** in the same declaration slot. A spec too rich for Value ranges becomes an obligation proved in Functional correctness.
- So declarations are the one specification language, growing from ranges to formulas, and every law reads its part of it.

**(b) Frames: what a word leaves alone.** To use a callee's spec, a proof must know which memory the call may change. Everything else keeps its value across the call. Without that, every call wipes out everything known about memory, and nothing composes.
- **This shapes Memory safety.** It shouldn't only answer "is every access in bounds". It should produce, for each word, its **footprint**: the regions it may read and the regions it may write, carried in its certificate like the stack effect is.
- Footprints compose up the DAG like stack effects do: a word's footprint is its own accesses plus its callees' footprints.
- **The A-register flow we just built is a small footprint already:** a word that leaves A alone lets A's facts survive the call.

**(c) Induction: why a loop's spec holds after any number of passes.** Termination's measures (`dec N`) are exactly the induction a loop proof needs. A loop invariant (Value ranges's witness after `FOR`/`BEGIN`) is the induction hypothesis. Total correctness ("it ends, and the result is right") needs both. Partial correctness ("if it ends, the result is right") is what `may-end` loops get.

**The proof kernel itself:**
- **A formal statement of the HAL semantics,** as definitions inside the logic: one per operation, matching `hal-underlayer-spec.md`.
- **A Metamath-style kernel:** a fixed set of inference rules and substitution, small enough to verify by hand and then mechanically.
- **The laws become proven rules.** Each law's checker is a fixed set of rules applied in one pass (foundation-review.md R1). Eventually the soundness of each law's rules can be proven once in the kernel, as a theorem about the HAL semantics. Then a law is a proven-sound fast path, and anything it can't decide falls through to a full proof.

---

## 3. Extensibility: how a new law joins

A law, in this design, is four small things:
1. **Tags,** registered with `KEYWORD` in the declaration table, so every checker parses them the same way.
2. **A checker:** one pass per word, verifying witnesses, never searching.
3. **Obligations:** what it can't decide goes to a later law or to Functional correctness, never silently assumed.
4. **A certificate entry,** cited by content hash, so results are reused and composed.

Nothing in the core changes when a law is added. That's the answer to "which standard": each one's demands become laws of this shape.

| Likely demand | As a law |
|---|---|
| Constant time for crypto | Constant time: secret and public tags, flow through the path scan; a per-port timing table |
| Worst-case execution time, for real-time standards | Termination's measures times per-emitter cycle counts from each port's table |
| Isolation of components on one controller | capabilities: which words may touch which I/O and memory-mapped regions; built on Memory safety footprints |
| Coding rules a standard requires | each one a small law over the log: a forbidden operation, a naming rule, a complexity bound |
| Functional requirements traced to evidence | Functional correctness specs in declarations, each certificate citing what it relied on (step 4) |

**What Forth contributes:**
- **The unit of evidence is a word,** small and with a declaration.
- **The dictionary is a DAG:** composition and reuse fall out of it.
- **Every path is straight-line:** no merges inside a word, so analysis is one pass and exact.
- **Extension is adding words,** not changing a monolith.

---

## 4. Proposed order (replacing law-roadmap.md §4)

1. **Step 4 (built 2026-12-19):** certificates cite the declarations and witnesses they used; the Merkle store file (merkle.md §3–5).
2. **Memory safety, with footprints:** bounds on every access, plus per-word read and write regions in the certificate. It needs buffer sizes visible to the checker (an old open point).
3. **The interference law:** shared regions, handlers as roots. Small once Memory safety exists.
4. **Refuse translator operations in checked code** (a few lines in Stack effects or Value ranges, like `X` today).
   - **G-core reached**, without Typed execution tokens.
5. **User laws (§0):** `law` words; invariants first, then transitions and per-element laws, checked at every store into guarded cells.
6. **Functional correctness's foundations:** the HAL semantics as definitions, and the kernel, for the obligations user laws leave.
7. **Application laws as needed:** Constant time, WCET, capabilities, Typed execution tokens.

## 4a. Decided (2026-12-02)

1. **User laws are Forthright words tagged `law`;** the cells a law word reads are the state it guards.
2. **Invariants first, then transitions and per-element laws. Liveness is out of scope,** but the design must leave room for someone else to build a liveness proof library on top after publication.
3. **Memory safety with footprints, the interference law, and refusing unchecked code (`X` and the translator operations) are required base laws,** because a user law is only as strong as the weakest way around it.

**Room for liveness, concretely.** None of this is built for liveness, but nothing may close the door on it:
- **Law kinds are open.** A law's kind is a tag registered with `KEYWORD`, like every other tag, so a library can add `law-eventually` or similar without changing the declaration parser.
- **Obligations are named by kind.** An obligation records which law and which kind of question it is, so a separate kernel can claim the kinds it knows how to prove, and leave the rest open, visibly.
- **Certificates have open result slots,** keyed by law, so a new law's results sit beside the base laws' results and are cited the same way.
- **The raw material stays available:**
  - Termination's measures (`dec N`) are the progress arguments liveness proofs are built from;
  - `forever` and `may-end` mark the loops whose behaviour such a library would reason about;
  - the HAL semantics is written as definitions, so any kernel can use it.

## 5. Decisions for the user

**From §0 (2026-12-01):**
- Laws as Forthright words tagged `law`, whose read footprint defines what they guard?
- Invariants first, then transitions and per-element laws, with liveness out of scope?
- Memory safety with footprints, the interference law and refusing unchecked code are required, since a user law is only as strong as the weakest bypass?

**Earlier:**

1. **Interference:** adopt a minimal interference law (shared regions, handlers as roots) as part of the base?
2. **Typed execution tokens:** leave it out of the minimal set, with `X` refused in checked code until something needs it?
3. **Translator operations:** refuse them in checked code, with run-time code generation as a later staging law?
4. **Memory safety's shape:** produce per-word footprints for framing, not only a bounds check?
5. **One specification language:** grow declarations from ranges to formulas for Functional correctness, rather than a separate spec syntax?
