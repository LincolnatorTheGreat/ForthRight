# Design study: Chuck Moore's FOR … NEXT on the F18A (GA144)

A study for Forthright's counted loops: how Moore's loop works on the F18A, the core of the GA144, what carries over to our design, and what doesn't.

---

## 1. How it works on the F18A

**The loop counter lives in R, the top of the return stack.**
- **`for`** is defined as `push begin`. `push` moves the count from the data stack to R; `begin` marks where the loop starts.
- **`next`:** if R is non-zero, decrement R and jump back to the loop start. Otherwise pop R and fall through.
- **`unext` ("micro-next"):** the same, but it jumps back to slot 0 of the *current instruction word*. An F18A instruction word holds several instructions in slots, so a loop of up to about 3 instructions runs with no instruction fetches at all. colorForth's notes say to prefer it when the loop body fits.

**Shape: test, then decrement, with the test after the body.** At `next`: if R is zero, pop it and fall through; otherwise decrement R and jump back. With a count of 2 the body runs with R = 2, 1, 0, and exits at the third `next`.

**Count semantics:** the test comes *after* the body and stops at zero, so a count of c gives c + 1 passes. colorForth's own checksum example, `0 63 for @+ . + unext`, reads 64 words. To get exactly n passes you pass n − 1. Jeff Fox notes that Pentium colorForth ran N passes while the F18 version runs N + 1, and that a separate word skips the loop when the count is zero.

**The index is rarely used.** Reading it costs `pop dup push`. Moore's style walks memory through A with `@+`/`!+`, so the body needs neither an index nor an address on the data stack. The checksum loop above is the model: a count in R, an address in A, and the data stack free for the work.

**Calls inside the loop** push their return address above the counter and pop it on return, so the counter survives. That's ordinary LIFO behaviour.

Moore introduced FOR … NEXT to avoid the complications of standard Forth's `DO … LOOP` (limit, index, `+LOOP`, `LEAVE`).

## 2. What's different here

**The F18A loop is inline: its body and its back-jump are in the same word as the code around it.** Forthright makes every loop a separate self-jumping helper word, so every word is a single forward pass with no merges (design-decisions.md, 2026-11-24). Two consequences:

1. **The counter can't live in R across the loop.** HAL requires every word to balance its own `{ }`. A counter pushed by the parent sits *below* the helper's return address, and the helper's back-jump must have nothing stashed of its own. So `next`'s trick, a counter in R tested at the jump, has no direct HAL equivalent.
2. **Our `TIMES … END-TIMES` keeps the counter on top of the data stack.** It works, and Termination proves it ends (`dup WHILE … 1- REPEAT`). But the body has to step around the counter: `3 TIMES swap 2 * swap END-TIMES`. On the F18A the data stack stays entirely the body's.

## 3. Insights

1. **Count in one place, address in A, data stack free.** The F18A's best loops touch no index and keep no address on the stack. Our A operations (`@a+ !a+ c@a+ c!a+`) already support the address half. What's missing is somewhere for the count that the body can't disturb.
2. **A loop primitive that bundles "test, decrement, jump" ends by construction.** If the body can't write the counter, the loop must end, with no measure to find and no `dec N` witness to supply. Termination would only need to check that the body leaves the counter alone. That is the strongest idea here for us: termination comes from the structure, not from a proof search or a witness.
3. **Count semantics are a choice with a cost either way.** Testing after the body (c + 1 passes) needs no test on entry, but a count of 0 still runs once, which is a classic source of off-by-one bugs. Testing before it (n passes, `0` runs nothing) costs one test on entry. For a checked system the before-test is the safer default: it matches what Termination already proves for `BEGIN dup WHILE … REPEAT`.
4. **`unext`'s no-fetch loop has no equivalent here,** and doesn't need one. On a conventional CPU a tight loop runs from cache. It matters on the F18A because instruction fetch costs time and energy there.
5. **No `DO … LOOP`.** Moore's experience supports what we've done: a counted loop without limit/index machinery, with indices replaced by A walking memory.

## 4. Options for a Forthright counted loop

| Option | Where the count lives | Ends by construction? | Cost |
|---|---|---|---|
| **A. Data stack** (today's `TIMES`) | on top of the data stack | no: Termination proves it, `dec 1` | body steps around the counter |
| **B. Caller's R stash** | the parent stashes it with `{` before calling the loop helper; a new HAL loop op decrements the value *below* the helper's own return address | yes, if only the loop op touches it | a new HAL operation, and a new cross-word rule the laws must check: every call to such a loop needs a stashed count at the call site |
| **C. A counter register, K** | a new HAL register next to A, with set, read and a "decrement, jump if non-zero" operation | yes, if the body only reads K | one more register per port; nested loops save the outer K on the return stack, balanced inside the parent |
| **D. Memory** | a compiler-allocated variable | no | Termination can't see memory, so termination would need a new kind of proof; recursion would share the variable |

## 5. Built: FOR … NEXT with the count on R (2026-11-26)

> **Update (2026-11-27):** FOR … NEXT is now ForthRight's own primitive structure, no longer two POSTPONE words over BEGIN/WHILE/REPEAT, which are gone. The compiled shape is unchanged. It adds: a read-only count, an automatic `dec 1` witness, and any number of `WHILE` exits (`} % U noop {`). See forthright.md §6e. The POSTPONE version below is kept as history.

**The user's design, which needs no new HAL operation.** The loop word pushes the count to R, runs the body, pops it back, decrements and jumps to itself. The count is on R during the body and on the data stack only for the test and between passes. In ForthRight it's two POSTPONE words:

```
: FOR  ([ -- ]) POSTPONE: BEGIN dup WHILE >r ;POSTPONE ; immediate
: NEXT ([ -- ]) POSTPONE: r> 1- REPEAT drop ;POSTPONE ; immediate
```

`3 FOR 42 emit NEXT` compiles to one loop word, `" Unoop { $2a Ie } $1 - J(self) ;`, called from the word that uses it.

- **Test, then decrement, with the test at the top:** n passes for n, and `0` runs nothing. Decrementing before the test would make 0 wrap round to $ffffffff, the bug Termination caught in `fct`.
- **Why the count can be on R:** the body is compiled *inline*, inside the loop word, between the stash and the unstash. Both are in the same pass, so HAL's per-word `{ }` rule holds and no value crosses a word boundary. That's what makes option B's new HAL operation unnecessary.
- **The body has the data stack to itself,** and `r@` reads the count, n down to 1, as the F18A's index. Nested FOR loops work; each inner count goes on top of the outer one.
- **The checkers prove it with no help:** Termination finds the measure, the count, by itself. Once witnesses are required, FOR can write the `dec 1` witness for every loop it makes, since the count is always in that slot.
- **The rules still apply:** a value saved before FOR can't be used inside it, and the body can't take the count away (`r>` in the body is refused with `?rstack`).

**Decided so far (2026-11-26):**
- **C is ruled out.** More registers make the HAL less portable, and Moore himself, designing the F18A from scratch, put the count on the return stack rather than adding a counter register.
- **D is ruled out.**
- **B as first imagined is unnecessary:** the count goes on R inside the loop word itself (§5), with no new HAL operation and no rule across words.
- **`TIMES` (option A) stays possible** as a user-defined example, but FOR … NEXT is the standard counted loop.

Whichever is chosen, it should be built as a library word (`FOR … NEXT` through POSTPONE or a registered builder), so users can define other counted loops the same way.

## Sources

- colorForth instruction reference: https://colorforth.github.io/inst.htm
- GreenArrays F18A Technology Reference, DB001: https://cartheur.com/docs/support/DB001-221113-F18A.pdf
- Jeff Fox, UltraTechnology blog, on FOR NEXT counts: https://ultratechnology.com/blog
- Anton van der Horst, "Do loops revisited": https://home.hccnet.nl/a.w.m.van.der.horst/forthlectureJ.html
