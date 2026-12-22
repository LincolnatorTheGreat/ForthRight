# Stack effects (Draft 0)

> **Declaration note (2026-11-24):** declarations are now typed (hal-underlayer-spec §4). Tags about a word go after a lone `|`. `rec:N` is now `rec N`, `dec:N` is `dec N`, and `forever` sits there too: `([ n -- n! | rec 13 ])`. Rules sit on the items: `([ x u:..31 -- y ])`. Older examples below may use the earlier form.

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

**The law.** Every word has exactly one stack effect `( in -- out )`. It's the same on every path through the word. At every call and every jump, the stack supplies what the target needs. When the law holds, a program that starts with enough items **can never underflow either stack, and it always leaves the depth its effect predicts.**

This is the foundation for the other laws. Memory bounds and constant time both need to know what sits in each stack slot, and this law establishes that the slots are well-defined.

The executable version is `stack_check.py`, with tests in `test_stack_check.py` and a cross-check against the HAL model in `fuzz_stack_check.py`.

---

## 1. What it checks: the compiled code

The checker reads the **compiled HAL code space**, which is what actually runs. It doesn't read the Forth source. A bug in the Forth compiler can therefore only produce code that fails this check. It can never produce a wrong program that passes. See the trust boundary in `design-decisions.md`.

Code built at run time with `D … ;` lives in the same code space, so it's checked the same way.

## 2. Why one pass is enough

The HAL design from draft 1 makes this simple:
- **A word body is straight-line code with exits**, and it has no merge points. So the checker walks it once, left to right, adding up effects.
- **Words can only reference earlier words, or themselves.** Checking in definition order means every target's effect is already known.

The state while scanning a word:
- `d`: the current stack height, relative to the height on entry
- `m`: the lowest height reached so far (0 or below)

Applying an effect `(i, o)` at height `d`:
```
m := min(m, d − i)       the i items must exist
d := d − i + o
```

When the word exits at `(d, m)`, its effect is `( −m -- d − m )`.

Worked example, `:t { R } + ;`:

| step | d | m |
|---|---|---|
| start | 0 | 0 |
| `{` (1,0) | −1 | −1 |
| `R` (0,1) | 0 | −1 |
| `}` (0,1) | 1 | −1 |
| `+` (2,1) | 0 | −1 |
| `;` | | effect **( 1 -- 1 )** |

The word only touches the top item: it doubles it. That corrected my own test, which had wrongly expected `( 2 -- 2 )`.

## 3. Rules by construct

| Construct | Rule |
|---|---|
| ordinary character | apply its `(i, o)` from the table in `stack_check.py`, which follows §5 of the HAL spec |
| call to word c | apply c's effect, then continue |
| `;` | record an exit. Anything after it is unreachable. |
| `Jc` (c is another word) | the path's exit effect is "the state so far, then c's effect". Nothing after it runs. |
| `Uc` | pop the flag. The jump side records an exit as `Jc` does; the fall-through side continues. |
| `Jw` / `Uw` to itself (a loop) | **the stack height must be back to exactly the entry height (d = 0).** Then each pass leaves the stack as it found it. The lowest point reached before the jump adds to the word's input count. |
| non-tail self-call (true recursion) | **needs a declared effect** (§4). The checker uses the declaration at the call, then checks that the body matches it. |
| calling or jumping to a word that never returns | that path ends there, but the callee's inputs must be on the stack (see below) |
| `X` (execute an address taken from the stack) | **rejected for now**. The target isn't known statically (§6). |

**All exits must agree.** Every exit must change the depth by the same net amount (`out − in`). The word's input count is the largest any path needs. A path that uses fewer items leaves the extra ones untouched, so taking the maximum is safe.

**Words that never return** (every exit is a self-loop, as in a main loop) get the effect *diverges*, rather than an error. Their loop must still keep d = 0 on each pass.

**A word that never returns still takes inputs (fixed 2026-12-03, red-team issue #2).** Its effect is *diverges with n inputs*: n is the most its body takes from the stack, at its loop backs and wherever it enters another word that never returns. Two checks follow:
- **A declared input count must cover n:** `:fg ([ -- | forever ]) _ " Jfg ;` takes two items and is refused (*declared ( 0 -- 0 ) but body needs 2 input(s)*).
- **Every caller must supply n:** calling, tail-jumping or `U`-jumping to such a word counts its n inputs against the stack at that point, like any callee's inputs.

Before this fix, both were skipped: a word that never returns could pop an empty stack and still pass, and Value ranges then crashed trusting it. law1.hal does the same, recording n in its input table.

## 4. Declared effects: the declaration's items

A comment directly after `:c` in the form `( a b -- c )` is read as the declared effect, counting the names on each side of `--`.
- **The net must match** what the body does.
- **The declared input may be wider** than the body needs. Extra items just pass through, so `( a b -- a b )` is fine for a word that does nothing.
- **A declaration is required for non-tail self-calls**, and optional everywhere else. When present, it becomes a checked promise and no longer just a comment.

## 5. Evidence

- **Unit tests:** every example program from the HAL tests passes with the effect you'd expect: abs, if/else/join, factorial, sum, copy, and scoped words. Deliberately broken words are rejected with a clear message:
  - paths that leave different depths
  - loops that grow or shrink the stack on each pass
  - a wrong declaration
  - recursion without a declaration
  - `X`
- **Cross-check against the HAL model:** 4,000 random words, including ones with conditional exits.
  - For the 2,780 the checker accepted: given at least `in` items, the model never underflowed, and it always left exactly `depth − in + out` items.
  - For straight-line words, giving one item fewer than `in` always underflowed, so the input count is exact, not padded.
  - The other 1,220 were rejected as inconsistent, mostly paths with different depths.

## 6. Known limits (Draft 0)

1. **`X` is rejected.** Supporting it needs typed execution tokens: every address stored in a table must belong to words with the same declared effect. That suits jump tables and callbacks, and it's a natural next step.
2. **The return stack** isn't tracked by this checker. Its balance is already enforced by the translator. `R` and `}` can't underflow, and the depth is zero at every exit.
3. **Stack overflow** (running out of stack space) needs a *maximum depth* analysis, not just the net effect. The DAG-plus-self-loops call graph makes the maximum easy to compute, except for non-tail recursion, which needs a bound on recursion depth. That's planned as an extension of this law.
4. **Top-level code** runs during translation, before checking. In this design that's build-time code, not part of the checked product.
5. **The checker itself is trusted**, so it's kept small, at about 150 lines of logic. Eventually it should be rewritten in HAL and checked by the framework itself, the same path planned for the Forth compiler.
