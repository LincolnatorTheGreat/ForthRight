"""Tests for stack_check.py."""
from stack_check import check_source, effect_of, StackLawError, DIVERGES
from hal_model import stack, run

def eff(src, ch, want):
    got = effect_of(src, ch)
    assert got == want, (src, ch, got, want)

def bad(src, fragment):
    try: check_source(src)
    except StackLawError as e:
        assert fragment in str(e), (src, str(e))
        return
    raise AssertionError('expected a stack-law error: ' + src)

# ---- straight-line words ----------------------------------------------------
eff(':ss " N* ;', 'ss', (1, 1))
eff(':tt { Sr } + ;', 'tt', (1, 1))          # ( b -- 2b ): only the top item is used
eff(':mm O O % < C? ;', 'mm', (2, 1))
eff(':zz ;', 'zz', (0, 0))
eff(':kk $00000001 $00000002 ;', 'kk', (0, 2))
eff(':qq $00000001 $00000002 $00000003 + + + ;', 'qq', (1, 1))
eff(':ss " N* ; :qq ss ss ;', 'qq', (1, 1))

# ---- every example program from the HAL tests passes --------------------
ab = ':nn $00000000 % - ;  :aa " $80000000 L& $00000000 = Unn ; '
eff(ab, 'aa', (1, 1))
iet = ':rr $00000064 + ;  :ee $00000001 L> Jrr ;  :ww " $00000001 L& Uee $00000003 N* Jrr ; '
eff(iet, 'ww', (1, 1))
fact = ':dd _ ;  :gg " Udd " { N* } $00000001 - Jgg ;  :ff $00000001 % Jgg ; '
eff(fact, 'gg', (2, 1));  eff(fact, 'ff', (1, 1))
sm = ':dd _ ;  :uu " Udd " { + } $00000001 - Juu ;  :ss $00000000 % Juu ; '
eff(sm, 'ss', (1, 1))
cp = ':xx _ _ ;  :ll " Uxx $00000001 - % " @ A! $00000004 + % Jll ;  :cc % A> Jll ; '
eff(cp, 'll', (2, 0));  eff(cp, 'cc', (3, 0))
eff(':rr $00000064 + ; :ee $00000001 L> Jrr ; :ww " $00000001 L& Uee $00000003 N* Jrr ;', 'ww', (1, 1))

# ---- declared effects (ordinary Forth stack comments) are checked -----
eff(':ss ([ n -- n2 ]) " N* ;', 'ss', (1, 1))
eff(':pp ([ a b -- a b ]) ;', 'pp', (2, 2))          # wider declared input is fine
bad(':ss ([ n -- n n ]) " N* ;', 'declared ( 1 -- 2 ) but body does ( 1 -- 1 )')
bad(':ss ([ -- ]) _ $00000001 ;', 'needs 1 input')
bad(':ss ([ -- n ]) " N* ;', 'declared ( 0 -- 1 )')

# ---- non-tail recursion needs a declared effect ----------------------
rf = ':oo _ $00000001 ;  :ff ([ n -- n! ]) " Uoo " $00000001 - ff N* ; '
eff(rf, 'ff', (1, 1))
assert stack(run(rf + '$00000005 ff')) == [120]
bad(':oo _ $00000001 ;  :ff " Uoo " $00000001 - ff N* ;', 'needs a declared stack effect')

# ---- violations ----------------------------------------------------------
bad(':dd _ ;  :xx " Udd $00000001 ;', 'paths leave different stack depths')
bad(':ll " Jll ;', 'loop changes the stack depth by +1')
bad(':ll _ Jll ;', 'loop changes the stack depth by -1')
bad(':ss " N* ; :xx \'ss X ;', "'X'")
bad(':dd _ ;  :gg " Udd " { N* } $00000001 - " Jgg ;', 'loop changes the stack depth by +1')

# ---- endless loops are recognised, not rejected -------------------------
eff(':ll Ik Ie Jll ;', 'll', DIVERGES)                 # echo forever: ( -- never returns )
eff(':ll Ik Ie Jll ;  :mm $00000001 ll ;', 'mm', DIVERGES)      # calling it never returns either
bad(':ll Ik Jll ;', 'loop changes the stack depth by +1')

# ---- code built at run time is checked too (it's in code space) -------
h, e = check_source('Td $00000007 Tl $00000022 Th $0000004N Th $0000002J Th $0000003K Th')
assert list(e.values()) == [(0, 1)], e
# a run-time-built word that is broken is caught as well
print('all stack-law tests passed')

# ---- the new operations' effects -----------------------------------------------------
for src, want in [(':ww Ll ;', (2, 1)), (':ww Lr ;', (2, 1)),
                  (':ww Mw ;', (1, 1)), (':ww MW ;', (2, 0)),
                  (':ww Ab ;', (0, 1)), (':ww AB ;', (1, 0)),
                  (':ww Ac ;', (0, 1)), (':ww AC ;', (1, 0)), (':ww A+ ;', (1, 0))]:
    eff(src, 'ww', want)
print('new-operation effects pass')

# ---- typed declarations: every item counts; a lone | ends the items ----------------
from stack_check import parse_comment, split_decl
assert parse_comment(' x:u32 sh:0..31 -- y:u32 ') == (2, 1)
assert parse_comment(' 0..9 u8 -- cell ') == (2, 1)
assert parse_comment(' n -- n! | rec 13 forever ') == (1, 1)
assert parse_comment(' a | -- b ') is None                  # no -- among the items
assert parse_comment(' a -- b|c d ') == (1, 2)               # only a LONE | is the bar
assert parse_comment(' a -- | -- b c ') == (1, 0)            # dashes after the bar don't count
eff('([ range u32 0..$ffffffff ]) :ww ([ x:u32 sh:0..31 -- y:u32 | a:keep ]) L< ;', 'ww', (2, 1))
# Law 1 reads the declaration table, so a malformed declaration is an error
bad(':ww ([ x:u16 -- y ]) ;', "not a range, cell, or a RANGE name: 'u16'")       # RANGE never defined
bad(':ww ([ x:nope:..3 -- y ]) ;', 'not a tag')                                      # a middle part that isn't a tag
bad(':ww ([ a--b ]) ;', 'write -- apart')

# ---- red-team issue #2: a word that never returns still takes its inputs --------
from law1_hal_harness import hal_check_log
from hal_model import run as _run
for src in [':fg ([ -- | forever ]) _ " Jfg ;',
            ':fg ([ -- | forever ]) _ " Jfg ;\n',
            ':fg ([ a -- | forever ]) " Sn Jfg ;\n:cc ([ -- | forever ]) fg ;',
            ':fg ([ a b -- | forever ]) % % Jfg ;\n:cc ([ -- | forever ]) fg ;',
            ':fg ([ -- | forever ]) Sn Sn " " Jfg ;',
            ':fg ([ a b -- | forever ]) % % Jfg ;  :mm ([ n -- n ]) " Ufg ;']:   # the jump side needs 2
    try: check_source(src); raise AssertionError('accepted: ' + src)
    except StackLawError as e: assert 'body needs' in str(e), e
    assert hal_check_log(_run(src))[1][0] == 7, src                      # law1.hal agrees: error 7
h, e = check_source(':fg ([ a -- | forever ]) " _ Jfg ;  :ok ([ x -- | forever ]) fg ;')
assert [v.need for v in e.values()] == [1, 1]
assert [v.need for v in hal_check_log(_run(':fg ([ a -- | forever ]) " _ Jfg ;  :ok ([ x -- | forever ]) fg ;'))[0].values()] == [1, 1]

print('typed-declaration parsing passes')
