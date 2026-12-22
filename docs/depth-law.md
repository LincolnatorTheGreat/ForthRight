# Max stack depth (Draft 0)

> **Declaration note (2026-11-24):** declarations are now typed (hal-underlayer-spec §4). Tags about a word go after a lone `|`. `rec:N` is now `rec N`, `dec:N` is `dec N`, and `forever` sits there too: `([ n -- n! | rec 13 ])`. Rules sit on the items: `([ x u:..31 -- y ])`. Older examples below may use the earlier form.

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

**The law.** For every word, the checker computes a fixed upper bound on how far each stack can rise above its height at entry while the word runs, including everything the word calls. Compare those bounds with the stack sizes. If they fit, **neither stack can overflow.** Stack effects already rules out underflow, so together the two laws say the stacks are always safe.

The executable version is `depth_check.py`, with tests in `test_depth_check.py` and a cross-check against the HAL model in `fuzz_depth_check.py`. It builds on Stack effects, which is run first, because it needs each word's `( in -- out )` effect.

---

## 1. Two numbers per word

| | Meaning |
|---|---|
| **P** | the parameter stack's peak height above the height at entry |
| **Rp** | the return stack's peak height above the height at entry. The return address of the call *into* this word is counted by the caller, not here. |

Stack heights at entry already include the word's inputs, so P measures only what the word adds on top.

## 2. Rules while scanning a word

`d` and `r` are the current heights relative to entry, as in Stack effects.

| Construct | Effect on the peaks |
|---|---|
| ordinary character | P ≥ d after the character |
| `{` / `}` | r goes up or down by 1. Rp ≥ r. |
| call word c | P ≥ d + P(c). Rp ≥ r + 1 + Rp(c), where the 1 is the return-address cell. |
| `Jc`, `Uc` (another word) | P ≥ d + P(c). Rp ≥ Rp(c). There's no extra cell, and r = 0 is guaranteed here by the translator's `{ }` check. |
| self tail-jump (loop) | nothing extra. Stack effects ensures each pass starts at the same heights, so **one pass sets the peak, no matter how many passes run.** |
| self call (true recursion) | needs a **recursion bound** (§3) |

**Why every peak is finite.** A word can only reach earlier words or itself, so the call structure has no cycles except self-loops. Tail self-loops add nothing, so the only way to get an unbounded peak is unbounded recursion, and that requires a declared bound.

## 3. Recursion bounds: the tag `rec N`

A word that calls itself non-tail must state, in its declaration's tags, how many levels deep it can go:
```
:o _ #1 ;
:ff ([ n -- n! | rec 13 ]) " Uoo " #1 - ff N* ;
```
`rec 13` means "at most 13 nested calls of `ff`", enough for ff(12) down to ff(0).

The checker then uses this formula:
```
P  = B  + (N − 1) × max(S, 0)
Rp = RB + (N − 1) × (Sr + 1)
```
- **B and RB** are the peaks of one level, with self-calls counted as adding nothing.
- **S and Sr** are the highest stack heights at any self-call site.
- **The +1** is the return-address cell each level adds.

**This is a safe overestimate, not always exact.** The formula assumes the deepest level can still reach the body's highest point. In the factorial example, the deepest level takes the short exit, so the real parameter-stack peak is 13 and the formula gives 14. The return-stack figure is exact. For an overflow proof, overestimating by a little is fine. Underestimating would not be.

**The bound itself is a claim that has to be justified.** Saying `rec:13` doesn't make it true. Proving that `f` really never nests more than 13 deep, for every input the program can pass it, is a separate law: termination and recursion depth, a future Law. Until then, `rec:N` is a clearly marked assumption that the checker uses but can't yet verify.

## 4. Fitting the stacks

`fits(word, entry_depth, entry_rdepth)` answers: can this word run, starting from these stack heights, without overflowing?
```
needed PS cells = entry_depth + P               must be ≤ PS size  (16,384 cells in the model)
needed RS cells = entry_rdepth + 1 + Rp         must be ≤ RS size  (16,384 cells in the model)
```
Test: factorial declared `rec:100000` is flagged as not fitting the return stack before it runs. Running it in the model does overflow, so the prediction and the model agree.

## 5. Evidence

- **Unit tests:** straight-line words, calls, tail jumps, loops and recursion all match measured peaks in the model.
  - Factorial by tail recursion has the same peak for 1, 5 and 12 passes.
  - Recursive factorial stays within its bound at every depth from 0 to 12.
- **Cross-check against the model:** 3,000 random programs, each with a helper word, calls and conditional exits.
  - **2,180 accepted programs:** the measured peaks never exceeded the prediction.
  - **1,755 straight-line programs among those:** the prediction was exact, on both stacks.
  - **The other 820** were rejected by Stack effects, mostly for inconsistent paths.
- **Writing the tests caught two of my own wrong expectations.** The checker was right both times, and the model confirmed it.

## 6. Obligations on each CPU port

These numbers count only abstract stack cells, so each port must guarantee:
1. **Emitters use registers for scratch, never stack cells.** In the RISC-V sketch, x10 and x11 are used and the stacks are not.
2. **Each call uses exactly one return-stack cell.** On RISC-V that's the prologue's `sw x1`. Tail jumps use none.
3. **Interrupt handlers have their own budget.** If they run on the same stacks, the port must reserve headroom, since this law doesn't know about them. That's open question 5 in the HAL spec.

## 7. Known limits (Draft 0)

1. **`X` is still rejected,** for the same reason as in Stack effects. Typed execution tokens would fix both.
2. **`rec:N` is an unchecked assumption** until the termination / recursion-depth law exists.
3. **For recursive words, the bound is safe but not tight** (§3).
4. **Like Stack effects, this checker is a Python prototype.** The real one will be written in HAL and cross-checked against this one.
