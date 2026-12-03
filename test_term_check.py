"""Tests for term_check.py (Law 3: termination and recursion depth)."""
from term_check import info_of, check_source, TermLawError
from stack_check import StackLawError
from hal_model import run, stack
from witness import measures_for_source, hal_names

def witnessed(src):
    """The source with every `dec N` witness.py proposes written in."""
    return measures_for_source(src, run, hal_names)[0]

def fin(src, ch, measure=None, rule=None):
    """With the proposed witnesses written in, the checker proves `ch` finishes.
    Without them, a word with a loop or recursion is refused: Law 3 doesn't search."""
    w = witnessed(src)
    if w != src: bad(src, 'needs a witness')
    i, obl = info_of(w, ch)
    assert i['finishes'], (src, i)
    if measure is not None: assert i['measure'] == measure, (src, i)
    if rule is not None: assert i['rule'] == rule, (src, i)
    return i, obl

def bad(src, fragment):
    try: check_source(src)
    except TermLawError as e:
        assert fragment in str(e), str(e); return
    raise AssertionError('expected a termination-law error: ' + src)

# ---- words without loops finish if everything they call finishes -------
fin(':ss " N* ;', 'ss');  fin(':ss " N* ; :qq ss Jss ;', 'qq')

# ---- the loops from the HAL tests are all proven to finish --------------
fin(':dd _ ;  :gg " Udd " { N* } $1 - Jgg ;  :ff $1 % Jgg ;', 'gg', measure=1)
fin(':dd _ ;  :gg " Udd " { N* } $1 - Jgg ;  :ff $1 % Jgg ;', 'ff')
fin(':dd _ ;  :uu " Udd " { + } $1 - Juu ;  :ss $0 % Juu ;', 'uu', measure=1)
fin(':xx _ _ ;  :ll " Uxx $1 - % " @ A! $4 + % Jll ;  :cc % A> Jll ;', 'll', measure=1)

# ---- other decrease rules ---------------------------------------------------
fin(':xx _ ;  :ll $2 O < Uxx $3 - Jll ;', 'll')       # tested n > 2, then n - 3
fin(':xx _ ;  :bb " Uxx $1 L> Jbb ;', 'bb')            # halve until zero
fin(':xx _ ;  :qq " Uxx " $1 - L& Jqq ;', 'qq')         # clear lowest 1 bit (popcount loop)

# measure need not be on top: found automatically, or named with the tag  dec N
fin(':xx _ _ ;  :ll O Uxx % $1 - % $5 + Jll ;', 'll', measure=2)
fin(':xx _ _ ;  :ll ([ n acc -- | dec 2 ]) O Uxx % $1 - % $5 + Jll ;', 'll', measure=2)

# ---- loops that can't be shown to end are rejected ---------------------
#   witness.py finds no measure for these, so none is written, and the checker refuses
#   them; a measure given by hand is refused too
for src in [':ll Jll ;',
            ':dd _ ;  :ll " Udd $1 + Jll ;',                     # counts UP
            ':dd _ ;  :ll " Udd Jll ;',
            ':xx _ ;  :ll " Uxx " $1 L& Ull $1 - Jll ;',         # one path doesn't shrink n
            ':xx ;  :ll $1 - " $0 = Ull _ ;']:                   # decrement BEFORE testing: 0 wraps
    assert witnessed(src) == src, src
    bad(src, 'its loop needs a witness')
bad(':xx ;  :ll ([ n -- | dec 1 ]) $1 - " $0 = Ull _ ;', 'dec 1 is given')

# ---- intentional endless loops must say so ---------------------------
bad(':ll Ik Ie Jll ;', 'forever')
i, _ = info_of(':ll ([ -- | forever ]) Ik Ie Jll ;', 'll');  assert not i['finishes']
bad(':ll ([ -- | forever ]) Ik Ie Jll ;  :mm $1 _ ll ;', 'may never finish')
i, _ = info_of(':ll ([ -- | forever ]) Ik Ie Jll ;  :mm ([ -- | forever ]) ll ;', 'mm')
assert not i['finishes']
# a loop with an exit that waits on the outside world: may-end, not forever
WAIT = ':xx ;  :ll ([ -- | may-end ]) Ik $71 = Uxx Jll ; '
i, _ = info_of(WAIT, 'll');  assert not i['finishes'] and i['class'] == 'may-end'
bad(WAIT.replace('may-end', 'forever'), 'can return')               # forever is checked: no way out
bad(WAIT.replace(' ([ -- | may-end ])', ''), 'may-end')               # an undeclared one is refused
bad(WAIT + ':mm $1 _ ll ;', 'may never finish')                       # and the tag spreads to callers
i, _ = info_of(WAIT + ':mm ([ -- | may-end ]) ll ;', 'mm');  assert i['class'] == 'may-end'
i, _ = info_of(WAIT + ':mm ([ -- | forever ]) ll Jmm ;', 'mm');  assert i['class'] == 'forever'
i, _ = info_of(':ll ([ -- | forever ]) Ik Ie Jll ;', 'll');  assert i['class'] == 'forever'
fin(':ss ([ n -- n | may-end ]) " N* ;', 'ss')                         # a weaker claim than needed is fine
# a dec N witness must hold: here input 1 grows
bad(':xx ;  :ll ([ n -- n | dec 1 ]) " Uxx $1 + Jll ;', 'dec 1 is given')

# ---- recursion: depth is proven, the tag rec N becomes a checked limit -------------
rf = ':oo _ $1 ;  :ff ([ n -- n! | rec 13 dec 1 ]) " Uoo " $1 - ff N* ; '
i, obl = fin(rf, 'ff', measure=1, rule=('sub', 1))
assert i['needs'] == (0, 12) and not obl
fin(rf + ':mm $c ff ;', 'mm')                                    # 12! : fits rec 13
bad(rf + ':mm $d ff ;', 'passes 13 to ff, but rec 13 allows at most 12')
i, obl = info_of(rf + ':mm ff ;', 'mm')                         # unknown argument:
assert obl == ['mm -> ff: argument 1 must be <= 12 (needs Law 4, value ranges)'], obl
assert stack(run(rf + '$c ff')) == [479001600]

#   halving recursion is bounded by 33 levels for ANY input
fin(':oo _ ;  :rr ([ n -- | rec 33 dec 1 ]) " Uoo $1 L> rr ;', 'rr', rule=('shift', None))
bad(':oo _ ;  :rr ([ n -- | rec 5 dec 1 ]) " Uoo $1 L> rr ;', 'rec 5 is too small')
bad(':oo _ $1 ;  :ff ([ n -- n! | rec 13 ]) " Uoo " $1 + ff N* ;', 'its recursion needs a witness')

# ---- the witness edits: tags go into the right declaration -------------------------
from witness import add_tag, apply
assert add_tag(' n -- m ', 'dec 1').split() == 'n -- m | dec 1'.split()
assert add_tag(' n -- | rec 3 ', 'dec 1').split() == 'n -- | rec 3 dec 1'.split()
assert add_tag(' | part ', 'dec 1').split() == '| part dec 1'.split()
assert witnessed(':xx _ ;  :ll " Uxx $1 - Jll ;') == ':xx _ ;  :ll ([ | dec 1 ]) " Uxx $1 - Jll ;'
assert witnessed(':xx _ _ ;  :ll ([ n acc -- ]) O Uxx % $1 - % $5 + Jll ;') == \
    ':xx _ _ ;  :ll ([ n acc -- | dec 2 ]) O Uxx % $1 - % $5 + Jll ;'
src, edits = apply(': sum ([ n -- s ]) 0 swap ; : t ;', {'sum': ['dec 1'], 't': ['forever']}, forth=True)
assert src == ': sum ([ n -- s | dec 1 ]) 0 swap ; : t ([ | forever ]) ;', src

print('all termination-law tests passed')
