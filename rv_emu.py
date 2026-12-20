"""A small RV32IM emulator, enough to run rv_emit images in tests here.
QEMU is the real target; this exists so the cross-emitter can be checked
against the HAL model in this workspace. It models the 16550 UART's transmit
side and the SiFive test device, and stops on anything it doesn't know."""
import struct
from rv_emit import CODE_AT, MEM_AT, UART, FINISHER

M32 = 0xFFFFFFFF


class EmuError(Exception):
    pass


def sx(v, bits):
    v &= (1 << bits) - 1
    return v - (1 << bits) if v >> (bits - 1) else v


class RV:
    def __init__(self, code, mem, extra=()):
        self.code, self.mem = bytearray(code), bytearray(mem)
        self.extra = [(a, bytearray(b)) for a, b in extra]   # more segments: (address, bytes)
        self.x = [0] * 32
        self.pc = CODE_AT
        self.out = []
        self.status = None

    def region(self, a, n):
        if CODE_AT <= a and a + n <= CODE_AT + len(self.code): return self.code, a - CODE_AT
        if MEM_AT <= a and a + n <= MEM_AT + len(self.mem): return self.mem, a - MEM_AT
        for base, buf in self.extra:
            if base <= a and a + n <= base + len(buf): return buf, a - base
        raise EmuError('access outside memory: %#x' % a)

    def load(self, a, n, signed=False):
        if a == UART + 5: return 0x60                     # transmitter always ready
        if a % n: raise EmuError('misaligned %d-byte load at %#x' % (n, a))
        buf, o = self.region(a, n)
        v = int.from_bytes(buf[o:o + n], 'little')
        return sx(v, 8 * n) & M32 if signed else v

    def store(self, a, n, v):
        if a == UART: self.out.append(chr(v & 0xFF)); return
        if a == FINISHER:
            self.status = (v & 0xFFFF, v >> 16); return
        if a % n: raise EmuError('misaligned %d-byte store at %#x' % (n, a))
        buf, o = self.region(a, n)
        buf[o:o + n] = (v & ((1 << (8 * n)) - 1)).to_bytes(n, 'little')

    def run(self, limit=10_000_000):
        x = self.x
        steps = 0
        while self.status is None:
            steps += 1
            if steps > limit: raise EmuError('step limit')
            ins = self.load(self.pc, 4)
            op, rd, f3 = ins & 0x7F, (ins >> 7) & 31, (ins >> 12) & 7
            rs1, rs2, f7 = (ins >> 15) & 31, (ins >> 20) & 31, ins >> 25
            a, b = x[rs1], x[rs2]
            npc = self.pc + 4
            v = None
            if op == 0x33:
                if f7 == 1:
                    if f3 == 0: v = a * b
                    elif f3 == 3: v = (a * b) >> 32
                    elif f3 == 5: v = M32 if b == 0 else a // b
                    elif f3 == 7: v = a if b == 0 else a % b
                    else: raise EmuError('M op %d' % f3)
                else:
                    sub = f7 == 0x20
                    v = {0: (a - b) if sub else (a + b), 1: a << (b & 31), 2: int(sx(a, 32) < sx(b, 32)),
                         3: int(a < b), 4: a ^ b, 5: (sx(a, 32) >> (b & 31)) if sub else (a >> (b & 31)),
                         6: a | b, 7: a & b}[f3]
            elif op == 0x13:
                imm = sx(ins >> 20, 12)
                if f3 == 1: v = a << rs2
                elif f3 == 5: v = (sx(a, 32) >> rs2) if f7 == 0x20 else (a >> rs2)
                else: v = {0: a + imm, 2: int(sx(a, 32) < imm), 3: int(a < (imm & M32)),
                           4: a ^ (imm & M32), 6: a | (imm & M32), 7: a & (imm & M32)}[f3]
            elif op == 0x03:
                addr = (a + sx(ins >> 20, 12)) & M32
                v = {0: lambda: self.load(addr, 1, True), 1: lambda: self.load(addr, 2, True),
                     2: lambda: self.load(addr, 4), 4: lambda: self.load(addr, 1),
                     5: lambda: self.load(addr, 2)}[f3]()
            elif op == 0x23:
                imm = sx(((ins >> 25) << 5) | ((ins >> 7) & 31), 12)
                self.store((a + imm) & M32, {0: 1, 1: 2, 2: 4}[f3], b)
            elif op == 0x63:
                imm = sx(((ins >> 31) << 12) | (((ins >> 7) & 1) << 11) | (((ins >> 25) & 63) << 5)
                         | (((ins >> 8) & 15) << 1), 13)
                take = {0: a == b, 1: a != b, 4: sx(a, 32) < sx(b, 32), 5: sx(a, 32) >= sx(b, 32),
                        6: a < b, 7: a >= b}[f3]
                if take: npc = (self.pc + imm) & M32
            elif op == 0x37: v = ins & 0xFFFFF000
            elif op == 0x17: v = self.pc + (ins & 0xFFFFF000)
            elif op == 0x6F:
                imm = sx(((ins >> 31) << 20) | (((ins >> 12) & 0xFF) << 12) | (((ins >> 20) & 1) << 11)
                         | (((ins >> 21) & 0x3FF) << 1), 21)
                v = npc; npc = (self.pc + imm) & M32
            elif op == 0x67:
                v = npc; npc = (a + sx(ins >> 20, 12)) & ~1 & M32
            else:
                raise EmuError('unknown instruction %#010x at %#x' % (ins, self.pc))
            if v is not None and rd: x[rd] = v & M32
            self.pc = npc
        return steps


def run_image(code, mem, limit=10_000_000):
    """-> (printed stack, top first, as ints; exit status; raw output)."""
    m = RV(code, mem)
    m.run(limit)
    text = ''.join(m.out)
    items = [int(t, 16) for t in text.split()]
    return items, m.status, text, m
