# Emission Log (Draft 0)

The translator keeps an **append-only log of everything it emits into code space**, as fixed-size cells in a memory region that programs can read but never write. It has three users:

1. **Checkers written in HAL** read it, because code space itself isn't readable (see "Writing vs. reading code" in the HAL spec).
2. **`seeHAL` and `see`** use it to show definitions.
3. **The Python checkers** can read it too, so the Python and HAL checkers work from the same input.

The model is `hal_model.py`. `program.py` turns either code space or the log into one shared program view, and it also holds `seeHAL`. The tests are in `test_emission_log.py`.

---

## 1. Where it lives

| | |
|---|---|
| Region | `LOG_LO`–`LOG_HI`: `#80000`–`#c0000` in the model. Readable by `@ G F`. **Written only by the translator**: a program store there is a violation, as with code space. |
| `SYSVARS +8` | LOGHERE: the end of the log so far (read-only copy) |
| `SYSVARS +c` | the number of definitions so far |

## 2. Cell format

Every cell is 32 bits. The top 4 bits are the kind, and the low 28 bits are the payload.

| Kind | Payload | Meaning |
|---|---|---|
| `1` DEF | def number (bits 0–19) and the name's first character (bits 20–27; 0 = unnamed `Td` word) | starts a definition record |
| `2` NOTE | byte count n, followed by ⌈n/4⌉ cells of text | a declaration, copied verbatim and not parsed. Right after a DEF, it belongs to that word: `([ … ])` after `:c`, or `W` after `D`. **Outside any definition** (after an END, before the next DEF), it's **program-wide**: a top-level `([ … ])`, or `W` with no definition open. Plain `( … )` comments are never logged. |
| `3` OP | **opcode number** (`OPCODES` in `hal_model.py`) | one simple operation. It's the opcode, not the character, so characters can be reassigned freely. |
| `4` LIT | (unused); the **next cell** is the full 32-bit value | a literal |
| `5` CALL | target def number | call |
| `6` TJ | target def number | tail-jump (`J`) |
| `7` TJZ | target def number | conditional tail-jump (`U`) |
| `8` END | | `;` |
| `9` ADDR | target def number | `'c`: the *address* of a word, recorded by def number |
| `A` NAME2 | a character | the **second character of a two-character name**, right after its DEF. Names are display-only: hashes leave them out, and checkers can skip this cell. |

**References are recorded by definition number, never by name or address.** That one choice is what makes the log easy for checkers:
- **Scopes (`B … E`) and shadowed names disappear.** A checker never needs the name table.
- **The log is the same on every CPU.** Addresses differ per port, and def numbers don't. Even `'c` is logged as a reference (ADDR), not as the port-specific number it pushes at run time.
- **Code built at run time** (`D C Z` `` ` ``) is logged like any other definition, so it's covered automatically. Code run inside `[ ]` is in scratch, not code space, so only what it *compiles* gets logged.

The cost to the trusted translator is small. It appends cells it already knows at each emission, and copies comment bytes without parsing them. **Declarations are parsed by the checkers, not the translator**, which keeps the trusted part small.

**Declared as a variant (decided 2026-12-22, checker-review.md P4).** The kinds above form a variant whose tag is packed into the top 4 bits of an item's first cell, with each kind's length declared once (1 cell; 2 for LIT; 1 + ⌈n/4⌉ for NOTE). Every reader of the log is a family over that variant, instantiated from one generic `walk-log`, so a new kind can't be silently skipped by any reader.

## 3. Faithfulness tests

3,000 random programs, of which 2,641 translated successfully. They mixed definitions with and without stack comments, `B … E` scopes with shadowing, `D`-built words, `'c`, `[ … C ]`, calls, `J`/`U`, and `{ }`.

| Check | Result |
|---|---|
| Words rebuilt from the log (ops, names, comments) are identical to code space | 2,641 / 2,641 |
| Stack effects, Max stack depth and Termination give identical results, or identical error messages, from the log and from code space | 2,641 / 2,641, for every law |
| `seeHAL` text of the log, translated again, reproduces the same log | 626 / 626 eligible programs (no scopes, no `D` words, no `[ ]`, no shadowing) |

The Python checkers were reorganised to take the shared program view. Every earlier test and fuzz count came out exactly the same afterwards, so the reorganisation changed nothing.

## 4. `seeHAL`

`seeHAL` renders the log back as HAL text. A reference whose name was later reused, or that has no name, is written `name#n` so it stays unambiguous:
```
:rz #64 + ;
:ey #1 L> Jrz#0 ;
:hx ([ n -- m ]) " #1 L& Uey #3 N* Jrz#0 ;
:rz ([ -- x ]) #7 ;
D( unnamed #4 ) #5 " N* ;
:tt 'hx X ;
```
In this example the first `rz` was a scope helper, later shadowed by a new `rz`, so references to it show as `rz#0`. Text with `#n` labels is for reading only. Text without them re-translates exactly.

## 5. Next

- **Port `law1.hal` to read the log in place of source text.** It loses its literal and comment modes. It gains scopes, `D` words and tick for free. Its new job is parsing declarations from NOTE cells.
- **`seeHAL` in HAL** is a natural small program to write once the HAL Stack effects checker has been ported, since both walk the same cells.
