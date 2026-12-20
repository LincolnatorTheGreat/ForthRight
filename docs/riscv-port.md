# RISC-V port, step 1: the emitter table and native images (2026-12-19)

The plan (design-decisions, 2026-12-19):
1. a Python cross-emitter that turns the model's compiled code into a bare-metal RISC-V image;
2. the checkers ported to Forthright, running natively;
3. the on-target translator, written in HAL and compiled once by the cross-emitter.

Per port, only the **emitter table** is trusted: the machine-instruction templates for each HAL operation, each one a small proof against Sail.

## What's built

| File | What |
|---|---|
| `rv_emit.py` | `EMIT`, the emitter table: RISC-V templates for every HAL operation, with holes for literals and targets. Also the runtime (64/32 division, `Lz`, UART in and out, hex printing), the boot driver, and the ELF writer. |
| `rv32.py` | a small RV32IM assembler, so building an image needs no external toolchain. `li` is always `lui` + `addi`, so a literal's code has a fixed size. |
| `rv_emu.py` | a small RV32IM emulator, for testing in workspaces without QEMU |
| `rv_image.py` | the command line: `python3 rv_image.py prog.hal WORD inputs… -o out.elf` |
| `test_rv.py` | the tests (below) |

**Running it:** `qemu-system-riscv32 -machine virt -bios none -nographic -kernel out.elf`. The image runs the word on the given inputs, prints the stack top first in hex, and exits QEMU through its test device (status 0). Exit status 2 means an operation a target doesn't have yet.

## Design

- **Registers** follow DuskOS's map: W = x4, PSP = x3, RSP = x2, A = x5, scratch x10–x15.
- **x9 holds the base of HAL memory.** HAL addresses are abstract, and the spec leaves the memory map to each port. So every memory access adds x9, and a HAL address names the same cell natively as in the model. PSP itself is a real address; `Sx` and `Sd` convert.
- **Memory is preloaded:** the image carries the model's memory after translation (at `0x80100000`, 1 MB), so variables, tables and the emission log are in place. Code sits at `0x80000000`.
- **Calls:** a word's entry saves x1 on the return stack, and `;` reloads it. A tail jump undoes the entry first, so the return stack holds what the model's holds, including `{ }` values above return addresses.
- **Not on a target yet:** `X` (refused by the laws anyway), the `T` operations and code addresses. Those belong to the on-target translator in step 3.

## Tests (`test_rv.py`)

- **Our assembler against llvm-mc:** every template and the runtime give identical bytes (265 instructions), plus `li` edge cases.
- **Every HAL operation,** native against the model, on edge and random values (480 runs). Data memory is compared as well as the stack.
- **61 random programs** with calls, a counted loop, the return stack and memory: native equals the model.
- **Arenas natively:** three items pushed through `Sx`, moved to a second arena and popped back, order kept.
- **law1.hal, the HAL Law 1 checker, run natively** on five programs gives the same results as in the model. The first real checker running as native code.

## Next

- A batch driver: one image runs a word over a table of inputs and prints every result, so QEMU fuzzing runs at native speed without a reboot per case.
- Step 2: the checkers in Forthright.
