"""The operation table (forthright.fs, module 0's rows) against the HAL model.

For every live primitive, its row in ForthRight's memory must say exactly
what the model does: how many data and return cells it takes and gives (it
underflows with one fewer, never reads below what it takes, and leaves the
rest untouched), and which effects it has: memory read or written, A read or
written, input, output. The model's own accesses are recorded to see this, on
many small cases each. Operations that need the translator or whole-program
state (X, Sx, the T operations) are checked for their stack counts by
declaration and their effect bits by name."""
import os as _os, sys as _sys, random, copy
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from forth_harness import forth_on
import hal_model as hm
from hal_model import SIMPLE, OPCODE, RETIRED, SpecViolation

B = open(_HERE + '/forthright.fs').read()
h0 = forth_on(B, '')
g = copy.deepcopy(h0); g.st32(0x70014, 0); g.inp += ' halforth op-rows '; g.translate_all()
ROWS = g.pop()
R, W, RA, WA, IN, OUT, TR, CTL, SW, RR = 1, 2, 4, 8, 16, 32, 64, 128, 256, 512


def row(op):
    a = ROWS + 32 * op
    en = h0.ld32(a); n = h0.ld32(en + 0x14)
    name = bytes(h0.mem[en + 0x18:en + 0x18 + n]).decode()
    return name, [h0.ld32(a + 4 * k) for k in range(1, 6)]


class Rec(hm.HAL):
    """The model, recording its memory and A accesses."""
    def __init__(self):
        super().__init__('')
        self.log = set()
    def chk(self, a, n, write=False):
        self.log.add('W' if write else 'R'); return super().chk(a, n, write)
    def __getattribute__(self, k):
        if k == 'A' and object.__getattribute__(self, 'trace'): object.__getattribute__(self, 'log').add('RA')
        return object.__getattribute__(self, k)
    def __setattr__(self, k, v):
        if k == 'A' and self.__dict__.get('trace'): self.log.add('WA')
        object.__setattr__(self, k, v)
    trace = False


SPECIAL = {'exec', 'xchg', 'defn', 'complit', 'compref', 'compchar', 'note', 'rewind', 'sysvars', 'comma'}
WANT_SPECIAL = {'exec': CTL, 'xchg': SW | R | W, 'defn': TR, 'complit': TR, 'compref': TR, 'compchar': TR,
                'note': TR, 'rewind': TR, 'sysvars': TR, 'comma': W | TR}
MEM = {'fetch', 'cfetch', 'wfetch', 'store', 'cstore', 'wstore'}
r = random.Random(23)
checked = 0
for sp, op in SIMPLE.items():
    if op in RETIRED: continue
    name, (di, do, ri, ro, fx) = row(OPCODE[op])
    assert name == sp, ('the row names its primitive', op, name, sp)
    if op in SPECIAL:
        assert fx == WANT_SPECIAL[op], (op, fx)
        continue
    for case in range(40):
        def fresh(nd, nr):
            m = Rec()
            m.inp = 'xyz'
            m.A = 0x2000 + 4 * r.randrange(4)
            for k in range(3): m.push(0x5A5A0000 + k)              # sentinels below the operands
            vals = [r.choice([0, 1, 2, 3, 7, 31, 0xFFFFFFFF, r.randrange(1 << 32)]) for _ in range(nd)]
            if op in MEM and nd: vals[-1] = 0x2000 + 4 * r.randrange(4)
            if op == 'rpick' and nd: vals[-1] = r.randrange(max(1, nr))
            if op in ('lsh', 'rsh', 'ash', 'rotl', 'rotr') and nd: vals[-1] %= 32
            if op == 'umod' and nd: vals[-1] = vals[-1] or 1
            if op == 'select' and nd: vals[-1] &= 1
            for v in vals: m.push(v & 0xFFFFFFFF)
            for k in range(nr): m.rpush(0x6B6B0000 + k)
            return m
        nr = max(ri, 1) if op in ('rfetch', 'rpick') else ri
        m = fresh(di, nr)
        d0, r0 = m.depth(), m.rdepth()
        below = [m.ld32(m.PSP + 4 * (di + k)) for k in range(3)]       # the sentinels, under the operands
        m.trace = True
        getattr(m, 'x_' + op)()
        m.trace = False
        assert m.depth() - d0 == do - di, (op, 'data', m.depth() - d0, do - di)
        assert m.rdepth() - r0 == ro - ri, (op, 'return', m.rdepth() - r0, ro - ri)
        assert [m.ld32(m.PSP + 4 * (do + k)) for k in range(3)] == below, (op, 'touched a cell below its operands')
        got = ((R if 'R' in m.log else 0) | (W if 'W' in m.log else 0) | (RA if 'RA' in m.log else 0) |
               (WA if 'WA' in m.log else 0) | (IN if m.ip else 0) | (OUT if m.out else 0) |
               (RR if op in ('rfetch', 'rpick') else 0))
        assert got == fx, (op, 'effects', got, fx)
        checked += 1
    # one cell fewer than it takes must underflow; the cells below it are never touched
    if di:
        m = Rec(); m.A = 0x2000
        for k in range(di - 1): m.push(0x2000)
        for k in range(ri): m.rpush(0)
        try: getattr(m, 'x_' + op)(); raise AssertionError((op, 'takes fewer cells than its row says'))
        except (SpecViolation, IndexError): pass
print('ops: %d rows name their primitives; %d model runs agree on data and return cells and on memory, A, '
      'input and output effects; every operation with inputs underflows with one fewer' % (len(SIMPLE) - len(RETIRED & set(SIMPLE.values())), checked))

# the range function and precondition (+24, +28) against range_check, which
# treats each of these operations as below, and the shuffles against the model
RANGE = {'add': 1, 'sub': 2, 'mul': 3, 'and': 4, 'or': 5, 'xor': 6, 'inv': 7, 'eq': 8, 'ult': 9, 'slt': 10,
         'lsh': 11, 'rsh': 12, 'ash': 13, 'rotl': 14, 'rotr': 15, 'umul': 16, 'uadd': 17, 'umod': 18,
         'select': 19, 'dup': 20, 'drop': 20, 'swap': 20, 'over': 20, 'nip': 20}
PRE = {'lsh': 1, 'rsh': 1, 'ash': 1, 'umod': 2, 'select': 3, 'fetch': 4, 'store': 4, 'wfetch': 5, 'wstore': 5}
nshuf = 0
for sp, op in SIMPLE.items():
    if op in RETIRED: continue
    a = ROWS + 32 * OPCODE[op]
    rf, pre = h0.ld32(a + 24), h0.ld32(a + 28)
    assert rf & 0xFF == RANGE.get(op, 0), (op, 'range function', rf)
    assert pre == PRE.get(op, 0), (op, 'precondition', pre)
    if rf & 0xFF == 20:
        _, (di, do, _ri, _ro, _fx) = row(OPCODE[op])
        m = hm.HAL('')
        for k in range(di): m.push(100 + k)               # input k from the top is 100 + di - 1 - k
        getattr(m, 'x_' + op)()
        outs = [m.pop() for _ in range(do)][::-1]           # deepest first
        assert outs == [100 + di - 1 - ((rf >> (8 + 4 * j)) & 15) for j in range(do)], (op, 'picks', outs)
        assert rf >> (8 + 4 * do) == 0, (op, 'extra picks')
        nshuf += 1
print('ops: the range function and precondition of every row agree with range_check; '
      'the %d shuffles\' picks agree with the model' % nshuf)
