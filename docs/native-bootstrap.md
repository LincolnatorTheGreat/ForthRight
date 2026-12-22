# Native Self-Build (2026-12-20)

**Goal:** the system builds itself on bare metal, from source, with no Python anywhere in the chain. Python stays a test oracle only (design-decisions, 2026-12-20). This is the riscv-port.md plan's step 3, moved ahead of the abstract-machine work.

**The chain at the end:**

```
seed (hex, per CPU) --translates--> tr.hal, the HAL translator
tr.hal (native)     --translates--> halforth.hal, then ForthRight and the checkers (through HALforth)
```

## 1. Why it isn't native today

The native port runs translated code but can't translate. The image is made by the Python model translating everything, then `rv_emit.py` turning the model's code list into RISC-V. Seven operations have no native form (`Td Tl Tr Th Tw T, '` and `X`), because they *are* the translator, which only exists in Python.

## 2. The translator in HAL: `tr.hal`

One HAL program, in two parts:
- **the portable core:** reading characters, the dispatch, names, definitions, `[ ]`, comments and declarations, the emission log, the translation-time checks. The same text on every CPU.
- **the port file (`tr-rv32.hal`):** the emitter table as data (machine words per HAL operation), and two small words that fill holes: a literal into `lui` + `addi`, and a branch offset into `jal`. **Per port, this file is what's trusted**, the same thing rv_emit.py's `EMIT` is now.

What each piece is, in machine terms:

| Piece | Natively |
|---|---|
| Code space | a region of machine memory. The translator writes instruction words into it through HAL stores at addresses outside data space. It is the only program allowed to (it is the emitter). |
| A definition's address (`'c`, `Td`) | its machine address. The spec already says this value is port-specific, and the log records references by definition number, so no checker sees it. |
| Names | a direct table: one cell per one-character name (128), and per lowercase prefix × second character (26 × 128). One load to look a name up. |
| Scopes `B … E` | removed 2026-12-20: names bind statically, and redefinition is enough |
| Top-level characters and `[ ]` | emitted into a scratch region, then called. `X` gains a `fence.i` so freshly written code is fetched afresh. |
| Input (`Ik`, and the translator's own reads) | one buffer in memory with a read pointer, shared, as in the model. `$ffffffff` at the end. A board would fill it from the UART. |
| `T` operations | calls into tr.hal's own words, using the ordinary calling convention. |
| Errors | an error number and the input position, printed, then a stop. The same cases as the model's TranslateError, by number. |

## 3. Order of work

1. **A fast emulator here:** a small RV32IM emulator in C, so full native builds can be tested in this workspace (rv_emu.py is too slow for them). QEMU on your workstation stays the real target.
2. **tr.hal and tr-rv32.hal, built by the cross-emitter.** Tested against the model on a corpus of programs, the error cases included:
   - the emission log equal byte for byte;
   - data memory equal, except cells holding code addresses;
   - output and stack equal.
3. **Self-build:** the native image translates halforth.hal, then ForthRight and the checkers, from source. The native checker runs (native.py) switch to images built this way, so the one-minute Python build goes away.
4. **Fixed point:** native tr.hal translates tr.hal; the code must equal what the cross-emitter made, byte for byte. From then on the translator reproduces itself.
5. **The seed:** a minimal translator in hand-written machine code (hex), just enough HAL to translate tr.hal. The seed-built translator must equal the self-built one. **Python then leaves the chain.**

## 4. Status (2026-12-20)

- **Steps 1–3 done.**
  - `rvemu.c` runs native suites here: a native walker shard runs in about 5 s.
  - `tr.hal` and `tr-rv32.hal` translate HALforth, ForthRight, decl.fs, arcs.fs and walker.fs natively in about 0.5 s. The Python model takes 22 s for the same build.
  - The emission log, data memory (apart from code addresses) and the stack equal the model's. That's `test_tr_native.py`, in the quick suite, with 30 error cases agreeing by code.
- **The native suites build their systems on the target** (`native.build_native`). native_law2, native_law3 and native_walker no longer need the Python model's build. Their shard 0 still checks native == model, with the model as the oracle. `NATIVE_FROM_MODEL=1` uses the model's build instead.
- **A change the native build showed was needed:** ForthRight's `[']` compiled a word's address as a plain literal. That put a port-specific number into the emission log, so a word's hash would have differed per CPU. `Tr` gained kind 3: a word's address, logged as a reference, like `'c`. `[']` now uses it.
- **Step 4 done: the fixed point.**
  - The native translator, translating tr-rv32.hal + tr.hal, gives exactly the cross-emitter's code for them: 35,824 bytes, every word equal.
  - That self-built translator was run alone in code space, with the cross-emitted one absent. It translated itself again (identical, relocated) and built the whole walker system with the same emission log.
  - `tm` now takes the main code's address, so a translator can build its successor somewhere else.
- **Next: step 5, the seed.** A minimal translator in hand-written machine code. With it, the cross-emitter is no longer needed for even the first build.

## 5. Decisions taken (reversible)

- Code addresses are machine addresses (the spec allows it).
- The translator writes code space through HAL stores outside data space. It is exempt from Memory safety's data-space rule because it is the emitter, verified with the port, not by the laws.
- `X` natively includes `fence.i`.
- Each definition's code starts with a header word, its definition number, just before the entry. The translator uses it to log references by number; the cross-emitter lays out the same.
- **Preconditions stay unchecked natively,** as everywhere: `Tr` or `X` on an address that isn't a definition is undefined behaviour, which the laws rule out. The model checks them.
- The cross-emitter builds the first tr.hal image. That's a bootstrap convenience until the seed exists (step 5), never something trusted: the fixed point (step 4) and the seed comparison (step 5) check it.

## 6. The seed: decisions (2026-12-20)

- **The seed emits the same code as tr.hal,** from a full emitter table: every HAL operation's template, used or not. The templates are what each port proves, so they should all be plainly present in the one table the seed carries, not added later by tr.hal. A bigger table adds data, not logic: the seed is a lookup on raw character codes either way. The check is direct: the seed's output for tr.hal equals the self-built translator, byte for byte.
- **The hex text is the source of record.** One 32-bit word per line, its mnemonic as a comment. An assembler or disassembler is used only to check the hex against its comments, outside the chain, never to produce it.
- **The seed's subset is syntax, not vocabulary.** tr.hal grows by defining words and using them, which needs nothing new from the seed. Only new syntax (`B E [ ] #`, the `T` operations, the log) would. tr.hal uses none of these today; a test keeps it that way, and the seed gains any of them only if tr.hal needs them.

## 7. The seed, built (2026-12-20)

**The chain now has no Python in it:**

```
seed-rv32.hex  --translates-->  tr.hal  --translates-->  everything else, from memory or the UART
```

- **seed-rv32.hex** is the source of record.
  - It holds 552 instructions (since D9, 2026-12-22): a minimal translator for the syntax tr.hal uses, the port's routines, and a routine per HAL operation for subroutine threading.
  - It holds data: HAL's spelling tables, the full emitter table (every operation's RISC-V template) and the port block.
  - `test_seed.py` checks every instruction against its comment with llvm-mc, independent of our assembler. It checks the tables against the model's.
  - `gen_seed.py` wrote it and is only an authoring aid.
- **tr.hal is fully portable:** tr-rv32.hal is gone. tr.hal meets the machine only through the port block the seed leaves at HAL `$CB800`:

  | Offset | What |
  |---|---|
  | +0 | the machine base of HAL memory |
  | +4 | where main code usually starts |
  | +8 | the scratch code area |
  | +c | routine: fill a literal `( n a -- )`: a call to `r_lit` and its value cell, or an inline lui and addi |
  | +10 | routine: fill a branch `( t a -- f )` |
  | +14 | routine: stop `( code -- )` |
  | +18 | routine: read a character `( -- c )` |

  - The routines are called with `X` and follow HAL's calling convention.
  - Output uses the HAL operation `Ie`, whose template calls the seed's UART routine.
  - The emitter table is at `$CA400`, the spelling tables at `$C8000` and `$C8400`.
- **Input is a stream.** Text placed in memory at HAL `$100000`, ending with EOT, is read from there. If there is none, the translator reads the UART until an EOT, byte 4 or Ctrl-D, keeping what it reads in that buffer so it can look ahead. `Ik` reads the same stream, so HALforth and ForthRight do too.
  - An image is just the seed and tr.hal. Everything else is sent: `python3 tr_native.py out.elf` makes one, then run `qemu-system-riscv32 -machine virt -bios none -nographic -kernel out.elf < source-with-EOT`.
  - Many identical cores can be started and fed different streams.
- **Checked (`test_tr_native.py`):**
  - the model's results on hand cases and 30 errors;
  - HALforth, ForthRight and the walker system: the same log and memory, from memory and over the UART;
  - the fixed point: the translator the seed built, translating its own source, gives the same words (3,058 subroutine-threaded; 7,119 when everything was inline). The only differences are where it was moved: code addresses in literal cells, and the offsets of calls to the seed's routines.
- **What Python still does:** packing the hex and the texts into an ELF, which is a plain copy; and the tests, as an untrusted oracle.

## 8. The direct character table (2026-12-20)

The design from the start: **each character's code is the address of its cell in one table, and the cell is the thing itself.** The first native translator had drifted from that: a class table, then an opcode, then an emitter table indexed by the opcode. It copied the Python model, which keys everything by opcode. Now:

```
D + 4c  (HAL $C8000 + 4c)
  0                     a name: look it up in the name table
  an entry's address    an operation: [opcode, kind, target, count, machine words..., inline count, inline words...]
  a table's address + 1 a prefix: its own 256 cells, indexed by the next character
  a routine + 2         a translation character: tr.hal's routine for it
```

- **Operations and prefixes:** translating `+` is one load and a copy; `L&` is two loads.
- **The opcode in an entry is used only for the emission log,** so the log, and hashes, stay the same on every CPU.
- **The seed fills the operation and prefix cells,** since their contents are machine code. **tr.hal fills the translation characters' cells when it starts** (decision (a)): `$ # ; ' J U [ ]` → its routines.
- **Neither the seed nor tr.hal puts the translator's own syntax in the table:** blanks, `(`, `:`. Each compares the character directly. The seed also compares the five translation characters it needs (`$ ; ' J U`), because it runs before tr.hal has filled their cells.
- The literal, call, jump, return and entry templates have no character. The port block points at them, at +1c..+30.
- **Gone:** the class table, the opcode-indexed emitter table, and in tr.hal the class decoder, the dispatch chain and `si` with its spelling lines. HAL's spelling is now the seed's character table: per CPU, as in the Quarter design.
- **Size:**
  - tr.hal went from 343 to 279 lines, and the translator it makes from 7,119 to 6,333 words.
  - The seed went from 321 to 313 instructions. It lost the class decoding but gained the comparisons for its own characters.
  - The seed's hex has 823 words, 18 fewer.
