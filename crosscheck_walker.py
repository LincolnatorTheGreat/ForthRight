"""Cross-check: the walker core (walker.fs, Value ranges) against the frozen
Python Law 4 (range_check.py) and against the HAL model, on random programs
without inline parts, memory rules or arenas (those come later).

Three oracles:
  - regression: every program range_check.py accepts, the walker accepts;
  - soundness: when the walker accepts, the model runs the words on inputs
    that meet their contracts (ends included) and never breaks a value
    precondition, and each word's result lies in the walker's range for it;
  - precision: when both accept, the walker's output range is inside the
    old one.

    python3 crosscheck_walker.py [seed count]"""
import random, sys, collections
from shard import mine, case_seed
from hal_model import hx, run, HAL, TranslateError, SpecViolation
from program import from_log
from stack_check import check as l1, StackLawError, DIVERGES
from range_check import check as l4, RangeLawError
from term_check import TermLawError
from depth_check import DepthLawError
import walker_harness as W

M = 0xFFFFFFFF
VALUE_RULES = ('shift amount', 'division by zero', 'select flag', 'misaligned')
CONSTS = [0, 1, 2, 3, 4, 7, 8, 15, 16, 31, 32, 33, 0xff, 0x100, 0x7fffffff, 0x80000000, 0xffffffff, 0xfffffffc]


def expr(rng, d):
    """An expression over the input, read with R (as fuzz_range_check.py)."""
    if d == 0 or rng.random() < 0.25:
        return 'Sr' if rng.random() < 0.6 else hx(rng.choice(CONSTS))
    e = lambda: expr(rng, d - 1)
    r = rng.random()
    if r < 0.30: return '%s %s %s' % (e(), e(), rng.choice(['+', '-', 'N*', 'L&', 'L|', 'L^']))
    if r < 0.45:
        amt = e() + rng.choice(['', ' $0000001O L&', ' $0000000O L&', ' $0000003O L&', ' $00000001 L>'])
        return '%s %s %s' % (e(), amt, rng.choice(['L<', 'L>', 'Ls', 'Ll', 'Lr']))
    if r < 0.57:
        dv = e() + rng.choice(['', ' $00000001 L|', ' $00000001 +', ' $00000007 L&'])
        return '%s %s N/ %s' % (e(), dv, rng.choice(['Sn', '_']))
    if r < 0.70:
        f = rng.choice(['%s %s <' % (e(), e()), '%s %s =' % (e(), e()), '%s %s Cs' % (e(), e()), e(),
                        e() + ' $00000001 L&', '%s %s < %s %s = L&' % (e(), e(), e(), e())])
        return '%s %s %s C?' % (e(), e(), f)
    if r < 0.82:
        off = rng.choice(['$00000004 N*', '$00000004 N*', '$00000003 L~ L&', '$00000002 N*', ''])
        return '%s $000000OO L& %s $00001000 + @' % (e(), off)
    if r < 0.86:
        return '%s $000000OO L& %s $00001000 + A> Ac' % (e(), rng.choice(['$00000004 N*', '$00000003 L~ L&', '']))
    if r < 0.90: return '%s L~' % e()
    return '%s %s %s' % (e(), e(), rng.choice('=<'))


GUARDS = ['', '', '" $00000020 < Uzz ', '" Uzz ', '$00000009 O < Uzz ', '$0000001O O < $00000000 = Uzz ',
          '" $00000000 = $00000000 = Uzz ',
          # combined flags: both tests must hold to fall through, or both fail to jump
          '" $00000020 < O $00000004 < $00000000 = L& $00000000 = Uzz ',
          '" $00000000 = O $00000020 < $00000000 = L| Uzz ']


def loop_program(rng):
    """A loop that counts up to a limit, with an invariant on its input that
    the jump back must meet again (or may break), and a caller."""
    n = rng.choice([7, 31, 100, 255])
    lim = rng.choice([n, n + 1, n - 1, n // 2, 300])
    step = rng.choice(['$00000001 +', '$00000002 +', '$00000001 L|', '$00000003 L&', '$00000001 -'])
    guard = rng.choice(['" %s < $00000000 = Uzz ' % hx(lim), '%s O < Uzz ' % hx(lim),
                        '" %s < $00000000 = O $00000000 = L| Uzz ' % hx(lim)])
    src = (':zz ([ x -- r ]) ; '
           ':ff ([ x:0..%d -- r | may-end ]) %s%s Jff ; '
           ':gg ([ y -- r | may-end ]) %s ff ; ' % (n, guard, step, rng.choice(['%s L&' % hx(n), '$00000007 L&', ''])))
    return src, 0, n


def program(rng):
    if rng.random() < .3: return loop_program(rng)
    guard = rng.choice(GUARDS)
    lo = rng.choice([0, 0, 1, 4])
    hi = rng.choice([None, 31, 7, 255, 0xffff])
    con = '' if hi is None and lo == 0 else ':%d..%s' % (lo, '' if hi is None else hi)
    out = rng.choice(['', '', ':..$ff', ':0..1'])
    body = expr(rng, rng.randint(1, 4))
    feed = rng.choice(['%s L&' % hx(rng.choice([7, 31, 255, 0xffff, 0xffffffff])),
                       '%s L&  $00000001 +' % hx(rng.choice([7, 31])), '$00000001 L|', '', '$00000003 L&  $00000004 +'])
    src = (':zz ([ x -- r ]) _ $00000000 ; '
           ':ff ([ x%s -- r%s ]) %s{ %s } _ ; '
           ':gg ([ y -- r ]) %s ff ; ' % (con, out, guard, body, feed))
    return src, lo, hi


def inputs(rng, lo, hi):
    top = M if hi is None else hi
    xs = {lo, top, lo + 1, top - 1, (lo + top) // 2} | {rng.randint(lo, top) for _ in range(6)}
    return [x for x in xs if lo <= x <= top]


def member(v, a):
    lo, hi, tz = a
    if tz >= 32: return v == 0
    return ((v - lo) & M) <= ((hi - lo) & M) and v & ((1 << tz) - 1) == 0


def within(a, v):
    """Is arc a (lo, hi, tz) inside the old unsigned interval v, as sets of numbers?"""
    lo, hi, _ = a
    return lo <= hi and v.lo <= lo and hi <= v.hi


def case(seed, t):
    rng = random.Random(case_seed(seed, t))
    src, lo, hi = program(rng)
    try:
        h = run(src); prog = from_log(h); eff = l1(prog)
    except (TranslateError, SpecViolation, StackLawError):
        return None
    try:
        info, _ = l4(h); py = {v['name']: v for v in info.values()}
    except (RangeLawError, TermLawError, DepthLawError) as e:
        py = None
    return src, lo, hi, h, prog, eff, py, rng


if __name__ == '__main__':
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (5, 300)
    st = collections.Counter()
    for t in range(count):
        if not mine(t): continue
        c = case(seed, t)
        if c is None: st['skipped (translator or Law 1)'] += 1; continue
        src, lo, hi, h, prog, eff, py, rng = c
        (err, ew), sums = W.walk(h, eff)
        if py is not None:
            assert err == 0, ('the old Law 4 accepts, the walker refuses', src, err, W.ERRORS.get(err), ew)
        if err:
            st['both refuse' if py is None else '?'] += 1; continue
        st['walker accepts' + ('' if py is not None else ', old refuses')] += 1
        names = {w['name']: w for w in prog}
        for word, top in (('ff', hi), ('gg', None)):
            k = names[word]['num']
            out = sums[k][0][0]
            if py is not None:
                old = py[word]['outs']
                if old and not within(out, old[0]) and out[0] <= out[1]:
                    assert False, ('wider than the old range', src, word, out, old[0])
            for x in inputs(rng, lo if word == 'ff' else 0, top):
                m = HAL(src + ' %s %s' % (hx(x), word))
                m.step_limit = 200000
                try:
                    m.translate_all()
                except SpecViolation as e:
                    if 'step limit' in str(e): st['  still looping (may-end)'] += 1; continue
                    assert not any(r in str(e) for r in VALUE_RULES), ('broke a value rule', src, word, x, str(e))
                    st['  memory outside (for Law 5)'] += 1; continue
                v = m.pop()
                assert member(v, out), ('result outside the walker range', src, word, x, v, out)
                st['  runs in range'] += 1
    print('seed %d:' % seed, dict(sorted(st.items())))
