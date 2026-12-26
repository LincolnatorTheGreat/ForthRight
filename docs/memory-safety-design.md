# Memory safety: design (2026-12-24)

Status: approved 2026-12-24. M1 built 2026-12-24, M2 to M4 built 2026-12-25 (see §7). It gathers what the record already decides about Memory safety (each item names its source) and adds a build order. Nothing here is built yet, except where it says so.

## 1. The law

**Every load and store lands inside one region the word is allowed to use** (law-roadmap.md, Law 5; allow-list by default, 2026-12-24).
- "Inside" means every byte the access could touch, given the address's range: `[lo, hi + size − 1]` lies within the region.
- "One region" means the whole range lies in a single region. An access that might fall in either of two regions is refused, even if both are allowed (decided 2026-12-24). The programmer adds a guard or narrows the index. So the footprint is always exact.
- Code space is never written. Stores never hit the stacks, which are reached only through stack operations and `Sx` (law-roadmap.md).
- Everything else is refused. There is no "might touch" obligation any more: today's Law 5 obligations (rn-obl, "a store that might reach a rule") become refusals or proofs of placement.

## 2. Regions

A region is a named range of memory with one owning module (2026-12-20, study §19: every region has exactly one owner).

| Region | Made by | Its cells |
|---|---|---|
| A variable | `VARIABLE` | one cell in its module's data area (2026-12-22) |
| A buffer | `BUFFER:` | n bytes in its module's data area |
| A thread-local variable | `TVARIABLE` | one cell per thread: the context base plus an offset (2026-12-22) |
| A stack arena | `ARENA:` | the arena's cells, plus its descriptor cell (2026-12-19) |
| A ring | `RING:` | elements, a descriptor of constants, and counters (2026-12-21) |
| A table | `table:`, `values:` | read-only, never written (§18) |
| A memory rule | `@first..last:rule` | as declared; inside one of the regions above |

**Each module's data area is fixed** (decided 2026-12-24): its variables and buffers are at fixed offsets from its base, laid out while it is compiled, and frozen with it (§19.3). Since a module has one copy per load (decided 2026-12-24), every variable's address is a constant after loading, and the checker sees it as one. Per-thread state uses `TVARIABLE`; per-object state goes in records in an arena, addressed by index, as a library.

**A stack arena only when the code writes `ARENA:`**: what is written is what is compiled. A module doesn't get one automatically.

**Buffer sizes become visible to the checker** (open since `BUFFER:` was built, 2026-11-22). Every defining word above emits a region declaration into the log: start, end, kind, owning module. The checker gathers them as it gathers memory rules today (`rn-regions`).

## 3. What a word may use

- **Write:** only its own module's regions (§19.1, enforced by the footprint).
- **Read:** its own module's regions, and regions exported by modules it imports. An unexported region can't be named elsewhere (2026-12-22), so it can't be read there either.
- **Tables:** read only, by a proven index (§18).
- **Calls:** a callee in another module writes that module's regions, which it owns, so the caller's check doesn't repeat it. The caller's footprint includes the callee's, so a law on a region can see every word that touches it.

## 4. Footprints

- **Inferred:** each word's summary gets its read set and its write set, as region names (stack-arenas study; §16). A call adds the callee's sets.
- **Declared, optional:** `writes R …` in a declaration (§18). The inferred write set must lie within it (decided 2026-12-24).
- **The frame rule comes free:** a store at base + offset of one region changes only that region (§16.2). A word whose write set misses a region keeps every rule on it with nothing to prove.
- **Purity:** an empty footprint is the `pure` tag's meaning (2026-12-19, approved 2026-12-22); the certificate says so.

## 5. Arenas

- **Fixed-offset access from the fixed end** (2026-12-12; the user's proposal, 2026-12-24). Item k from the arena's fixed end is at a constant address. It is in bounds if k is below the capacity, and holds a live item if the path knows the pointer has gone past it. The run already keeps the pointer's value per path (built 2026-12-24), so a guard such as `ptr hi 8 - u<` makes the read of item 1 provably fresh.
- **P-relative indexes** (2026-12-19, memory model item 3): an address made from the arena's current pointer plus something non-negative carries P's identity. It must still match the pointer at the access, and is dropped when the arena is pushed or popped, here or by a callee.
- **The descriptor cell** (2026-12-19, item 2): while its arena is inactive it may be read, and stored to with a value meeting its pointer rule, so release and mark-and-release are one store. While its arena is in, any access is refused. Today's error 32 refuses every store; it will be relaxed to this, in range_check and the run together.
- **Capacity bounds and index-typed cells first** (decided 2026-12-24): "the cells of `nodes` hold indexes into `nodes`" (§16) is checked at every store and assumed at every load. "An index stays below a stored count" and "a tag decides the layout" are user laws for Functional correctness.

## 6. What waits

- **Rings' rules:** a published counter only grows; only stage j passes counter j; each stage touches only its own elements (2026-12-21, 2026-12-22).
- **The interference law:** shared regions, interrupt handlers as roots (2026-12-02).
- **Device regions:** loads and stores as streams (§16; held 2026-12-19).
- **Code space as a kernel privilege:** the `T` operations leave the instruction set (2026-12-19).
- **Obligations as structured RPN terms** (2026-12-19), for what Memory safety hands to Functional correctness.

## 7. Build order

Each step is built in the Python oracle (range_check.py, with Memory safety as its own part) and in the one run together, and cross-checked as now.

1. **M1, regions in the log:** `VARIABLE`, `BUFFER:`, `ARENA:`, `RING:`, `table:` and `values:` emit region declarations with their owner; the checker gathers them. *Built 2026-12-24:* `@$first..$last:kind` (var buffer arena ring memory, and `a n memory` for hand-placed memory); the owner is the module the log has it in, and a region belongs to the definition before it, exported with it. `IMPORT` and `REEXPORT` write `import N` and `reexport N`, modules numbered by their marks from 1, 0 outside every module. mem.fs gathers the tables in the run's program-wide stage, mem_check.py is its oracle (codes 33–37 for a full table or marks that don't nest). `table:`, `values:` and `TVARIABLE` get regions when they are built.
2. **M2, placement:** every load and store must land in one allowed region; read and write permissions by module. *Built 2026-12-25:* `@ ! c! w! c@ w@` and the operations through A, in range_check (when given mem_check's layout) and the run together; codes 38–41 in stage 8, 42 for a memory rule not inside one region, 43 for an unload with nothing to unload. A nested module reads the regions of the modules around it and what they import; it writes only its own. A store that might touch a ruled or descriptor cell and break it is refused (18, 32). range_check without a layout, as the trusted code's Laws 1–4 tests use it, still leaves those as obligations until M5.
3. **M3, footprints:** read and write sets in summaries and certificates; `writes R` checked; calls compose. *Built 2026-12-25:* the read and write sets, a bit per region of mem.fs's table, plus a bit for anything else a pure word may not do (I/O, the translator, X, Sx), in the run's summaries and range_check's results; loads, stores, `Sx` (the regions holding its descriptor and those its pointer's range touches) and calls add to them, on paths with Value ranges on. ForthRight writes `writes name` as `writes $a`, the address the constant gives (const, marks constants with flag 64); 44 a write outside the named regions, 45 `pure` with a non-empty footprint, 46 an address in no region. range_check's per-word results name the footprint's regions by their owning words; certificates (merkle.py) get them with M5, when the trusted code is checked with a layout.
4. **M4, arenas:** fixed-offset fresh reads, descriptor stores while inactive, P-relative indexes. *Built 2026-12-25:* an arena's cells are the addresses its pointer's rule allows below its empty end. While it is switched in, any access to them by address is refused (48); while out, a load needs a live item (49), known from the ranges (the pointer's highest value at most the address) or because the address is `P + c`, c ≥ 0, for the very value the path holds as the pointer; stores, to free cells too, are allowed. A descriptor store is `lit D !` while the arena is out, meeting its rule; it counts as entering the arena in Stack effects, so re-entry (11), callers forgetting and parts handing back all apply; switched in, or any other store that might reach D, is 32. Index-typed cells, `@first..last:index R` (ForthRight: `index name` among a VARIABLE's or BUFFER:'s rules): each cell holds 0..count−1, count the cells of the region holding R; R in no region is 50. Memory safety's tables are now gathered first in the program-wide stage, since index rules need them.
5. **M5, the trusted code passes:** ForthRight and the checker's own words (938 stores are Law 5 obligations today) are made to place every access, by guards or masks where the ranges don't already do it. *Decided 2026-12-25:* the innermost region holding an access decides (regions overlapping without nesting give 39); address-in-region rules `in R`; setter words in the owning module for cross-module writes; harness tables declared with `a n memory`, left in place. *(a) built 2026-12-25:* the innermost region, in both checkers. *(b) built 2026-12-25:* address-in-region rules, `name:in R/S` on stack items and `@first..last:in R/S` on memory (ForthRight: `q:in name/S` in a colon definition's declaration, `in name/S` among a VARIABLE's or BUFFER:'s rules, the name replaced by the address its constant gives). The reader writes the rule unresolved, `a S -2`; once the regions are gathered, the program-wide stage rewrites it in the table to the innermost region holding R's cell, among those of definitions up to the rule's own (all of them, program-wide), live or not: start .. end−S, cell-aligned. S not a positive multiple of 4 is declaration error 30; no such region, or one smaller than S, is 51. Without a layout (the trusted code's Laws 1–4 tests) the rule is read as any value. `in` is now also a name a RANGE may not take (29).

Then the items in §6.
