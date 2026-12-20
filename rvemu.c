/* rvemu.c -- a small, fast RV32IM emulator for this repository's images.

   QEMU (qemu-system-riscv32 -machine virt) is the real target. This exists so
   full native builds can be tested in workspaces without QEMU, where
   rv_emu.py is far too slow. It runs the same ELF images and models the same
   devices as rv_emu.py:
     UART 16550 at 0x10000000: transmit to stdout; LSR (+5) says the
       transmitter is ready, and data ready while stdin has bytes; RBR (+0)
       reads stdin.
     SiFive test device at 0x100000: 0x5555 passes; (code << 16) | 0x3333 fails.
   Memory is one flat block from 0x80000000. Execution starts at 0x80000000,
   as QEMU's does with -bios none, not at the ELF's entry point. FENCE and
   FENCE.I are no-ops (there are no caches to flush here).

     rvemu image.elf [step-limit]
   Exit status: 0 on pass; the failure code on fail; 100 for an emulator
   error (printed to stderr); 101 at the step limit. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define BASE 0x80000000u
#define SIZE (64u << 20)
#define UART 0x10000000u
#define FINISHER 0x100000u

static uint8_t *mem;
static uint32_t x[32], pc;
static int stdin_byte = -2;          /* -2: not read yet; -1: end of input */

/* RVEMU_DUMP=path: on exit, the first 2 MB of memory (code from 0x80000000,
   HAL memory from 0x80100000) are written there */
static void dump(void) {
    const char *p = getenv("RVEMU_DUMP");
    if (!p) return;
    FILE *f = fopen(p, "wb");
    if (f) { fwrite(mem, 1, 0x200000, f); fclose(f); }
}

static void die(const char *what, uint32_t a) {
    dump();
    fprintf(stderr, "rvemu: %s %#x at pc %#x\n", what, a, pc);
    fflush(stdout);
    exit(100);
}

static int peek_in(void) {
    if (stdin_byte == -2) stdin_byte = getchar();
    return stdin_byte;
}

static uint32_t load(uint32_t a, int n) {
    if (a == UART + 5) return 0x60 | (peek_in() >= 0);
    if (a == UART) { int c = peek_in(); stdin_byte = -2; return c < 0 ? 0 : (uint32_t)c; }
    if (a & (n - 1)) die("misaligned load", a);
    if (a < BASE || a - BASE > SIZE - n) die("load outside memory", a);
    uint8_t *p = mem + (a - BASE);
    if (n == 1) return p[0];
    if (n == 2) return p[0] | p[1] << 8;
    return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24;
}

static void store(uint32_t a, int n, uint32_t v) {
    if (a == UART) { putchar(v & 0xFF); return; }
    if (a == FINISHER) {
        fflush(stdout);
        dump();
        if ((v & 0xFFFF) == 0x5555) exit(0);
        exit((int)(v >> 16) ? (int)(v >> 16) : 1);
    }
    if (a & (n - 1)) die("misaligned store", a);
    if (a < BASE || a - BASE > SIZE - n) die("store outside memory", a);
    uint8_t *p = mem + (a - BASE);
    p[0] = v;
    if (n >= 2) p[1] = v >> 8;
    if (n == 4) { p[2] = v >> 16; p[3] = v >> 24; }
}

static int32_t sx(uint32_t v, int bits) { return (int32_t)(v << (32 - bits)) >> (32 - bits); }

static void load_elf(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { perror(path); exit(100); }
    fseek(f, 0, SEEK_END); long len = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *e = malloc(len);
    if (fread(e, 1, len, f) != (size_t)len) { perror(path); exit(100); }
    fclose(f);
    uint32_t entry, phoff; uint16_t phnum, phsize;
    memcpy(&entry, e + 24, 4); memcpy(&phoff, e + 28, 4);
    memcpy(&phsize, e + 42, 2); memcpy(&phnum, e + 44, 2);
    for (int i = 0; i < phnum; i++) {
        uint32_t *ph = (uint32_t *)(e + phoff + i * phsize);
        if (ph[0] != 1) continue;
        uint32_t off = ph[1], va = ph[2], fsz = ph[4], msz = ph[5];
        if (va < BASE || va - BASE + msz > SIZE) die("segment outside memory", va);
        memcpy(mem + (va - BASE), e + off, fsz);
    }
    (void)entry;
    pc = BASE;          /* as QEMU's virt machine with -bios none: it starts at the base
                           of RAM, whatever the ELF's entry point says */
    free(e);
}

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: rvemu image.elf [step-limit]\n"); return 100; }
    uint64_t limit = argc > 2 ? strtoull(argv[2], 0, 0) : 0, steps = 0;
    mem = calloc(SIZE, 1);
    load_elf(argv[1]);
    for (;;) {
        if (limit && ++steps > limit) { dump(); fflush(stdout); fprintf(stderr, "rvemu: step limit\n"); return 101; }
        uint32_t ins = load(pc, 4), npc = pc + 4, v = 0;
        uint32_t op = ins & 0x7F, rd = ins >> 7 & 31, f3 = ins >> 12 & 7;
        uint32_t rs1 = ins >> 15 & 31, rs2 = ins >> 20 & 31, f7 = ins >> 25;
        uint32_t a = x[rs1], b = x[rs2];
        int wr = 1;
        switch (op) {
        case 0x33:
            if (f7 == 1) {
                switch (f3) {
                case 0: v = a * b; break;
                case 3: v = (uint32_t)(((uint64_t)a * b) >> 32); break;
                case 5: v = b ? a / b : 0xFFFFFFFFu; break;
                case 7: v = b ? a % b : a; break;
                default: die("unknown M op", ins);
                }
            } else {
                int sub = f7 == 0x20;
                switch (f3) {
                case 0: v = sub ? a - b : a + b; break;
                case 1: v = a << (b & 31); break;
                case 2: v = (int32_t)a < (int32_t)b; break;
                case 3: v = a < b; break;
                case 4: v = a ^ b; break;
                case 5: v = sub ? (uint32_t)((int32_t)a >> (b & 31)) : a >> (b & 31); break;
                case 6: v = a | b; break;
                case 7: v = a & b; break;
                }
            }
            break;
        case 0x13: {
            uint32_t imm = (uint32_t)sx(ins >> 20, 12);
            switch (f3) {
            case 0: v = a + imm; break;
            case 1: v = a << rs2; break;
            case 2: v = (int32_t)a < (int32_t)imm; break;
            case 3: v = a < imm; break;
            case 4: v = a ^ imm; break;
            case 5: v = f7 == 0x20 ? (uint32_t)((int32_t)a >> rs2) : a >> rs2; break;
            case 6: v = a | imm; break;
            case 7: v = a & imm; break;
            }
            break;
        }
        case 0x03: {
            uint32_t ad = a + (uint32_t)sx(ins >> 20, 12);
            switch (f3) {
            case 0: v = (uint32_t)sx(load(ad, 1), 8); break;
            case 1: v = (uint32_t)sx(load(ad, 2), 16); break;
            case 2: v = load(ad, 4); break;
            case 4: v = load(ad, 1); break;
            case 5: v = load(ad, 2); break;
            default: die("unknown load", ins);
            }
            break;
        }
        case 0x23: {
            uint32_t ad = a + (uint32_t)sx((ins >> 25) << 5 | (ins >> 7 & 31), 12);
            store(ad, f3 == 0 ? 1 : f3 == 1 ? 2 : 4, b);
            wr = 0;
            break;
        }
        case 0x63: {
            uint32_t imm = (uint32_t)sx((ins >> 31) << 12 | (ins >> 7 & 1) << 11 | (ins >> 25 & 63) << 5
                                        | (ins >> 8 & 15) << 1, 13);
            int take = 0;
            switch (f3) {
            case 0: take = a == b; break;
            case 1: take = a != b; break;
            case 4: take = (int32_t)a < (int32_t)b; break;
            case 5: take = (int32_t)a >= (int32_t)b; break;
            case 6: take = a < b; break;
            case 7: take = a >= b; break;
            default: die("unknown branch", ins);
            }
            if (take) npc = pc + imm;
            wr = 0;
            break;
        }
        case 0x37: v = ins & 0xFFFFF000u; break;
        case 0x17: v = pc + (ins & 0xFFFFF000u); break;
        case 0x6F: {
            uint32_t imm = (uint32_t)sx((ins >> 31) << 20 | (ins >> 12 & 0xFF) << 12 | (ins >> 20 & 1) << 11
                                        | (ins >> 21 & 0x3FF) << 1, 21);
            v = npc; npc = pc + imm;
            break;
        }
        case 0x67: v = npc; npc = (a + (uint32_t)sx(ins >> 20, 12)) & ~1u; break;
        case 0x0F: wr = 0; break;                       /* fence, fence.i */
        default: die("unknown instruction", ins);
        }
        if (wr && rd) x[rd] = v;
        pc = npc;
    }
}
