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
- **the portable core:** reading characters, the dispatch, names, definitions, scopes, `[ ]`, comments and declarations, the emission log, the translation-time checks. The same text on every CPU.
- **the port file (`tr-rv32.hal`):** the emitter table as data (machine words per HAL operation), and two small words that fill holes: a literal into `lui` + `addi`, and a branch offset into `jal`. **Per port, this file is what's trusted**, the same thing rv_emit.py's `EMIT` is now.

What each piece is, in machine terms:

| Piece | Natively |
|---|---|
| Code space | a region of machine memory. The translator writes instruction words into it through HAL stores at addresses outside data space. It is the only program allowed to (it is the emitter). |
| A definition's address (`'c`, `Td`) | its machine address. The spec already says this value is port-specific, and the log records references by definition number, so no checker sees it. |
| Names | a direct table: one cell per one-character name (128), and per lowercase prefix × second character (26 × 128). One load to look a name up. |
| Scopes `B … E` | an undo log: binding a name inside a scope records the old value; `E` puts them back, then re-binds the scope's last definition. The same result as the model's saved copy of the whole table. |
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

## 4. Decisions taken (reversible)

- Code addresses are machine addresses (the spec allows it).
- The translator writes code space through HAL stores outside data space. It is exempt from Memory safety's data-space rule because it is the emitter, verified with the port, not by the laws.
- `X` natively includes `fence.i`.
- The cross-emitter builds the first tr.hal image. That's a bootstrap convenience until the seed exists (step 5), never something trusted: the fixed point (step 4) and the seed comparison (step 5) check it.
