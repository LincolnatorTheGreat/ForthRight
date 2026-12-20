"""Tests for depth_check.py (Law 2: maximum stack depth)."""
import random
from depth_check import peaks_of, fits, peaks, DepthLawError, PS_CELLS, RS_CELLS
from hal_model import hx, HAL, run, stack, SpecViolation

def pk(src, ch, want):
    got = peaks_of(src, ch)
    assert got == want, (src, ch, got, want)

def bad(src, fragment):
    try: peaks(run(src))
    except DepthLawError as e:
        assert fragment in str(e), str(e); return
    raise AssertionError('expected a depth-law error: ' + src)

def measured(src, ch, args):
    """Run src, push args, reset the peak trackers, then run word ch."""
    h = HAL(src + ' ' + ' '.join('%s' % hx(a) for a in args)); h.translate_all()
    h.peak, h.rpeak = h.depth(), h.rdepth()
    h.inp += ' ' + ch; h.translate_all()
    return h.peak - len(args), h.rpeak - 2      # minus inputs; minus sentinel + call cell

# ---- straight-line words ----------------------------------------------------
pk(':ss " N* ;', 'ss', (1, 0))                 # dup rises 1 above entry
pk(':kk $00000001 $00000002 $00000003 + + ;', 'kk', (3, 0))
pk(':tt { Sr } + ;', 'tt', (1, 1))             # after } the stack is 1 above entry; { uses 1 RS cell
pk(':zz ;', 'zz', (0, 0))

# ---- calls add the callee's peak at the call height --------------------
pk(':ss " N* ; :qq $00000001 $00000002 ss _ _ ;', 'qq', (3, 1))   # s runs at height 2, rises 1; call cell
pk(':ss " N* ; :qq ss Jss ;', 'qq', (1, 1))          # tail-jump adds no return cell

# ---- loops: one pass decides the peak, however many passes run -------
fact = ':dd _ ;  :gg " Udd " { N* } $00000001 - Jgg ;  :ff $00000001 % Jgg ; '
pk(fact, 'gg', (1, 1));  pk(fact, 'ff', (2, 1))   # f pushes acc, then g rises 1 more
for n in (1, 5, 12):
    assert measured(fact, 'ff', [n]) == (2, 1)

# ---- true recursion needs a bound ------------------------------------
rf = ':oo _ $00000001 ;  :ff ([ n -- n! | rec 13 ]) " Uoo " $00000001 - ff N* ; '
P, R = peaks_of(rf, 'ff')
assert stack(run(rf + '$0000000L ff')) == [479001600]          # 12! still works with the annotation
for n in range(0, 13):                                    # depth n+1 calls of f
    mp, mr = measured(rf, 'ff', [n])
    assert mp <= P and mr <= R, (n, mp, mr, P, R)
mp, mr = measured(rf, 'ff', [12])                          # deepest allowed recursion:
assert mr == R and P - mp == 1, (mp, mr, P, R)            # RS exact; PS over by 1 (the last
                                                          # level takes the short exit)
bad(':oo _ $00000001 ;  :ff ([ n -- n! ]) " Uoo " $00000001 - ff N* ;', 'unbounded')

# ---- capacity: does it fit the stacks? -------------------------------------
ok, ps, rs = fits(run(rf), 'ff', entry_depth=1)
assert ok and ps == 1 + P
deep = ':oo _ $00000001 ;  :ff ([ n -- n! | rec 100000 ]) " Uoo " $00000001 - ff N* ; '
ok, ps, rs = fits(run(deep), 'ff', entry_depth=1)
assert not ok and rs > RS_CELLS                           # flagged before running ...
try:                                                      # ... and the model agrees
    run(deep + '$000186J0 ff'); raise AssertionError('expected overflow')
except SpecViolation as e:
    assert 'overflow' in str(e)

print('all depth-law tests passed')
