"""arcs.fs, the walker's value domain, against exact arithmetic.

For random arcs X and Y (biased to the edges: 0, the sign boundary, the top,
wrapping arcs, single values, every value, alignments 0..3 and 32), each
operation runs in arcs.fs, and then:
  - soundness: for sampled members x of X and y of Y (the ends included),
    the exact result is a member of Z (and W): arc and alignment;
  - exactness: add, subtract, negate and invert on small unaligned arcs give
    exactly the image's arc, found by brute force;
  - meet: holds every common member, and is empty only when there is none
    (brute force on small arcs); join holds both;
  - keeps? (does X meet the rule Y) equals set inclusion, computed by
    splitting each arc into unsigned intervals.
Also: arcs.fs's own words pass Laws 1-4."""
import os, random, sys
_HERE = os.path.dirname(os.path.abspath(__file__))
from forth_harness import forth_on, dictionary_names
from build_cache import translated
from forth_harness import HALFORTH, PRIMS

M = 0xFFFFFFFF
CASES, RES = 0x40000, 0x50000
B = open(_HERE + '/forthright.fs').read()
A = open(_HERE + '/arcs.fs').read()
OPS = {'add': 1, 'sub': 2, 'neg': 3, 'inv': 4, 'mul': 5, 'and': 6, 'or': 7, 'xor': 8, 'eq': 9, 'ult': 10,
       'slt': 11, 'lsh': 12, 'rsh': 13, 'ash': 14, 'join': 15, 'meet': 16, 'keeps': 17, 'ump': 18,
       'umm': 19, 'umod': 20, 'rotl': 21, 'rotr': 22}


def s32(v): return v - (1 << 32) if v >> 31 else v


def exact(op, x, y):
    """-> (z, w): the exact results (w None for one-result operations)."""
    if op == 'add': return (x + y) & M, None
    if op == 'sub': return (x - y) & M, None
    if op == 'neg': return -x & M, None
    if op == 'inv': return ~x & M, None
    if op == 'mul': return (x * y) & M, None
    if op == 'and': return x & y, None
    if op == 'or': return x | y, None
    if op == 'xor': return x ^ y, None
    if op == 'eq': return int(x == y), None
    if op == 'ult': return int(x < y), None
    if op == 'slt': return int(s32(x) < s32(y)), None
    if op == 'lsh': return (x << y) & M, None
    if op == 'rsh': return x >> y, None
    if op == 'ash': return (s32(x) >> y) & M, None
    if op == 'ump': s = x + y; return s & M, s >> 32
    if op == 'umm': p = x * y; return p & M, p >> 32
    if op == 'umod': return x % y, x // y
    if op == 'rotl': r = y & 31; return ((x << r) | (x >> (32 - r))) & M, None
    if op == 'rotr': r = (32 - (y & 31)) & 31; return ((x << r) | (x >> (32 - r))) & M, None
    raise AssertionError(op)


def size(lo, hi, tz):
    return 1 if tz >= 32 else (((hi - lo) & M) >> tz) + 1


def member(v, a):
    lo, hi, tz = a
    if tz >= 32: return v == 0
    return ((v - lo) & M) <= ((hi - lo) & M) and v & ((1 << tz) - 1) == 0


def samples(a, rng, k=5):
    lo, hi, tz = a
    if tz >= 32: return [0]
    n = size(lo, hi, tz)
    out = {lo, hi}
    for _ in range(k): out.add((lo + (rng.randrange(n) << tz)) & M)
    return sorted(out)


def all_members(a):
    lo, hi, tz = a
    return [0] if tz >= 32 else [(lo + (j << tz)) & M for j in range(size(lo, hi, tz))]


def intervals(a):
    lo, hi, tz = a
    return [(lo, hi)] if lo <= hi else [(lo, M), (0, hi)]


def subset(x, y):
    """Is X's arc inside Y's, as sets of numbers (alignment aside), and does
    X keep Y's alignment? Computed as: X misses everything outside Y."""
    if ((y[1] - y[0]) & M) == M: inside = True
    else:
        outside = intervals(((y[1] + 1) & M, (y[0] - 1) & M, 0))
        inside = not any(max(a, c) <= min(b, d) for a, b in intervals(x) for c, d in outside)
    return inside and (y[2] == 0 or x[2] >= y[2])


def arc(rng, small=False, shift=False, divisor=False):
    if shift:
        lo = rng.randint(0, 31); hi = rng.choice([lo, rng.randint(lo, 31)]); return (lo, hi, 0)
    tz = 0 if small else rng.choice([0, 0, 0, 1, 2, 2, 3, 32])
    if tz == 32 and divisor: tz = 0
    if tz == 32: return (0, 0, 32)
    step = 1 << tz
    lo = rng.choice([0, 1, 2, 0x7FFFFFFF, 0x80000000, M, 0xFFFFFFF0, rng.getrandbits(32),
                     rng.getrandbits(8)]) & ~(step - 1) & M
    cap = 1 << (32 - tz)
    n = rng.choice([1, 2, 3, 5, 17, 40] if small else [1, 1, 2, 3, 5, 17, 256, 1 << 20, cap // 2, cap - 1, cap])
    n = min(n, cap)
    if divisor:
        lo = max(lo, step) if lo else step
        n = min(n, ((M - lo) >> tz) + 1)
    hi = (lo + (n - 1) * step) & M
    return (lo, hi, tz)


def run(cases):
    """Run cases [(op, X, Y)] in arcs.fs in the model; -> [(Z, W, flag)]."""
    assert len(cases) <= 2048
    h = system()
    for i, (op, x, y) in enumerate(cases):
        cells = [OPS[op], *x, *y, 0]
        for j, v in enumerate(cells): h.st32(CASES + 32 * i + 4 * j, v & M)
    h.inp += ' aa %d ar-run ' % len(cases)
    h.translate_all()
    out = []
    for i in range(len(cases)):
        c = [h.ld32(RES + 32 * i + 4 * j) for j in range(7)]
        out.append((tuple(c[0:3]), tuple(c[3:6]), c[6]))
    return out


_sys = None
def system():
    global _sys
    import copy
    if _sys is None:
        _sys = translated(HALFORTH + PRIMS + B + A)
        assert ''.join(_sys.out).strip() == '', ''.join(_sys.out)
    return copy.deepcopy(_sys)


def check(cases, results, rng):
    counts = {}
    for (op, x, y), (z, w, f) in zip(cases, results):
        counts[op] = counts.get(op, 0) + 1
        where = (op, x, y, z, w, f)
        if op == 'join':
            for v in samples(x, rng) + samples(y, rng): assert member(v, z), ('join misses', v, where)
            # two arcs going up without wrapping join as unsigned intervals do (the hull),
            # so arcs are never less precise than plain unsigned ranges; else the smallest arc
            if x[0] <= x[1] and y[0] <= y[1]:
                assert (z[0], z[1]) == (min(x[0], y[0]), max(x[1], y[1])), ('join is not the hull', where)
            else:
                def holds(c, a): return subset((a[0], a[1], 0), (c[0], c[1], 0))
                best = min(((c[1] - c[0]) & M) for c in [x, y, (x[0], y[1]), (y[0], x[1]), (0, M)]
                           if holds(c, x) and holds(c, y))
                assert ((z[1] - z[0]) & M) == best, ('join is not the smallest arc', best, where)
            continue
        if op == 'meet':
            small = size(*x) <= 64 and size(*y) <= 64
            common = [v for v in (all_members(x) if small else samples(x, rng, 12)) if member(v, y)]
            if f: assert not common, ('meet says empty', common[:3], where)
            else:
                for v in common: assert member(v, z), ('meet misses', v, where)
            if small and not common: assert f, ('meet should be empty', where)
            if small and common and x[2] == 0 and y[2] == 0:       # one piece: exactly it; two: the smaller arc
                cs = set(common)
                starts = [v for v in cs if (v - 1) & M not in cs]
                if len(starts) == 1:
                    want = (starts[0], (starts[0] + len(cs) - 1) & M)
                else:
                    want = min([x, y], key=lambda a: (a[1] - a[0]) & M)[:2]
                assert (z[0], z[1]) == want, ('meet is not exact', want, where)
                counts['  exact meet'] = counts.get('  exact meet', 0) + 1
            continue
        if op == 'keeps':
            want = subset(x, y)
            assert f == want, ('keeps? is wrong', want, where)
            if f and size(*x) <= 64:                 # and it is sound: every member of X keeps Y
                assert all(member(v, y) for v in all_members(x)), ('keeps? says yes wrongly', where)
            continue
        for a in samples(x, rng):
            for b in samples(y, rng):
                ez, ew = exact(op, a, b)
                assert member(ez, z), ('result outside Z', a, b, ez, where)
                if ew is not None: assert member(ew, w), ('second result outside W', a, b, ew, where)
        if op in ('add', 'sub', 'neg', 'inv') and x[2] == 0 and y[2] == 0 and size(*x) <= 40 and size(*y) <= 40:
            img = {exact(op, a, b)[0] for a in all_members(x) for b in all_members(y)}
            start = next(v for v in img if (v - 1) & M not in img)
            assert (z[0], z[1]) == (start, (start + len(img) - 1) & M), ('not exact', sorted(img)[:4], where)
            counts['  exact ' + op] = counts.get('  exact ' + op, 0) + 1
    return counts


def laws():
    from program import from_log, Program
    from stack_check import check as l1
    from depth_check import peaks as l2
    from term_check import check as l3
    from range_check import check as l4
    h = forth_on(B, A)
    prog = from_log(h); names = dictionary_names(h)
    by = {w['key']: w for w in prog}
    need = {w['key'] for w in prog if names.get(w['num']) == 'ar-run'}; todo = list(need)
    while todo:                               # ar-run and everything it can reach
        for op in by[todo.pop()]['ops']:
            if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
    keep = Program([w for w in prog if w['key'] in need])
    keep.decls = prog.decls
    for w in keep: w['name'] = names.get(w['num']) or w['name']
    l1(keep); l2(keep); l3(keep)
    info4, obl4 = l4(keep, decls=prog)
    return len(keep), [o for o in obl4 if 'needs Law 5' not in o]


if __name__ == '__main__':
    seed, rounds = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (1, 1)
    rng = random.Random(seed)
    total = {}
    for _ in range(rounds):
        cases = []
        for op in OPS:
            for _ in range(60):
                small = rng.random() < .35 and op in ('add', 'sub', 'neg', 'inv', 'meet', 'keeps')
                x = arc(rng, small)
                y = arc(rng, small, shift=op in ('lsh', 'rsh', 'ash'), divisor=op == 'umod')
                cases.append((op, x, y))
        for k, v in check(cases, run(cases), rng).items(): total[k] = total.get(k, 0) + v
    n, bad = laws()
    assert not bad, bad[:3]
    print('arcs: %d cases, every operation sound on sampled members; add/sub/neg/inv exact on %d small cases; '
          'meet, join and keeps? checked by brute force; %d words pass Laws 1-4'
          % (sum(v for k, v in total.items() if not k.startswith(' ')),
             sum(v for k, v in total.items() if k.startswith('  exact')), n))
