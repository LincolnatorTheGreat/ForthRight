# Law Roadmap: The Minimal Set

> **Names, not numbers (2026-12-21).** The laws are referred to by name everywhere else in the docs. This roadmap keeps its numbers as history; they map as: Law 1 **Stack effects**, Law 2 **Max stack depth**, Law 3 **Termination**, Law 4 **Value ranges**, Law 5 **Memory safety**, Law 6 **Typed execution tokens** (now tables and `defer:` contracts, abstract-machine-study §18), Law 7 **Constant time**, Law 8 **Functional correctness** (the proof kernel).

The goal is to fix **ahead of time** the smallest set of laws that the rest of the system can build on as guarantees. Upper layers (the Forth compiler, the proof checker, crypto libraries, safety-critical applications) may then assume these guarantees as axioms, without re-proving them.

---

## 0. The trusted foundation (not laws: these are what the laws stand on)

| Piece | How it's trusted |
|---|---|
| HAL abstract-machine spec (`hal-underlayer-spec.md` + `hal_model.py`) | small; reviewed; executable |
| Each CPU's emitters | proven against the spec using the CPU's formal ISA model (Sail for RISC-V) |
| The CPU's formal ISA model | **assumed**. This is where trust in silicon starts. |
| The law checkers | small; Python prototypes now; to be rewritten in HAL and cross-checked against the prototypes |

**One principle for every law:** when a law can't decide a question, it doesn't guess. It emits an **obligation** for a later law, ultimately Law 8, the proof checker. Law 3 already does this (`argument 1 must be <= 12 (needs Law 4)`). So every question either gets answered or is left visibly open. Nothing is silently assumed.

---

## 1. Core laws: "well-defined execution"

Once L1–L6 all pass, a program gets the guarantee **G-core**: *its behaviour is exactly the HAL abstract-machine semantics. It has no undefined behaviour, never corrupts code, stacks or memory it doesn't own, and every word either finishes or is declared `forever`.*

G-core is the axiom Law 8's proofs rely on. A proof about a program's meaning only makes sense if the program has a single well-defined meaning.

| Law | Status | Guarantee it provides |
|---|---|---|
| **L1 Stack effects** | ✅ draft 0 | Every word has one `( in -- out )`. No underflow on any path. |
| **L2 Max stack depth** | ✅ draft 0 | Both stacks have a proven peak, so overflow is impossible when the peak fits. |
| **L3 Termination and recursion depth** | ✅ draft 0 | Every word finishes or is declared `forever`. Recursion depth is proven, or left as an obligation. |
| **L4 Value ranges (no UB)** | ✅ draft 0 (`range-law.md`) | Every HAL §7 precondition holds: shift amount ≤ 31, divisor ≠ 0, select flag is 0 or 1, cell addresses aligned. It also discharges L3's recursion obligations. |
| **L5 Memory safety** | | Every `@ ! G P F Q ,` stays inside a region it's allowed to use. Code space is never written. Stores never hit the stacks or another buffer. Its obligations must allow invariants that relate cells (tag → payload, length → valid prefix, index < count); see design-decisions.md, "Requirements for the Memory safety design". |
| **L6 Typed execution tokens** | | `X` and dynamic `Z` only target words with the expected declared effect, so L1–L5 stay sound with jump tables and callbacks, and the `X` restriction is lifted. |

**Dependencies:** L1 → L2 → L3 → L4 → L5. L6 can be done any time after L1, but it has to extend L2–L5 so they handle `X`.

**What annotations will be needed.** L4 and L5 need a small **contract language** in stack comments, e.g. `( a n -- ) a:buf(n) n<=64`. It should stay tiny: value intervals, alignment, and "this address lies in region R with length L". Anything that doesn't fit is an obligation for L8, not a reason to grow the contract language. That keeps the checkers small, which matters because they're trusted.

## 2. Application laws

| Law | For | Guarantee |
|---|---|---|
| **L7 Constant time / secret flow** | crypto | Values marked secret never reach a branch condition (`U`), an address (`@ ! G P F Q X`), a shift amount, or a variable-time operation. Choices on secrets use `?` (select). |
| **L8 Functional correctness** | everything else | A program meets a stated specification, for example "this AES equals FIPS-197" or "this controller never commands more than X". Checked by a small Metamath-style proof kernel over the HAL semantics. |

**An honest caveat for L7.** Formal ISA models, Sail included, describe *what* instructions do, not *how long* they take. Constant time therefore depends on a per-CPU **timing table**: which emitters run in data-independent time on that core. For example, `/` is variable-time on most cores and `*` is on some small ones. Each port supplies that table from the core's documentation or from measurement, and it's a separate, explicitly trusted input. L7 is only as good as that table.

**L7 is cheap and can come early.** It's the same left-to-right path scan as L3: tag each slot public or secret and follow the tags. It doesn't need L4 or L5 for the basic rule, only for secret-dependent addresses.

**L8 is the big one:** a logic, a formal statement of the HAL semantics inside that logic, and the proof kernel. G-core makes it far simpler. The semantics a proof reasons about has no undefined corners, and every loop either finishes or is declared `forever`.

## 3. Optional, later

- **Worst-case execution time (WCET)** for real-time safety code. L3's measures already bound iteration counts, so adding per-emitter cycle counts from each port's timing table gives cycle bounds. A natural extension of L3 + L7's timing table.
- **A-register and scratch-register discipline:** words tagged `a:keep` must restore A on every exit, and code that holds a value in A across a call may only call `a:keep` words. This is the same symbolic path scan as Law 3, tracking A. Per port, it also covers each emitter's scratch registers.
- **Capabilities / I/O discipline:** which words may touch which devices (`I`, `O`, memory-mapped I/O regions). Useful for isolating untrusted components on one microcontroller. It would build on L5 regions.
- **Interrupt safety:** stack headroom and scratch registers for handlers. Partly a per-port obligation (see Law 2 §6).

## 4. Recommended order

1. **L4 value ranges.** ✅ Python draft 0. It closes L3's open obligations and the HAL §7 value preconditions, and hands stores that might hit an invariant cell to L5.
2. **L5 memory safety.** It needs L4's ranges for addresses.
3. **L6 typed execution tokens.** It unlocks `X`, which the proof checker's own term dispatch will want.
   - At this point G-core is reached.
4. **L7 constant time.** It could move earlier if crypto work starts first.
5. **L8 proof kernel**, then the first in-framework application: 64-bit sane-float verification, as decided earlier.

**Checkers written on the real system:** Law 1 in raw HAL (`law1.hal`) and Law 2 in Forthright (`law2.fs`) are both done, and both are cross-checked against the Python prototypes. Law 3 waits for Law 4, which now has its Python draft 0.

**Rewriting the checkers in HAL** can start once L1–L3 are stable. Doing it before L4–L6 has one advantage: the checkers themselves get checked by L1–L3 early.
