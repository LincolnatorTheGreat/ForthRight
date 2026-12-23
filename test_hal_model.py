"""Tests for hal_model.py (draft 1: tail calls, select, scopes)."""
from hal_model import hx
import random
from hal_model import run, stack, SpecViolation, TranslateError, M32

def ok(src, want):
    got = stack(run(src))
    assert got == want, (src, got, want)

def bad(src, exc):
    try: run(src)
    except exc: return
    raise AssertionError('expected %s: %s' % (exc.__name__, src))

# ---- straight-line ops ------------------------------------------------
ok('$00000003 $00000004 +', [7]);  ok('$0000000J $00000003 -', [7]);  ok('$00000005 " N*', [25])
ok('$00000001 $00000002 %', [2, 1]);  ok('$00000001 $00000002 O', [1, 2, 1]);  ok('$00000001 $00000002 Sn', [2])
ok('$00000000 L~', [M32]);  ok('$000000OO $0000000O L&  $000000O0 $0000000O L|', [0xF, 0xFF])
ok('$00000001 $0000001O L<  $80000000 $0000001O L>  $80000000 $0000001O Ls', [0x80000000, 1, M32])
ok('$00000003 $00000003 =  $00000003 $00000004 =  $00000003 $00000004 <  $OOOOOOOO $00000000 <', [1, 0, 1, 0])
ok('$00000011 $00000004 N/', [1, 4])
ok('$00000002 (a comment) $00000003 +', [5])
ok(':tt { Sr } + ; $00000002 $00000003 tt', [2, 6])            # return stack inside a word

# ---- branchless select ------------------------------------------------
ok('$0000000J $0000000K $00000001 C?  $0000000J $0000000K $00000000 C?', [0xA, 0xB])
ok(':mm O O % < C? ; $00000003 $00000009 mm  $00000009 $00000003 mm  $00000005 $00000005 mm', [9, 9, 5])   # unsigned max
bad('$0000000J $0000000K $00000002 C?', SpecViolation)              # flag must be exactly 0 or 1

# ---- calls and tail calls ----------------------------------------------
ok(':ss " N* ; $00000007 ss', [49])
ok(':ss " N* ; :qq ss Jss ; $00000003 qq', [81])           # q = s then *become* s

# absolute value: one-armed conditional, exit word defined first
ab = ':nn $00000000 % - ;  :aa " $80000000 L& $00000000 = Unn ; '
ok(ab + '$00000005 aa', [5]);  ok(ab + '$OOOOOOOK aa', [5])

# IF x ELSE y THEN z   as   r (rest), e (else), w (head)
#   odd n -> 3n + 100,  even n -> n/2 + 100
iet = ':rr $00000064 + ;  :ee $00000001 L> Jrr ;  :ww " $00000001 L& Uee $00000003 N* Jrr ; '
ok(iet + '$00000007 ww  $00000008 ww', [121, 104])

# ---- loops by tail recursion -----------------------------------------
fact = ':dd _ ;  :gg " Udd " { N* } $00000001 - Jgg ;  :ff $00000001 % Jgg ; '
ok(fact + '$00000005 ff', [120]);  ok(fact + '$00000000 ff', [1]);  ok(fact + '$00000001 ff', [1])
sm = ':dd _ ;  :uu " Udd " { + } $00000001 - Juu ;  :ss $00000000 % Juu ; '
ok(sm + '$0000000J ss', [55]);  ok(sm + '$00000000 ss', [0])
cp = ':xx _ _ ;  :ll " Uxx $00000001 - % " @ A! $00000004 + % Jll ;  :cc % A> Jll ; '
src = '$00000011 $00003000 ! $00000022 $00003004 ! $00000033 $00003008 ! '
ok(src + cp + '$00003000 $00004000 $00000003 cc $00004000 @ $00004004 @ $00004008 @', [0x11, 0x22, 0x33])

# a loop that runs a million times without growing the return stack
h = run(':dd _ ;  :ll " Udd $00000001 - Jll ;  $000O4240 ll')
assert stack(h) == [] and h.rdepth() == 0

# ---- names bind statically: a redefinition leaves earlier callers alone ----------
sc = ':rr $00000064 + ;  :ee $00000001 L> Jrr ;  :ww " $00000001 L& Uee $00000003 N* Jrr ;  :rr $00000007 ;  :ee ; '
ok(sc + '$00000007 ww $00000008 ww', [121, 104])
ok(sc + '$00000007 rr', [7, 7])                       # the name now means the newest rr
ok(sc + 'ee', [])                                    # and the newest ee
ok(':aa $00000001 ; :bb aa $00000001 + ; :aa $00000005 ; :cc bb bb + ; cc', [4])   # bb keeps the first aa
ok(':B $00000002 ; :E B B N* ; E', [4])                          # B and E are ordinary names now

# ---- memory, A register, data comma ------------------------------------
ok('$00001234 $00002000 ! $00002000 @', [0x1234])
ok('$00000041 $00002001 MB $00002001 Mb $00002000 Mb', [0x41, 0])
ok('$00004000 A> $00000009 A! $00000008 A! $00004000 A> A@ A@', [9, 8])
ok('T$ @ $00000007 T, T$ @ % @', [0x1004, 7])

# ---- um* and um+ against Python ----------------------------------------
random.seed(3)
for _ in range(300):
    a, b = random.getrandbits(32), random.getrandbits(32)
    p, s = a * b, a + b
    assert stack(run('%s %s Nm %s %s Nc' % hx(a, b, a, b))) == [p >> 32, p & M32, s >> 32, s & M32]

# ---- I/O ---------------------------------------------------------------
assert ''.join(run('$00000048 Ie $00000069 Ie').out) == 'Hi'
assert run(':kk Ik Ie ; kkZ').out == ['Z']

# ---- tick, execute, [ ] ---------------------------------------------------
ok(':ss " N* ; $00000006 \'ss X', [36])
ok(':vv [ $00000002 $00000003 + Tl ] ; vv vv +', [10])

# ---- building code at run time (what the Forth compiler will do) ------
ok('Td $00000007 Tl $00000022 Th $0000004N Th $0000002J Th $0000003K Th X', [49])                       # "7 dup *"
ok(':ss " N* ; Td \'ss $00000000 Tr \'ss $00000000 Tr $0000003K Th $00000003 % X', [81])         # call s, call s
ok(':ss " N* ; Td \'ss $00000001 Tr $0000003K Th $00000005 % X', [25])                 # tail-jump to s
bad('Td $00000007 Tl', TranslateError)                                # never closed

# ---- the translator rejects malformed text -----------------------------
bad(':xx $00000001 { ;', TranslateError)       # { not balanced at ;
bad(':xx $00000001 { Jxx ;', TranslateError)    # ... or at a tail jump
bad(':xx } ;', TranslateError)          # } with nothing stashed
bad(':xx Sr ;', TranslateError)
bad(':xx Uqq ;', TranslateError)         # jump target must already exist
bad('Jxx', TranslateError)              # control flow at top level
bad('jj', TranslateError)               # undefined char
bad(':xx " ', TranslateError)           # input ended inside a definition
bad(':xx [ ; ] ;', TranslateError)      # ; inside [ ]
bad(':xx :yy ; ;', TranslateError)       # nested definition

# ---- precondition violations ---------------------------------------------
bad('_', SpecViolation);  bad('$00000001 +', SpecViolation)
bad('$00000001 $00000020 L<', SpecViolation);  bad('$00000001 $00000000 N/', SpecViolation)
bad('$00002002 @', SpecViolation);  bad('$00000001 $00000010 !', SpecViolation)
bad('$00001234 X', SpecViolation);  bad('$00000001 Tl', SpecViolation)   # C with no definition open
print('all HAL model tests passed')

# ---- declarations ([ ... ]) and comments ( ... ) -------------------------------
from program import from_log, from_code
h = run(':ff ([ a b -- c ]) ( a plain comment ) + ;  ( another )  ([ @$2000:..9 ])  :gg ([ -- n ]) $00000001 ;')
p = from_log(h)
assert [w['comment'] for w in p] == [' a b -- c ', ' -- n '], p
assert p.decls == [' @$2000:..9 '], p.decls                     # program-wide, between defs
assert from_code(h).decls == p.decls
assert run(':ff ( a b -- c ) + ;').defs[0]['comment'] is None    # a comment is not a declaration
for bad_src, frag in [(':ff $00000001 ([ -- n ]) ;', 'right after its name'),
                      (':ff ([ a -- b ) ;', 'must end with ])')]:
    try: run(bad_src); raise AssertionError(bad_src)
    except TranslateError as e: assert frag in str(e), e
# W: right after D, the new word's declaration; with nothing open, program-wide
h = run('$0000006L $00002000 MB  $0000006O $00002001 MB  $00002000 $00000002 Tw')
assert from_log(h).decls == ['lo'], from_log(h).decls
print('declaration tests passed')

# ---- prefix tables: one level, a prefix is never an op by itself ------------------
from hal_model import KERNEL_CHARS, op_prefixes
assert len(KERNEL_CHARS) == 32 and op_prefixes() == set('SNLCMAIT')   # B and E are names now
for bad_src in ['$00000001 S', '$00000001 S $00000002', '$00000001 Sq', '$00000001 N ;']:               # prefix alone, or an unknown entry
    try: run(bad_src); raise AssertionError(bad_src)
    except TranslateError: pass
# user names: one character, or a lowercase prefix and ANY printable character
ok(':a( $00000005 ; :b; a( $00000001 + ; :H $00000002 ; :K $00000003 ; b; H K', [6, 2, 3])
ok(':q# $00000009 ; :zz q# Jq# ; zz', [9, 9])
bad(':a ;', TranslateError)                                       # a lowercase letter alone isn't a name
bad(':S $00000001 ;', TranslateError)                                    # prefixes and ops can't be bound
for c in 'K&.GPYFQ':                                             # freed by the prefix tables
    ok(':%s $00000007 ; %s' % (c, c), [7])
# the log keeps two-character names (DEF + NAME2), and seeHAL shows them
from program import seeHAL
h = run(':a( $00000005 ; :zz a( Ja( ;')
assert [w['name'] for w in from_log(h)] == ['a(', 'zz']
assert seeHAL(from_log(h)) == ':a( #05 ;\n:zz a( Ja( ;', seeHAL(from_log(h))
# Th feeds characters one at a time, so a prefix waits for its second character
ok('Td $00000022 Th $0000004N Th $0000002J Th $0000003K Th $00000003 % X', [9])  # dup N*: a prefix waits for its second character
bad(':sq " N* ; Td $00000073 Th', SpecViolation)                   # a name: Th compiles characters only, names go through Tr
bad('Td $00000024 Th', SpecViolation)                                # a literal needs its digits: use Tl

# ---- the new operations -------------------------------------------------------------
for retired in ('Sd', 'Nd', 'Lz'):                                  # retired 2026-12-19: arith.fs
    bad(retired, TranslateError)
ok('$80000001 $00000001 Ll  $80000001 $00000001 Lr  $12345678 $00000020 Ll  $00000001 $00000024 Lr', [3, 0xC0000000, 0x12345678, 0x10000000])   # $24 = 36, i.e. 4 mod 32
ok('$0000KNNO $00002000 MW  $00002000 Mw  $00002001 Mb', [0xBEEF, 0xBE])
bad('$00002001 Mw', SpecViolation); bad('$00000001 $00002001 MW', SpecViolation)  # 16-bit needs an even address
ok('$00002000 A> $00000041 AB $00000042 AB  $00002000 A> Ab Ab A<', [0x41, 0x42, 0x2002])
random.seed(9)
for _ in range(300):
    a, u = random.getrandbits(32), random.randrange(64)
    r = u & 31
    assert stack(run('%s %s Ll %s %s Lr' % hx(a, u, a, u))) == \
        [(a << r | a >> (32 - r)) & M32, (a >> r | a << (32 - r)) & M32]
# literals: $ and exactly 8 digits from 0-9 J-O (each digit's value is its low
# nybble); # and exactly 10 decimal digits. Anything else is refused by the model.
assert stack(run('$0000001O $0000000J #1O #00 #OO $OOOOOOOO')) == [31, 10, 31, 0, 255, M32]
assert stack(run(':aa #01 ; :ff #1Oaa ; ff')) == [31, 1]          # fixed width: #1O, then aa
from hal_model import hexlit, shortlit, lit, HEX_DIGITS
assert all(ord(c) & 15 == i for i, c in enumerate(HEX_DIGITS)), 'each digit is its low nybble'
for v in (0, 1, 9, 10, 15, 16, 0xdeadbeef, M32):
    assert stack(run(hexlit(v) + ' ' + lit(v))) == [v, v]
for v in (0, 1, 31, 128, 255):
    assert stack(run(shortlit(v))) == [v] and lit(v) == shortlit(v)
assert lit(256) == hexlit(256)
for src, frag in (('#', 'exactly 2 digits'), ('$', 'exactly 8 digits'), ('$1f', 'exactly 8 digits'),
                  ('$0000001f', 'exactly 8 digits'), ('$0000000A', 'exactly 8 digits'),     # conventional hex is refused
                  ('$0000000j', 'exactly 8 digits'), ('#0j', 'exactly 2 digits'),
                  ('#1f', 'exactly 2 digits'), ('#3', 'exactly 2 digits'), (':# ;', 'cannot bind')):
    try: run(src); raise AssertionError('accepted ' + src)
    except AssertionError: raise
    except Exception as e: assert frag in str(e), (src, e)
# A without moving it: @a !a, and a+
ok('$00002000 A> $00000007 AC Ac  $00000004 A+ $00000009 AC  $00002004 @  A<', [7, 9, 0x2004])
bad('$00002001 A> Ac', SpecViolation); bad('$00002002 A> $00000001 AC', SpecViolation)        # cells still need alignment
print('prefix and new-operation tests passed')

# Sp ( k -- x ): the return-stack cell k below the top, left in place (2026-12-22)
assert stack(run(':aa #07 { #00 Sp } _ ; aa')) == [7]
assert stack(run(':bb #01 Sp ; :cc #09 { bb } _ ; cc')) == [9]        # a helper reads its caller's saved value
try: run(':aa #05 Sp ; aa'); raise AssertionError('Sp below the return stack')
except SpecViolation: pass
import stack_check
from program import from_log
for w in from_log(run(':bb ([ -- x ]) #01 Sp ;')):
    try: stack_check.check([w]); raise AssertionError('Stack effects must refuse Sp for now')
    except Exception as e: assert 'unknown op' in str(e) or 'rpick' in str(e), e
print('Sp tests passed')

# Tu ( a -- ): main code from a on given back, for unloading the newest module (2026-12-23)
ok(':aa #05 ; T$ #04 + @ :bb #06 ; Tu :cc #07 ; cc', [7])        # bb's code given back, cc reuses it
bad(':aa [ T$ #04 + @ Tu ] ;', SpecViolation)                      # never with a definition open
bad('$OOOOOOOO Tu', SpecViolation)                                 # past the end of the code
bad('#00 Tu', SpecViolation)                                       # before the start of main code
import hal_model as _hm
h = _hm.HAL(":aa #05 ; T$ #04 + @ :bb #06 ; Tu :cc #07 ;"); h.translate_all()
assert h.addr2def.get(max(h.entries)) is not None and len(h.entries) == 2, 'bb is gone, cc took its place'
print('Tu tests passed')
