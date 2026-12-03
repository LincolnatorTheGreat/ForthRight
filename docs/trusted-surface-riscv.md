# Verified Forth — Trusted Surface Map (DuskOS, RISC-V target)

First sketch of what would have to be formally verified, taken from the DuskOS source in this project (`duskos.tar.gz`). RISC-V was picked as the target because it has an official formal ISA model (Sail), no flags register, and a small, regular instruction encoding.

## 1. The big finding: the HAL is a code generator, not a set of runtime words

Dusk's HAL ("Harmonized Assembly Layer") is a **portable assembler**. Words like `+,` `@,` `br,` don't *do* an add, fetch or branch when they run. They **write RISC-V machine code** into memory at `HERE`. (The trailing comma is the Forth convention for "compile something into the dictionary".)

```
code bi1+ ( n n -- n+1 n+1 )  1 i) +,  1 PSP) +n,  exit,
```

Running that line emits roughly `addi x4,x4,1 / lw ... / addi ... / sw ... / ret`.

What this means for verification:

- Proving a HAL word correct is a **compiler-correctness proof**: *for every operand this word accepts, the bytes it emits, run under RISC-V semantics, do what the HAL spec says.*
- The good news is that each HAL instruction word is a small, bounded function from (operand bitfield) to (1–4 machine instructions). The input space is finite: about 25 instruction words × a handful of operand modes. That's a lot of cases, but they're mechanical and could even be checked exhaustively.
- The opaque 32-bit operand (`i)`, `m)`, `&)`, `dir)`, `8b)`, `16b)`, `signed)`, `+)`) is a packed bitfield. That's easy to formalize, since it's just bit masks, the way you'd think about a G-code word's address and value.

## 2. Layers and size (RISC-V port)

| Layer | File | Lines | Role |
|---|---|---|---|
| Assembler | `fs/asm/riscv.fs` | 211 | Turns `addi) x3 x3 -4 3p) ,)` into instruction encodings |
| Kernel | `fs/xcomp/riscv/kernel.fs` | 537 | ~65 words hand-written in RISC-V asm: stack ops, `@ !`, the parser, dictionary lookup, the `:` compiler, boot |
| HAL, common part | `fs/xcomp/hallo.fs` + `riscv/hallo.fs` | 90 | Operand constructors/modifiers, `if then begin while` |
| HAL, instructions | `fs/xcomp/riscv/hal.fs` | 242 | The code-generating words `@, +, -, br, ?br, …` |
| Forth core | `fs/xcomp/boot.fs` | 584 | ~240 words built *on* the HAL: `do loop`, `does>`, `case`, `move`, `interpret`, `quit`, units… |
| **Total** | | **~1,660** | Everything else in Dusk is built from these |

For scale: CompCert is about 100k lines of Coq, and Lean's kernel is about 10k lines of C++. Roughly 1,700 lines of Forth and assembly is a genuinely small trusted base.

## 3. Kernel primitives (hand-written asm) and stack effects

Dusk register map on RISC-V: **W = x4** (top of stack, kept in a register), **PSP = x3** (points at the *second* item), **RSP = x2**, A = x5, S = x6. Temporaries that get clobbered: x10, x11, x12.

**Stack and arithmetic.** These are the easy wins to verify first.

| Word | Effect | Notes |
|---|---|---|
| `dup` | a -- a a | `addi x3,x3,-4 ; sw x4,0(x3)` |
| `drop` | a -- | `lw x4,0(x3) ; addi x3,x3,4` |
| `swap` | a b -- b a | clobbers x10 |
| `over` | a b -- a b a | |
| `rot` | a b c -- b c a | clobbers x10 |
| `+` `-` | a b -- n | |
| `and` `or` `xor` | a b -- n | |
| `invand` | a b -- n | a AND (NOT b) |
| `lshift` `rshift` | n u -- n | Undefined if u > 31 (an x86 limitation the spec inherits) |
| `bool` | n -- f | f = 1 if n ≠ 0 |
| `not` | n -- f | f = 1 if n = 0 |
| `@` `c@` | a -- n | |
| `!` `c!` | n a -- | |
| `hibits` | n -- n' | Upper 20 bits, used for `lui` encoding |
| `?>12b` | n -- f | Does n overflow a 12-bit immediate? |

**Compiler and dictionary.** These are harder because they read and write code and parse text.

| Word | Effect |
|---|---|
| `,` | n -- (writes n at HERE, advances HERE) |
| `alignhere` | -- (aligns HERE to 4 bytes) |
| `litn` | n -- (compiles code that pushes n) |
| `call,` `relcall,` | a -- (compiles a call) |
| `exit,` `pushlr,` `poplr,` `popexit,` | -- |
| `imm,` `loadimm,` `Iimm!` `Jimm!` | encoding helpers |
| `execute` | a -- |
| `word` | -- str |
| `parse` | str -- n? f |
| `parsehex` | a u -- n? f |
| `findentry` | name 'dict -- e-or-0 |
| `entry[]` `code` `create` | dictionary building |
| `:` `;` `[` `]` | the compiler itself |
| `run1` `main` | interpreter loop and boot |
| `stack?` | -- (errors if the stack has underflowed) |

## 4. HAL instruction words (code generators)

All of these have the effect `( op -- )`. They consume an operand and emit code.

- **Data:** `@, @!, le@, be@, u@, @+, -@,`
- **Arithmetic and logic:** `+, -, swap-, *, /mod, <<, >>, lrot, rrot, &, |, ^,`
- **Source-only:** `testz, +n, !n, dropz,`
- **Control:** `br, brr, ?br, if, ?brz, ?brnz, ifz, ifnz, bool, br! exit,`
- **Range:** `fill[], move[], []=,` and their byte versions. These use fixed registers and take no operand.

Operand constructors and modifiers, each `( … -- op )`: `W) A) S) PSP) RSP) i) m) sys) +) W>) A>) S>) &) dir) 8b) 16b) 32b) signed)`

## 5. Hazards a verifier has to model

1. **Code is data.** `br!` patches branch instructions after they're written, and `,` and `litn` write code that runs later. The semantics need one memory that holds both code and data, not a Harvard model. RISC-V also needs `fence.i` between writing code and running it.
2. **No stack-bounds checks.** `dup` will happily write below the parameter stack, and `stack?` only catches underflow, and only when it's called. Every spec needs a precondition like *"PSP − 4 is still inside the PS region"*, or the verified subset adds checks.
3. **Clobbered temporaries.** x10–x12 are trashed by many words. Each spec must say exactly which registers are preserved. Dusk's docs already do this informally with the `*A*` tag ("preserves A").
4. **The Z flag is emulated.** RISC-V has no flags, so the HAL fakes one. The "promises Z" contract must be stated precisely: which instruction sets it, and what may come between that instruction and the branch that reads it.
5. **Branch range.** Conditional branches are limited to ±1 MiB (21 bits). That's a precondition on `if,` and the words built on it.
6. **Undefined behaviour.** Shifts by more than 31, alignment of `@,` on PSP/RSP, and 8/16-bit access on 32-bit arrays (endianness). The verified subset should either forbid these or give them definitions.
7. **Runtime metaprogramming.** `IMMEDIATE`, `does>`, `execute`, `to`/`value`, and `realias` (which re-points existing words) all break static stack-effect inference. These are prime candidates to exclude from the verified core.

## 6. The bootstrap problem ("trusting trust")

Dusk builds a bare-metal RISC-V image by **cross-compiling from Dusk running on a C virtual machine**: `posix/vm.c`, 815 lines of C, compiled by GCC. If you verify only the source, GCC, vm.c and the cross-compiler are all still trusted.

**Recommended approach: verify the output bytes, not the build tools.** This is called *translation validation*. Take the final image, decode each kernel word's machine code, and check it against its register-level spec. A wrong build chain then can't hurt you, because a bad image fails the check. It also suits the project: what gets verified is the actual bits on the metal.

## 7. What a spec looks like: `dup`

The machine code for `dup` on RISC-V, from `kernel.fs` plus the `ppush,` macro:

```
addi x3, x3, -4      ; PSP := PSP - 4
sw   x4, 0(x3)       ; mem[PSP] := W
jalr x0, 0(x1)       ; ret
```

The spec as a Hoare triple:

```
PRE:   W = a,  PSP = p,  p - 4 in PS region
POST:  W = a,  PSP = p - 4,  mem[p - 4] = a,
       all other registers and memory unchanged
```

Proving it means stepping those three instructions through the Sail RISC-V model and checking that POST holds. Every kernel stack word has this same shape, so a few dozen of these make up the first milestone.

## 8. Suggested order of work

1. **Pick the verified subset.** Start with the stack/arithmetic kernel words in §3, plus `exit,` and `call,`. Leave the parser, `does>`, `execute` and `realias` out for now.
2. **Write specs** like §7 for each one, as plain text tables of registers and memory before/after.
3. **Choose the proof tool** for checking those specs against RISC-V semantics. This is the main decision still open.
4. **HAL code generators next:** for each `X,` word and each operand mode, prove the emitted instructions meet the HAL spec.
5. **Then `boot.fs`:** prove the Forth core words correct by composing the verified HAL pieces. This is where stack-effect composition pays off.
6. **Then the checker:** a Metamath-style verifier written in the verified subset.
