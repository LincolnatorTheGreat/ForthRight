"""Tests for parts.py, the reference for grouping parts with their parent,
and its agreement with the grouping Law 4 does today (range_check.check_parts)."""
import random
import parts
from parts import PartsError
from hal_model import run
from program import from_log


def par(src): return parts.of(run(src))


def err(src, code, at):
    try: par(src)
    except PartsError as e:
        assert (e.code, e.at) == (code, at), (src, e.code, e.at); return
    raise AssertionError('accepted ' + src)


P = '([ | part ])'
assert par(':aa ; :bb ;') == [0, 1]                                    # no parts
assert par(':pp %s ; :qq %s pp ; :aa qq ; :bb ;' % (P, P)) == [2, 2, 2, 3]   # two parts of aa
assert par(':pp %s ; :aa pp ; :qq %s ; :bb qq ;' % (P, P)) == [1, 1, 3, 3]   # one each
assert par(':pp %s $00000000 Upp ; :aa $00000000 Upp ;' % P) == [1, 1]               # jumps, and to itself
err(':aa ; :pp %s ;' % P, 1, 1)                                         # no parent after it
err(':pp %s ; :aa pp ; :bb pp ;' % P, 2, 2)                             # used by another word
err(':pp %s ; :qq %s ; :aa ; :bb pp ;' % (P, P), 2, 3)
err(":pp %s ; :aa 'pp _ ;" % P, 3, 1)                                  # its address taken
err(":pp %s ; :qq %s 'pp _ ; :aa qq ;" % (P, P), 3, 1)                 # ... even inside its group
print('parts: reference tests pass')

# the program-view version (what the Python checkers use) agrees with the log version
import crosscheck_parts as C
import decl_table as d

rng = random.Random(4)
same = 0
for _ in range(400):
    h = run(C.program(rng))
    prog = from_log(h)
    try: want = parts.of(h)
    except PartsError as e: want = (e.code, e.at, e.target)
    try: got = parts.of_program(prog, d.Decls(prog)); got = [got[k] for k in range(len(got))]
    except PartsError as e: got = (e.code, e.at, e.target)
    assert got == want, (want, got)
    same += 1
print('parts: the program view agrees with the log on %d random programs' % same)
