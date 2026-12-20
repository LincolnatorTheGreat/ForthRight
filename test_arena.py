"""Tests for arenas (stack-arenas-study.md §11): the Sx exchange in the model,
and how Stack effects, Max stack depth, Termination and Value ranges check it.

The arena used here: cells $2000..$2043, descriptor cell $3000, pointer rule
$2000..$2040 cell (the pointer addresses the top item; $2040 is empty)."""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from hal_model import run, SpecViolation, stack, OPCODE
from stack_check import check as l1, StackLawError
from depth_check import peaks as l2, DepthLawError
from term_check import check as l3, TermLawError
from range_check import check as l4, RangeLawError
from merkle import check_model, Store
import arena

HDR = '$2040 $3000 ! ([ range xp $2000..$2040 cell ]) ([ @$3000:xp @$3000:=$2040 ])  '
HDR2 = '$2140 $3004 ! ([ range yp $2100..$2140 cell ]) ([ @$3004:yp @$3004:=$2140 ])  '


def laws(src):
    """'ok', or the first refusal, from Laws 1-4."""
    h = run(HDR + HDR2 + src)
    try:
        l1(h); l2(h); l3(h); l4(h)
        return 'ok'
    except (StackLawError, DepthLawError, TermLawError, RangeLawError) as e:
        return str(e)


def refused(src, want):
    r = laws(src)
    assert want in r, (src, r)


def call(h, name):
    h.inp, h.ip = name, 0
    h.translate_all()


assert OPCODE['xchg'] == 55, 'opcodes are append-only'

# ---- the model: Sx switches stacks, keeps each one's items, and switches back
h = run(HDR + ':pp ([ x -- ]) { $3000 Sx } $3000 Sx ;  :oo ([ -- x ]) $3000 Sx { $3000 Sx } ;')
arena.limits(h)
assert h.arena_limits == {0x3000: (0x2000, 0x2044)}
for v in (7, 8, 9):
    h.push(v); call(h, 'pp')
assert stack(h) == [] and h.ld32(0x3000) == 0x2040 - 12, hex(h.ld32(0x3000))
got = []
for _ in range(3):
    call(h, 'oo'); got.append(h.pop())
assert got == [9, 8, 7] and h.ld32(0x3000) == 0x2040, (got, hex(h.ld32(0x3000)))
try:
    call(h, 'oo'); raise AssertionError('popping an empty arena must stop the model')
except SpecViolation as e:
    assert 'arena underflow' in str(e), e

# ---- Stack effects: pairing, the literal, re-entry, Sd -----------------------
refused(':pp ([ x -- ]) { $3000 Sx } ;', 'switched in: switch it out first')
refused(':pp ([ -- ]) $3000 % Sx ;', 'needs the arena\'s descriptor cell as a literal')
refused(':ee ([ -- ]) $3000 Sx $3000 Sx ;  :ff ([ -- ]) $3000 Sx ee $3000 Sx ;',
        'enters the arena at 0x3000, which is already switched in')
refused(':pp ([ -- ]) $3000 Sx Sd _ $3000 Sx ;', 'Sd while the arena at 0x3000 is switched in')
refused(':dd ([ -- n ]) Sd ;  :pp ([ -- ]) $3000 Sx dd _ $3000 Sx ;', 'uses Sd while the arena')
eff = {}
from stack_check import check as l1a
assert set(l1a(run(HDR + ':pp ([ x -- ]) { $3000 Sx } $3000 Sx ;'), arenas=eff).values()) == {(1, 0)}
assert [u.enters for u in eff.values()] == [frozenset({0x3000})]

# ---- Value ranges: every push and pop is checked against the pointer rule ----
refused(':pp ([ x -- ]) { $3000 Sx } $3000 Sx ;', 'may overflow the arena at 0x3000')
refused(':oo ([ -- x ]) $3000 Sx { $3000 Sx } ;', 'may underflow the arena at 0x3000')
# guarded: test the pointer first, then switch in only where there is room (an IF part)
PG = ':gp ([ x -- | part ]) { $3000 Sx } $3000 Sx ;  :gd ([ x -- | part ]) _ ;' \
     '  :pg ([ x -- ]) $3000 @ $2008 < Ugp Jgd ;'
OG = ':go ([ -- x | part ]) $3000 Sx { $3000 Sx } ;  :gz ([ -- x | part ]) $0 ;' \
     '  :og ([ -- x ]) $3000 @ $2040 = Ugo Jgz ;'
assert laws(PG) == 'ok' and laws(OG) == 'ok' and laws(PG + '  ' + OG) == 'ok'
# the guard must leave room for everything the region pushes, the switch-out literal included
refused(PG.replace('$2008', '$2004'), 'may overflow')
refused(':gp ([ x -- | part ]) { $3000 Sx } $1 $3000 Sx ;  :gd ([ x -- | part ]) _ ;'
        '  :pg ([ x -- ]) $3000 @ $2008 < Ugp Jgd ;', 'may overflow')
# a callee's peak lands on the arena
refused(':t3 ([ -- ]) $1 $2 $3 _ _ _ ;  :gp ([ x -- | part ]) { $3000 Sx } t3 $3000 Sx ;'
        '  :gd ([ x -- | part ]) _ ;  :pg ([ x -- ]) $3000 @ $2008 < Ugp Jgd ;', 'may overflow')
assert laws(':t3 ([ -- ]) $1 $2 $3 _ _ _ ;  :gp ([ x -- | part ]) { $3000 Sx } t3 $3000 Sx ;'
            '  :gd ([ x -- | part ]) _ ;  :pg ([ x -- ]) $3000 @ $2014 < Ugp Jgd ;') == 'ok'
# after switching out, the word knows the new pointer: two pushes in a row need room for two
assert laws(':gp ([ x y -- | part ]) { $3000 Sx } $3000 Sx { $3000 Sx } $3000 Sx ;'
            '  :gd ([ x y -- | part ]) _ _ ;  :pg ([ x y -- ]) $3000 @ $200c < Ugp Jgd ;') == 'ok'
refused(':gp ([ x y -- | part ]) { $3000 Sx } $3000 Sx { $3000 Sx } $3000 Sx ;'
        '  :gd ([ x y -- | part ]) _ _ ;  :pg ([ x y -- ]) $3000 @ $2008 < Ugp Jgd ;', 'may overflow')
# the descriptor cell: no stores, no reads while it holds the way back, and it needs a rule
refused(PG + '  :sx ([ -- ]) $2040 $3000 ! ;', 'only Sx may write it')
refused(':rr ([ -- ]) $3000 Sx $3000 @ _ $3000 Sx ;', 'holds the way back')
refused(':pp ([ -- ]) $3008 Sx $3008 Sx ;', 'needs a memory rule')

# ---- two arenas: move three items from one to the other, order kept ---------
MOVE = ':mv ([ -- | part ]) $3000 Sx { { { $3000 Sx $3004 Sx } } } $3004 Sx ;  :mz ([ -- | part ]) ;' \
       '  :m2 ([ -- | part ]) $3004 @ $2110 < Umv Jmz ;  :mw ([ -- ]) $2034 $3000 @ < Um2 Jmz ;'
assert laws(PG + '  ' + MOVE) == 'ok', laws(PG + '  ' + MOVE)
h = run(HDR + HDR2 + PG + '  ' + MOVE + '  :oy ([ -- x ]) $3004 Sx { $3004 Sx } ;')
arena.limits(h)
for v in (1, 2, 3): h.push(v); call(h, 'pg')
call(h, 'mw')
out = []
for _ in range(3): call(h, 'oy'); out.append(h.pop())
assert out == [3, 2, 1] and h.ld32(0x3000) == 0x2040, (out, hex(h.ld32(0x3000)))
# a nested switch: from inside arena X into arena Y and back, then out of X
NEST = (':nn ([ -- | part ]) $3000 Sx $3004 Sx $3004 Sx $3000 Sx ;  :nz ([ -- | part ]) ;'
        '  :n2 ([ -- | part ]) $3000 @ $2004 < Unn Jnz ;  :ny ([ -- | part ]) ;'
        '  :nw ([ -- ]) $3004 @ $2104 < Un2 Jny ;')
assert laws(NEST) == 'ok', laws(NEST)
refused(NEST.replace('$3004 @ $2104 <', '$3004 @ $2100 <'), 'may overflow the arena at 0x3004')
refused(':nn ([ -- ]) $3000 Sx $3004 Sx $3000 Sx $3004 Sx ;', 'already switched in')

# ---- run the guarded push many times: it never overflows, the unguarded one does
h = run(HDR + PG + '  :uu ([ -- ]) $9 { $3000 Sx } $3000 Sx ;')
arena.limits(h)
for i in range(40): h.push(i); call(h, 'pg')
assert h.ld32(0x3000) == 0x2004 and stack(h) == [], hex(h.ld32(0x3000))
try:
    for i in range(40): call(h, 'uu')
    raise AssertionError('the unguarded push must overflow')
except SpecViolation as e:
    assert 'arena overflow' in str(e), e

# ---- certificates: arena use is recorded, and survives the store file --------
st = Store()
hs, certs, n, _ = check_model(run(HDR + PG), st)
assert any(c['arenas']['enters'] == [0x3000] for c in certs.values())
assert any(c['cites']['memory'] for c in certs.values()), 'an arena word rests on its pointer rule'
_, _, n2, _ = check_model(run(HDR + PG), st)
assert n2 == 0
try:
    check_model(run(HDR + ':ee ([ -- ]) $3000 Sx $3000 Sx ;  :ff ([ -- ]) $3000 Sx ee $3000 Sx ;'), st)
    raise AssertionError('re-entry through a reused certificate')
except StackLawError as e:
    assert 'already switched in' in str(e), e

print('arenas: Sx in the model; pairing, re-entry and Sd (Stack effects); overflow, underflow '
      'and descriptor cells (Value ranges); two-arena moves keep order; certificates')
