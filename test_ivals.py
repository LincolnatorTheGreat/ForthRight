"""ivals.fs, the run's value domain (stage E), against its reference and against
exact arithmetic.

For random values X and Y in each reading (untagged, tagged unsigned, s32;
biased to the edges: 0, the sign boundary, the top, single values, every
value; alignments 0..3 and 32), each operation runs in ivals.fs, and then:
  - reference: Z, W and the error flag equal range_check.py's own operations
    (binop, exact, compare, shift, inv, rot, umul, uadd, umod, join, retag,
    Rule.meets) cell for cell: the trusted Forth and the oracle agree;
  - soundness: for sampled members x of X and y of Y, the exact result is a
    member of Z (and W), in Z's reading and alignment; keeps? is true only
    when every sampled member of X lies in the rule Y.
Also: ivals.fs's own words pass Laws 1-4."""
import os, random, sys, copy
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from forth_harness import HALFORTH, PRIMS, dictionary_names
from build_cache import layered
import range_check as rc
from range_check import V, SV, K, M32, RangeLawError

CASES, RES = 0x40000, 0x50000
B = open(_HERE + '/forthright.fs').read()
I = open(_HERE + '/ivals.fs').read()
DRIVER = '''
IMPORT ivals
$40000 CONSTANT tc   $50000 CONSTANT tr
0 VARIABLE case-a   0 VARIABLE res-a
: c@4  ([ k -- v ]) 4 * case-a @ + @ ;
: r!4  ([ v k -- ]) 4 * res-a @ + ! ;
: t-op ([ op -- f ]) CASE 1 OF iv-add 0 ENDOF 2 OF iv-sub 0 ENDOF 3 OF iv-mul 0 ENDOF 4 OF iv-and 0 ENDOF
   5 OF iv-or 0 ENDOF 6 OF iv-xor 0 ENDOF 7 OF iv-inv 0 ENDOF 8 OF iv-eq 0 ENDOF 9 OF iv-ult 0 ENDOF
   10 OF iv-slt 0 ENDOF 11 OF iv-lsh 0 ENDOF 12 OF iv-rsh 0 ENDOF 13 OF iv-ash 0 ENDOF 14 OF iv-rotl 0 ENDOF
   15 OF iv-rotr 0 ENDOF 16 OF iv-umul 0 ENDOF 17 OF iv-uadd 0 ENDOF 18 OF iv-umod 0 ENDOF
   19 OF iv-join 0 ENDOF 20 OF iv-keeps? ENDOF 21 OF 8 c@4 iv-retag 0 ENDOF
   22 OF 5 c@4 6 c@4 iv-narrow 0 ENDOF 23 OF 5 c@4 6 c@4 7 c@4 8 c@4 iv-entry 0 ENDOF
   24 OF 5 c@4 6 c@4 7 c@4 8 c@4 iv-meets? ENDOF 0 swap ENDCASE ;
: t-case ([ i -- ]) dup 64 * tc + case-a !  48 * tr + res-a !
   1 c@4 2 c@4 3 c@4 4 c@4 iv-x!  5 c@4 6 c@4 7 c@4 8 c@4 iv-y!  0 iv-bad !
   0 c@4 t-op 10 r!4  iv-z@ 3 r!4 2 r!4 1 r!4 0 r!4  iv-w@ 7 r!4 6 r!4 5 r!4 4 r!4  iv-bad @ 8 r!4 ;
: t-run ([ n -- ]) dup FOR dup r@ - t-case NEXT drop ;
'''
OPS = ['add', 'sub', 'mul', 'and', 'or', 'xor', 'inv', 'eq', 'ult', 'slt', 'lsh', 'rsh', 'ash', 'rotl',
       'rotr', 'umul', 'uadd', 'umod', 'join', 'keeps', 'retag', 'narrow', 'entry', 'meets']
TWO = ('umul', 'uadd', 'umod')
RD = {None: 0, 'u': 1, 's': 2}
BIAS = (0, 0, 1 << 31)


# ---- values: cells (lo', hi', tz, rd) <-> range_check's V ------------------------
def to_v(c):
    lo, hi, tz, rd = c
    if rd == 2:
        v = SV(lo - (1 << 31), hi - (1 << 31), tz)
    else:
        v = V(lo, hi, tz); v.t = 'u' if rd == 1 else None
    return v


def cells(v):
    """A Python value as ivals cells; None when it is empty."""
    if v.t == 's':
        lo, hi = v.s
        if lo > hi: return None
        return ((lo + (1 << 31)) & M32, (hi + (1 << 31)) & M32, v.tz, 2)
    if v.lo > v.hi: return None
    return (v.lo, v.hi, v.tz, RD[v.t])


def gen(r, rd=None, small=False):
    """A random value, normalized through range_check's constructors."""
    rd = r.choice((0, 0, 1, 2)) if rd is None else rd
    tz = r.choice((0, 0, 0, 1, 2, 2, 3)) if r.random() < .95 else 32
    edges = (0, 1, 0x7FFFFFF0, 0x7FFFFFFF, 0x80000000, 0x80000010, 0xFFFFFFF0, M32)
    if small: a = r.randrange(64); b = a + r.randrange(16)
    elif r.random() < .3: a = r.choice(edges); b = r.choice(edges)
    elif r.random() < .5: a = r.getrandbits(32); b = a
    else: a = r.getrandbits(32); b = a + r.randrange(1 << r.randrange(1, 32))
    a, b = sorted((a & M32, min(b, M32)))
    if r.random() < .05: a, b = 0, M32
    c = (a, b, tz, rd)
    v = to_v(c)
    out = cells(v)
    return out if out is not None else gen(r, rd, small)


# ---- the reference: range_check's own operations ----------------------------------
def ref(op, xc, yc):
    """-> (Z cells, W cells or None, bad, flag)."""
    a, b = to_v(xc), to_v(yc)
    def fail(msg): raise RangeLawError(msg)
    try:
        if op in ('add', 'sub', 'mul'):
            z = rc.exact(op, a, b, fail) if a.t or b.t else rc.binop(op, a, b)
        elif op in ('and', 'or', 'xor'): z = rc.binop(op, a, b)
        elif op == 'inv': z = rc.inv(a)
        elif op in ('eq', 'ult', 'slt'): z = rc.compare(op, a, b)
        elif op in ('lsh', 'rsh', 'ash'): z = rc.shift(op, a, b)
        elif op in ('rotl', 'rotr'): z = rc.rot(op, a, b)
        elif op == 'umul': w, z = rc.umul(a, b); return cells(z), cells(w), 0, 0
        elif op == 'uadd': w, z = rc.uadd(a, b); return cells(z), cells(w), 0, 0
        elif op == 'umod': w, z = rc.umod(a, b); return cells(z), cells(w), 0, 0
        elif op == 'join': z = rc.join(a, b)
        elif op == 'retag': z = rc.retag(a, (None, 'u', 's')[yc[3]])
        elif op in ('entry', 'meets'):          # Y's cells are a rule: an arc lo hi, tz, tag
            rule = rc.arc_rule(yc)
            if op == 'meets': return None, None, 0, int(rule.meets(a))
            z = rule.entry()
            return (None if z.lo > z.hi else cells(z)), None, 0, 0
        elif op == 'narrow':                      # Y's cells are the unsigned bounds of the test
            z = rc.narrow(a, yc[0], yc[1])
            return (None if z.lo > z.hi else cells(z)), None, 0, 0
        elif op == 'keeps':
            lo, hi, tz, rd = yc
            if rd == 2:
                s0, s1 = lo - (1 << 31), hi - (1 << 31)
                parts = (((s0, s1),) if s0 >= 0 else ((s0 + (1 << 32), s1 + (1 << 32)),) if s1 < 0
                         else ((0, s1), (s0 + (1 << 32), M32)))
            else: parts = ((lo, hi),)
            rule = rc.Rule(parts, tz, signed=rd == 2, reading=(None, 'u', 's')[rd])
            return None, None, 0, int(rule.meets(a))
    except RangeLawError:
        return None, None, 1, 0
    return cells(z), None, 0, 0


# ---- running the Forth --------------------------------------------------------------
_sys = None
def system():
    global _sys
    if _sys is None:
        _sys = layered(HALFORTH + PRIMS, B, I + DRIVER)
        assert ''.join(_sys.out).strip() == '', ''.join(_sys.out)
    return copy.deepcopy(_sys)


def run(cases):
    h = system()
    for i, (op, x, y) in enumerate(cases):
        for j, v in enumerate([OPS.index(op) + 1, *x, *y]): h.st32(CASES + 64 * i + 4 * j, v & M32)
    h.inp += ' halforth %d t-run ' % len(cases)
    h.translate_all()
    out = []
    for i in range(len(cases)):
        c = [h.ld32(RES + 48 * i + 4 * j) for j in range(11)]
        out.append((tuple(c[0:4]), tuple(c[4:8]), c[8], c[10]))
    return out


def norm(c):
    """ivals cells, or None when empty (lo above hi)."""
    return None if c[0] > c[1] else c


def member(v, c):
    lo, hi, tz, rd = c
    b = (v ^ BIAS[rd]) & M32
    if not lo <= b <= hi: return False
    return v == 0 if tz >= 32 else v & ((1 << tz) - 1) == 0


def sample(r, c, n=6):
    lo, hi, tz, rd = c
    if tz >= 32: return [0]
    step = 1 << tz
    k = (hi - lo) // step
    picks = {0, k} | {r.randrange(k + 1) for _ in range(n)}
    return [((lo + i * step) ^ BIAS[rd]) & M32 for i in picks]


def s32(v): return v - (1 << 32) if v >> 31 else v


def exact(op, x, y):
    if op == 'add': return (x + y) & M32, None
    if op == 'sub': return (x - y) & M32, None
    if op == 'mul': return (x * y) & M32, None
    if op == 'and': return x & y, None
    if op == 'or': return x | y, None
    if op == 'xor': return x ^ y, None
    if op == 'inv': return ~x & M32, None
    if op == 'eq': return int(x == y), None
    if op == 'ult': return int(x < y), None
    if op == 'slt': return int(s32(x) < s32(y)), None
    if op == 'lsh': return (x << y) & M32, None
    if op == 'rsh': return x >> y, None
    if op == 'ash': return (s32(x) >> y) & M32, None
    if op == 'rotl': r = y & 31; return ((x << r) | (x >> (32 - r))) & M32, None
    if op == 'rotr': r = (32 - (y & 31)) & 31; return ((x << r) | (x >> (32 - r))) & M32, None
    if op == 'umul': p = x * y; return p & M32, p >> 32
    if op == 'uadd': s = x + y; return s & M32, s >> 32
    if op == 'umod': return x // y, x % y
    raise AssertionError(op)


if __name__ == '__main__':
    r = random.Random(2026)
    cases = []
    for op in OPS:
        for _ in range(60):
            x = gen(r, small=r.random() < .3)
            y = gen(r, small=r.random() < .3)
            if op in ('lsh', 'rsh', 'ash'):
                a = r.randrange(32); b = a if r.random() < .6 else r.randrange(a, 32)
                y = cells(V(a, b))
            if op in ('entry', 'meets'):
                lo = r.choice([0, 1, 5, 100, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFB, M32, r.getrandbits(32)])
                hi = r.choice([0, 5, 100, 0x7FFFFFFF, 0x80000000, M32, lo, (lo + r.randrange(1 << 20)) & M32,
                               r.getrandbits(32)])
                y = (lo, hi, r.choice((0, 0, 1, 2, 2)), r.choice((0, 0, 1, 2, 2, 3)))
            if op == 'narrow':
                a = r.getrandbits(32) if r.random() < .5 else to_v(x).lo + r.randrange(-3, 4)
                a = max(0, min(a, M32))
                b = a + r.randrange(1 << r.randrange(1, 32)) if r.random() < .7 else M32
                a, b = sorted((a & M32, min(b, M32))); y = (a, b, 0, 0)
            if op == 'umod' and y[0] == 0 and y[3] != 2: y = (1, max(y[1], 1), 0, y[3])
            if op == 'umod' and (y[3] == 2 or to_v(y).lo == 0): y = (1, max(to_v(y).hi, 1), 0, 0)
            cases.append((op, x, y))
    got = []
    for i in range(0, len(cases), 600): got += run(cases[i:i + 600])
    agree = bad_seen = 0
    for (op, x, y), (z, w, bad, flag) in zip(cases, got):
        rz, rw, rbad, rflag = ref(op, x, y)
        what = (op, x, y, z, w, bad, flag, (rz, rw, rbad, rflag))
        assert bad == rbad, ('error flag differs', what)
        if bad: bad_seen += 1; continue
        if op in ('keeps', 'meets'): assert flag == rflag, (op + ' differs', what)
        else:
            assert norm(z) == rz, ('Z differs from range_check', what)
            if op in TWO: assert norm(w) == rw, ('W differs from range_check', what)
        agree += 1
        # soundness on sampled members
        for xv in (sample(r, x) if op not in ('join', 'keeps', 'retag', 'narrow', 'entry', 'meets') else []):
            for yv in sample(r, y):
                if op == 'umod' and yv == 0: continue
                ez, ew = exact(op, xv, yv)
                assert z[0] > z[1] or member(ez, z), ('Z misses a result', op, xv, yv, ez, what)
                if ew is not None: assert member(ew, w), ('W misses a result', op, xv, yv, ew, what)
        if op == 'join':
            for v in sample(r, x) + sample(r, y): assert member(v, z), ('join misses a member', what)
        if op == 'narrow':
            for v in sample(r, x):
                if y[0] <= v <= y[1]: assert z[0] <= z[1] and member(v, z), ('narrow loses a member', v, what)
        if op == 'retag':
            for v in sample(r, x): assert member(v, z) or (z[0] > z[1]), ('retag misses a member', what)
        if op == 'keeps' and flag:
            for v in sample(r, x): assert member(v, y), ('keeps? true, but a member is outside', what)

    # ivals.fs's own words pass Laws 1-4
    from program import from_log, Program
    from merkle import check_incremental, Store
    h = system(); prog = from_log(h); names = dictionary_names(h)
    by = {w['key']: w for w in prog}
    need = {w['key'] for w in prog if (names.get(w['num']) or '').startswith('iv-')}; todo = list(need)
    while todo:
        for op_ in by[todo.pop()]['ops']:
            if op_[0] in ('call', 'tj', 'tjz', 'addr') and op_[1] not in need: need.add(op_[1]); todo.append(op_[1])
    keep = [w for w in prog if w['key'] in need]
    _, _, _, obl = check_incremental(keep, Store(), decls=prog)
    assert all('needs Law 5' in o for o in obl), [o for o in obl if 'needs Law 5' not in o][:3]
    print('ivals: %d cases agree with range_check cell for cell (%d tagged refusals agree), every sampled '
          'result is a member; its %d words pass Laws 1-4' % (agree, bad_seen, len(keep)))
