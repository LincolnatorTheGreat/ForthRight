"""Tests for Law 4 (range_check.py): each value rule, contracts, guards,
loop invariants, Law 3's rec N obligations, memory invariants, and the two
real checkers (law1.hal, law2.fs) passing Law 4."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from range_check import check, check_source as _check_source, RangeLawError
from hal_model import run
from witness import witnesses_for, hal_names


def witnessed(src):
    """The source with the witnesses witness.py proposes written in. If even
    the tool's full inference finds an error, the source is left as it is,
    and the checker reports it."""
    from witness import measures_for_source
    try: return witnesses_for(src, run, hal_names)[0]
    except Exception: pass
    try: return measures_for_source(src, run, hal_names)[0]
    except Exception: return src


def check_source(src, roots=None):
    """Law 4 on the source, with witness.py's witnesses written in."""
    return _check_source(witnessed(src), roots)


def ok(src, roots=None):
    h, info, obl = check_source(src, roots); return h, info, obl


def bad(src, frag):
    try: check_source(src)
    except RangeLawError as e:
        assert frag in str(e), (src, str(e)); return str(e)
    raise AssertionError('accepted: ' + src)


# shifts
bad(':ss ([ x u -- y ]) L< ;', 'shift amount')
ok(':ss ([ x u:..31 -- y ]) L< ;')
ok(':ss ([ x u -- y ]) $0000001O L& L< ;')                        # masking proves it
bad(':ss ([ x u:..31 -- y ]) L< ; :dd ([ x -- y ]) $00000020 ss ;', 'calls ss with argument 1 = 32')
ok(':ss ([ x u:..31 -- y ]) L< ; :dd ([ x -- y ]) $0000001O ss ;')
# guards refine values on each side of U
bad(':zz ([ x u -- y ]) _ ; :ss ([ x u -- y ]) " $00000021 < Uzz L< ;', 'may be 0..32')
ok(':zz ([ x u -- y ]) _ ; :ss ([ x u -- y ]) " $00000020 < Uzz L< ;')
ok(':zz ([ x u -- y ]) _ ; :ss ([ x u -- y ]) $0000001O O < $00000000 = Uzz L< ;')   # (31 < u) == 0
# divide
bad(':qq ([ a b -- r q ]) N/ ;', 'divisor')
ok(':qq ([ a b:1.. -- r q ]) N/ ;')
ok(':zz ([ a b -- r q ]) ; :qq ([ a b -- r q ]) " Uzz N/ ;')
ok(':qq ([ a b -- r q ]) $00000001 L| N/ ;')
# select
bad(':mm ([ a b f -- x ]) C? ;', 'select')
ok(':mm ([ a b -- x ]) O O < C? ;')
ok(':gg ([ a b -- f ]) < ; :mm ([ a b c d -- x ]) gg C? ;')     # g's flag range flows to m
ok(':mm ([ a b f:..1 -- x ]) C? ;')
# alignment
bad(':ff ([ a -- n ]) @ ;', 'multiple of 4')
ok(':ff ([ a:cell -- n ]) @ ;')
ok(':ff ([ i -- n ]) $00000004 N* $00001000 + @ ;')
bad(':ff ([ i -- n ]) $00001001 + @ ;', 'multiple')
ok(':ff ([ a:cell -- b ]) A> A@ _ A@ _ A< ;')                   # A stays aligned through F
bad(':ff ([ a -- ]) A> A@ _ A< $00000001 + A> A@ _ ;', 'F needs A')
# loops: the word's own contract is its invariant
bad(':xx ([ m n -- ]) _ _ ; :ll ([ m:..10 n -- ]) " Uxx $00000001 - % $00000002 N* % Jll ;', 'at the jump back')
ok(':xx ([ m n -- ]) _ _ ; :ll ([ m:..10 n -- ]) " Uxx $00000001 - % $00000001 L> % Jll ;')
# ... or written by witness.py from the values the loop is entered with
ok(':xx ([ a n -- ]) _ _ ; :ll ([ a n -- ]) " Uxx $00000001 - % " @ _ $00000004 + % Jll ; :mm ([ -- ]) $00002000 $00000008 ll ;')
bad(':xx ([ a n -- ]) _ _ ; :ll ([ a n -- ]) " Uxx $00000001 - % " @ _ $00000002 + % Jll ; :mm ([ -- ]) $00002000 $00000008 ll ;',
    'll: @ address')                    # no invariant holds: the tool writes none, the checker refuses
# with no witness written in, the checker alone refuses the loop: it doesn't infer
try: _check_source(':xx ([ a n -- ]) _ _ ; :ll ([ a n -- | dec 1 ]) " Uxx $00000001 - % " @ _ $00000004 + % Jll ; :mm ([ -- ]) $00002000 $00000008 ll ;'); raise AssertionError
except RangeLawError as e: assert 'll: @ address' in str(e), e
assert witnessed(':xx _ _ ; :ll ([ a n -- ]) " Uxx $00000001 - % " @ _ $00000004 + % Jll ; :mm ([ -- ]) $00002000 $00000008 ll ;') == \
    ':xx _ _ ; :ll ([ a:cell n -- | dec 1 ]) " Uxx $00000001 - % " @ _ $00000004 + % Jll ; :mm ([ -- ]) $00002000 $00000008 ll ;'
# outputs
bad(':bb ([ c -- d:..9 ]) $0000000O L& ;', 'output 1 may be 0..15')
ok(':bb ([ c -- d:..9 ]) $00000007 L& ;')
# Law 3's rec N: the bound it needs (here n <= 12) must be the word's own input rule,
# so it is checked at every caller, the prompt included (red-team issue #5)
def raw_bad(src, frag):
    try: _check_source(src)
    except RangeLawError as e:
        assert frag in str(e), (src, str(e)); return
    raise AssertionError('accepted: ' + src)
raw_bad(':xx ([ n -- n ]) ; :ff ([ n -- n | rec 13 dec 1 ]) " Uxx $00000001 - ff $00000001 + ;',
        'rec 13 holds only if input 1 is at most 12')
raw_bad(':oo ([ a -- a ]) _ #01 ; :aa ([ n -- n! | rec 5 dec 1 ]) " Uoo " #01 - aa N* ;',   # issue #5
        'rec 5 holds only if input 1 is at most 4')
R = ':xx ([ n -- n ]) ; :ff ([ n:..12 -- n | rec 13 dec 1 ]) " Uxx $00000001 - ff $00000001 + ;'
ok(R + ' :mm ([ -- n ]) $0000000L ff ;')
raw_bad(R + ' :mm ([ n -- n ]) ff ;', 'calls ff with argument 1 = 0..4294967295, but it needs ..12')
ok(R + ' :mm ([ n -- n ]) $0000000O L& " $0000000M < Uxx ff ;')
raw_bad(R + ' :mm ([ n -- n ]) $0000000O L& $0000000L O < Uxx ff ;', '13..15')     # the guard the wrong way round
# a word with no input rules is checked once, from any input: callers that need
# more get it a contract, which witness.py proposes from what they pass
try: _check_source(':ss ([ x u -- y ]) L< ; :dd ([ x -- y ]) $00000007 ss ;'); raise AssertionError
except RangeLawError as e: assert 'ss: shift amount' in str(e), e
assert witnessed(':ss ([ x u -- y ]) L< ; :dd ([ x -- y ]) $00000007 ss ;') == ':ss ([ x u:$7..$7 -- y ]) L< ; :dd ([ x -- y ]) $00000007 ss ;'
h, info, _ = ok(':ss ([ x u -- y ]) L< ; :dd ([ x -- y ]) $00000007 ss ;')
assert info[h.table['ss']]['checked'] == 'contract' and info[h.table['dd']]['checked'] == 'any input'
bad(':ss ([ x u -- y ]) L< ;', 'shift')                      # nothing calls it: no witness to propose
# A: its rule is checked at entry and at the jump back; a:keep is checked too
ok(':ff ([ -- n | A:cell ]) Ac ; :gg ([ -- n ]) $00002000 A> ff ;')
bad(':ff ([ -- n | A:cell ]) Ac ; :gg ([ -- n ]) $00002001 A> ff ;', 'it needs A:cell')
bad(':ff ([ -- | a:keep ]) $00000001 A> ;', 'a:keep')
ok(':ff ([ -- | a:keep ]) A< $00000001 A> A> ; :gg ([ -- n ]) $00002000 A> ff Ac ;')   # A put back: kept
ok(':ff ([ -- ]) ; :gg ([ -- n ]) $00002000 A> ff Ac ;')                      # untouched: kept, computed
bad(':ff ([ -- ]) $00000001 A> ; :gg ([ -- n ]) $00002000 A> ff Ac ;', '@a needs A')
# cell invariants: checked at every store, assumed at every fetch
C = ':vv ([ -- | @$2000:..31 @$2000:=0 ]) ; '
ok(C + ':pp ([ x -- ]) $0000001O L& $00002000 ! ; :ss ([ x -- y ]) $00002000 @ L< ;')
bad(C + ':pp ([ x -- ]) $00002000 ! ;', 'stores 0..4294967295 into memory at 0x2000')
h, info, obl = ok(C + ':pp ([ x a:cell -- ]) ! ;')
assert obl and 'needs Law 5' in obl[0] and '0x2000' in obl[0], obl
bad(':vv ([ -- | @$2000:1.. ]) ;', 'no starting value')          # a rule needs a start
bad(':vv ([ -- | @$2000:1.. @$2000:=0 ]) ;', 'starts at 0, outside')   # ... that keeps the rule
ok('$00000005 $00002000 ! :vv ([ -- | @$2000:1.. @$2000:=5 ]) ; :qq ([ a -- r q ]) $00002000 @ N/ ;')  # never 0: a safe divisor
bad('$00000005 $00002000 ! :vv ([ -- | @$2000:1.. @$2000:=5 ]) ; :pp ([ -- ]) $00000000 $00002000 ! ;', 'stores 0')
# a starting value is a claim about memory: it must be true when the program begins
bad(':vv ([ -- | @$2000:1.. @$2000:=5 ]) ;', 'declared to start at 5, but it holds 0')
# red-team issue #3: a start declared on memory the compiler uses, which holds something else
import redteam as _rt
_r3 = _rt.handle({'tool': 'check', 'lang': 'forthright', 'source': '([ @$10c..$10f:cell @$10c:=0 ]) : g ([ -- n ]) $10c @ @ ;'})
assert _r3.get('refused_by') == 'Law 4' and 'declared to start at 0' in _r3['message'], _r3
bad(':vv ([ -- | @$2000:..9 @$2000..$2007:=0 @$2004:=1 @$2004:=2 ]) ;', 'two starting values')
# regions: a rule on every cell of a buffer
Bf = ':vv ([ -- | @$3000..$300f:..9 @$3000..$300f:=0 ]) ; '
ok(Bf + ':pp ([ x i -- ]) $00000003 L& $00000004 N* $00003000 + % $00000007 L& % ! ;')        # any cell, value fits
bad(Bf + ':pp ([ x i -- ]) $00000003 L& $00000004 N* $00003000 + % $0000000O L& % ! ;', 'into memory at 0x3000..0x300f')
h, info, obl = ok(Bf + ':pp ([ x i -- ]) $00000007 L& $00000004 N* $00003000 + % $0000000O L& % ! ;')  # may run past it
assert len(obl) == 1 and '0x3000..0x300f' in obl[0], obl
ok(Bf + ':gg ([ i -- n ]) $00000003 L& $00000004 N* $00003000 + @ ; :ss ([ x i -- y ]) gg $00000003 L& L< ;')
ok(Bf + ':gg ([ i -- n ]) $00000003 L& $00000004 N* $00003000 + @ ; :ss ([ x i -- y ]) gg L< ;')    # fetched value <= 9
bad(Bf + ':gg ([ i -- n ]) $00000007 L& $00000004 N* $00003000 + @ ; :ss ([ x i -- y ]) gg L< ;', 'shift')  # may read past
# rules on the same cell combine
ok(':vv ([ -- | @$3000..$300f:..100 @$3008:cell @$3000..$300f:=0 ]) ; :ff ([ -- n ]) $00003008 @ @ ; :gg ([ -- ]) $00000040 $00003008 ! ;')
bad(':vv ([ -- | @$3000..$300f:..100 @$3008:cell @$3000..$300f:=0 ]) ; :gg ([ -- ]) $00000041 $00003008 ! ;', 'invariant')
bad(':vv ([ -- | @$3000..$300f:..100 @$3008:cell @$3000..$300f:=0 ]) ; :gg ([ -- ]) $00000104 $00003008 ! ;', '0..100')
bad(':vv ([ -- | @$3000..$300f:..9 @$3000..$300f:=0 ]) ; :pp ([ c -- ]) $00003004 MB ;', 'byte')

# the real checkers pass Law 4
info, obl = check(run(open(_HERE + '/law1.hal').read()))
assert obl and all('needs Law 5' in o for o in obl), obl
assert {o.split(':')[0] for o in obl} == {'8', 'bb', 'hh', 'ii'}, obl
print('law1.hal passes Law 4 (%d words); %d store sites left for Law 5' % (len(info), len(obl)))

# law2.fs, with its invariant written in Forthright: 0 VARIABLE log-addr ([ cell ])
from forth_harness import forth_on, forth, dictionary_names
from program import from_log
B = open(_HERE + '/forthright.fs').read()
first = len(forth_on(B, "").defs); h = forth_on(B, open(_HERE + '/decl.fs').read() + open(_HERE + '/law2.fs').read())
prog = from_log(h); names = dictionary_names(h)
by = {w['key']: w for w in prog}
need = {w['key'] for w in prog if names.get(w['num']) == 'law2'}; todo = list(need)
while todo:
    for op in by[todo.pop()]['ops']:
        if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
info, obl = check([w for w in prog if w['key'] in need], decls=prog)
assert obl and all('needs Law 5' in o for o in obl), obl
sites = {o.split(':')[0] for o in obl}
print('law2.fs passes Law 4 (%d words); store sites left for Law 5: %d (%d obligations)'
      % (len(info), len(sites), len(obl)))
# Forthright declarations: rules and starting values, checked
def decl(src):
    return check([], decls=from_log(forth_on(B, src)))
decl('5 VARIABLE d ([ 1..10 ])  7 3 BUFFER: t ([ ..9 ])  $100 VARIABLE p ([ cell ])')
hm = forth_on(B, '5 VARIABLE d ([ 1..10 ])  7 8 BUFFER: t ([ ..9 ])  0 VARIABLE plain  -1 VARIABLE e  d @ t 4 + @ e @')
from hal_model import stack as stk
assert stk(hm)[-3:] == [5, 7, 0xffffffff], stk(hm)   # starts really are in memory
for src, frag in [('0 VARIABLE z ([ 1..10 ])', 'starts at 0, outside'),
                  ('0 8 BUFFER: z ([ 1.. ])', 'starts at 0, outside'),
                  ('0 VARIABLE z  z 4 1 10 holds-range', 'starts at 0, outside')]:
    try: decl(src); raise AssertionError('accepted ' + src)
    except RangeLawError as e: assert frag in str(e), e
# ---- the new operations under Law 4 ----------------------------------------------------
ok(':rr ([ x u -- y ]) Ll ;')                                    # rotate: any amount is fine
ok(':ww ([ i -- n ]) $00000002 N* $00002000 + Mw ;')                       # 16-bit: even is enough
bad(':ww ([ i -- n ]) $00002001 + Mw ;', 'must be even')
ok(':ww ([ i -- n ]) $000000OO L& $00000002 N* $00002000 + Mw $0000001O L& ;')
ok(':bb ([ -- c ]) $00002001 A> Ab ;')                                # byte via A: no alignment
# @a !a a+: A doesn't move, so it must already be aligned; a+ keeps alignment when n is a multiple of 4
ok(':aa ([ x -- ]) $00002000 A> AC  $00000008 A+ Ac _ ;')
bad(':aa ([ -- n ]) $00002002 A> Ac ;', '@a needs A to be a multiple of 4')
bad(':aa ([ x -- ]) $00002000 A> $00000002 A+ AC ;', '!a needs A to be a multiple of 4')
ok(':aa ([ i -- n ]) $00000003 L& $00000004 N* $00002000 A> A+ Ac ;')                   # a computed, aligned offset
# ---- typed declarations: rules on the items, RANGE names, signed ranges -------------
U = '([ range u8 0..255 ])  ([ range sh 0..31 ])  ([ range i8 -128..+127 ]) '
ok(U + ':ss ([ x:u8 n:sh -- y ]) L< ;')                         # name:RANGE
ok(U + ':ss ([ u8 sh -- y ]) L< ;')                              # a RANGE name alone
bad(U + ':ss ([ x:u8 n:u8 -- y ]) L< ;', 'shift amount')
ok(U + ':ss ([ x 0..31 -- y ]) L< ;')                            # a range alone
bad(U + ':cc ([ x -- y:u8 ]) $000001OO L& ;', 'output 1 may be 0..511, but the contract says 0..255')
ok(U + ':cc ([ x -- y:u8 ]) $000000OO L& ;')
bad(U + ':cc ([ x:u8 -- y ]) ; :dd ([ -- ]) $00000100 cc _ ;', 'needs 0..255')
# signed: a range written with + or - ; one crossing zero holds negative values
ok(U + ':nn ([ -- y:i8 ]) $OOOOOO80 ;')                          # -128
ok(U + ':nn ([ -- y:i8 ]) $0000007O ;')                                # +127
bad(U + ':nn ([ -- y:i8 ]) $00000080 ;', 'contract says -128..+127')   # +128
ok(':nn ([ -- y:-5..-1 ]) $OOOOOOOK ;')
bad(':nn ([ -- y:-5..-1 ]) $00000000 ;', '-5..-1')
# a bare `cell` stays a plain name; the alignment rule is  a:cell
ok(':ff ([ cell -- n ]) $00000003 L& ;')
bad(':ff ([ a -- n ]) @ ;', 'multiple of 4'); ok(':ff ([ a:cell -- n ]) @ ;')
ok('([ range ptr 0..$ffffffff cell ]) :ff ([ a:ptr -- n ]) @ ;')  # alignment inside a RANGE
# RANGE names work in memory rules too
ok(U + '$00000003 $00002000 ! ([ @$2000:sh @$2000:=3 ]) :ss ([ x -- y ]) $00002000 @ L< ;')
# one number syntax: $hex, #decimal, plain decimal, a sign first
ok(':ss ([ x u:#0..#31 -- y ]) L< ;'); ok(':ss ([ x u:..$1f -- y ]) L< ;')
bad(':ss ([ x u:..$20 -- y ]) L< ;', 'shift amount')
ok(':nn ([ -- y:-$80..+#127 ]) $OOOOOO80 ;')
ok('$00000003 $00002000 ! ([ @$2000:..9 @8192:=3 ]) :ss ([ x -- y ]) $00002000 @ L< ;')   # $2000 and 8192 are one cell
bad(':ff ([ a:..1f -- ]) _ ;', 'cannot read the number')
# mistakes are reported
for src, frag in [(':ff ([ a:nope -- ]) _ ;', 'not a range, cell, or a RANGE name'),
                  (':ff ([ a -- @$2000:..9 ]) ;', 'a memory rule among the stack items'),
                  ('([ range r 5..2 ])', 'low bound is above'),
                  ('([ range r 1..5 ]) ([ range r 1..6 ])', 'defined twice'),
                  (':ff ([ a:-1..+$80000000 -- ]) _ ;', 'outside 32-bit values')]:
    bad(src, frag)
# parts: helpers tagged  part  belong to the next non-part definition and are
# analysed only inline there, with the values the parent passes
h, info, _ = ok(':pp ([ x u -- y | part ]) L< ; :aa ([ x -- y ]) $00000003 pp ;')
assert [v['checked'] for v in info.values() if v['name'] == 'pp'] == ['part of aa'], info
bad(':pp ([ x u -- y | part ]) L< ; :aa ([ x -- y ]) $00000020 pp ;', 'shift amount')
ok(':pp ([ x u -- y | part ]) L< ; :qq ([ x u -- y | part ]) pp ; :aa ([ x -- y ]) $0000001O qq ;')
bad(':pp ([ x u -- y | part ]) L< ; :aa ([ x -- y ]) $00000003 pp ; :bb ([ x -- y ]) $00000003 pp ;',
    'bb: uses pp, which is a part of aa')
bad(":pp ([ x u -- y | part ]) L< ; :aa ([ -- a ]) 'pp ;", 'takes the address of pp')
bad(':aa ([ x -- y ]) ; :pp ([ x u -- y | part ]) L< ;', 'a part with no parent')
# Forthright: RANGE name ([ rules ]), and typed declarations
hT = forth_on(B, ' RANGE u8 ([ 0..255 ])  RANGE sh ([ 0..31 ])  : shl ([ x:u8 n:sh -- y ]) lshift ; '
              ': bad ([ x n:u8 -- y ]) lshift ; ')
names = dictionary_names(hT)
pT = from_log(hT); keep = [w for w in pT if names.get(w['num']) in ('shl', 'bad')]
for w in keep: w['name'] = names[w['num']]
from program import Program
progT = Program(keep); progT.decls = pT.decls
try:
    check(progT); raise AssertionError('bad was accepted')
except RangeLawError as e:
    assert 'bad' in str(e) and 'shift amount' in str(e), e
progT = Program([w for w in keep if names.get(w['num']) == 'shl']); progT.decls = pT.decls
check(progT)
# ---- tags decide (stage D): untagged words wrap; a tagged number's + - * must be exact
ok(':aa ([ x -- y ]) $00000001 + ;'); ok(':aa ([ x -- y ]) $00000001 - ;')
bad(':aa ([ x:u32 -- y ]) $00000001 + ;', 'carry past 32 bits')
bad(':aa ([ x:u32 -- y ]) $00000001 - ;', 'go below 0')
ok(':aa ([ x:u32:1.. -- y ]) $00000001 - ;'); ok(':aa ([ x:u32:..10 y:0..10 -- z ]) + ;')
bad(':aa ([ x:u32 y -- z ]) + ;', 'carry')                                # an untagged operand must fit
ok(':aa ([ x:s32:-5..+5 -- y:s32:-6..+4 ]) $00000001 - ;')               # signed reading, signed contract
bad(':aa ([ x:s32 -- y ]) $00000001 - ;', 'on an s32 may overflow')
ok(':aa ([ x:s32:-100..+100 y:s32:-100..+100 -- z:s32:-10000..+10000 ]) N* ;')
bad(':aa ([ x:s32:..100 -- y:s32 ]) $00000002 N* ;', 'on an s32 may overflow')
ok(':aa ([ x:u32 -- y ]) $00000001 Nc Sn ;')                               # +%: wrapping on purpose
ok(':aa ([ p:addr -- q ]) $00000008 + ;')                                  # addr is bounded by memory
bad(':aa ([ x:u32:..10 -- y:u32 ]) $00000005 + ; :bb ([ x:u32:..10 -- y ]) aa $OOOOOOOO + ;',
    'carry')                                                               # the tag goes through the call
ok(':aa ([ x:s32:-5..+5 -- f:flag ]) $00000000 Cs ;')                      # signed < on an s32
# mixed readings, by value (2026-12-23): a tagged unsigned read as an s32 must mean the same number
bad(':aa ([ n:u32 x:s32:-5..+5 -- y ]) + ;', 'read as an s32 must lie in')
ok(':aa ([ n:u32:..1000 x:s32:-5..+5 -- y:s32:-5..+1005 ]) + ;')
bad(':aa ([ n:u32 x:s32:-5..+5 -- f ]) Cs ;', 'read as an s32 must lie in')
ok(':aa ([ n:u32:..9 x:s32:-5..+5 -- f ]) Cs ;')
ok(':aa ([ n:s32:-5..+5 -- y:s32:-6..+4 ]) $OOOOOOOO + ;')                 # an untagged literal is bits: -1
# a tag survives into an inline part, ForthRight's IF branches (review 2026-12-23)
bad(':pp ([ x -- y | part ]) $00000001 + ; :aa ([ x:u32 -- y ]) pp ;', 'carry')
ok(':pp ([ x -- y | part ]) $00000001 + ; :aa ([ x:u32:..9 -- y ]) pp ;')
print('all range-law tests passed')
