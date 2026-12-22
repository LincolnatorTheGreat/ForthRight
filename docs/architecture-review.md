# Architecture Review: the Earlier Design Against the New Vision (2026-12-21)

**Why:** between 2026-12-19 and 2026-12-21 the design changed at its foundations: modules, one arena primitive, dataflow concurrency, interrupts as latches, failure layers, sane floats, wide values, tags and families, exact arithmetic (abstract-machine-study §19–24). This review reads every earlier decision, spec and source file against that design, and lists what conflicts, what is now stale, what can fold away, and what needs a decision.

**How to read it:**
- §1 is record-keeping: corrections, including one mistake of mine from today. No decisions needed.
- §2 lists conflicts, each with the earlier position, the new one, and a proposed resolution. Items marked **Decide** need you.
- §3 lists what can now be removed or folded together.
- §4 collects every open decision in one place, and §5 suggests an order.

Law names are used throughout, not numbers: Stack effects, Max stack depth, Termination, Value ranges, Memory safety, typed execution tokens, Constant time, Functional correctness (the proof kernel).

---

## 1. Corrections (record-keeping)

### 1.1 `Nh` and `UM*` already exist (my mistake today)
- I said on 2026-12-21 that `N*` was the only multiply and proposed adding `Nh` (high half) and a primitive `UM*`. **Both already exist:** `Nm` (opcode 11, `umstar`, `a b -- lo hi`) and `Nc` (opcode 12, `umplus`, add with carry-out), in hal-underlayer-spec §5, hal_model.py and seed-rv32.hex. They were proposed on 2026-11-22 for sane floats and have been in the HAL since its early drafts (opcodes 11 and 12).
- **Fix:** study §22 and the decision log should say that `Nm` is the widening multiply (`UM*` in Forthright) and `Nc` the carry, both existing; no new HAL operation. "Carry via `<`" was also unnecessary: `Nc` gives it directly. The checker reasoning mod 2⁶⁴ stands.
- `Nm`'s result order (`lo hi`, high on top) is Forth's convention. It **conflicts with the decision that wide values have the low cell on top** (§2.10).

### 1.2 The study's own status line
- abstract-machine-study.md opens with "Status: proposed, not decided", and §1–10 (the one-run checker) were never formally decided, though later decisions rely on them: the checkers as a pipeline (§20), summaries for families and rule 2 (§18, §23).
- **Decide:** adopt §1–10 as the checker architecture (§4, item D1).

### 1.3 Contradictions inside study §20
- "Revised: one dataflow model" says **free-running threads are a library**. The later "Paced and free threads" makes free threads **core**, with one kernel primitive (wait on any of several channels). The later one stands; the earlier sentence should go.
- §19 says hot swap "goes through `defer:`". Later decisions made whole-build hot swap a context switch at the loop boundary, triggered by a message, with the old branch released whole. Both are right at different scales: `defer:` swaps one word inside a thread; the context switch swaps a whole build. §19 should say so.
- §20 items 1–4 describe the superseded free-running Kahn level. Rewrite §20 as the final design, keeping the history short.

### 1.4 The decision log
- Sane floats are recorded twice on 2026-12-21; merge them.
- The 2026-11-22 sane-float entry says IEEE conversion is "part of the trusted set" and that 32-bit operations are verified exhaustively. Under today's decision, float arithmetic is a **checked library**, not trusted (§2.8).

### 1.5 Stale text in the HAL spec (hal-underlayer-spec.md)
- "Changes since draft 0" and §6 (idioms) still use `B … E` scopes, removed on 2026-12-20.
- §3 says "Stack depth: (PS0 − PSP) / 4", and §5 `Sx` refers to `Sd`, both retired.
- §3's fixed regions (SYSVARS at `$100`, data space `$1000–$80000`, the log at `$80000–$C0000`) predate arenas and modules (§2.3).
- §9's open questions: endianness (decided: little-endian), errors (decided: halt with a code), interrupts (designed today, study §20). Only limits and long jumps remain open.

---

## 2. Conflicts and stale decisions

### 2.1 What a word's hash covers: code or summary
- **Earlier (merkle.md §2):** a word's content hash is SHA-256 of its HAL record, with each callee replaced by the **callee's content hash**. So changing any callee's body changes every caller's hash.
- **Now (study §18, rule 2; §22–23):** callers depend on a callee's **summary**. A new body with the same summary needs no caller re-checked; ports substitute faster implementations when summaries match; families share instantiations by hash.
- **The conflict:** with callee *content* hashes inside callers, swapping a library implementation changes every caller's identity, so rule 2's exchange can't work.
- **Proposed resolution: two hashes per word.**
  - **Interface hash:** the hash of the derived summary (formula, footprint, ranges, termination class, tags). Callers include their callees' *interface* hashes. This is what certificates are keyed on, and what rule 2 compares.
  - **Code hash:** the hash of the word's own HAL record (with callees by interface hash). This ties a word to what actually runs, and to the per-port native-code record.
  - merkle.md's planned "early cutoff" (re-check callers only when a callee's *results* change) **is** rule 2. The two plans are one.
- **Decide** (D2).

### 2.2 The emission log: permanent record or pipeline ring
- **Earlier:** one global, append-only log at a fixed region, read by `see`, the checkers and the hashes.
- **Now:** the checkers become stages of a ring over the log (study §20, "One arena primitive", item 7), and every word lives in a module with its own arenas.
- **The tension:** a ring that wraps releases old records, but `see`, hashing and re-checking on load need them.
- **Proposed resolution:** each module's log is its own stack arena, frozen with the module, and released when the module is unloaded. The checker pipeline is a chain of counters over that arena that **never wraps** (a ring whose size covers the module). That is the same primitive with wrapping unused, so `see` and hashing keep their records.
- **Decide** (D3).

### 2.3 Hand-placed memory addresses
- **Earlier:** fixed regions in the HAL spec (§3), and hand-placed addresses in the code: about 116 lines of forthright.fs use addresses of the form `$7…` (tables at `$7c000`, `$7105c`…); walker.fs places its tables at `$20000`–`$57500`; law1.hal and tr.hal use fixed cells too.
- **Now:** arenas are the one way to allocate (study §14, "arenas first", agreed 2026-12-20), modules own their regions, and the one arena primitive covers stacks, logs and dictionaries.
- **Resolution (no decision needed, it follows):** every fixed region becomes an arena: data space (`dp`) is the module's data arena, the log a log arena, the walker's tables a scratch arena and a formula arena. The HAL spec's region table becomes a description of the kernel module's arenas.
- **Cost:** a broad but mechanical rewrite of ForthRight, HALforth and the walker. Best done together with modules (§5).

### 2.4 Cooperative threads and the pause-step law
- **Earlier (stack-arenas-study §8, §9, §9a, decided 2026-12-12):** threads switched by `pause`; user threads either accept a preempting timer or **prove they reach `pause` within N steps**, a Max-stack-depth-shaped law.
- **Now:** preemptive scheduling is safe anywhere, because ownership forbids shared writable memory and the dataflow model makes results independent of timing (study §20).
- **Proposed:** retire the pause-step law and cooperative `pause` from the core. A port with no timer can still switch at blocking channel operations, which every thread reaches each iteration. Timing bounds go to the planned timing law.
- **Decide** (D4).

### 2.5 The interference law
- **Earlier (laws-study §4a, 2026-12-02):** memory shared with interrupt handlers or devices is declared, and every read of it is fresh.
- **Now:** no writable memory is shared between contexts at all; devices are streams (study §16); interrupts reach threads only through channels whose cells each have one writer.
- **Resolution:** the interference law is replaced by ownership, device streams and the channel rules. Nothing separate is needed. The law roadmap's "interrupt safety" and "capabilities" items are covered the same way.

### 2.6 Execution tokens: typed `X`, dispatch sets, tables and families
- **Earlier:** law-roadmap's typed execution tokens (lifting the refusal of `X`); positioning.md §3's declared dispatch sets.
- **Now:** tables (`table:`), `values:`, `defer:` contracts (study §18), and families and variants built on tables (§23).
- **Resolution:** dispatch sets are tables; "typed execution tokens" becomes `defer:` contracts plus tables. `X` stays refused in checked code, except inside the code that `table:` and `defer:` generate, which the checker recognises.
- **Decide** whether table and `defer:` calls use the existing `X` with a recognised pattern, or a dedicated operation (D5). A recognised pattern adds no HAL operation; a dedicated one makes the checker's job a plain lookup.

### 2.7 Positioning
- positioning.md's "accepted costs" are largely superseded: untyped cells (now tags), no floating point (sane floats), parallelism only through cooperative threads (now dataflow and free threads), dispatch sets (tables).
- Its "no new HAL operation enters the portable language" for optimizer libraries still holds; today's port-specific libraries with extra HAL operations are per-port and never portable, which is consistent if stated.
- **Resolution:** rewrite positioning.md, adding the Rust comparison from today (what Forthright proves that Rust doesn't; generics and traits versus tags and families).

### 2.8 Sane floats: trusted or checked
- **Earlier (2026-11-22):** conversion to and from IEEE in the trusted set; 32-bit operations verified exhaustively.
- **Now:** the arithmetic is a checked portable library; port libraries substitute under rule 2.
- **Resolution:** exhaustive testing becomes *how the library's summaries are established* for one-input operations and conversions (2³² cases each). Two-input operations (2⁶⁴ cases) need proofs, so their summaries are trusted statements until the proof kernel exists, like the wide library's. Nothing float-related is in the trusted core.

### 2.9 Named ranges and tags
- **Earlier:** `RANGE u32 ([ 0..$ffffffff ])` names a **set of values**; `x:u32` means "x is in that set".
- **Now:** tags are **names of meaning**, checked by equality: `meters` and `feet` may both be u32 underneath, and must not mix.
- **The clash:** `x:u32` and `x:meters` share one syntax. Today u32 is a range; under tags it's naturally a tag too.
- **Proposed:** a tag declares its representation range: `TAG meters ([ u32 ])`. A slot's item `x:meters` then carries both, the tag (checked by equality) and its range (checked by Value ranges). A bare `RANGE` stays a set with no tag, for rules such as `0..31`. One namespace, resolved by the declaration table.
- **Decide** (D6).

### 2.10 Wide values and existing operations
- **The decision:** wide values have the **low cell on top** (study §22).
- **Existing operations put the high cell on top:** `Nm` gives `lo hi`; `Nc` gives `sum carry`; `N/` gives `rem quot`; arith.fs's `um/mod` follows Forth.
- **Options:** (a) redefine `Nm`'s result order (a new opcode, since opcodes are append-only, and the retired one never reused); or (b) keep the HAL operation as is and have Forthright's `UM*` reorder with a swap, which costs one instruction per use.
- **Decide** (D7). (a) is consistent all the way down; (b) changes nothing below Forthright.

### 2.11 Exact arithmetic and existing code
- **The decision:** `+ - *` mean exact results, proved not to wrap; `+% -% *%` wrap on purpose (study §24).
- **Existing code that wraps on purpose:** the walker's interning hash `h3` multiplies by large constants (walker.fs line 100); future SHA-256 and CRC code will too. These must become `*%` and `+%`.
- **Existing code that relies on wrap silently:** none found by inspection, but every Forthright file must be re-checked under exact semantics. The walker's arcs already know whether a result can wrap, so the check itself is small.
- **No decision needed;** it's a migration step (§5).

### 2.12 Which operations belong in the HAL: one stated criterion
- **2026-12-19:** `Nd` (64÷32 divide) and `Lz` (count leading zeros) were retired because small CPUs have no instruction for them, so each port would need a routine and a proof.
- **But `N*` and `Nm` were kept,** and RV32I and RV32E cores (such as the CH32V003) have no multiply instruction either.
- **Proposed criterion:** an operation is in the HAL if it is a single instruction on the main targets (RV32IM, ARM Cortex-M3 and up), **or** if emulating it in Forthright would be several times slower in code the language depends on (sane-float multiply needs `Nm`). Ports without the instruction supply a routine and a proof. By that rule, `N*`, `Nm`, `Nc`, `N/` and `Cs` stay, and `Nd` and `Lz` stay retired.
- **Decide** (D8).

### 2.13 The dictionary
- **Earlier:** HALforth keeps one global dictionary: a creation-order list with a crit-bit tree (halforth.md); ForthRight shares it.
- **Now:** every word is in a module; each module has its own tree, root cell and import map, frozen with it; freezing `main` ends a module (study §19–20).
- **Resolution:** HALforth's single tree is the kernel module's. ForthRight gains modules: per-module trees, import maps and `import` (never built so far). It follows from §19; the work is in §5.

### 2.14 The translator operations in the HAL
- **2026-12-19, decided but not carried out:** compiling leaves the instruction set: the `T` operations, `'`, `X`, `D … ;` and `[ ]` become stage-1 kernel words, and writing code space becomes a kernel privilege under Memory safety.
- **Now:** modules own their code arenas; writing code is the kernel's job, done for a module while it compiles.
- **Resolution:** the earlier plan stands and fits better now: the `T` operations are the kernel module's words; checked code may not call them. It should be done when modules are built.

### 2.15 The walker's interning: generation stamps
- **Now (walker.fs):** each hash slot holds a 20-bit generation and a 12-bit node index; a slot of another generation, or an index at or above the node arena's top, reads as empty.
- **Today's rule (study §20, item 4):** the index check alone is enough for newest-first forgetting, because a survivor's probe path holds only older entries.
- **Simplification:** drop the generation. Slots hold a plain node index, the 4,096-node limit that the 12-bit index imposes goes away, and `new-word` no longer bumps a generation. Worth confirming with the walker's cross-checks, since the walker also releases nodes between words, which is newest-first.

### 2.16 Arenas as built and the arena primitive
- **Built (stack-arenas-study §11):** an arena is a buffer, a descriptor cell D, and a memory rule on D; `Sx` exchanges PSP with D.
- **Decided today:** an arena is memory plus a chain of counters, each private or published.
- **They agree:** D *is* the stack arena's private counter (it holds the arena's stack pointer while the arena is inactive, and `Sx` moves it into PSP). Rings add published counters, which are ordinary cells with one writer that only grow. **No change to `Sx` is needed.** What's new is the rule for published counters, in Memory safety.
- **One wrinkle:** data space (`dp`) grows upward, stacks grow downward. With private counters, the direction doesn't matter; the docs should just say which way each arena grows.

### 2.17 Law numbers in the documents
- Most documents referred to the laws as Law 1 to Law 8 (about 330 occurrences). You prefer the names.
- **Done 2026-12-21:** the docs now use names; the law roadmap keeps its numbers, with a table mapping them to names.

### 2.18 Small points
- **The emission log after spellings freeze:** the plan to record spellings instead of opcodes (the decision log's "once the HAL is final" entry) can go ahead once the HAL operation set is settled (D8). Today's design added no new HAL operation (§1.1), so the set may be close to final.
- **Forthright's "compiler checks nothing":** ForthRight refuses some definitions itself (`?rstack`). That's a convenience, since a checker would refuse them too; worth stating as the rule ("the compiler may refuse early, never accept on its own").
- **Code space is "write-once, never patched":** with unloading, a code arena's counter moves back and the space is reused. Each load's code is still write-once within its lifetime; ports need an instruction-cache flush (`fence.i`) after reuse, as after hot swap. The spec should say so.

---

## 3. What can now be removed or folded together

| What | Why it can go | When |
|---|---|---|
| law1.hal, law2.fs, law3.fs, parts.fs | fold into the one-run checker (study §9), once it matches them | after D1 and the one-run steps |
| The pause-step law, cooperative `pause` | preemption is safe under ownership (§2.4) | with D4 |
| The interference law | replaced by ownership, device streams and channels (§2.5) | now |
| Dispatch sets, typed-`X` plans | replaced by tables and `defer:` (§2.6) | now |
| Generation stamps in the walker | the counter check is enough (§2.15) | next walker change |
| Hand-placed addresses | arenas (§2.3) | with modules |
| One-time Python converters: hal_convert, hal_dollar_convert, hal_prefix_convert, hal_literal_convert, decl_convert, decl_typed_convert, region_convert | their migrations are done; keeping them adds files without adding checking | now (they stay in git history) |
| hal_model_v0.py, law1_v0_text.hal | kept for reference only; nothing uses them, and law1_v0_text.hal is in the old alphabet | now |
| Python prototypes stack_check.py, depth_check.py, term_check.py, range_check.py | already untrusted oracles; they retire when the one-run checker matches them | with the one-run checker |

---

## 4. Open decisions, collected

| | Decision | Where |
|---|---|---|
| **D1** | Adopt the one-run checker (study §1–10) as the checker architecture. **Decided 2026-12-21: option (c),** one run for every law; law1.hal, law2.fs, law3.fs and parts.fs stay only as test oracles until the run matches them, then retire | §1.2 |
| **D2** | Two hashes per word: interface (summary) and code. **Decided 2026-12-21:** yes; callers reference callees' interface hashes; certificates keyed by code hash; image hash kept separately; pinning pins the interface hash by default, with an explicit form for exact code; summaries have a canonical form | §2.1 |
| **D3** | How the log is stored. **Decided 2026-12-21: option (c), chosen per build:** keep (each module's log is a frozen arena, the stages' counters never wrap; `see` and re-check on load work) or stream (a ring released once the last stage passes, so memory stays bounded and the whole system can compile and check itself on a small microcontroller). Keep is the default; the build declares which, and its summary records it | §2.2 |
| **D4** | Retire the pause-step law and cooperative `pause`. **Decided 2026-12-21:** the pause-step law is retired. `pause` stays as a scheduling hint: semantically a no-op, "a good place to switch", with no law attached; useful on ports without a timer and when running as a process under a conventional operating system | §2.4 |
| **D5** | Table and `defer:` calls. **Decided 2026-12-21: option (a),** no new operation: `X` is accepted when its operand's node is a load from a declared table region or a `defer:` cell, refused otherwise. Waits on regions in the one run (study §10 step 3) | §2.6 |
| **D6** | Tags and named ranges. **Decided 2026-12-21:** `TAG` and `RANGE` are separate declaration words in one namespace; items are one token, `name:tag:range`; an untagged parameter accepts any tag (opt-in rigour); built-in tags `u32 s32 addr flag char sf32`, with signedness for exact arithmetic coming from the tag (untagged reads as unsigned) | §2.9 |
| **D7** | `Nm` and `Nc` order. **Decided 2026-12-21: option (a):** new opcodes with the low cell on top; opcodes 11 and 12 retired, never reused. `N/` is unchanged (two separate results, not a wide value). To be built with the other seed and HAL changes (D8, D9) | §2.10 |
| **D8** | The criterion for HAL operations. **Decided 2026-12-21:** an operation belongs if it is a capability nothing else expresses, has a semantic role in checking (`C?` as select), is needed for speed where the language depends on it, or is very frequent and cheap natively; it leaves when rarely used and cheaply composed. No removals from the current set. `Lz` stays retired: sane floats' fixed fields need no leading-zero count to decode. **Library operations (decided the same day):** a library operation is a word with a required portable HAL body and optional per-port native bodies; no new opcodes or characters. Native bodies must be proved equivalent to the portable body; unproven ones are listed as trusted code in the build's summary and can be refused | §2.12 |
| **D9** | Code forms. **Decided 2026-12-21:** subroutine threading (each HAL operation a call to its routine) is the default; inline emission is chosen explicitly per word for performance-critical code; token threading (the HAL text itself, run by a dispatch loop through the character table) is added to the seed. **Built 2026-12-22:** subroutine threading and `^` for inline; token threading still to design | raised while deciding D3 |

**Still open from the study (§25):**
- the bottom of the trust chain: what checks the walker's own build before the walker exists (law1.hal as the root, or a small check in HALforth);
- the operation table's form (HAL data, a Forthright table, or both from one file);
- fetches inside a stack's region through a computed address;
- how much of a callee's writes a summary records, at first;
- where per-port scratch registers enter the proofs.

**Running as an operating-system process (raised 2026-12-21, to explore after D5–D8):** the port block becomes the system-call layer, devices are file descriptors with an event loop as the latch, and token threading needs no executable memory, so it works even where writable code is forbidden (still far smaller and faster than Python). Leaning: Forthright threads spread over a few OS threads (option c). Only instances that compile at run time (adding to the dictionary, loading modules, hot swap) need writable code; a prebuilt static binary carries its code in the executable's own code segment and runs anywhere, in any code form.

**Still open from today:** a timing law (planned), clock division across islands (decided as two forms), the quire, 64-bit sane floats, and the module-hash detail for cell width.

---

## 5. Suggested order

1. **Record-keeping, no decisions:** §1's corrections, the HAL spec's stale text, the decision log's duplicates, §20's rewrite, removing the one-time converters, the law-name pass. **Done 2026-12-21.**
2. **Decide D1–D8.** D1 and D2 shape everything after them.
3. **Build the arena primitive:** published counters with the "only grows" rule in Memory safety, rings, the kernel's arenas replacing the fixed regions.
4. **Modules:** per-module arenas, dictionaries and logs, `import`, the `T` operations as kernel words (§2.13, §2.14), and the hand-placed addresses gone (§2.3).
5. **The one-run checker** steps (study §10), with exact arithmetic (§2.11) and tags (§2.9) as part of Value ranges, and the interface hash (§2.1).
6. **Concurrency:** contexts, channels, the scheduler, latches and the port-block entries.

Steps 3–4 are the foundation the rest stands on, and the place where the design first meets real code.
