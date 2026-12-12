# Study: stack arenas instead of a heap (2026-12-12)

**Question.** How much do we gain by taking Goose's memory model, adapted to Forthright? In Goose, every growable value lives alone on top of its own bump-pointer stack. Our version would have three changes:

- **Explicit:** each arena is declared and placed by hand. Goose's compiler works out how many stacks there are; ours wouldn't.
- **Static:** each arena holds one variable-length item.
- **The item is a real stack:** a word switches the data-stack pointer to the arena and works on the item with ordinary stack operations.

Planning only; nothing is decided or built.

## 1. Where we start

Forthright has **no heap today.** The base has no allocator (forth-design.md §defining words). `VARIABLE` and `BUFFER:` take fixed-size memory at compile time, and dynamic allocation was listed as a later library. So the real comparison is three-way:

| | Static buffers (now) | Stack arenas (proposed) | Heap library (deferred plan) |
|---|---|---|---|
| Variable-length data | no: size fixed at compile time | yes, up to a fixed capacity per arena | yes |
| Runtime bookkeeping | none | one cell per arena (its top) | free lists, headers, splitting, merging |
| What Law 5 must show | address inside a named region | address inside a named region, the arena's capacity | address inside a block that is **still allocated**, sized at run time |
| Footprints | sets of region names | sets of region names | sets of blocks reached through pointers |
| Freeing | never | one store: put the old top back | `free`, with the risk of use-after-free and double free |
| Allocator code to verify | none | none | the allocator and its invariants |

Goose describes its own model the same way (github.com/aardappel/goose wiki): Each data stack is "a large address-space reservation with a bump pointer." "At most one resizable value is live per stack and it is always on top." "Growth never moves anything and never checks a capacity." "The free: one store to the stack top."

## 2. The gain: the heap's proof problem never appears

A heap's hard part is not the allocator's code, but what every *use* of heap memory has to prove: that the block is still allocated, that the address is inside it, and that two pointers do or don't reach the same block. That is separation logic, with per-pointer provenance tracked through Law 4 and footprints that change at run time. It's the largest piece of most verified-systems projects, and it would be the largest piece of ours.

Arenas avoid all of it:

- **Regions stay static.** An arena is a named region `[base, base+cap)`, fixed when the program is built, like a `BUFFER:`. Law 5 stays a static-region law, and footprints remain sets of names that combine up the call graph as they do now.
- **No aliasing between items.** Two arenas never overlap, so a store into one can't change another. The "frame" comes for free from the names.
- **No use-after-free or double free,** because there's no `free`. The memory always belongs to the arena; only the top moves.
- **Most of the reasoning already exists.** An arena is a stack, and Laws 1 and 2 already reason about stacks: effects, balance, peak depth. The proof for an arena reuses that machinery instead of adding a memory logic.
- **It suits the user laws.** "Inventory holds the key" is a fact about one named region. A user law that guards an arena reads one region, not a reachable heap structure.

**Rough size of the gain:** the heap path needs a verified allocator plus a dynamic Law 5 (provenance, liveness, dynamic footprints). The arena path needs one HAL operation, a Law 1 rule like `{ }`, and a Law 2 extension (§4). The second is a small fraction of the first.

## 3. How the switch could work

**One HAL operation: exchange the data-stack pointer with a memory cell.** Each arena has a descriptor cell holding its current top. Exchanging switches into the arena: the stack pointer now walks the arena, and the cell holds the main stack's pointer. A second exchange switches back and stores the arena's new top in the cell. In and out are the same operation, as balanced as `{` and `}`. The per-port proof is two loads and two stores.

- **W, the cached top of stack,** has to be spilled before the exchange and reloaded after. That's part of the operation's emitter and its proof, not something the user sees.
- **Getting values across: through the return stack.** While switched, the main stack's items are out of reach, but the return stack isn't switched. So `x { [switch] }` carries x into the arena, and `{ [switch back] }` carries a result out. No extra transfer operations are needed.
- **Law 1 rule:** a switch-in and switch-out must pair up within one word, on every path, like `{ }`. Between them, the stack effect is counted against the arena, and the main stack is untouched. The checker tracks one extra fact: which stack is current.

**A cheaper option without switching:** the A register already stores and steps (`A!`), so pushing onto an arena is "load A from the descriptor, `A!`, store A back". It needs no new operation, but only gives store-and-step. Switching gives the whole Forth instruction set on the item (`+`, `swap`, loops, calls). That plays to the strengths of Forth, which is the point of the design.

## 4. The costs, and the decisions they need

**a. Growth across loop passes is new for Law 2.** Today, Law 1 makes every loop pass start at the same stack height, so Law 2 only adds peaks. Filling an arena *means* rising on each pass. Showing it can't overflow needs (rise per pass) × (number of passes) ≤ capacity. The pass count comes from the Law 3 measure (`dec N`) and its Law 4 range. Options:
  1. **Proven:** extend Law 2 with per-arena peaks and loop counts. That's real work, but it uses only facts we already have.
  2. **Checked at run time:** a push to a full arena takes a declared failure path (a flag, or an exit) instead of overflowing. Little to prove, but every push site needs a failure branch.
  3. **Both:** proven where Law 2 can, and checked at run time where it can't (input-dependent sizes, such as reading a file).

**b. Reading above the top.** An address in `[top, base+cap)` is inside the arena, so memory-safe, but it holds stale data. Goose accepts the same thing in its reusable pools and calls this a logic bug, not memory corruption. Options:
  1. **Safety only:** Law 5 checks against the capacity, a static bound.
  2. **Also live data:** Law 4 checks an index against the current depth. That is a relation between two run-time values, harder than anything Law 4 does now.

  Option 1 is the minimal base; option 2 can come when a user law needs it.

**c. Interrupts.** If an interrupt arrives while the stack pointer is switched, a handler that uses the data stack pushes onto the arena. That's harmless only if there's headroom above the top. The interference law should require handlers to switch to their own stack on entry, which is one exchange. Then arenas don't need headroom for handlers.

**d. Capacity is real memory.** Goose reserves 2 GB of virtual address space per stack and commits pages as they're used. On bare metal there's no virtual memory, so every arena's capacity is carved out of RAM up front, even when it's empty. The memory used is the sum of the capacities, not of the actual sizes. That's the price of static regions, and the same price `BUFFER:` already pays.

**e. What arenas can't do well.** Removing an item from the middle means shifting the ones above it, or swapping in the top item (order lost). A tree or graph lives in one arena as nodes linked by index (Goose's relative references, measured from a named pool's base), and only the most recent nodes can be removed. Freeing nodes in any order needs a free list inside the arena. That is a heap again, with the stale-alias logic bug. For the game-state examples (entities, inventories, rooms), fixed tables plus arenas fit well. A general heap could still be built later as untrusted user code inside an arena: memory-safe through Law 5, with its logic verified only by user laws.

**f. Temporary use.** A word can use an arena as scratch space: save the top on entry, put it back on every exit. That's mark and release, Goose's scope-based freeing, but explicit. Law 1 can check that the top is restored, the same way it checks rstack balance.

## 5. Recommendation

Adopt stack arenas as **the** dynamic-memory mechanism of the checked base, and drop the heap library from the plan. The gain is large: Law 5 stays a static-region law, and footprints stay name sets. The cost is mostly one Law 2 extension that the user laws need anyway (bounded growth). It fits the base's principles: no hidden machinery, everything declared by hand, and one small HAL operation.

**Order:** it belongs in front of Law 5, because it decides what Law 5 has to handle. Certificates (step 4) don't depend on it.

## 6. Decisions for the user

1. Adopt arenas in place of a heap library?
2. Switching the stack pointer (the whole instruction set on the item), or A-register pushes only?
3. Overflow: proven, run-time checked, or both (§4a)?
4. Reads above the top: memory safety only for now (§4b, option 1)?
5. Interrupt handlers switch to their own stack on entry (§4c)?
