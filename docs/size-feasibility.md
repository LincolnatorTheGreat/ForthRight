# Size and Feasibility Review (2026-12-21)

**The question:** how big will the decided architecture be, in source and in memory, and can it bootstrap, compile and check itself from source on a small microcontroller, or even a Commodore 64?

**Method:** measure what exists (sources, and the native RISC-V build of the walker system: seed → tr.hal → HALforth → ForthRight → decl.fs, arcs.fs, walker.fs), then scale by what the decided architecture adds. **Measured** figures come from the real build, run in the C emulator with an instruction counter. **Estimated** figures are marked, with how they were reached. Treat estimates as ±50%.

---

## 1. What exists today (measured)

### Source

| File | Lines | Bytes |
|---|---|---|
| seed-rv32.hex | 975 (313 instructions, plus tables) | 23,933 |
| tr.hal | 266 | 16,378 |
| halforth.hal | 243 | 14,366 |
| forthright.fs | 494 | 30,803 |
| decl.fs | 365 | 23,128 |
| arcs.fs | 185 | 11,125 |
| walker.fs | 538 | 31,937 |
| law3.fs, law2.fs, parts.fs, law1.hal | 625 | 36,915 (all to retire, D1) |
| arith.fs, prims.fs | 75 | 3,313 |

The walker system's build input is **113.6 KB of source text.** Comments are about 10–15% of it.

### The native build of the walker system

| | Measured |
|---|---|
| Seed code | 1,252 bytes (313 instructions) |
| Native code, inline form | **219,744 bytes**, of which about 22.9 KB is tr.hal itself |
| Emission log | 110,704 bytes (6,015 cells of it declaration text) |
| Data space (HALforth's dictionary, ForthRight's tables, variables) | about 47 KB |
| Definitions | 1,808, of which 784 are helper parts and 1,024 named |
| Log contents | 5,499 operations, 3,713 literals, 2,191 calls, 810 jumps |
| Most frequent operations | fetch 1,174; drop 584; dup 582; store 572; equals 486 |

**Instructions to build, from the seed up:**

| Step | Instructions |
|---|---|
| seed translates tr.hal | 0.63 million |
| tr.hal translates HALforth and the primitives | 7.3 million |
| HALforth compiles ForthRight (30.8 KB) | 27 million |
| ForthRight compiles decl, arcs and walker (66 KB) | 92 million |
| **Whole build** | **127 million** (1.1 s in the emulator) |

So compiling Forthright source costs about **1,400 instructions per byte**. That's slow for a Forth compiler (stage B reads whole definitions, builds helpers, and searches the dictionary), and a place to gain later.

**Checking** wasn't measured natively here. From the model: decl.fs takes 36 million HAL steps for 417 declarations. At about 3 RISC-V instructions per HAL step, that's roughly 250,000 instructions per declaration. **Estimate:** checking a system of this size costs 0.5–1 billion instructions, several times the cost of compiling it.

---

## 2. Code size in each code form (estimated from the measured log)

| Form (D9) | How counted | System code |
|---|---|---|
| **inline** | measured | 197 KB |
| **subroutine-threaded** | estimated: 4 bytes per operation and call; 8 per literal and conditional jump; 12 per definition entry; 4 per return | 95 KB (about 0.49×); about 84 KB with 2-byte compressed calls |
| **subroutine-threaded, as built (2026-12-22)** | measured: the whole native code area after building the walker system, the same measure that gives 220 KB inline | **123 KB (0.56×)**; the seed-built translator is 3,058 words instead of 7,119 inline |
| **token-threaded** | 1.5 bytes per operation, 5 per literal, 3 per call or jump, plus a 4-byte table entry per definition | **45 KB** (about 0.23×) |

**Why 0.56× rather than 0.49×:** the conditional tail jump is still 7 instructions inline, a tail jump 3, and each definition's entry 2. Routines for the conditional test, and tail jumps that land past the target's entry sequence, would close most of the gap.

**Literals are the largest single item:** 3,713 of them, mostly hand-placed variable addresses (`$7…`). Arenas (review §2.3) and a short form for small literals would shrink every form.

---

## 3. The decided architecture (estimated)

**What's added:** Memory safety (regions, footprints, the memory map), the verifier, tags and families, the dataflow balance and graph checks, interface and code hashes with SHA-256, canonical summaries and certificates, modules and per-module dictionaries, the arena primitive, the concurrency kernel (scheduler, rings, latches), and the sane-float library. **What leaves:** law1.hal, law2.fs, law3.fs and parts.fs.

| | Today | Projected |
|---|---|---|
| Source of the self-hosting system | about 131 KB (excluding retiring checkers) | **about 220–260 KB** |
| Definitions | 1,808 | about 3,500–4,500 |
| Native code, inline | 220 KB | about 400–480 KB |
| Native code, subroutine-threaded | (95 KB) | **about 190–230 KB** |
| Native code, token-threaded | (45 KB) | **about 90–110 KB** |
| Instructions to compile from source | 127 million | about 300–400 million |
| Instructions to compile and check everything | about 0.6–1.1 billion | **about 2.5–5 billion** |

### Memory needed to rebuild and check from source

What must be in RAM at once, with the log **streamed** (D3):

| Item | Size | Notes |
|---|---|---|
| Code of the compiler and checker | 90–230 KB by code form | 0 RAM if run from flash in place (XIP) |
| Summaries of words later code may call | **the largest variable** | today 96 bytes per word; with hashes kept off-chip (written out as certificates), about 100 bytes |
| Dictionary | about 30 bytes per name | today 28.6 KB for 969 names |
| Checker scratch (nodes, trail, interning) | about 32–64 KB | released per word |
| Log ring | 4–8 KB | the largest group of a parent and its parts |
| Stacks | about 8 KB | |

**Summaries decide whether small chips can do it.** Kept for every named word, the projected system needs about 240 KB of them. **Modules shrink that:** once a module is frozen and certified, later modules can only call its *exports*, so only exports' summaries need to stay. Internal summaries are released by sliding the exports' summaries down to the module's base, the same move as the growable hash table. With perhaps a quarter of words exported, summaries drop to about **60–100 KB**. The same goes for internal names in the dictionary.

**Peak RAM to rebuild and check everything from source:**

| Code form | Code in RAM | Code run from flash |
|---|---|---|
| token-threaded | about 250–350 KB | about 160–240 KB |
| subroutine-threaded | about 350–470 KB | about 160–240 KB |

---

## 4. Feasibility by target

| Target | CPU | RAM | Verdict |
|---|---|---|---|
| **CH32V003** | RV32EC, 48 MHz | 2 KB | **Runs small prebuilt programs only.** Self-hosting is impossible. |
| **ESP32-C3** | RV32IMC, 160 MHz | 400 KB (about 300+ usable) | **Feasible:** token-threaded, with module-trimmed summaries. Compile and check everything in about **2–8 minutes** token-threaded, about 1–2 minutes subroutine-threaded (at roughly 100 million instructions per second inline). |
| **RP2350** | Hazard3 RV32 cores, 150 MHz | 520 KB | **Feasible, with room** in any code form. |
| **ESP32-S3/C6 with PSRAM, STM32H7** | various | 1–8 MB | **Comfortable.** |
| **Commodore 64** | 6510, about 1 MHz, 8-bit | 64 KB | see §5 |

**Source text** (about 250 KB) comes in over the UART from a host, or from flash, so it needn't be in RAM.

---

## 5. The Commodore 64

**What it has:** a 6510 (a 6502 variant) at about 1 MHz, 8-bit, with three registers, a 256-byte hardware stack and a fast "zero page"; 64 KB of RAM with the ROMs banked out; no multiply instruction. Expansions such as the REU add 256 KB to 16 MB of banked RAM, moved by DMA.

**The core cost: 32-bit cells on an 8-bit CPU.** Every cell operation is four byte operations. W, PSP, RSP and A live in the zero page. A 32-bit add is about 25–30 cycles; a fetch through a pointer about 40; a multiply in software runs to hundreds or thousands of cycles. With dispatch, **estimate about 80 cycles per HAL operation, about 12,000 HAL operations per second.**

**What fits and how long it takes:**

| Task | Memory | Time (estimated) |
|---|---|---|
| **Running prebuilt programs** | token-threaded code is small; fits easily | as fast as an 8-bit Forth with 32-bit cells: fine for control, games, tools |
| **The compiler alone** (seed, tr.hal, HALforth, ForthRight), compiling from source, no checking | about 40 KB token-threaded, plus dictionary: **fits in 64 KB**, tightly | about **2–3 hours** for the whole system |
| **Compile and check everything** | needs the summaries and checker together, **well beyond 64 KB**: only with an REU of 512 KB or more | about **1–2 days** |

**Also needed:** a 6502 port, meaning a new seed with 8-bit templates (or routines, under subroutine threading, using `JSR`) and a port block for the C64's hardware. That's per-port work like any other, with nothing in the language changing.

**Conclusion for the C64:** running Forthright programs is natural; Forth has a long history on the machine. Self-compiling the compiler is possible, slowly. Self-checking needs a memory expansion and is a stunt, not a workflow. The 32-bit cell, chosen for proofs and portability, is what makes it slow on an 8-bit CPU.

---

## 6. Conclusions

1. **The goal holds for 32-bit microcontrollers with about 300 KB of RAM or more,** such as an ESP32-C3 or RP2350. They can rebuild and check the whole system from source in minutes, using token or subroutine threading, a streamed log, and module-trimmed summaries.
2. **The biggest memory item is summaries,** not code. Releasing internal summaries when a module is frozen is what brings self-checking within reach of small chips. It should be part of the module design.
3. **The biggest time item is checking,** several times the cost of compiling. The compiler itself is also slow, at about 1,400 instructions per source byte, which is worth improving.
4. **Literals are the largest part of the code,** mostly hand-placed addresses. Arenas and a short literal form shrink every code form.
5. **A Commodore 64 can run Forthright and compile it,** slowly; checking needs an REU and about a day.

**To make these estimates firmer:** measure checking natively (the walker on its own log), and measure token threading once it is built (subroutine threading is measured above).
