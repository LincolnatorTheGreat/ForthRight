"""Tests for hal_model.py (draft 1: tail calls, select, scopes)."""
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
ok('$3 $4 +', [7]);  ok('$a $3 -', [7]);  ok('$5 " N*', [25])
ok('$1 $2 %', [2, 1]);  ok('$1 $2 O', [1, 2, 1]);  ok('$1 $2 Sn', [2])
ok('$0 L~', [M32]);  ok('$ff $f L&  $f0 $f L|', [0xF, 0xFF])
ok('$1 $1f L<  $80000000 $1f L>  $80000000 $1f Ls', [0x80000000, 1, M32])
ok('$3 $3 =  $3 $4 =  $3 $4 <  $ffffffff $0 <', [1, 0, 1, 0])
ok('$11 $4 N/', [1, 4])
ok('$2 (a comment) $3 +', [5])
ok(':tt { Sr } + ; $2 $3 tt', [2, 6])            # return stack inside a word

# ---- branchless select ------------------------------------------------
ok('$a $b $1 C?  $a $b $0 C?', [0xA, 0xB])
ok(':mm O O % < C? ; $3 $9 mm  $9 $3 mm  $5 $5 mm', [9, 9, 5])   # unsigned max
bad('$a $b $2 C?', SpecViolation)              # flag must be exactly 0 or 1

# ---- calls and tail calls ----------------------------------------------
ok(':ss " N* ; $7 ss', [49])
ok(':ss " N* ; :qq ss Jss ; $3 qq', [81])           # q = s then *become* s

# absolute value: one-armed conditional, exit word defined first
ab = ':nn $0 % - ;  :aa " $80000000 L& $0 = Unn ; '
ok(ab + '$5 aa', [5]);  ok(ab + '$fffffffb aa', [5])

# IF x ELSE y THEN z   as   r (rest), e (else), w (head)
#   odd n -> 3n + 100,  even n -> n/2 + 100
iet = ':rr $64 + ;  :ee $1 L> Jrr ;  :ww " $1 L& Uee $3 N* Jrr ; '
ok(iet + '$7 ww  $8 ww', [121, 104])

# ---- loops by tail recursion -----------------------------------------
fact = ':dd _ ;  :gg " Udd " { N* } $1 - Jgg ;  :ff $1 % Jgg ; '
ok(fact + '$5 ff', [120]);  ok(fact + '$0 ff', [1]);  ok(fact + '$1 ff', [1])
sm = ':dd _ ;  :uu " Udd " { + } $1 - Juu ;  :ss $0 % Juu ; '
ok(sm + '$a ss', [55]);  ok(sm + '$0 ss', [0])
cp = ':xx _ _ ;  :ll " Uxx $1 - % " @ A! $4 + % Jll ;  :cc % A> Jll ; '
src = '$11 $3000 ! $22 $3004 ! $33 $3008 ! '
ok(src + cp + '$3000 $4000 $3 cc $4000 @ $4004 @ $4008 @', [0x11, 0x22, 0x33])

# a loop that runs a million times without growing the return stack
h = run(':dd _ ;  :ll " Udd $1 - Jll ;  $f4240 ll')
assert stack(h) == [] and h.rdepth() == 0

# ---- scopes: helpers are freed, the last definition is kept ----------
sc = 'B  :rr $64 + ;  :ee $1 L> Jrr ;  :ww " $1 L& Uee $3 N* Jrr ;  E '
ok(sc + '$7 ww $8 ww', [121, 104])
bad(sc + '$7 rr', TranslateError)               # helper r no longer has a name
bad(sc + '$7 ee', TranslateError)
ok(':rr $1 ; ' + sc + 'rr', [1])                 # outer r is restored after E
ok('B :aa $1 ; B :bb aa $1 + ; E :cc bb bb + ; E cc', [4])   # nested scopes
bad('B :aa $1 ;', TranslateError)               # unclosed scope
bad(':xx B ;', TranslateError)                   # scopes only between definitions

# ---- memory, A register, data comma ------------------------------------
ok('$1234 $2000 ! $2000 @', [0x1234])
ok('$41 $2001 MB $2001 Mb $2000 Mb', [0x41, 0])
ok('$4000 A> $9 A! $8 A! $4000 A> A@ A@', [9, 8])
ok('T$ @ $7 T, T$ @ % @', [0x1004, 7])

# ---- um* and um+ against Python ----------------------------------------
random.seed(3)
for _ in range(300):
    a, b = random.getrandbits(32), random.getrandbits(32)
    p, s = a * b, a + b
    assert stack(run('$%x $%x Nm $%x $%x Nc' % (a, b, a, b))) == [p & M32, p >> 32, s & M32, s >> 32]

# ---- I/O ---------------------------------------------------------------
assert ''.join(run('$48 Ie $69 Ie').out) == 'Hi'
assert run(':kk Ik Ie ; kkZ').out == ['Z']

# ---- tick, execute, [ ] ---------------------------------------------------
ok(':ss " N* ; $6 \'ss X', [36])
ok(':vv [ $2 $3 + Tl ] ; vv vv +', [10])

# ---- building code at run time (what the Forth compiler will do) ------
ok('Td $7 Tl $22 Th $4e Th $2a Th $3b Th X', [49])                       # "7 dup *"
ok(':ss " N* ; Td \'ss $0 Tr \'ss $0 Tr $3b Th $3 % X', [81])         # call s, call s
ok(':ss " N* ; Td \'ss $1 Tr $3b Th $5 % X', [25])                 # tail-jump to s
bad('Td $7 Tl', TranslateError)                                # never closed

# ---- the translator rejects malformed text -----------------------------
bad(':xx $1 { ;', TranslateError)       # { not balanced at ;
bad(':xx $1 { Jxx ;', TranslateError)    # ... or at a tail jump
bad(':xx } ;', TranslateError)          # } with nothing stashed
bad(':xx Sr ;', TranslateError)
bad(':xx Uqq ;', TranslateError)         # jump target must already exist
bad('Jxx', TranslateError)              # control flow at top level
bad('jj', TranslateError)               # undefined char
bad(':xx " ', TranslateError)           # input ended inside a definition
bad(':xx [ ; ] ;', TranslateError)      # ; inside [ ]
bad(':xx :yy ; ;', TranslateError)       # nested definition

# ---- precondition violations ---------------------------------------------
bad('_', SpecViolation);  bad('$1 +', SpecViolation)
bad('$1 $20 L<', SpecViolation);  bad('$1 $0 N/', SpecViolation)
bad('$2002 @', SpecViolation);  bad('$1 $10 !', SpecViolation)
bad('$1234 X', SpecViolation);  bad('$1 Tl', SpecViolation)   # C with no definition open
print('all HAL model tests passed')

# ---- declarations ([ ... ]) and comments ( ... ) -------------------------------
from program import from_log, from_code
h = run(':ff ([ a b -- c ]) ( a plain comment ) + ;  ( another )  ([ @$2000:..9 ])  :gg ([ -- n ]) $1 ;')
p = from_log(h)
assert [w['comment'] for w in p] == [' a b -- c ', ' -- n '], p
assert p.decls == [' @$2000:..9 '], p.decls                     # program-wide, between defs
assert from_code(h).decls == p.decls
assert run(':ff ( a b -- c ) + ;').defs[0]['comment'] is None    # a comment is not a declaration
for bad_src, frag in [(':ff $1 ([ -- n ]) ;', 'right after its name'),
                      (':ff ([ a -- b ) ;', 'must end with ])')]:
    try: run(bad_src); raise AssertionError(bad_src)
    except TranslateError as e: assert frag in str(e), e
# W: right after D, the new word's declaration; with nothing open, program-wide
h = run('$6c $2000 MB  $6f $2001 MB  $2000 $2 Tw')
assert from_log(h).decls == ['lo'], from_log(h).decls
print('declaration tests passed')

# ---- prefix tables: one level, a prefix is never an op by itself ------------------
from hal_model import KERNEL_CHARS, op_prefixes
assert len(KERNEL_CHARS) == 33 and op_prefixes() == set('SNLCMAIT')
for bad_src in ['$1 S', '$1 S $2', '$1 Sq', '$1 N ;']:               # prefix alone, or an unknown entry
    try: run(bad_src); raise AssertionError(bad_src)
    except TranslateError: pass
# user names: one character, or a lowercase prefix and ANY printable character
ok(':a( $5 ; :b; a( $1 + ; :H $2 ; :K $3 ; b; H K', [6, 2, 3])
ok(':q# $9 ; :zz q# Jq# ; zz', [9, 9])
bad(':a ;', TranslateError)                                       # a lowercase letter alone isn't a name
bad(':S $1 ;', TranslateError)                                    # prefixes and ops can't be bound
for c in 'K&.GPYFQ':                                             # freed by the prefix tables
    ok(':%s $7 ; %s' % (c, c), [7])
# the log keeps two-character names (DEF + NAME2), and seeHAL shows them
from program import seeHAL
h = run(':a( $5 ; :zz a( Ja( ;')
assert [w['name'] for w in from_log(h)] == ['a(', 'zz']
assert seeHAL(from_log(h)) == ':a( $5 ;\n:zz a( Ja( ;', seeHAL(from_log(h))
# Th feeds characters one at a time, so a prefix waits for its second character
ok(':sq " N* ; Td $22 Th $4e Th $2a Th $73 Th $71 Th $3b Th $3 % X', [81])  # dup N* then sq: a prefix waits for its second character
bad('Td $24 Th', SpecViolation)                                # a literal needs its digits: use Tl

# ---- the new operations -------------------------------------------------------------
ok('Sd  $1 $2 Sd', [0, 1, 2, 3])
ok('$5 $0 $3 Nd  $0 $1 $2 Nd', [2, 1, 0, 0x80000000])             # 64 / 32 bits
bad('$1 $0 $0 Nd', SpecViolation); bad('$1 $5 $3 Nd', SpecViolation)  # d = 0; quotient too big
ok('$80000001 $1 Ll  $80000001 $1 Lr  $12345678 $20 Ll  $1 $24 Lr', [3, 0xC0000000, 0x12345678, 0x10000000])   # $24 = 36, i.e. 4 mod 32
ok('$0 Lz  $1 Lz  $ffffffff Lz  $10000 Lz', [32, 31, 0, 15])
ok('$beef $2000 MW  $2000 Mw  $2001 Mb', [0xBEEF, 0xBE])
bad('$2001 Mw', SpecViolation); bad('$1 $2001 MW', SpecViolation)  # 16-bit needs an even address
ok('$2000 A> $41 AB $42 AB  $2000 A> Ab Ab A<', [0x41, 0x42, 0x2002])
random.seed(9)
for _ in range(300):
    a, u = random.getrandbits(32), random.randrange(64)
    r = u & 31
    assert stack(run('$%x $%x Ll $%x $%x Lr' % (a, u, a, u))) == \
        [(a << r | a >> (32 - r)) & M32, (a >> r | a << (32 - r)) & M32]
    lo, d = random.getrandbits(32), random.getrandbits(32) | 1
    hi = random.randrange(d)
    assert stack(run('$%x $%x $%x Nd' % (lo, hi, d))) == [(hi << 32 | lo) % d, (hi << 32 | lo) // d]
# literals: $hex and #decimal; a value that doesn't fit 32 bits is an error
assert stack(run('$1f $a #31 #0 #4294967295 $ffffffff')) == [31, 10, 31, 0, M32, M32]
assert stack(run(':aa #1 ; :ff #31aa ; ff')) == [31, 1]          # a literal ends at a non-digit: #31, then aa
for src, frag in (('#1f', 'second character'), ('#', 'no decimal digits'), ('$', 'no hex digits'),
                  ('#4294967296', 'does not fit'), ('$100000000', 'does not fit'), (':# ;', 'cannot bind')):
    try: run(src); raise AssertionError('accepted ' + src)
    except AssertionError: raise
    except Exception as e: assert frag in str(e), (src, e)
# A without moving it: @a !a, and a+
ok('$2000 A> $7 AC Ac  $4 A+ $9 AC  $2004 @  A<', [7, 9, 0x2004])
bad('$2001 A> Ac', SpecViolation); bad('$2002 A> $1 AC', SpecViolation)        # cells still need alignment
print('prefix and new-operation tests passed')
