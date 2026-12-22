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
| What Memory safety must show | address inside a named region | address inside a named region, the arena's capacity | address inside a block that is **still allocated**, sized at run time |
| Footprints | sets of region names | sets of region names | sets of blocks reached through pointers |
| Freeing | never | one store: put the old top back | `free`, with the risk of use-after-free and double free |
| Allocator code to verify | none | none | the allocator and its invariants |

Goose describes its own model the same way (github.com/aardappel/goose wiki): Each data stack is "a large address-space reservation with a bump pointer." "At most one resizable value is live per stack and it is always on top." "Growth never moves anything and never checks a capacity." "The free: one store to the stack top."

## 2. The gain: the heap's proof problem never appears

A heap's hard part is not the allocator's code, but what every *use* of heap memory has to prove: that the block is still allocated, that the address is inside it, and that two pointers do or don't reach the same block. That is separation logic, with per-pointer provenance tracked through Value ranges and footprints that change at run time. It's the largest piece of most verified-systems projects, and it would be the largest piece of ours.

Arenas avoid all of it:

- **Regions stay static.** An arena is a named region `[base, base+cap)`, fixed when the program is built, like a `BUFFER:`. Memory safety stays a static-region law, and footprints remain sets of names that combine up the call graph as they do now.
- **No aliasing between items.** Two arenas never overlap, so a store into one can't change another. The "frame" comes for free from the names.
- **No use-after-free or double free,** because there's no `free`. The memory always belongs to the arena; only the top moves.
- **Most of the reasoning already exists.** An arena is a stack, and Stack effects and Max stack depth already reason about stacks: effects, balance, peak depth. The proof for an arena reuses that machinery instead of adding a memory logic.
- **It suits the user laws.** "Inventory holds the key" is a fact about one named region. A user law that guards an arena reads one region, not a reachable heap structure.

**Rough size of the gain:** the heap path needs a verified allocator plus a dynamic Memory safety (provenance, liveness, dynamic footprints). The arena path needs one HAL operation, a Stack effects rule like `{ }`, and a Max stack depth extension (§4). The second is a small fraction of the first.

## 3. How the switch could work

**One HAL operation: exchange the data-stack pointer with a memory cell.** Each arena has a descriptor cell holding its current top. Exchanging switches into the arena: the stack pointer now walks the arena, and the cell holds the main stack's pointer. A second exchange switches back and stores the arena's new top in the cell. In and out are the same operation, as balanced as `{` and `}`. The per-port proof is two loads and two stores.

- **W, the cached top of stack,** has to be spilled before the exchange and reloaded after. That's part of the operation's emitter and its proof, not something the user sees.
- **Getting values across: through the return stack.** While switched, the main stack's items are out of reach, but the return stack isn't switched. So `x { [switch] }` carries x into the arena, and `{ [switch back] }` carries a result out. No extra transfer operations are needed.
- **Stack effects rule:** a switch-in and switch-out must pair up within one word, on every path, like `{ }`. Between them, the stack effect is counted against the arena, and the main stack is untouched. The checker tracks one extra fact: which stack is current.

**A cheaper option without switching:** the A register already stores and steps (`A!`), so pushing onto an arena is "load A from the descriptor, `A!`, store A back". It needs no new operation, but only gives store-and-step. Switching gives the whole Forth instruction set on the item (`+`, `swap`, loops, calls). That plays to the strengths of Forth, which is the point of the design.

## 4. The costs, and the decisions they need

**a. Growth across loop passes is new for Max stack depth.** Today, Stack effects makes every loop pass start at the same stack height, so Max stack depth only adds peaks. Filling an arena *means* rising on each pass. Showing it can't overflow needs (rise per pass) × (number of passes) ≤ capacity. The pass count comes from the Termination measure (`dec N`) and its Value ranges range. Options:
  1. **Proven:** extend Max stack depth with per-arena peaks and loop counts. That's real work, but it uses only facts we already have.
  2. **Checked at run time:** a push to a full arena takes a declared failure path (a flag, or an exit) instead of overflowing. Little to prove, but every push site needs a failure branch.
  3. **Both:** proven where Max stack depth can, and checked at run time where it can't (input-dependent sizes, such as reading a file).

**b. Reading above the top.** An address in `[top, base+cap)` is inside the arena, so memory-safe, but it holds stale data. Goose accepts the same thing in its reusable pools and calls this a logic bug, not memory corruption. Options:
  1. **Safety only:** Memory safety checks against the capacity, a static bound.
  2. **Also live data:** Value ranges checks an index against the current depth. That is a relation between two run-time values, harder than anything Value ranges does now.

  Option 1 is the minimal base; option 2 can come when a user law needs it.

**c. Interrupts.** If an interrupt arrives while the stack pointer is switched, a handler that uses the data stack pushes onto the arena. That's harmless only if there's headroom above the top. The interference law should require handlers to switch to their own stack on entry, which is one exchange. Then arenas don't need headroom for handlers.

**d. Capacity is real memory.** Goose reserves 2 GB of virtual address space per stack and commits pages as they're used. On bare metal there's no virtual memory, so every arena's capacity is carved out of RAM up front, even when it's empty. The memory used is the sum of the capacities, not of the actual sizes. That's the price of static regions, and the same price `BUFFER:` already pays.

**e. What arenas can't do well.** Removing an item from the middle means shifting the ones above it, or swapping in the top item (order lost). A tree or graph lives in one arena as nodes linked by index (Goose's relative references, measured from a named pool's base), and only the most recent nodes can be removed. Freeing nodes in any order needs a free list inside the arena. That is a heap again, with the stale-alias logic bug. For the game-state examples (entities, inventories, rooms), fixed tables plus arenas fit well. A general heap could still be built later as untrusted user code inside an arena: memory-safe through Memory safety, with its logic verified only by user laws.

**f. Temporary use.** A word can use an arena as scratch space: save the top on entry, put it back on every exit. That's mark and release, Goose's scope-based freeing, but explicit. Stack effects can check that the top is restored, the same way it checks rstack balance.

## 5. Recommendation

Adopt stack arenas as **the** dynamic-memory mechanism of the checked base, and drop the heap library from the plan. The gain is large: Memory safety stays a static-region law, and footprints stay name sets. The cost is mostly one Max stack depth extension that the user laws need anyway (bounded growth). It fits the base's principles: no hidden machinery, everything declared by hand, and one small HAL operation.

**Order:** it belongs in front of Memory safety, because it decides what Memory safety has to handle. Certificates (step 4) don't depend on it.

## 6. Decided (2026-12-12)

1. **Arenas replace the heap library.** They do what a heap is normally for without a heap's proof problem.
2. **Arenas are switched by moving the data-stack pointer.** A set of words does the switching, and data moves between arenas through the return stack. Moving n items that way keeps their order: popping n onto the return stack reverses them, and popping them off in the other arena reverses them back. The return stack's capacity bounds n, which Max stack depth already checks.
3. **Overflow is proven by Max stack depth.** There's no run-time check.
4. **Stale reads, in stages (decided after §7):**
   - depth ranges come with the arena work, and underflow and constant-offset reads come with them;
   - computed indexes wait for Memory safety footprints, and are refused until then unless the ranges alone prove them.
5. **Interrupt handlers switch to their own stack on entry.**
6. **Every arena declares its capacity.** There's no default size and no reliance on virtual memory; an arena is a plain block of RAM sized by its declaration.

## 7. How hard is blocking stale reads?

The barrier is one address per arena, its top. There are three ways to reach past it, and each costs something different.

**First, a fact needed anyway: each arena's depth is a tracked value.** Max stack depth counts rise relative to a word's entry. For an arena that persists between calls (an inventory), the depth at entry isn't zero. To prove `entry depth + rise <= capacity`, the checker must know a range for the entry depth. So every arena needs a declared depth range (an invariant, like the memory rules: `inventory depth 0..16`), and every word that touches the arena must keep it. Inside a word, Stack effects already gives the exact change at every point, because pushes and pops are counted. **Decision 3 already needs this**, and the stale-read checks ride on it.

| Way past the barrier | What must be shown | Difficulty |
|---|---|---|
| **Popping past the bottom** while switched in, which reads below the arena's base, possibly another arena's memory | depth at that point >= items taken | **Easy.** The tracked depth range against Stack effects's exact count. It's the same check as overflow, at the other end. |
| **Reading a fixed depth below the top** (a `PICK` with a constant k, or a constant offset from the base) | depth >= k+1 | **Easy.** Same interval check. |
| **Reading at a computed index** (`base + i*4 @`, an index from a loop or an input) | i < depth *at the moment of the read* | **Moderate.** This is a relation between two run-time values. Value ranges tracks a range for each value separately, so `i:0..3` with `depth:4..16` passes, but the everyday loop over 0 … depth-1 needs to know that i was made from depth. |

**What the computed case needs.** Value ranges already gives values identities (it tracks A's identity across calls for `a:keep`). The extension is to remember, for an index, "made from arena X's depth minus at least c", and drop that fact whenever X's depth may have fallen. Inside the word that's visible from Stack effects; across a call, the callee's **footprint** says whether it writes X's top. This is a narrow form of what the literature calls difference bounds, for one pair of values at a time, not general relational reasoning. It's a real but contained piece of Value ranges work, and it depends on Memory safety footprints.

**Why the heap version is so much harder.** On a heap, the barrier isn't one address; it's every block's edges plus whether the block is still allocated, and pointers to it can be anywhere. Here it's one cell per arena, and only words whose footprint includes that cell can move it.

**Suggested order:**
1. Track arena depth as a declared range, needed for overflow anyway.
2. Underflow and constant-offset reads, which come with step 1.
3. Computed indexes, after Memory safety footprints exist. Until then, a computed read is refused unless the ranges alone prove it.

## 8. Threads and async (noted, not planned)

> **Superseded (2026-12-21):** threads are now preemptive, made safe by ownership (abstract-machine-study §20). The pause-step law in §9a is retired; `pause` remains only as a scheduling hint (architecture-review.md D4).

Arenas make cooperative multitasking straightforward, as classic Forth multitaskers did:

- **A thread is a data arena plus a return arena,** together with its saved A register and W. A suspended thread is in the middle of a word, so its return addresses must be kept too.
- **The switch is a different operation.** Switching into a data arena must be undone in the same word; a thread switch isn't. A `pause` word swaps both stack pointers to the next thread. Each thread is checked as its own root (like interrupt handlers under the interference law). From a thread's own view, `pause` has the effect `( -- )`.
- **Waiting on a done flag:** the flag is a shared region under the interference law, read fresh every time. With one core and cooperative switching only at `pause`, nothing changes under a thread between its own steps. With real parallel cores, the interference law covers it.
- **Termination:** a waiting loop is `may-end`, and a worker thread's main loop is `forever`. Both classes exist already.

This is a strong direction for later. It needs the arenas, Memory safety and the interference law first.

## 9. Kernel and user separation without hardware (noted 2026-12-12)

Once checked code can only do what the laws allow, the checker can do the job a CPU's kernel mode and MMU usually do. It works even on chips that have neither. This is called language-based isolation; the Singularity research OS worked this way. A user program is admitted only if it is checked against a stricter profile. Four separate things are needed, and the first is the only trivial one:

| What hardware protection normally stops | Software rule | Cost |
|---|---|---|
| privileged instructions | **an operation whitelist:** user code may not use the operations reserved for the kernel (the stack-pointer exchange onto foreign arenas, I/O ports, interrupt control, the translator operations, `X`). A scan of the emitted operations. | **trivial** |
| touching kernel or other programs' memory | **Memory safety footprints:** a user word's footprint is limited to its own arenas and declared shared regions | needs Memory safety |
| jumping into the middle of the kernel | **call rules:** user code may call only words exported as the kernel interface. Words can only call words already defined (no computed jumps once `X` is refused), so the interface is exactly the set of words user code is allowed to see. | small: a visibility check on calls |
| hogging the CPU | **preemption:** a timer interrupt switches stacks to the scheduler, which is decision 5 again. The alternative is to prove a user thread reaches `pause` within N steps, a Termination-style bound that is much harder. | the timer handler, plus the interference law |

**What it does not cover:** devices that write memory on their own (DMA) bypass every software rule, so DMA has to stay kernel-only. Timing side channels (Constant time's territory) are a separate question. Code loaded later must be checked again on load (merkle.md already requires this); a certificate is never trusted alone.

**The trust moves rather than vanishing.** Without an MMU, the checker and the translator take its place, which is exactly the small, verified base this project exists to build.

### 9a. Two ways to run a user thread (decided 2026-12-12)

A user program chooses one:

1. **Preemptible:** it accepts the timer, which hands control back to the scheduler by switching stacks.
2. **Proven cooperative:** it proves it reaches `pause` within N steps. No timer is needed, and its scheduling is deterministic, which suits real-time control.

**Why the proof is within reach here.** It is the same shape as Max stack depth, with three numbers per word instead of one peak:

- **before:** steps from entry to its first `pause`, or to its exit if it has none;
- **between:** the most steps between two `pause`s inside it;
- **after:** steps from its last `pause` to its exit.

At a call, the caller's running count adds the callee's *before*. If the callee pauses, the count restarts from its *after*. These combine up the call graph like stack peaks do.

- **A loop that pauses on every pass** needs no pass count at all: the distance is one pass, however long the loop runs. So `forever` server loops are fine as long as each pass pauses.
- **A loop without a pause** needs a pass count, (steps per pass) × (passes), from the Termination measure and its Value ranges range. That is **the same product the arena-overflow proof needs** (rise per pass × passes), so the two share one piece of work.
- **A `may-end` or `forever` loop with no pause** has no bound, and is refused for this option.
- **Recursion** multiplies by its proven `rec N`.
- **Kernel words** carry their step counts in their certificates, like their stack effects.

**Limits:**
- A step is one HAL operation. Turning N steps into time needs each port's worst-case cycles per operation, a per-port table that goes with the emitter proofs.
- A proven bound can be correct but useless: a loop over a full 32-bit measure is bounded by about four billion passes. Such code should pause inside the loop.
- Interrupt handlers add their own time on top.

## 10. Further implications (review 2026-12-12; all adopted 2026-12-19)

**Must be designed in:**

1. **No re-entering an active arena.** While arena X is switched in, X's descriptor cell holds the *outer* stack pointer. Switching into X again, through a nested switch, a recursive word, or an interrupt handler using X, overwrites that saved pointer, and the way back is lost. Rule: a switch into X is refused while X is active. Within a word, the switching words track it; across calls, each word's arena effect (item 2) lists the arenas it switches into, and a call made while X is active may not include X. Handlers use only their own arenas.
2. **Stack effects gain arena effects.** A word called while an arena is switched in takes its inputs from that arena, and its Max stack depth peak is charged to that arena, not to the main stack. A word that switches internally changes an arena's depth by a known amount. Both belong in the declaration and the certificate, next to the stack effect, and combine up the call graph the same way.
3. **Descriptor cells belong to the switching words alone.** While X is active, its cell holds a foreign pointer, so reading it gives nonsense and writing it is corruption. Memory safety forbids every other access, and the kernel whitelist keeps it from user code.
4. **The certificate format (step 4) must leave room** for arena effects, footprints and pause-step counts. Step 4 still comes first, but its format should be designed with these fields in mind.

**Fall out for free or nearly:**

5. **Arena 0 is the return stack; arena 1 is the first data stack (decided 2026-12-19).** Every other arena is a data stack too, so arena 0 is the only special one. Max stack depth's fixed stack-size check becomes the general per-arena check.
6. **Thread stack sizes are checked and reported.** Max stack depth computes each thread root's peak; the declared capacity must meet it, and the checker can report what is needed.
7. **Total memory use is known at build time:** the sum of all declared capacities. A checked system can never run out of memory at run time, which matters for safety certification.
8. **Saving and loading state:** an arena is one contiguous block linked by indexes, not addresses, so saving it is a block copy, and its Merkle hash is the hash of one region.

**New work items:**

9. **Loops that run until an arena is empty** need the arena's depth as their Termination measure, which lives in memory, not on the stack. Termination needs a witness form like `dec depth(X)`, checked against the arena effects of the loop body.
10. **User laws over collections.** "The inventory holds the key" ranges over everything in an arena. Pushes and pops are stores through the stack pointer, not `!`, so the user-law store check must treat them as stores. Per-element laws, already planned, get a natural domain: every live item of an arena.
11. **Threads own arenas.** An arena may be reachable by only one thread at a time (footprints enforce it); sharing goes only through declared shared regions under the interference law. Handing an arena to another thread transfers ownership, which is checked, not shared.
12. **Interrupt entry on each port.** A handler must not touch the interrupted stack before switching away, and W (the cached top of stack) has to be saved somewhere. That needs a reserved register or scratch cell per port, a detail for the emitter proofs.

## 11. The minimal design (decided and built 2026-12-19)

The rule for the foundation is to add only what a library can't do, because everything added is trusted. Most of the arena design turns out to be library work on top of things we already have.

**An arena is three things a library already makes:**
- a `BUFFER:` for its cells, `[base, top)`;
- a `VARIABLE` for its descriptor cell D, starting at `top` (empty);
- **a memory rule on D:** `D:base..top cell`.

The depth range is that memory rule, written as a range of stack-pointer values. `ARENA:` is a library word that builds all three, and turns `depth 0..16` into the pointer range. **No new declaration kind.**

**What the foundation must add:**
1. **One HAL operation: exchange PSP with the cell at an address.** It spills and reloads W. The address must be a constant at check time, so the checker knows which arena it is. The same operation enters and leaves.
2. **Stack effects:** at an exchange, the "current stack" changes, and the exchanges must pair up inside one word on every path, like `{ }`. A word called while switched in uses the current stack. Every word's stack effect is already about "the current stack", so no marking is needed.
3. **Value ranges:** at entry, the arena's stack pointer is the value read from D, known from D's memory rule. Every pop is checked against its upper end (underflow), every push and callee peak against its lower end (overflow), and the store back into D on leaving is checked against D's rule by the existing store check. **The overflow and underflow proofs reuse the memory-rule machinery** that's already built.
4. **No re-entry:** each word's certificate records the set of arenas it enters, computed and combined up the call graph like stack effects. A call made while X is active may not enter X.
5. **The descriptor cell:** while its arena is active, D holds the way back, so any access to it is refused (Memory safety, later). While the arena is inactive, D may be read: that's how a word checks "is there room?" before pushing, and a `U` test on it narrows the range as usual. Only the exchange operation writes it.
6. **`depth`** reports the main data stack's depth, so it is refused while an arena is switched in.

**Not added to the foundation:** a declaration syntax for arena effects (Stack effects computes them), marks on words usable inside an arena, and choosing arenas at run time.

## 12. Structs: a library, with no foundation change (proposed 2026-12-19)

**The layout is a structure of arrays:** each field of a table is its own contiguous run of cells, so `sprites.x` is 16 cells in a row and `sprites.y` another 16. Field access is `index cells field-base + @`, generated by the library as inline words.
- **Every field rule is a contiguous memory rule,** which already exists: `@sprites.x+64:0..639`. Value ranges checks every store into the field, with no checker change.
- **The interleaved layout (an array of structs)** would need either memory rules with a stride, or tracking address residues like "8i+4" in Value ranges. Both add trusted code for no gain in what a program can express. So it's not added unless a real need appears (memory-mapped device registers are the likeliest one).
- **Records in an arena:** one arena per field, or a record pushed as a fixed group of cells.
- **Links between records are indexes, not addresses,** so Value ranges can check them (`i:0..15`).

## 13. Built (2026-12-19)

- **`Sx`, opcode 55, in the model** (`hal_model.py`). It spills W, swaps PSP with the descriptor cell, and reloads W. The model tracks which stack is current for its own bounds checks. `arena.py` reads each arena's bounds from the rule on its descriptor cell, so test runs stop on an arena overflow or underflow (`limits(h)`, also used by the red-team `attack` tool).
- **Layout:** the pointer addresses the top item's cell. The empty arena's pointer is the rule's high end, and that cell is the bottom slot W spills into. An arena whose rule is `lo..hi` has cells `lo .. hi+3`. A region that pushes n items needs the pointer at least `lo + 4(n+1)` on entry: the extra cell is the descriptor literal pushed just before switching out.
- **Stack effects** (`stack_check.py`):
  - `lit D` must come just before `Sx`;
  - switch-ins and switch-outs pair up innermost first, with no exit, jump or self-call while switched in;
  - `Sd` is refused while switched in, directly or through a callee;
  - a callee that enters an arena already switched in is refused.
  
  Each word's `ArenaUse` (arenas entered, uses `Sd`) is combined up the call graph and kept in its certificate.
- **Max stack depth** (`depth_check.py`): operations inside a region count against the arena, not the stack it came from. The return stack is shared, so it is still counted.
- **Termination** (`term_check.py`): an arena's items are opaque values.
- **Value ranges** (`range_check.py`):
  - on entry, the arena's pointer is the value known for its descriptor cell: read from the cell's rule, or narrowed by a test on a value read from it;
  - the region's lowest and highest depth relative to entry, callee peaks included, must keep every pointer value inside the rule (*may overflow the arena …*, *may underflow …*);
  - on switching out, the word knows the new pointer.
  
  An IF part receives what its caller knows, so `D @ limit < IF switch in … switch out THEN` works. The descriptor cell can't be stored to (*only Sx may write it*), or read while its arena is switched in (*holds the way back*). A descriptor without a rule is refused.
- **Not yet:**
  - filling an arena in an unguarded loop: each pass must test for room, since the pass count isn't used yet;
  - the `ARENA:` library word;
  - law1.hal (the HAL Stack effects checker), which refuses `Sx` for now;
  - the witness tool, which doesn't know `Sx`.
- **Tests:** `test_arena.py`. The model switches arenas and keeps each one's items. Pairing, re-entry and `Sd` are refused. Unguarded pushes and pops are refused, guarded ones accepted. A guard one cell short is refused, and a callee's peak counts. Two pushes in a row need room for two. Three items move between arenas with their order kept, checked in the model. A nested switch through two inline parts passes, and a guard on the inner arena that's too weak is refused. Forty guarded pushes in the model never overflow, while the unguarded push overflows. Arena use survives the certificate store, and re-entry is caught through a reused certificate.
