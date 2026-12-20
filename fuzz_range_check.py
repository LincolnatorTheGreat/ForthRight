"""Soundness fuzz for Law 4 against the HAL model.

Random words are built from expression trees over one input x (read with R),
using every op that has a value precondition: shifts, divide, select and cell
fetch. Some words have a guard (U) in front, some a contract on x, and a second
word calls the first with a masked or offset value. Whenever Law 4 accepts a
program, the model runs both words on many inputs that meet the contracts
(boundary values included), and must never hit a VALUE precondition: shift
amount, division by zero, select flag, or misaligned access. Out-of-range
memory is Law 5's business and is only counted."""
from hal_model import hx
from shard import mine, case_seed, first
import random
from range_check import check, RangeLawError
from hal_model import run
from stack_check import StackLawError
from term_check import TermLawError
from hal_model import HAL, SpecViolation

VALUE_RULES = ('shift amount', 'division by zero', 'select flag', 'misaligned')
CONSTS = [0, 1, 2, 3, 4, 7, 8, 15, 16, 31, 32, 33, 0xff, 0x100, 0x7fffffff,
          0x80000000, 0xffffffff, 0xfffffffc]


def expr(d):
    if d == 0 or random.random() < 0.25:
        return 'Sr' if random.random() < 0.6 else '%s' % hx(random.choice(CONSTS))
    e = lambda: expr(d - 1)
    r = random.random()
    if r < 0.30: return '%s %s %s' % (e(), e(), random.choice(['+', '-', 'N*', 'L&', 'L|', 'L^']))
    if r < 0.45:                                  # shift; amount often masked
        amt = e() + random.choice(['', ' $0000001O L&', ' $0000000O L&', ' $0000003O L&', ' $00000001 L>'])
        return '%s %s %s' % (e(), amt, random.choice(['L<', 'L>', 'Ls', 'Ll', 'Lr']))
    if r < 0.57:                                  # divide; divisor often forced non-zero
        dv = e() + random.choice(['', ' $00000001 L|', ' $00000001 +', ' $00000007 L&'])
        return '%s %s N/ %s' % (e(), dv, random.choice(['Sn', '_']))
    if r < 0.70:                                  # select on a flag or on junk
        f = random.choice(['%s %s <' % (e(), e()), '%s %s =' % (e(), e()),
                           '%s %s Cs' % (e(), e()), e(), e() + ' $00000001 L&'])
        return '%s %s %s C?' % (e(), e(), f)
    if r < 0.82:                                  # cell fetch, aligned or not
        off = random.choice(['$00000004 N*', '$00000004 N*', '$00000003 L~ L&', '$00000002 N*', ''])
        return '%s $000000OO L& %s $00001000 + @' % (e(), off)
    if r < 0.84: return '%s $000000OO L& %s $00001000 + Mw' % (e(), random.choice(['$00000002 N*', '']))
    if r < 0.86:                                  # a cell at A, A not moved; aligned or not
        return '%s $000000OO L& %s $00001000 + A> Ac' % (e(), random.choice(['$00000004 N*', '$00000003 L~ L&', '']))
    if r < 0.88: return '%s %s' % (e(), random.choice(['L~', 'L~']))
    return '%s %s %s' % (e(), e(), random.choice('=<'))


def program():
    guard = random.choice(['', '', '" $00000020 < Uzz ', '" Uzz ', '$00000009 O < Uzz ', '$0000001O O < $00000000 = Uzz ', '" $00000000 = $00000000 = Uzz '])
    lo = random.choice([0, 0, 1, 4])
    hi = random.choice([None, 31, 7, 255, 0xffff])
    con = '' if hi is None and lo == 0 else ':%d..%s' % (lo, '' if hi is None else hi)
    body = expr(random.randint(1, 4))
    feed = random.choice(['%s L&' % hx(random.choice([7, 31, 255, 0xffff, 0xffffffff])),
                          '%s L&  $00000001 +' % hx(random.choice([7, 31])), '$00000001 L|', ''])
    src = (':zz ([ x -- r ]) _ $00000000 ; '
           ':ff ([ x%s -- r ]) %s{ %s } _ ; '
           ':gg ([ y -- r ]) %s ff ; ' % (con, guard, body, feed))
    return src, lo, hi


def inputs(lo, hi):
    top = 0xffffffff if hi is None else hi
    xs = {lo, top, lo + 1, top - 1, (lo + top) // 2}
    xs |= {random.randint(lo, top) for _ in range(6)}
    return [x for x in xs if lo <= x <= top]


random.seed(7)
acc = rej = runs = l5 = 0
reasons = {}
for t in range(6000):
    if not mine(t): continue
    random.seed(case_seed(7, t))
    src, lo, hi = program()
    try:
        h = run(src)
        check(h, roots={h.table['ff'], h.table['gg']})   # both run directly below
    except (RangeLawError, StackLawError, TermLawError) as e:
        rej += 1
        m = str(e).split(': ', 1)[-1].split(',')[0]
        reasons[m[:40]] = reasons.get(m[:40], 0) + 1
        continue
    acc += 1
    tests = [('ff', x) for x in inputs(lo, hi)] + \
            [('gg', y) for y in [0, 1, 7, 31, 32, 0xffff, 0xffffffff] +
             [random.getrandbits(32) for _ in range(4)]]
    for word, v in tests:
        m = HAL(src + ' %s %s' % hx(v, word))
        try:
            m.translate_all()
        except SpecViolation as e:
            msg = str(e)
            assert not any(r in msg for r in VALUE_RULES), \
                ('Law 4 accepted, but the model broke a value rule', src, word, v, msg)
            l5 += 1
        runs += 1

print('fuzz: %d programs accepted, %d model runs, no value-rule violations '
      '(%d runs stopped by memory range: Law 5); %d rejected' % (acc, runs, l5, rej))
for r, n in sorted(reasons.items(), key=lambda kv: -kv[1])[:6]:
    print('   rejected %5d  %s' % (n, r))
