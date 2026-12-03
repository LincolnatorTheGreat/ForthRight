# Verified Forth — Kernel Word Specs: Stack, Arithmetic, Memory (RISC-V)

This is milestone 1 from `trusted-surface-riscv.md`: a before/after spec for each hand-written kernel word in the stack, arithmetic and memory groups. The machine code is copied from `fs/xcomp/riscv/kernel.fs`, with the `ppush,` and `ppop,` macros from `fs/asm/riscv.fs` expanded inline.

**Status:** these specs are *tested*, not *proven*. `check_specs.py` (also in this project) steps each word's instructions through a small RV32 model and checks the spec on 20,000 random and edge-case inputs per word. That includes checking that no other register and no other memory cell changed. Every word passed. Proving them for *all* inputs against the official Sail RISC-V model is the next step.

---

## Notation

**Registers**

| Name | RISC-V | Role |
|---|---|---|
| W | x4 | top of stack (TOS), kept in a register |
| PSP | x3 | parameter stack pointer; points at the *second* item |
| RA | x1 | return address |
| x10, x14 | — | scratch registers (may be destroyed) |
| x0 | — | always reads 0 |

**Memory** is written `m[addr]`, one 32-bit cell, little-endian.

**Stack picture**, left = deeper, right = top:

```
  ... c   b   a
          │   └─ W
          └───── m[p]        (p = PSP)
  c = m[p+4], and so on downward
```

**Each spec has four parts:**

- `PRE` must be true before the word runs.
- `POST` is guaranteed afterwards.
- `CLOBBERS` lists registers left holding garbage.
- **Frame rule:** every register and memory cell not mentioned in POST or CLOBBERS is unchanged. The test script checks this too.

**Stack-region conditions.** The parameter stack has no hardware bounds check, so the specs state the bounds themselves:

- `ROOM(k)`: at least k free cells below p (`p − 4k ≥ PS_bottom`). Needed by words that grow the stack.
- `DEPTH(k)`: at least k items below W (cells `p … p+4(k−1)` are inside the stack region). Needed by words that read deeper items.

All arithmetic is mod 2³². `&` `|` `^` `~` are bitwise AND, OR, XOR, NOT. `s(x)` means "x read as signed".

---

## Group A: stack shuffles

### `dup` ( a -- a a )
```
addi x3,x3,-4
sw   x4,0(x3)
ret
```
- **PRE:** W=a, PSP=p, ROOM(1)
- **POST:** W=a, PSP=p−4, m[p−4]=a
- **CLOBBERS:** none

### `drop` ( b a -- b )
```
lw   x4,0(x3)
addi x3,x3,4
ret
```
- **PRE:** W=a, PSP=p, m[p]=b, DEPTH(1)
- **POST:** W=b, PSP=p+4
- **CLOBBERS:** none
- **Note:** without DEPTH(1), `drop` happily reads the cell above the stack top. Nothing stops underflow.

### `swap` ( b a -- a b )
```
lw   x10,0(x3)
sw   x4,0(x3)
addi x4,x10,0      ; mv W,x10
ret
```
- **PRE:** W=a, PSP=p, m[p]=b, DEPTH(1)
- **POST:** W=b, PSP=p, m[p]=a
- **CLOBBERS:** x10 (it ends up holding b)

### `over` ( b a -- b a b )
```
addi x3,x3,-4
sw   x4,0(x3)      ; this pair is "dup"
lw   x4,4(x3)
ret
```
- **PRE:** W=a, PSP=p, m[p]=b, DEPTH(1), ROOM(1)
- **POST:** W=b, PSP=p−4, m[p−4]=a, m[p]=b
- **CLOBBERS:** none
- **Note:** this is "dup, then reach one cell deeper". Its proof can reuse the `dup` proof, so it's the first example of composition.

### `rot` ( c b a -- b a c )
```
lw   x10,0(x3)     ; x10 := b
sw   x4,0(x3)      ; m[p] := a
lw   x4,4(x3)      ; W := c
sw   x10,4(x3)     ; m[p+4] := b
ret
```
- **PRE:** W=a, PSP=p, m[p]=b, m[p+4]=c, DEPTH(2)
- **POST:** W=c, PSP=p, m[p]=a, m[p+4]=b
- **CLOBBERS:** x10

---

## Group B: two-input arithmetic and logic

All of these share one shape: pop the second item into x10, combine it with W, return.

```
lw   x10,0(x3)
addi x3,x3,4
<OP> x4, …
ret
```

- **Common PRE:** W=a, PSP=p, m[p]=b, DEPTH(1)
- **Common POST:** PSP=p+4, W = result below
- **Common CLOBBERS:** x10 (it ends up holding b)

| Word | Effect | OP instruction | W after |
|---|---|---|---|
| `+` | b a -- n | `add x4,x4,x10` | b + a |
| `-` | b a -- n | `sub x4,x10,x4` | b − a (operand order matters) |
| `and` | b a -- n | `and x4,x4,x10` | b & a |
| `or` | b a -- n | `or x4,x4,x10` | b \| a |
| `xor` | b a -- n | `xor x4,x4,x10` | b ^ a |
| `lshift` | b u -- n | `sll x4,x10,x4` | b << u |
| `rshift` | b u -- n | `srl x4,x10,x4` | b >> u (logical: zeros shift in) |

**Extra PRE for `lshift` and `rshift`: u < 32.** On RISC-V, `sll` only looks at the low 5 bits of u, so shifting by 32 really shifts by 0. The HAL doc calls a shift over 31 *undefined*, because x86 behaves differently. The verified subset should keep the u < 32 precondition so the spec means the same thing on every CPU.

### `invand` ( b a -- n )
```
xori x4,x4,-1      ; W := ~a
j    and           ; tail-jump into "and"
```
- **PRE:** same as `and`
- **POST:** W = b & ~a, PSP=p+4
- **CLOBBERS:** x10
- **Note:** `invand` doesn't return on its own; it jumps into `and`. Its proof is "one instruction, then whatever `and` guarantees". That's composition done directly in the machine code.

---

## Group C: one-input tests

### `bool` ( n -- f )
```
sltu x4,x0,x4      ; W := (0 < W unsigned) ? 1 : 0
ret
```
- **PRE:** W=n
- **POST:** W = 1 if n ≠ 0, else 0
- **CLOBBERS:** none

### `not` ( n -- f )
```
sltiu x4,x4,1      ; W := (W < 1 unsigned) ? 1 : 0
ret
```
- **PRE:** W=n
- **POST:** W = 1 if n = 0, else 0
- **CLOBBERS:** none

**Note:** Dusk's "true" is **1**, not −1 as in ANS Forth. The spec has to pin this down, because any word that uses a flag as a bit mask depends on it.

---

## Group D: memory

### `@` ( a -- n )
```
lw x4,0(x4)
ret
```
- **PRE:** W=a, a is 4-aligned, a is readable memory
- **POST:** W = m[a]
- **CLOBBERS:** none

### `c@` ( a -- c )
```
lbu x4,0(x4)
ret
```
- **PRE:** W=a, a is readable memory
- **POST:** W = byte at a, zero-extended (0–255)
- **CLOBBERS:** none

### `!` ( n a -- )
```
lw   x10,0(x3)     ; x10 := n
addi x3,x3,4
sw   x10,0(x4)     ; m[a] := n
lw   x4,0(x3)      ; drop
addi x3,x3,4
ret
```
- **PRE:** W=a, PSP=p, m[p]=n, m[p+4]=c, DEPTH(2), a is 4-aligned and writable, and **a lies outside the stack cells p and p+4**
- **POST:** m[a]=n, W=c, PSP=p+8
- **CLOBBERS:** x10

### `c!` ( n a -- )
Same as `!`, except `sb x10,0(x4)` replaces `sw`.
- **PRE:** same as `!`, but no alignment needed
- **POST:** byte at a = n & 0xFF, the other 3 bytes of that cell unchanged, W=c, PSP=p+8
- **CLOBBERS:** x10

**Two notes on memory words:**

- **Aliasing.** The "a lies outside the stack cells" precondition on `!` exists because if a points into the stack, the store and the following `drop` interact. Specs for memory-writing words always need a *separation* condition like this. It's the main idea behind *separation logic*, which is worth reading about when you choose a proof tool.
- **Misalignment.** On RISC-V, a misaligned `lw`/`sw` may trap, or the firmware may emulate it slowly. It's implementation-defined, so the verified subset just requires alignment.

---

## Group E: encoding helpers (used by the compiler)

### `hibits` ( n -- h )
```
srli x14,x4,11
srli x4,x4,12
andi x14,x14,1
add  x4,x4,x14     ; W := (n >> 12) + bit11(n)
ret
```
- **PRE:** W=n
- **POST:** `(h << 12) + s(n & 0xFFF) = n` (mod 2³²), and 0 ≤ h ≤ 2²⁰. In words: h is the upper value a `lui`+`addi` pair needs to build n, already corrected for `addi` sign-extending its 12-bit immediate.
- **CLOBBERS:** **x14**

### `?>12b` ( n -- f )
```
srai x4,x4,11      ; arithmetic shift: keeps the sign
addi x4,x4,1
andi x4,x4,-2      ; clear bit 0
ret
```
- **PRE:** W=n
- **POST:** W = 0 if −2048 ≤ s(n) ≤ 2047 (n fits a signed 12-bit immediate); otherwise W is **some nonzero value**, not necessarily 1
- **CLOBBERS:** none

---

## Findings: places where the code and the docs disagree

Finding these is a big part of what writing specs is for.

1. **`hibits` clobbers x14, which isn't in the documented temporary list.** `doc/hal.txt` says the RISC-V temporaries are x10, x11, x12, and that interrupt handlers must save exactly those. `hibits` (and parts of `findentry` and `Iimm!`) also use x14. An interrupt handler that follows the doc could have x14 changed under it. The fix is either to add x14 to the documented list or to rewrite those words to avoid it.
2. **`hibits`'s comment understates what it does.** The comment `( n -- n:31-12>>12 )` says "top 20 bits". The code also adds bit 11, which is the right behaviour for a `lui`/`addi` pair. The result can then be 2²⁰, one bit wider than "20 bits". An example is n = 0xFFFFF800. It still works, because `lui` keeps only the low 20 bits and the wrap-around is correct mod 2³². But the true spec is the equation above, not the comment.
3. **The flag returned by `?>12b` isn't a clean 1/0.** Anything that treats it as exactly 1 would be wrong. Today it's only used with `if`, which is fine.
4. **Nothing checks stack bounds.** Every word that grows or reads the stack relies on ROOM and DEPTH. The verified core either proves those preconditions hold at every call site, or adds bounds checks.
5. **The shift range differs by CPU.** RISC-V defines shifts of 32 and more, but the HAL calls them undefined because of x86, so the portable spec has to be the stricter one.

## Next steps

- **Prove, not just test:** replace the random tests with proofs over all inputs against the Sail RISC-V model, once a proof tool is chosen.
- **Next spec batch:** the control words `exit,` `call,` `relcall,` `execute` and `litn`. These write or jump to code, so their specs need the "code is data" memory model.
