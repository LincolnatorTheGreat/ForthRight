# Witnesses (step 3)

Foundation review R1, decided: each law's trusted checker only **verifies** answers it's given, in one pass, and never searches. The answers are **witnesses**. An untrusted tool may find them. A wrong or missing witness can only cause a rejection, never a false pass.

This note set out what counts as a witness, how it's written, where it lives, and what the trusted checkers do with and without one. Decisions are in §7; what was built is in §9.

---

## 1. What searches today, and what each becomes

| Law | Searches or infers today | Becomes |
|---|---|---|
| Stack effects | nothing: one pass per word | unchanged |
| Max stack depth | nothing | unchanged |
| Termination | tries every stack slot (up to 64) to find one that shrinks on every loop-back | the measure slot is a witness: `dec N`. The checker tests that one slot against its fixed decrease rules. |
| Value ranges | loop invariants by repetition until stable, with widening after 3 rounds; a word without an input contract is re-analysed at **every** call, on the actual arguments ("checked at use") | loop invariants and word contracts are witnesses. Each named word is checked **once**. |

`rec N` isn't a witness: it's a claim the programmer makes about recursion depth, and it stays one. Memory rules (`@$2000:..9`) and RANGE names are already declarations.

## 2. What counts as a witness

1. **A word's contract:** the rules on its stack items, inputs and outputs: `([ off:cell -- addr:cell ])`. Exactly today's typed declaration.
2. **A loop's invariant:** the rules on the stack at the top of every pass, plus A's rule if the loop uses A. A loop is a self-jumping word: a ForthRight loop helper, or a hand-written HAL word that jumps to itself.
3. **A loop's or recursion's measure:** `dec N`, the stack position (1 = top at entry) that gets smaller on every pass.

Ordinary IF and CASE helpers need no witness: they are parts, analysed inside their parent with the values it passes (R2). Only loop parts need one, because a loop's body runs many times.

## 3. Witnesses are written as declarations

**Proposal: one grammar, one parser.** A witness is declaration text, read by the declaration table like any other. Two small additions:

- **A loop's declaration, in Forthright, goes right after `BEGIN`.** ForthRight attaches it to the loop helper it makes, together with the tag `part`:
  ```
  : sum ([ n -- s ]) 0 swap BEGIN ([ s n -- s | dec 1 ]) dup WHILE swap over + swap 1 - REPEAT drop ;
  ```
  Its items describe the data stack at the top of each pass, as the loop helper receives it. Its outputs are what the loop leaves. Stack effects checks that effect, as it checks every declaration. In hand-written HAL, a loop is its own word, so its declaration is simply the word's: `:ll ([ a:cell n -- | dec 1 ]) … Jll ;`.
- **A's rule is a tag, `A:rule`:** `([ n -- | A:cell dec 1 ])` means A holds a multiple of 4 at the top of each pass. It's a new tag kind whose argument is a rule (3 cells), next to `rec` and `dec`, whose argument is a number.

## 4. Where witnesses live

**(a) In the source, only.** The tool proposes witnesses as text to paste into the source; the programmer reviews and pastes them.
- Every witness has a natural place in the source: a named word's declaration, or the `BEGIN` of a loop. IF and CASE parts need none.
- Witnesses are then in the log and covered by the word's content hash. Certificates need cite only program-wide declarations, as R4 already plans.
- No new input channel and no matching by hash.
- Cost: more annotation in source, and the programmer pastes the tool's output.

**(b) A witness file, keyed by content hash.** The tool writes `<hash> <declaration text>` lines. A loader puts them into the log as program-wide declarations, `([ witness <hash> … ])`, before checking.
- Source stays as written; the tool's work stays separate and can be regenerated.
- Cost: a second channel into the checkers, matching by hash, and a rule for when a witness and a declaration both say something. Parts have no identity of their own outside their parent, so they'd need a key like (parent's hash, part number). Certificates must cite every witness they used.

**Recommendation: (a) now.** It's the minimal base and needs no new machinery. (b) can be built on top later as comfort: a witness file is only declarations that live somewhere else.

## 5. The trusted checkers

**Termination:**
- A word with a loop or a recursive call needs `dec N`. Without it the checker stops, with a message naming the word and saying that `witness.py` can propose one.
- The fixed decrease rules (`m - c`, `m >> c`, `m & (m-1)`) are checked on that one slot, as today.

**Value ranges:**
- **A named word is checked once,** from its contract. With no input rules it's checked from *any* input values. If it passes, it's safe for every caller, the REPL included.
- **A caller uses the callee's output rules:** the declared ones, or else the outputs computed in that one check. There's one summary per word, never one per call.
- **IF and CASE parts are analysed inline in their parent,** at each place the group uses them.
- **A loop part is checked from its invariant:**
  - the invariant must hold where the loop is entered, which is checked in the parent;
  - the body is checked once, assuming the invariant;
  - the invariant must hold again at every loop-back.
- **Removed:** the repeat-until-stable loop, widening, and the cache of per-call analyses keyed by argument shape. "Checked at use" and "safe as used" go with them.

**Stack effects** checks each witness's stack effect like any declaration. A witness that claims a wrong effect is rejected there.

## 6. The tool: `witness.py`

**Untrusted, in Python.** It contains the inference that leaves the trusted core: today's repeat-until-stable loop and widening, the slot search, and the per-call analyses.

**For each word and loop, it proposes:**
- **input rules:** what every call site in the program actually passes, combined;
- **output rules:** the outputs that follow from those inputs;
- **loop invariants**, found by repeating until stable;
- **`dec N`.**

**Output:** each proposal as the line of source it changes, old and new, to paste in. Later it could edit the source directly.

**Tests:**
- the checker alone rejects a program with a missing witness;
- the tool's witnesses make it pass;
- a wrong witness is rejected.

## 7. Decided (2026-11-25)

1. **Witnesses live in the source.** The metadata file (content hashes and certificates, the Merkle store) comes with step 4, when certificates cite what they used.
   - **Hashes are SHA-256 truncated to 64 bits,** for every word while the system is built. Later, the words a library exposes to the outside get the full 32 bytes, since they cross a trust boundary; words inside stay truncated. Done in `merkle.py`.
   - **Revised 2026-12-01: the full 32 bytes, everywhere.** A reused certificate trusts the hash, so collision resistance is a soundness assumption for incremental checking. 64 bits can be collided with about 2³² work, which is in reach of an adversarial program generator. Hashes live in the certificate store, not in the program image.
2. **Loop declarations go right after `BEGIN`.** Every Forthright loop starts with `BEGIN` anyway. The minimum is the measure, `BEGIN ([ dec 1 ])`: with no `--` a declaration is all tags. Items appear only when Value ranges needs an invariant.
3. **A's rule is the tag `A:rule`.** Addressing stays as DuskOS does it (§8).
4. **A named word with no input rules is checked from any input values.** Its callers then need it to have a contract (option a); the error should name where the value came from.

## 8. Addressing through A (decided)

Asked: should every memory address go through A, as the user remembered DuskOS doing? Findings so far:
- **DuskOS doesn't.** Its HAL instructions take an operand that can address memory through any register (`W)`, `A)`, `S)`, `PSP)`, `RSP)`) with offsets and widths. At the Forth level, `@ ! c@ c!` take the address from the stack, and A is used for struct bases and for sequential access (`@A@ @A! A+ >A A>`, and `to{` and `doto` with fields). Words are tagged *A* when they preserve A.
- **Chuck Moore's F18A does:** every memory instruction takes its address from A, B or P, never from the data stack.
- **Measured in our own code:** in law2.fs, decl.fs and parts.fs, 355 of 444 memory accesses are variable accesses with a literal address. A-only would roughly double the cost of each (4 RISC-V instructions to about 9), and A would have to be set again after every call that doesn't keep it.
- **Decided:** keep both, as DuskOS does at its Forth level. `@ !` take the address from the stack, for one-off accesses; A serves for walking buffers and as a structure base. Added the operations Dusk has and we lacked: `Ac`/`AC` (`@a`/`!a`), a cell at A without moving A, and `A+` (`a+`). Opcodes 52–54. Byte access at A without moving it is `A< Mb`, as cheap as a dedicated operation, so it isn't one.

## 9. Built (2026-11-28)

**Loop declarations** (forthright.md §6e). Right after `FOR` or `BEGIN`, in the usual form, describing one pass as if it were a word: `0 swap FOR ([ s:0..100 -- s ]) r@ + NEXT`. The `--` is needed, since a declaration without one is all tags. In a FOR, the count isn't written: ForthRight adds it on both sides, on top, so the helper's declaration is `s:0..100 count -- s count | part dec 1`. A loop with tags only is fine: `BEGIN ([ | A:cell ])`. Stack effects checks the effect like any declaration's.

**`A:rule`** is tag key 9 in both parsers, its rule in the first three arguments; decl.fs and decl_table.py agree.

**Termination never searches.** A loop or recursive call needs `dec N` (FOR passes get `dec 1` from ForthRight), or the word is `may-end` or `forever`. Otherwise: *its loop needs a witness: `dec N` … (witness.py can propose one)*. The trusted check is `measure_rules(p, passes)`, one slot.

**Value ranges checks each word once,** from its declaration:
- a named word from its input rules, or from any input if it has none;
- a loop (a ForthRight loop part, or any word that jumps to itself) from its invariant: its declaration's input rules and `A:rule`. `into` checks them where the loop is entered and at every jump back: *at the jump back, input 2 may be 0..20, but the invariant says ..10*;
- IF and CASE parts, with no loop, stay inline in their parent with its values;
- A passes through a call when the callee's one check shows it leaves A as it found it. That's computed like an output range. `a:keep` promises it and is checked.

The repeat-until-stable loop, widening and the per-use analyses are gone from range_check.py.

**`witness.py`,** untrusted:
- **Termination:** it tries every slot and writes the first that works as `dec N`.
- **Value ranges:** it runs the old engine, kept as `witness_ranges.py`, to learn what each word is entered with and where each loop settles. It then adds witnesses **lazily and weakest first:**
  - it runs the trusted Value ranges and takes the word it refuses (or, if that word's own witness doesn't help, a word it uses);
  - it tries just `cell` on aligned inputs, then the full ranges seen;
  - it keeps the first that moves the refusal elsewhere, and repeats until the program passes.

  Edits are made in the declarations in memory, and in the source once at the end, by name (the right one of repeated names), and for loops after the right `FOR`/`BEGIN`.
- `witness_files.py` runs it on the project's own Forthright programs.

**Results:**
- **decl.fs, parts.fs, law2.fs:** 21 witnesses, every one a `cell` rule on an address, such as `: count ([ a:cell -- a n ])` and `FOR ([ x1:cell -- y1 ])`. All pass Stack effects, Max stack depth, Termination and Value ranges.
- **law1.hal:** one `dec 1`. Its variable helper `vv` was replaced by literal addresses, `$9018` for `$18 vv`, as Forthright's VARIABLE already compiles. A word checked once can't tell its caller which variable it gave, so the rules on variables were lost through it. law1.hal passes Value ranges with no other witnesses.
- **The Termination fuzzer, through the tool:** 477 loops proven, all halted in the model. That's the same as before the change.
- **The Value ranges fuzzer:** 22,868 model runs and no value-rule violations.
