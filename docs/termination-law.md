# Termination and Recursion Depth (Draft 0)

> **Declaration note (2026-11-24):** declarations are now typed (hal-underlayer-spec §4). Tags about a word go after a lone `|`. `rec:N` is now `rec N`, `dec:N` is `dec N`, and `forever` sits there too: `([ n -- n! | rec 13 ])`. Rules sit on the items: `([ x u:..31 -- y ])`. Older examples below may use the earlier form.

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

**The law.** Every word either **provably finishes**, or is explicitly declared `forever` in its stack comment, as main loops and servers are. For recursive words, the recursion depth is **proven, not assumed**. That turns Max stack depth's `rec:N` from an assumption into either a proven fact or an explicit obligation on the callers.

The executable version is `term_check.py`, with tests in `test_term_check.py` and a cross-check against the HAL model in `fuzz_term_check.py`. It runs Stack effects first.

---

## 1. Method: exact symbolic execution of each path

A HAL word body is straight-line code with exits, so every path through it can be followed **symbolically and exactly**. Each stack slot holds an expression built from the word's inputs, for example `n − 1` or `acc × n`. This is only possible because draft 1 removed merge points inside words. With IF/THEN there would be places where two paths join, and the expressions would have to be approximated.

Along each path the checker also collects **guards**: what each `U` test established.
- Falling through `Uc` means the flag was nonzero.
- Taking the jump means the flag was zero.

## 2. The rule: a measure must shrink on every pass

A path that jumps back to its own word (`Jw`, `Uw`) or calls itself (`w`) must make one input slot, **the measure**, strictly smaller, using only facts the path itself has tested. The accepted ways to shrink it:

| New value | Needs on that path | Why it's smaller |
|---|---|---|
| `m − c` (c a constant ≥ 1) | m ≥ c | ordinary subtraction, with no wrap-around |
| `m >> c` (1 ≤ c ≤ 31) | m ≠ 0 | halving or more |
| `m & (m − 1)` | m ≠ 0 | clears the lowest set bit (the popcount / bit-scan idiom) |

Measures are unsigned 32-bit values, which can't keep getting smaller forever, so the loop must stop.

**Guards the checker understands:**
- `" Ux`: a nonzero n falls through.
- `#c O < Ux`: falling through means c < n.
- `#0 =` tests, in either jump direction.
- `(n < c) == 0` being true, which means n ≥ c. Added for ForthRight's inverted tail `IF`s, as in `fib`.

Anything else is treated as "unknown", which is safe: the checker gives up rather than guessing.

**The measure is a witness (2026-11-28).** The checker doesn't search: a word with a loop or recursive call names its measure with `dec N`, where N = 1 means the top of the stack at entry, and the checker tests that one slot against the rules above. A FOR pass gets `dec 1` from ForthRight. Without one, the word is refused (*its loop needs a witness: `dec N` … witness.py can propose one*), unless it's `may-end` or `forever` (§4). The untrusted `witness.py` tries every slot and writes the first that works into the source; the Termination fuzzer, run through it, proves exactly the loops the old search did.

**Callees must finish too.** Words are checked in definition order, so every callee's status is already known.

### A real bug the rule catches
```
:l #1 - " #0 = Ul _ ;        decrement first, then test
```
If this is entered with n = 0, the first `#1 -` wraps to 4,294,967,295, and the loop runs about four billion times. It does stop eventually, but almost certainly not as intended. The checker rejects it, because nothing on the path showed n ≠ 0 *before* the subtraction. Testing first, `" Ux #1 - Jl`, is accepted.

## 3. Recursion depth

Each recursion level shrinks the measure, so:

| Rule | Depth bound |
|---|---|
| `m − c` | at most m₀ / c + 1 levels, where m₀ is the measure at the first call |
| `m >> c`, `m & (m − 1)` | at most **33 levels for any input** |

`rec:N` (Max stack depth's recursion bound) is now checked:
- **Shift-style recursion:** `rec:N` must be at least 33, and is then fully proven. It places no requirement on callers.
- **Subtract-style recursion:** `rec:N` becomes a requirement on every caller: *the measure passed in must be ≤ (N − 1) × c*.
  - **Since 2026-12-04 (red-team issue #5), that bound must be written on the word's own input,** e.g. `:aa ([ n:..4 -- n! | rec 5 dec 1 ])`. Value ranges refuses a recursive word whose declaration allows more: *aa: rec 5 holds only if input 1 is at most 4, but its declaration allows any value*. Before, the bound was checked only at calls inside the program, so a call from outside it (the prompt, or the red-team `attack`) could recurse past N and overrun Max stack depth's predicted peaks.
  - If a caller passes a constant, it's checked immediately. `#c f` (12) is accepted for `rec:13`; `#d f` (13) is rejected.
  - If the value isn't known statically, it's recorded as an **open obligation**, for example: `m -> f: argument 1 must be <= 12 (needs Value ranges)`. Value ranges will discharge these.

So the chain Max stack depth → Termination → Value ranges closes the stack-overflow question for recursive words.

## 4. Words that may not finish: `may-end` and `forever` (revised 2026-11-27)

A word whose loop can't be shown to end is rejected unless its declaration says which of two things it is:

| Tag | Claim | Checked by Termination |
|---|---|---|
| (none) | always finishes, with its declared effect | a measure shrinks on every pass; every callee finishes |
| `may-end` | may run forever; **if** it returns, it has its declared effect | nothing more: Stack effects already holds on every exit |
| `forever` | never returns | no path through it can return (Stack effects finds it *diverges*) |

```
:xx ;  :ll ([ -- | may-end ]) Ik $71 = Uxx Jll ;     wait for q
:ll ([ -- | forever ]) Ik Ie Jll ;                      echo input forever
```

- **The tags spread upward.** A word that calls or jumps to one that may not finish must carry one of the two itself, so "this may not return" can never hide inside a word that looks like it finishes. The chain stops at the top of the program, or inside an outer `forever` loop, which never claimed to end.
- **`forever` is checked, not trusted:** a word declared `forever` that has a way out is refused (*declared `forever`, but it can return*).
- **A weaker claim than needed is fine.** If a `may-end` word can be shown to finish after all, it counts as finishing, and callers aren't held to its tag.
- **A given `dec N` must hold.** If the declaration names input N as the measure and it doesn't shrink on every pass, the word is refused, whatever its other tags.
- **The tags excuse loops, never recursion (2026-12-04, red-team issue #7).** A jump back reuses the same return-stack level, so a loop can run forever in fixed space. A recursive call pushes a return address each time, so recursion that never stops overflows the return stack, and a `rec N` that nothing proves would be a claim Max stack depth believes. So a recursive word needs a `dec N` whose input shrinks on every recursive call, whatever its class: *its recursion needs a witness … may-end and forever excuse loops, not recursion*. Before this, `:ff ([ -- | forever rec 2 ]) ff ff Jff ;` was accepted and overflowed the return stack.
- **ForthRight writes the tags for its loop helpers** (forthright.md §6e): a `FOR` pass `dec 1`, a `BEGIN … AGAIN` loop `forever`, and one with `WHILE` exits `may-end`. A named word still declares its own.

The rule of thumb: if a bound can be named, the loop is a `FOR` and is proven to end; if it waits on the outside world, it's a `BEGIN` loop and is proven correct whenever it does exit.

## 5. Evidence

- **Unit tests:**
  - **Accepted:** every loop from the HAL tests, plus halving, popcount, guarded subtract-by-3, and a measure in the second stack slot (found automatically).
  - **Rejected:** a loop that counts up, a loop where only one path shrinks the counter, decrement-before-test, and endless loops without `forever`.
  - **Recursion:** factorial's limit is enforced on constant arguments and reported as an obligation otherwise. Halving recursion is proven at 33 levels.
- **Cross-check against the model:** 3,000 random loops, each run on 10 inputs with a step budget.
  - **477 accepted:** all halted in the model, every time.
  - **2,523 rejected:** 1,890 of those really do hang. The other ~630 halt, but the checker couldn't prove it: their guards or decreases use patterns outside §2. That's the intended trade-off. The checker may say "I can't prove this", but it must never say "this finishes" about a loop that doesn't.

## 6. Known limits (Draft 0)

1. **Single-slot measures only.** Nested-loop patterns that need a *pair* of measures, compared lexicographically (outer counter first, then inner), aren't supported. In this design each loop is its own word, so nesting is usually two separate single-measure words, which works today.
2. **A small set of decrease rules and guard patterns.** Add more as real code needs them. Each new rule must come with its own one-line justification, as in the table in §2.
3. **Values from memory, calls or input are unknown.** A loop whose counter is re-read from memory each pass can't be proven yet. That needs Value ranges and Memory safety (memory).
4. **`X` is still rejected.**
5. **Python prototype**, like Stack effects and Max stack depth.
