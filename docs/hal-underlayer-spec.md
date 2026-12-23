# Forthright HAL Underlayer — Draft 1 Spec

This is the bottom layer of the verified Forth. It's a tiny per-CPU translator that reads **one character at a time** and emits native code for each one, built like Quarter Forth. The Forth kernel is written in this HAL text and runs as the native code it produces.

`hal_model.py` is this spec in executable form, with tests in `test_hal_model.py`. When this document and the model disagree, the model is the reference and the document should be fixed.

**Spellings are only spelling.** Since 2026-11-24 the HAL has 13 single-character operations and 8 prefix tables (§5), and lowercase letters are reserved as user-name prefixes. The emission log and content hashes store **fixed opcode numbers** (`OPCODES` in `hal_model.py`, append-only), never characters. So reassigning a character changes no hash, and `test_merkle.py` checks this. On 2026-11-23, over `V`→`O`, emit `O`→`.`, and rshift `\`→`>`.

**Changes since draft 0:** IF/ELSE/THEN and BEGIN/UNTIL/AGAIN/WHILE are gone. In their place: tail calls (`J`), conditional tail calls (`U`) and a branchless select (`C?`). Code space is now **write-once**, meaning there are no forward branches and nothing is ever patched. Names bind statically and may be redefined, so helpers can reuse short names (`B … E` scopes, added in draft 1, were removed on 2026-12-20). `{ }` balance is checked at translation time.

---

## 1. Layering and what gets proven

```
  Forth kernel (HAL text)        proven ONCE against §3 (the abstract machine)
  ───────────────────────────
  HAL abstract machine (§3)      the contract; this document plus hal_model.py
  ───────────────────────────
  per-CPU translator             proven PER CPU: each emitter's output
  (dispatch loop + emitters)     implements its character's §5 semantics
```

**The per-CPU proof:** for every character, the machine code its emitter writes changes the CPU state exactly the way §5 says that character changes the abstract state. The CPU state is mapped to the abstract state by the register mapping in §8.

**Why it composes:** each character is translated on its own, with no optimization across characters, and **emitted code is never modified afterwards**. Every jump goes to an address that already exists when the jump is emitted. So each character's bytes are final the moment they're written, and any sequence of proven characters is proven.

**Reuse after unloading.** Modules unload newest-first (abstract-machine-study §19), so a code arena's space can be written again by a later load. Each load's code is still write-once for as long as it is loaded. A port must flush the instruction cache after reuse (`fence.i` on RISC-V), as it does after a hot swap.

## 2. Speed model

> **Code forms (decided 2026-12-21, architecture-review.md D9).** A port emits one of three forms, with the same meaning, log and hashes:
> - **subroutine-threaded, the default:** each HAL operation is one call to that operation's routine (a literal is a call to a `lit` routine followed by the value). Code is about a third the size, reading it back to HAL is a lookup per call, and each port proves each routine once plus one generic "write a call to routine k" step, so the translator's proof shrinks. Each operation costs a call and a return.
> - **inline,** chosen explicitly per word for performance-critical code: each operation's template is copied in place, as described below.
> - **token-threaded:** the code is the HAL text itself, run by a small dispatch loop in the seed that looks each character up in the direct character table and calls its routine instead of emitting it. The smallest form and the slowest; it needs an instruction-pointer register, and calls between token-threaded words push it on the return stack.
>
> **Built 2026-12-22 (subroutine-threaded and inline):**
> - Every operation that isn't the translator's own (and not `X`, which calls through the link register itself) is a routine in the seed: its template, then a return. Its entry is a call to the routine.
> - A literal is a call to the seed's `r_lit` followed by the value cell; `r_lit` pushes the cell at its return address and returns past it. `#` short literals use the same form on RISC-V.
> - Every word's return is one jump to the seed's shared `r_ret`.
> - Each entry ends with an inline form: a word count (0 when the entry's own words are already inline) and the words. **`^` before `:` marks the next definition inline** (provisional spelling): its operations, literals and return use the inline forms. `^` inside a definition is error 39. It isn't logged, so log and hashes are the same either way.
> - The port's literal filler (`p_lit`) fills either form: it looks at the first word it is given.
> - Calls, jumps, conditional jumps and the entry sequence have one form so far.
> - Token threading isn't built yet.
>
> The rest of this section describes the inline form.

- **The table lookup happens only while translating.** A compiled word is straight native code: each HAL character becomes 1–4 inline instructions. A user character becomes a native `call`, and `J`/`U` become native jumps.
- **The top of the stack lives in a register (W).**
- **Loops cost nothing extra.** A tail-recursive loop is one jump per pass, exactly like BEGIN/AGAIN, and it never grows the return stack.
- **The cost:** no merging of adjacent characters into one instruction, and slightly more small words, since branch arms and join points become words. The extra calls only happen when entering a loop or conditional, not on every pass.

## 3. Abstract machine state

| Part | Meaning |
|---|---|
| `W` | top of the parameter stack (TOS), kept in a register |
| `PSP` | parameter stack pointer. It points at the **second** item. The stack grows downward. |
| `RSP` | return stack pointer. Return addresses *and* `{ }` values share this stack. |
| `A` | address register, for fast sequential memory access |
| data memory | byte-addressed; cells are 32-bit **little-endian** |
| code space | **append-only**, written only by emitters. Not readable by checked programs: native bytes differ per CPU. See the note below. |
| input stream | HAL source. The translator *and* `Ik` (key) read from the same stream. |
| output stream | written by `Ie` (emit) |
| translator state | DHERE and CHERE, the name table, the `{ }` counter, the current mode |

**Stack depth:** `(PS0 − PSP) / 4`. W counts as an item once depth is at least 1.

**Regions** (each port chooses its own addresses). *Under review (architecture-review.md §2.3): these fixed regions predate arenas and modules, and are to become the kernel module's arenas.*

| Region | Model address | Notes |
|---|---|---|
| SYSVARS | `0x100` | `+0` = DHERE, `+4` = CHERE, `+8` = LOGHERE, `+c` = definition count (read-only copies); `+10`, `+14` = where names are looked up and bound (writable, 2026-12-23): 0 means the translator's own table; otherwise a routine called with `X` as `( c -- a )` or `( c a -- )` with the name's first character, which reads the rest of the name itself. HALforth puts its dictionary there when it takes over the input |
| Emission log | `0x80000`–`0xC0000` | readable; written only by the translator (see `emission-log.md`) |
| Data space | `0x1000`–`0x80000` | the only memory `!` `MB` `MW` `A!` `AB` `T,` may write. **Starts as zero**, except for the starting values declared in the log (`@A+N:=v`). On hardware this is a per-port boot duty: start-up code, or the image loader. |
| Stacks | 64 KiB each | |

**Code is never data.** Only the fixed, verified emitters write executable memory, so every instruction the system ever runs came out of a verified emitter. On microcontrollers without memory protection, this is a precondition on stores, enforced by the checker.

**Writing vs. reading code.** The essential rule is about *writing*. Reading is restricted for a different reason: portability of meaning. The native bytes in code space differ per CPU. If a checked program could read them, its behaviour could depend on the port, which would break "proven once against this spec, correct on every CPU". So:
- **`seeHAL` reads the translator's emission log.** That's the append-only HAL text of every definition, the same on every CPU, and freely readable.
- **`see`** (Forth-level) builds on the log plus Forth names.
- **A per-port `see-native`** may read raw code bytes, for debugging a port. Checked programs either can't use it, or must treat its result as an unknown value.

## 4. Translation rules

- **Whitespace** does nothing. **`( … )`** is a comment: skipped, and never logged.
- **`([ … ])`** is a **declaration**. It's never emitted as code, but it *is* copied into the emission log, which is how the checkers see it. Its text is everything between `[` and `]`, unparsed.
  - Right after `:c`, it's that word's declaration: `:f ([ a b -- c ]) + ;`.
  - Between definitions, it's a **program-wide** declaration, such as a memory rule.
  - Anywhere else inside a definition, it's a translation error.
  - It's an ordinary comment that starts with `[`, so it can't contain `)`, just as a comment can't. The translator needs one character of lookahead.
  - **The text inside is read only by the checkers.** The translator and compiler copy it unparsed. The grammar the checkers use:
    ```
    items  --  items   [ |  tags ]
    item:  name          any value                    x   n   cell
           rule          a range or a RANGE name      0..31   u32
           name:rule     both; the rule may be cell   sh:0..31   a:cell   y:i8
    number: $hex, #decimal, or plain decimal; a sign goes first: -$80 +#127
    range: lo..hi, either end may be left out. A bound written with + or -
           makes it signed (two's complement): -128..+127, +0..+$7fffffff.
    tags:  rec N   dec N   forever   a:keep   memory rules @addr+len:rule @addr+len:=v  (@$2000..$200f:..9)
    ```
    - **Stack effects counts every item,** typed or not, and stops at a lone `|`.
    - **A bare `cell` is a plain name,** as in Forth stack comments. Alignment is written `a:cell`, or inside a RANGE.
  - **Program-wide declarations:** memory rules (`@$2000:0..9 @$2000:=0`), and named ranges: `range u32 0..$ffffffff`. In Forthright that's `RANGE u32 ([ 0..$ffffffff ])`.
- **At top level**, each item is emitted to a scratch area, run, and discarded. `; J U { } Sr` aren't allowed at top level.
- **`:c … ;`** defines a word and binds the name `c` to it. The name is bound *at the colon*, so the body can call or jump to itself.
- **`[ … ]`** inside a definition: the characters between the brackets are emitted to scratch and run once, at `]`.
- **Names bind statically, and may be redefined** (2026-12-20; `B … E` scopes removed). A call, jump or `'` resolves the name when it is translated, to the definition bound at that moment, and a later `:c` rebinds the name for what follows. So helpers with short names can be reused freely: every earlier caller keeps the helper it was compiled with. Hiding names, with enforcement, is the job of ForthRight's modules. `B` and `E` are ordinary name characters.
- **Short literals (built 2026-12-22):** `#` followed by exactly two digits from `0123456789JKLMNO` is a one-byte literal, 0..255, zero-extended: `#1O` is 31. It replaces the 10-digit decimal form below. Text inside `hal0:` bodies is Forthright, not raw HAL, so there `#` stays decimal. `seeHAL` writes the short form whenever a value fits; the log records the value either way, so hashes don't change. Each port emits it with its own short template (on RISC-V, one `addi`).
- **Literals (fixed width, 2026-12-19):** `$` followed by exactly 8 digits from `0123456789JKLMNO` (`$0000001O` is 31), or `#` followed by exactly 10 decimal digits (`#0000000031`). Each hex digit's value is the low nybble of its character code, so the HAL seed decodes a digit with one AND and never looks for where a literal ends. The model refuses any other character in a literal (conventional `a`–`f` included), since the seed would silently misread it. Tools write literals with `hexlit` and `declit` (hal_model.py); `hal_literal_convert.py` converted text in the old form (removed on 2026-12-21; in git history).
- **Whitespace is only cosmetic in raw HAL.** Every item is self-delimiting: an operation is one character or a prefix and one, a name one or two, and a literal a fixed width. Space, tab, CR and LF are skipped; nothing else counts as a separator.
  - **A decimal literal above 4294967295 is a translation error.** It's never cut down to its low 32 bits.
  - Forthright and declarations use the same forms, plus plain decimal with no prefix.
- **Names of user words** are either:
  - **one character** that isn't a kernel character or a lowercase letter: the digits, `H V \`, and the characters freed by the prefix tables, such as `K G P Y F Q D Z W R & | ^ ~ > ? / , .`;
  - **or two characters: a lowercase letter, then any printable character.** `:sq`, `:a(`, `:x#`. Lowercase letters are only ever name prefixes.
  - That's about 2,400 two-character names plus about 37 single ones. Redefinition recycles names.
- **Kernel characters can never be rebound.** An unknown name, or an unknown entry after a prefix, is a translation error.
- **Prefixes.** `S N L C M A I T` are **prefix characters**. A prefix is never an operation by itself: it means "look up the next character in this prefix's own table". There is **one level only**: no entry is itself a prefix. So the translator stays a pure table lookup, at most two deep. The same goes for name prefixes.

### Translation-time checks
- **Jump targets must exist.** The name after `J`, `U` or `'` must already be bound.
- **`{ }` balance.** A word body has no internal branches, only exits, so the translator keeps a running count. `}` and `Sr` need the count to be at least 1. The count must be exactly 0 at every `J`, `U` and `;`. This guarantees that the top of the return stack is the caller's return address whenever control leaves the word.
- **No nesting.** No definitions inside definitions.

**Retired 2026-12-19:** `Sd` (depth), `Nd` (um/mod) and `Lz` (clz). **Retired 2026-12-22:** the high-on-top `Nm` and `Nc` (opcodes 11, 12), replaced by low-on-top forms (57, 58). Retired opcodes are never reused; `clz` and `um/mod` are Forthright words in `arith.fs`.

## 5. Operations: 13 single characters and 8 prefix tables (33 kernel characters)

The spellings are provisional; the semantics and the fixed opcode numbers are what matter. The log and hashes use opcodes, so a spelling can change without changing any hash. Stack pictures read deepest to top. **f** is a flag: exactly 1 or 0.

### Single characters: the most frequent operations
| Char | Effect | Meaning | Precondition |
|---|---|---|---|
| `"` | a -- a a | dup | |
| `_` | a -- | drop | |
| `%` | a b -- b a | swap | |
| `O` | a b -- a b a | over | |
| `{` | a -- (R: -- a) | >r | inside a definition |
| `}` | -- a (R: a --) | r> | inside a definition |
| `+` `-` | a b -- n | add, subtract | |
| `@` | a -- n | fetch cell | a aligned and readable |
| `!` | n a -- | store cell | a aligned, in data space |
| `=` | a b -- f | f = 1 if a = b | |
| `<` | a b -- f | f = 1 if a < b, unsigned | |
| `X` | addr -- | execute (call) addr | addr is a definition entry |

### `S` stack
| | Effect | Meaning |
|---|---|---|
| `Sn` | a b -- b | nip |
| `Sr` | -- a (R: a -- a) | r@ (inside a definition; counted in the `{ }` balance) |
| `Sp` | k -- x | **read the return stack k cells down** (opcode 56, 2026-12-22), without removing anything: `#00 Sp` is r@. A helper part reads its parent's saved values below its own return address. The checkers refuse it until the one-run checker can check it per group (checker-review.md P6). |
| `Sx` | D -- | **exchange stacks** (opcode 55): spill W onto the current data stack, swap PSP with the cell at D, reload W from the stack now current. The same operation switches into an arena and back out. A stack that isn't current is a pointer, held in its descriptor cell, to its top item's cell. Depth (§3) is measured on the main stack, so it isn't defined while an arena is switched in. Checked code writes `lit D Sx` (stack-arenas-study.md §11). |

### `N` numbers
| | Effect | Meaning | Precondition |
|---|---|---|---|
| `N*` | a b -- n | multiply, low 32 bits | |
| `Nm` | a b -- hi lo | **um\***: full 64-bit unsigned product, **low cell on top** (opcode 57; the high-on-top form, opcode 11, retired 2026-12-22) | |
| `Nc` | a b -- carry sum | **um+**: add with carry-out (0/1), **sum on top** (opcode 58; opcode 12 retired) | |
| `N/` | a b -- rem quot | unsigned divide | b ≠ 0 |

### `L` logic and bits
| | Effect | Meaning | Precondition |
|---|---|---|---|
| `L&` `L\|` `L^` | a b -- n | and, or, xor | |
| `L~` | a -- n | invert | |
| `L<` | a u -- n | shift left | u ≤ 31 |
| `L>` | a u -- n | shift right, logical | u ≤ 31 |
| `Ls` | a u -- n | shift right, arithmetic | u ≤ 31 |
| `Ll` `Lr` | a u -- n | **rotate** left, right. The amount is taken mod 32, so any u is defined. | |

### `C` compare and select
| | Effect | Meaning | Precondition |
|---|---|---|---|
| `Cs` | a b -- f | f = 1 if a < b, **signed** (two's complement) | |
| `C?` | a b f -- x | **select:** x = a if f = 1, b if f = 0 | f is exactly 0 or 1 |

`C?` doesn't branch. It builds a mask m = −f, which is all ones or all zeros, and computes `b ^ ((a ^ b) & m)`. Both cases take identical time, so it's the tool for choices involving secret data.

`Cs` was added for speed. The software alternative costs about 20 RISC-V instructions against 1 native `slt`.

### `M` memory: lowercase fetches, uppercase stores
| | Effect | Meaning | Precondition |
|---|---|---|---|
| `Mb` | a -- c | fetch byte | readable |
| `MB` | c a -- | store byte | in data space |
| `Mw` | a -- n | **fetch 16 bits**, little-endian | a even, readable |
| `MW` | n a -- | **store 16 bits** (the low half of n) | a even, in data space |

### `A` the A register
| | Effect | Meaning | Precondition |
|---|---|---|---|
| `A>` | a -- | A := a | |
| `A<` | -- a | push A | |
| `A@` | -- n | n := cell at A, A += 4 | aligned, readable |
| `A!` | n -- | cell at A := n, A += 4 | aligned, in data space |
| `Ab` | -- c | **byte** at A, A += 1 | readable |
| `AB` | c -- | byte at A := c, A += 1 | in data space |
| `Ac` | -- n | cell at A; **A doesn't move** | aligned, readable |
| `AC` | n -- | cell at A := n; **A doesn't move** | aligned, in data space |
| `A+` | n -- | A := A + n | |

A is the address register: a pointer kept out of the data stack, for walking a buffer (`A@ A! Ab AB` move it on) or as the base of a structure (`Ac AC` with `A+`). This follows DuskOS, whose Forth level uses A the same way while `@ !` take their address from the stack. Byte access at A without moving it is `A< Mb` and `A< MB`: as cheap as a dedicated operation would be, so there isn't one.

### `I` input and output
| | Effect | Meaning |
|---|---|---|
| `Ik` | -- c | next input character. At end of input: `$ffffffff`. |
| `Ie` | c -- | emit a character |

### `T` the translator, at run time. This is how the Forth compiler is built.
| | Effect | Meaning |
|---|---|---|
| `Td` | -- addr | start an unnamed definition at CHERE |
| `Tl` | n -- | compile literal n |
| `Tr` | addr k -- | compile a reference to addr: k=0 call, k=1 tail-jump, k=2 conditional tail-jump, k=3 push its address (the run-time form of `'c`, logged as a reference, since the address is port-specific) |
| `Th` | c -- | compile one HAL character through the translator, exactly as if it came from source text. A prefix character waits for the next `Th` to complete it. Not allowed for `: ' $ # ( [ ] B E J U ^`, and **not for a name** (2026-12-23): a name's end can't be known one character at a time, so calls, jumps and addresses go through `Tr`, and literals through `Tl`. |
| `Tw` | addr len -- | **declaration**, the run-time form of `([ … ])`. Right after `Td`, before any code, it's that definition's declaration. With no definition open, it's a program-wide declaration. |
| `T,` | n -- | data comma |
| `T$` | -- addr | SYSVARS address |
| `Tu` | a -- | give back main code space from `a` on, for unloading the newest module (2026-12-23): only outside every definition, and `a` between where main code started and CHERE (error 40). The log isn't rewound: it is the record. Opcode 59. The checkers refuse it for now |

`Tl`, `Tr` and `Th` need an open definition: either a `Td … ;` built at run time, or a source definition being worked on from inside `[ ]`. The same `{ }` balance rule applies to run-time definitions.

### Control and structure: single characters, read by the translator
| Char | Effect | Meaning |
|---|---|---|
| *name* | | **call** that user word |
| `;` | | **return**. Ends the definition. |
| `Jc` | | **tail-jump** to word c. Nothing is pushed, so when c returns it returns to *our* caller. |
| `Uc` | f -- | **conditional tail-jump**: jump to c if f = 0, otherwise fall through. f may be any value; zero means jump. |
| `'c` | -- addr | address of word c. The value is port-specific, so the log records it as a reference. |
| `:c` | | start a definition bound to name c |
| `$hex` `#dec` | | literal: `$0000001O`, `#0000000031` |
| `[ … ]` | | run code once during translation |
| `( … )` `([ … ])` | | comment; declaration |

**There are no forward branches.** Every target is a word that already exists, or the word being defined.

**The call graph is a DAG plus self-loops.** A word can only reach words defined before it, or itself. Mutual recursion is impossible. That makes stack-depth and termination arguments much simpler: only self-loops need a termination argument, and only non-tail self-calls grow the return stack.

## 6. Idioms

**One-armed conditional:** the exit path is a word defined first.
```
:ng $0 % - ;                          negate
:ab " $80000000 L& $0 = Ung ;         abs: if negative, become ng; otherwise return as is
```

**IF x ELSE y THEN z:** the join point and the else-arm become words, defined in reverse order.
```
  :rz $64 + ;                         z: the rest (shared by both paths)
  :ey $1 L> Jrz ;                     y: else-arm, then become rz
  :hx " $1 L& Uey $3 N* Jrz ;         test; if false become ey; else x, then become rz
```
Later definitions may reuse the names `rz` and `ey`; `hx` keeps the ones it was compiled with.

**Loop = a word that tail-jumps to itself.** Its exit is a word defined earlier.
```
:dx _ ;                               exit: drop the counter
:f1 " Udx " { N* } $1 - Jf1 ;         ( acc n -- n! )
:f! $1 % Jf1 ;                        ( n -- n! )  set up acc=1, then become f1
```
At the `Jf1` point, the stack must have the same shape as when `f1` was entered. That's the loop invariant, and it's a simple static check.

**Choosing a value:** no jump at all.
```
:mx O O % < C? ;                      unsigned max ( a b -- max ), constant time
```

### What this means for the Forth layer above
If the Forth language keeps the familiar `IF … ELSE … THEN` syntax, its compiler has to **read a whole definition before emitting it**. It then emits the pieces bottom-up: join points first, then the arms, then the head. Forth definitions are short, so buffering one is cheap. This compiler is written once, in HAL, and proven once.

## 7. Preconditions = proof obligations

The model checks these while running. **The real translator emits no runtime checks**, so a program's proofs (or the law checker) must show that they never happen:
- stack underflow and overflow, on both stacks
- misaligned cell access
- a store outside data space
- a shift by more than 31 (rotations take any amount)
- division by zero
- a 16-bit access at an odd address
- a select flag that isn't 0 or 1
- `X` or `Tr` on something that isn't a definition entry

These are **checked by the translator instead**, so they can't occur in translated code: `{ }` balance, jump targets existing, definition structure.

## 8. RISC-V translator sketch

Register mapping: W = x4, PSP = x3, RSP = x2, A = x5. x10 and x11 are scratch.

Each definition has two entry points:
- the **call entry**, at the prologue
- the **jump entry**, which is the call entry plus the size of the prologue. `J` and `U` target it, so that a tail jump doesn't save the return address a second time.

| HAL | Emitted RISC-V |
|---|---|
| `:` prologue | `addi x2,x2,-4 ; sw x1,0(x2)` (8 bytes) |
| `;` | `lw x1,0(x2) ; addi x2,x2,4 ; jalr x0,0(x1)` |
| user word | `jal x1,<call entry>` |
| `Jc` | `jal x0,<jump entry>` |
| `Uc` | `mv x10,x4 ; lw x4,0(x3) ; addi x3,x3,4 ; bne x10,x0,+8 ; jal x0,<jump entry>` |
| `C?` | `lw x10,0(x3) ; lw x11,4(x3) ; addi x3,x3,8 ; sub x4,x0,x4 ; xor x10,x11,x10 ; and x10,x10,x4 ; xor x4,x10,x11`. The result is b ^ ((a ^ b) & mask). There are no branches, so it runs in constant time. |
| `"` | `addi x3,x3,-4 ; sw x4,0(x3)` |
| `+` | `lw x10,0(x3) ; addi x3,x3,4 ; add x4,x4,x10` |
| `Nm` | `lw x10,0(x3) ; mulhu x11,x10,x4 ; mul x4,x10,x4 ; sw x11,0(x3)` |
| `Nc` | `lw x10,0(x3) ; add x4,x10,x4 ; sltu x11,x4,x10 ; sw x11,0(x3)` |
| `Cs` | `lw x10,0(x3) ; addi x3,x3,4 ; slt x4,x10,x4` |
| `Lr` | with the bit-manipulation extension (Zbb): `lw x10,0(x3) ; addi x3,x3,4 ; ror x4,x10,x4`. Without it: two shifts and an or, with the amount masked to 5 bits. |

Every jump goes **backward to a known address**. The conditional is a fixed `bne` over one `jal`, so nothing is patched. `jal` reaches ±1 MiB. A system bigger than that would need a long-jump form, which is still fixed-size and unpatched.

## 9. Open questions

1. ~~Endianness~~ **decided:** little-endian everywhere, including the cell order of wide values (abstract-machine-study §22).
2. ~~Errors in the real translator~~ **decided:** print an error code and halt (tr.hal lists the codes).
3. **Limits:** scratch-area size and the name table.
4. **Code bigger than 1 MiB:** add a long-jump form when needed.
5. **Interrupts:** designed on 2026-12-21 (abstract-machine-study §20): a kernel latch per interrupt, handlers as threads, and port-block entries for traps, the interrupt controller and the timer. Still to do here: each emitter's scratch registers must be documented, since the trap entry saves them (the x14 lesson from Dusk).
6. **The select flag:** the precondition "f is 0 or 1" is a proof obligation. An alternative is to have `C?` accept any nonzero value, at the cost of two more instructions to normalize it.
7. **Future performance avenue, not adopted: keep the top two stack items in registers.** A well-known Forth speed-up when a CPU has registers to spare: W holds the top and a second register holds the next item, so `swap`, `over`, `+` and the like touch memory less. It's a **per-port register-allocation choice**. The HAL semantics, the emission log, opcodes, hashes and every law are about the abstract stack and don't change. What changes per port is each emitter's native code and its PRE/POST proof. Ports with few registers keep the one-register layout. Deferred: functionality and proof integrity come first. If adopted, swap there becomes a register-register swap. Use a move through a scratch register, not XOR swap: no faster on in-order cores, slower on out-of-order cores, and it adds an "operands are different registers" side condition to the proof.
