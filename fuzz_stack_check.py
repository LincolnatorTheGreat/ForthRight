"""Cross-check the stack-law checker against the HAL model on random words:
the inferred ( in -- out ) must predict exactly when the model underflows and
what depth it leaves. Words have random straight-line bodies plus optional
U-exits to a fixed helper, so multi-path words are exercised too."""
from hal_model import hx
from shard import mine, case_seed, first
import random
from stack_check import check_source, StackLawError
from hal_model import run, SpecViolation

OPS = ['"', '_', '%', 'O', 'Sn', '+', '-', 'N*', 'L&', 'L|', 'L^', 'L~', '=', '<', 'Nm', ' ', 'Nc',
       '$00000001 ', '$00000002 ', '{}', '{Sr}', '$00000003 $00000002 $00000001 C?', ' A>', 'A<', 'Ll', 'Lr']
random.seed(7)
agree = rejected = 0
for t in range(4000):
    if not mine(t): continue
    random.seed(case_seed(7, t))
    body = ''.join(random.choice(OPS) for _ in range(random.randint(1, 8)))
    if random.random() < .4:
        body += ' " Uhh ' + ''.join(random.choice(OPS) for _ in range(random.randint(0, 3)))
    src = ':hh _ ; :ww ' + body + ' ;'
    try:
        h, eff = check_source(src)
    except StackLawError:
        rejected += 1; continue
    i, o = eff[h.table['ww']]
    for k in range(0, 7):
        args = ' '.join('%s' % hx(n + 1) for n in range(k))
        try:
            m = run(src + ' ' + args + ' ww')
            ran = True
        except SpecViolation:
            ran = False
        if k < i:
            # straight-line words: the declared need is exact, so one fewer
            # input must underflow. (Multi-path words may not take the
            # deepest path, so only soundness is checked for those.)
            if 'U' not in body and k == i - 1:
                assert not ran, ('checker over-estimated input', src, eff)
            continue
        assert ran, ('checker said OK with %d inputs' % k, src, eff)
        assert m.depth() == k - i + o, (src, eff, k, m.depth())
    agree += 1
print('fuzz: %d words agreed, %d rejected as inconsistent' % (agree, rejected))
