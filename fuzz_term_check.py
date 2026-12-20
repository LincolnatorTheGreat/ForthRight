"""Cross-check Law 3 against the HAL model. Random loop bodies are built
around a counter; whenever the checker says a loop finishes, the model must
finish it, for many inputs, well within a step budget. Loops the checker
rejects are run too, to count how many of them really do hang (they are
allowed to: the checker is cautious, not complete)."""
import random
from shard import mine, case_seed, first
from term_check import check_source, TermLawError
from stack_check import StackLawError
from hal_model import hx, HAL, SpecViolation, run
from witness import measures_for_source, hal_names

PIECES = ['$00000001 -', '$00000002 -', '$00000003 -', '$00000001 L>', '$00000002 L>', '$00000001 +', '" $00000001 - L&', '$00000003 N*',
          '$00000002 O < Uxx', '" Uxx', '$00000000 O = L~ $00000001 L& Uxx', '$00000007 L^', '']
random.seed(5)
acc = rej = hang_rej = 0
for t in range(3000):
    if not mine(t): continue
    random.seed(case_seed(5, t))
    body = ' '.join(random.choice(PIECES) for _ in range(random.randint(1, 4)))
    if t % 2:   # half the time, shape it like a real loop: guard, then shrink
        body = random.choice(['" Uxx', '$00000002 O < Uxx', '$00000000 O = L~ $00000001 L& Uxx']) + ' ' + \
               random.choice(['$00000007 L^ $00000007 L^', '$00000003 N* $00000003 N/' if False else '', '" _']) + ' ' + \
               random.choice(['$00000001 -', '$00000001 L>', '" $00000001 - L&', '$00000002 -', '$00000003 -', '$00000001 +'])
    src = ':xx _ ;  :ll %s Jll ;' % body
    try:
        src = measures_for_source(src, run, hal_names)[0]   # witness.py writes dec N; the checker verifies it
        h, info, obl = check_source(src)
        accepted = info[h.table['ll']]['finishes']
    except (TermLawError, StackLawError):
        accepted = False
    for n in [0, 1, 2, 3, 7, 100, 255] + [random.getrandbits(8) for _ in range(3)]:
        m = HAL(src + ' %s ll' % hx(n))
        m.step_limit = 20000
        try:
            m.translate_all(); halted = True
        except SpecViolation as e:
            halted = 'step limit' not in str(e)     # other violations still stop it
        if accepted:
            assert halted, ('accepted loop ran past the step budget', src, n)
        elif not halted:
            hang_rej += 1; break
    if accepted: acc += 1
    else: rej += 1
print('fuzz: %d loops proven to finish (all halted in the model), '
      '%d rejected (%d of those really hang)' % (acc, rej, hang_rej))
