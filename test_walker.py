"""The walker core (walker.fs): hand cases with known answers, each also run
through the frozen range_check.py, so every case shows what changed.

In HAL, U jumps when the flag is ZERO. So the code after a U runs when the
test held, and the word jumped to gets the test's failure."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from hal_model import run
from program import from_log
from stack_check import check as l1
from range_check import check as l4
import walker_harness as W

# (what it shows, source, walker accepts?, old Law 4 accepts?)
CASES = [
    ('a range through + 5', ':aa ([ x:0..9 -- y:5..14 ]) $00000005 + ;', True, True),
    ('an output rule broken', ':aa ([ x:0..9 -- y:..13 ]) $00000005 + ;', False, False),
    ('a wrapping range is one arc', ':aa ([ x:-5..+5 -- y:0..10 ]) $00000005 + ;', True, False),
    ('subtract below zero', ':aa ([ x:0..9 -- y:-9..0 ]) $00000000 % - ;', True, False),
    ('shift amount unknown', ':aa ([ x u -- y ]) L< ;', False, False),
    ('shift amount masked', ':aa ([ x u -- y ]) $0000001O L& L< ;', True, True),
    ('select flag unknown', ':aa ([ a b f -- x ]) C? ;', False, False),
    ('select flag from a compare', ':aa ([ a b x y -- z ]) < C? ;', True, True),
    ('divisor unknown', ':aa ([ a b -- q ]) N/ Sn ;', False, False),
    ('address aligned', ':aa ([ i -- x ]) $00000004 N* $00001000 + @ ;', True, True),
    ('address misaligned', ':aa ([ i -- x ]) $00000001 + @ ;', False, False),
    # a guard: the code after U runs when the test held
    ('guard proves a shift', ':zz ([ u -- y ]) ;  :aa ([ u -- y ]) " $00000020 < Uzz $00000001 % L< ;', True, True),
    # the same node: x 1 + is built twice, and the guard on the first narrows the second
    ('one node, built twice', ':zz ([ x -- r ]) ;  :aa ([ x -- r ]) " $00000001 + $00000020 < Uzz $00000001 + $00000001 % L< ;',
     True, False),
    # and: both tests held; signed 0 <= c and c < 8, so the shift is safe
    ('and gives both facts', ':zz ([ c -- r ]) ;  :aa ([ c -- r ]) " $00000000 Cs $00000000 = O $00000008 Cs L& Uzz $00000001 % L< ;',
     True, False),
    # the jump side gets the failure: or = 0 means n != 0 and n < 100, which dv's contract needs
    ('or = 0 on the jump side', ':dv ([ n:1..99 -- q ]) $000003J8 % N/ Sn ;  '
     ':aa ([ n -- q ]) " $00000000 = O $00000064 < $00000000 = L| Udv _ $00000000 ;', True, False),
    # and = 0 says only "one failed": nothing for the jump side
    ('and = 0 gives nothing', ':dv ([ c:0..7 -- r ]) ;  :aa ([ c -- r ]) " $00000000 Cs $00000000 = O $00000008 Cs L& Udv ;',
     False, False),
    # a loop's invariant must hold again at the jump back
    ('loop keeps its invariant', ':zz ([ x -- r ]) ;  :ff ([ x:0..7 -- r | may-end ]) " $00000007 < Uzz $00000001 + Jff ;',
     True, True),
    ('loop breaks its invariant', ':zz ([ x -- r ]) ;  :ff ([ x:0..7 -- r | may-end ]) " $00000007 < $00000000 = Uzz $00000001 + Jff ;',
     False, False),
    ('a call meets a contract', ':kk ([ x:0..15 -- y ]) ;  :aa ([ y -- r ]) $0000000O L& kk ;', True, True),
    ('a call breaks a contract', ':kk ([ x:0..15 -- y ]) ;  :aa ([ y -- r ]) $0000001O L& kk ;', False, False),
    ('a callee summary', ':kk ([ x -- y ]) $0000000O L& ;  :aa ([ y -- r:..15 ]) kk ;', True, True),
    ('A kept by a:keep', ':aa ([ x -- x | a:keep ]) ;', True, True),
    ('A changed under a:keep', ':aa ([ x -- | a:keep ]) A> ;', False, False),
    # found by native_walker: a join of $fffffffc and $1f must not wrap through 0 (then 1 + would reach 0)
    ('a join stays unsigned', ':ff ([ x:4.. -- r ]) { $00000007 $OOOOOOOL $0000001O Sr Sr < Sr Sr = L& C? $00000001 + N/ Sn } _ ;',
     True, True),
    ('a formula needs Law 8', ':aa ([ n -- f:[ n 0 = ] ]) " $00000000 = % _ ;', False, False),
]

# the walker's own words pass Laws 1-4
from forth_harness import forth_on, dictionary_names
from program import Program
from depth_check import peaks as l2
from term_check import check as l3
hw = forth_on(W.B, W.D + W.A + W.W)
prog = from_log(hw); names = dictionary_names(hw)
by = {w['key']: w for w in prog}
need = {w['key'] for w in prog if names.get(w['num']) == 'walker'}; todo = list(need)
while todo:                                   # walker and everything it can reach
    for op in by[todo.pop()]['ops']:
        if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
keep = Program([w for w in prog if w['key'] in need]); keep.decls = prog.decls
for w in keep: w['name'] = names.get(w['num']) or w['name']
l1(keep); pk = l2(keep); l3(keep)
_, obl4 = l4(keep, decls=prog)
assert all('needs Law 5' in o for o in obl4), [o for o in obl4 if 'needs Law 5' not in o][:3]
top = [w['key'] for w in keep if w['name'] == 'walker'][0]

# Law 3, folded in: the error code the walker must give (0 accepts)
L3 = [
    ('a counted loop', ':zz ;  :aa ([ n -- n | dec 1 ]) " Uzz $00000001 - Jaa ;', 0),
    ('a loop without a witness', ':zz ;  :aa ([ n -- n ]) " Uzz $00000001 - Jaa ;', 5),
    ('dec 1, but it grows', ':zz ;  :aa ([ n -- n | dec 1 ]) " Uzz $00000001 + Jaa ;', 4),
    ('dec 2 on a word of one input', ':zz ;  :aa ([ n -- n | dec 2 ]) " Uzz $00000001 - Jaa ;', 4),
    ('the guard proves n at least 3', ':zz ;  :aa ([ n -- n | dec 1 ]) $00000002 O < Uzz $00000003 - Jaa ;', 0),
    ('n - 3 with n maybe 1', ':zz ;  :aa ([ n -- n | dec 1 ]) " Uzz $00000003 - Jaa ;', 4),
    ('a shift recursion', ':zz ;  :aa ([ n -- n | dec 1 rec 33 ]) " Uzz $00000001 L> aa ;', 0),
    ('rec 32 for a shift', ':zz ;  :aa ([ n -- n | dec 1 rec 32 ]) " Uzz $00000001 L> aa ;', 9),
    ('rec 0', ':zz ;  :aa ([ n -- n | dec 1 rec 0 ]) " Uzz $00000001 L> aa ;', 16),
    ('rec 9 by ones, input unbounded', ':zz ;  :aa ([ n -- n | dec 1 rec 9 ]) " Uzz $00000001 - aa ;', 47),
    ('rec 9 by ones, input bounded', ':zz ;  :aa ([ n:..8 -- n | dec 1 rec 9 ]) " Uzz $00000001 - aa ;', 0),
    ('a caller passes too much', ':zz ;  :aa ([ n:..8 -- n | dec 1 rec 9 ]) " Uzz $00000001 - aa ;  :bb ([ -- n ]) $00000009 aa ;', 34),
    ('forever, and it can return', ':zz ;  :aa ([ n -- n | forever ]) " Uzz Jaa ;', 12),
    ('calls a forever word', ':gg ([ n -- n | forever ]) Jgg ;  :aa ([ n -- n ]) gg ;', 10),
    ('may-end calls a forever word', ':gg ([ n -- n | forever ]) Jgg ;  :aa ([ n -- n | may-end ]) gg ;', 0),
    ('a dead loop still needs its witness', ':zz ;  :aa ([ n:..0 -- n ]) " Uzz $00000001 + Jaa ;', 5),
    ('a dead loop back needn\'t shrink', ':zz ;  :aa ([ n:..0 -- n | dec 1 ]) " Uzz $00000001 + Jaa ;', 0),
]

for what, src, code in L3:
    h = run(src)
    (err, ew), sums = W.walk(h, l1(from_log(h)))
    assert err == code, (what, src, err, W.ERRORS.get(err))

new = 0
for what, src, want, want_old in CASES:
    h = run(src)
    (err, ew), _ = W.walk(h, l1(from_log(h)))
    try: l4(h); old = True
    except Exception: old = False
    assert (err == 0) == want, (what, src, err, W.ERRORS.get(err))
    assert old == want_old, (what, 'the old Law 4 changed?', old)
    assert want or not old, (what, 'the old Law 4 accepts what the walker refuses')
    new += want and not old
print('walker: %d Law 3 cases as expected' % len(L3))

# tags decide (stage D): the walker and the old Law 4 agree on each case
TAGS = [(':aa ([ x -- y ]) $00000001 - ;', True), (':aa ([ x:u32 -- y ]) $00000001 + ;', False),
        (':aa ([ x:u32:1.. -- y ]) $00000001 - ;', True), (':aa ([ x:u32 y -- z ]) + ;', False),
        (':aa ([ x:s32:-5..+5 -- y:s32:-6..+4 ]) $00000001 - ;', True), (':aa ([ x:s32 -- y ]) $00000001 - ;', False),
        (':aa ([ x:s32:-100..+100 y:s32:-100..+100 -- z:s32:-10000..+10000 ]) N* ;', True),
        (':aa ([ x:s32:..100 -- y:s32 ]) $00000002 N* ;', False), (':aa ([ x:u32 -- y ]) $00000001 Nc Sn ;', True),
        (':aa ([ p:addr -- q ]) $00000008 + ;', True),
        (':aa ([ n:u32 x:s32:-5..+5 -- y ]) + ;', False), (':aa ([ n:u32:..1000 x:s32:-5..+5 -- y:s32:-5..+1005 ]) + ;', True),
        (':aa ([ x:u32:..10 -- y:u32 ]) $00000005 + ; :bb ([ x:u32:..10 -- y ]) aa $OOOOOOOO + ;', False)]
for src, want in TAGS:
    h = run(src); (err, ew), _ = W.walk(h, l1(from_log(h)))
    try: l4(h); old = True
    except Exception: old = False
    assert (err == 0) == want == old and err in (0, 48), (src, err, old)
print('walker: %d tag cases agree with the old Law 4' % len(TAGS))
print('walker: %d hand cases as expected; %d of them accepted now that the old Law 4 refuses; its own %d words '
      'pass Laws 1-4 (needs %d data, %d return cells; %d stores left for Law 5)'
      % (len(CASES), new, len(keep), pk[top][0], pk[top][1], len(obl4)))
