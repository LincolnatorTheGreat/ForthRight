"""Tiny RV32 stepper: checks each kernel word's machine code against its spec
on random inputs. Instruction sequences transcribed from fs/xcomp/riscv/kernel.fs
+ ppush,/ppop, macros in fs/asm/riscv.fs. x3=PSP x4=W x1=RA x10/x14=temps."""
import random
M = 0xFFFFFFFF
def sx(v, b): v &= (1 << b) - 1; return v - (1 << b) if v >> (b - 1) else v

def run(prog, R, mem):
    for op, *a in prog:
        g = lambda r: 0 if r == 0 else R[r]
        def s(r, v):
            if r: R[r] = v & M
        if op == 'addi': s(a[0], g(a[1]) + a[2])
        elif op == 'xori': s(a[0], g(a[1]) ^ (a[2] & M))
        elif op == 'andi': s(a[0], g(a[1]) & (a[2] & M))
        elif op == 'add': s(a[0], g(a[1]) + g(a[2]))
        elif op == 'sub': s(a[0], g(a[1]) - g(a[2]))
        elif op == 'and': s(a[0], g(a[1]) & g(a[2]))
        elif op == 'or': s(a[0], g(a[1]) | g(a[2]))
        elif op == 'xor': s(a[0], g(a[1]) ^ g(a[2]))
        elif op == 'sll': s(a[0], g(a[1]) << (g(a[2]) & 31))
        elif op == 'srl': s(a[0], g(a[1]) >> (g(a[2]) & 31))
        elif op == 'srli': s(a[0], g(a[1]) >> a[2])
        elif op == 'srai': s(a[0], sx(g(a[1]), 32) >> a[2])
        elif op == 'sltu': s(a[0], int(g(a[1]) < g(a[2])))
        elif op == 'sltiu': s(a[0], int(g(a[1]) < (a[2] & M)))
        elif op == 'lw':
            ad = (g(a[1]) + a[2]) & M; assert ad % 4 == 0, 'misaligned lw'
            s(a[0], mem[ad])
        elif op == 'lbu':
            ad = (g(a[1]) + a[2]) & M; s(a[0], (mem[ad & ~3] >> 8 * (ad & 3)) & 0xFF)
        elif op == 'sw':
            ad = (g(a[1]) + a[2]) & M; assert ad % 4 == 0, 'misaligned sw'
            mem[ad] = g(a[0])
        elif op == 'sb':
            ad = (g(a[1]) + a[2]) & M; w = ad & ~3; sh = 8 * (ad & 3)
            mem[w] = (mem.get(w, 0) & ~(0xFF << sh) & M) | ((g(a[0]) & 0xFF) << sh)
        elif op == 'ret': return
        else: raise ValueError(op)

PUSH = lambda r: [('addi', 3, 3, -4), ('sw', r, 3, 0)]
POP = lambda r: [('lw', r, 3, 0), ('addi', 3, 3, 4)]
RET = [('ret',)]
AND = POP(10) + [('and', 4, 4, 10)] + RET
WORDS = {
 'dup':  PUSH(4) + RET,
 'drop': POP(4) + RET,
 'swap': [('lw', 10, 3, 0), ('sw', 4, 3, 0), ('addi', 4, 10, 0)] + RET,
 'over': PUSH(4) + [('lw', 4, 3, 4)] + RET,
 'rot':  [('lw', 10, 3, 0), ('sw', 4, 3, 0), ('lw', 4, 3, 4), ('sw', 10, 3, 4)] + RET,
 '+':    POP(10) + [('add', 4, 4, 10)] + RET,
 '-':    POP(10) + [('sub', 4, 10, 4)] + RET,
 'and':  AND,
 'or':   POP(10) + [('or', 4, 4, 10)] + RET,
 'xor':  POP(10) + [('xor', 4, 4, 10)] + RET,
 'invand': [('xori', 4, 4, -1)] + AND,
 'lshift': POP(10) + [('sll', 4, 10, 4)] + RET,
 'rshift': POP(10) + [('srl', 4, 10, 4)] + RET,
 'bool': [('sltu', 4, 0, 4)] + RET,
 'not':  [('sltiu', 4, 4, 1)] + RET,
 'hibits': [('srli', 14, 4, 11), ('srli', 4, 4, 12), ('andi', 14, 14, 1), ('add', 4, 4, 14)] + RET,
 '?>12b': [('srai', 4, 4, 11), ('addi', 4, 4, 1), ('andi', 4, 4, -2)] + RET,
}
# spec: (inputs, outputs, extra clobbers). stack lists are bottom..top
def hib(n):  # value needed so (hib<<12) + sext12(n & 0xfff) == n  (lui/addi pair)
    return ((n - sx(n & 0xFFF, 12)) & M) >> 12 if ((n - sx(n & 0xFFF, 12)) & M) >> 12 < (1 << 20) else 1 << 20
SPEC = {
 'dup':  (1, lambda a: [a, a], []),
 'drop': (1, lambda a: [], []),
 'swap': (2, lambda a, b: [b, a], [10]),
 'over': (2, lambda a, b: [a, b, a], []),
 'rot':  (3, lambda a, b, c: [b, c, a], [10]),
 '+':    (2, lambda a, b: [(a + b) & M], [10]),
 '-':    (2, lambda a, b: [(a - b) & M], [10]),
 'and':  (2, lambda a, b: [a & b], [10]),
 'or':   (2, lambda a, b: [a | b], [10]),
 'xor':  (2, lambda a, b: [a ^ b], [10]),
 'invand': (2, lambda a, b: [a & ~b & M], [10]),
 'lshift': (2, lambda a, u: [(a << u) & M], [10]),   # pre: u < 32
 'rshift': (2, lambda a, u: [a >> u], [10]),         # pre: u < 32
 'bool': (1, lambda n: [int(n != 0)], []),
 'not':  (1, lambda n: [int(n == 0)], []),
 'hibits': (1, lambda n: [None], [14]),  # checked separately
 '?>12b': (1, lambda n: [None], []),     # checked separately
}
BASE = 0x1000
def trial(name, ins):
    R = [random.getrandbits(32) for _ in range(32)]; R[0] = 0
    depth = len(ins) + 2
    mem = {BASE + 4 * i: random.getrandbits(32) for i in range(-8, depth + 4)}
    # lay stack: W = top, mem[PSP] = second, mem[PSP+4] = third ...
    rest = ins[:-1][::-1]
    R[3] = BASE
    for i, v in enumerate(rest): mem[BASE + 4 * i] = v
    R[4] = ins[-1]
    R0, mem0 = R[:], dict(mem)
    run(WORDS[name], R, mem)
    n_in, f, clob = SPEC[name]
    out = f(*ins)
    nout = len(out)
    # reconstruct output stack: W top, then mem from PSP upward
    got = [R[4]] + [mem[R[3] + 4 * i] for i in range(nout - 1)] if nout else []
    got = got[::-1]
    assert R[3] == (BASE + 4 * (n_in - nout)) & M, (name, 'PSP')
    if nout and out[0] is not None: assert got == out, (name, ins, got, out)
    for r in range(32):
        if r not in (3, 4) + tuple(clob): assert R[r] == R0[r], (name, 'clobbered x%d' % r)
    # memory: only cells that are part of the output stack may change
    live = {R[3] + 4 * i for i in range(max(nout - 1, 0))}
    for ad in mem0:
        if ad not in live: assert mem[ad] == mem0[ad], (name, 'mem changed', hex(ad))
    return R, got

random.seed(1)
edge = [0, 1, 2, 31, 0x7FF, 0x800, 0xFFF, 0x7FFFFFFF, 0x80000000, M, M - 1, 0xFFFFF800, 0xFFFFF7FF]
for name, (n_in, f, clob) in SPEC.items():
    for t in range(20000):
        ins = [random.choice(edge) if random.random() < .3 else random.getrandbits(32) for _ in range(n_in)]
        if name in ('lshift', 'rshift'): ins[1] &= 31
        R, got = trial(name, ins)
        n = ins[0]
        if name == 'hibits':
            h = R[4]
            assert h <= 1 << 20
            assert (((h & 0xFFFFF) << 12) + sx(n & 0xFFF, 12)) & M == n, ('hibits', hex(n), hex(h))
        if name == '?>12b':
            assert (R[4] == 0) == (-2048 <= sx(n, 32) <= 2047), ('?>12b', hex(n), R[4])
    print('ok', name)

# memory words: @ c@ ! c!
for t in range(20000):
    a = BASE + 4 * random.randrange(20, 40); v = random.getrandbits(32)
    R = [random.getrandbits(32) for _ in range(32)]; R[0] = 0; R[3] = BASE; R[4] = a
    mem = {BASE + 4 * i: random.getrandbits(32) for i in range(-4, 44)}; mem[a] = v
    R0, m0 = R[:], dict(mem); run([('lw', 4, 4, 0)] + RET, R, mem)
    assert R[4] == v and R[3] == BASE and mem == m0
    b = a + random.randrange(4); R = R0[:]; R[4] = b; mem = dict(m0)
    run([('lbu', 4, 4, 0)] + RET, R, mem); assert R[4] == (v >> 8 * (b - a)) & 0xFF
    # ! ( n a -- )
    n = random.getrandbits(32); R = R0[:]; mem = dict(m0); R[4] = a; mem[BASE] = n
    run(POP(10) + [('sw', 10, 4, 0)] + POP(4) + RET, R, mem)
    assert mem[a] == n and R[3] == BASE + 8 and R[4] == m0[BASE + 4]
    # c! ( n a -- )
    R = R0[:]; mem = dict(m0); R[4] = b; mem[BASE] = n
    run(POP(10) + [('sb', 10, 4, 0)] + POP(4) + RET, R, mem)
    assert (mem[a] >> 8 * (b - a)) & 0xFF == n & 0xFF and R[3] == BASE + 8
print('ok @ c@ ! c!')
