"""Cross-check Law 2 against the HAL model on random programs: the measured
peak of each stack must never exceed the predicted one, and for straight-line
words (no conditional exits) it must equal it exactly."""
from hal_model import hx
from shard import mine, case_seed, first
import random
from depth_check import peaks, DepthLawError
from stack_check import StackLawError
from hal_model import HAL, run, SpecViolation

OPS = ['"', '_', '%', 'O', 'Sn', '+', '-', 'N*', 'L&', 'L|', 'L^', 'L~', '=', '<', 'Nm', 'Nc',
       '$00000001 ', '$00000002 ', '{}', '{Sr}', '$00000003 $00000002 $00000001 C?', '{ " } _ ', 'Ll']
random.seed(11)
n_ok = n_exact = n_rej = 0
for t in range(3000):
    if not mine(t): continue
    random.seed(case_seed(11, t))
    body = lambda k: ''.join(random.choice(OPS) for _ in range(random.randint(1, k)))
    helper = body(5)
    w = body(6) + random.choice(['', ' pp ', ' pp pp ']) + body(3)
    cond = random.random() < .4
    if cond: w += ' " Uhh ' + body(3)
    src = ':hh _ ; :pp ' + helper + ' ; :ww ' + w + ' ;'
    try:
        h0 = run(src); pk = peaks(h0)
        from stack_check import check
        i, o = check(h0)[h0.table['ww']]
    except (StackLawError, DepthLawError):
        n_rej += 1; continue
    P, R = pk[h0.table['ww']]
    args = ' '.join('%s' % hx(k + 1) for k in range(i + 2))
    h = HAL(src + ' ' + args); h.translate_all()
    base, rbase = h.depth(), h.rdepth()
    h.peak, h.rpeak = base, rbase
    h.inp += ' ww'
    try: h.translate_all()
    except SpecViolation as e:
        raise AssertionError(('model failed on an accepted word', src, str(e)))
    mp, mr = h.peak - base, h.rpeak - rbase - 2
    assert mp <= P and mr <= R, ('peak exceeded prediction', src, (mp, mr), (P, R))
    if not cond:
        assert (mp, mr) == (P, R), ('straight-line peak not exact', src, (mp, mr), (P, R))
        n_exact += 1
    n_ok += 1
print('fuzz: %d programs within prediction (%d straight-line, all exact), %d rejected'
      % (n_ok, n_exact, n_rej))
