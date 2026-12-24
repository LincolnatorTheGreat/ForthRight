"""A layered build (build_cache.layered) is the same model as translating the
joined text in one stream: every field but the input and the step counters.
Checked on HALforth, the primitives, ForthRight and ivals.fs, built afresh."""
from hal_model import HAL
from forth_harness import HALFORTH, PRIMS
import run_harness as RH

parts = [HALFORTH + PRIMS, RH.B, RH.I]
one = HAL(''.join(parts)); one.translate_all()
lay = HAL(parts[0]); lay.translate_all()
for t in parts[1:]:
    lay.st32(0x70014, 0); lay.inp += ' halforth ' + t; lay.translate_all()
skip = {'inp', 'ip', 'steps', 'peak', 'rpeak'}
diff = [k for k in vars(one) if k not in skip and getattr(one, k) != getattr(lay, k)]
assert not diff, ('a layered build differs from one stream in', diff)
print('build_cache: a layered build equals one stream in all %d fields' % (len(vars(one)) - len(skip)))
