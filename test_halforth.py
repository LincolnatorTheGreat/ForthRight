"""Tests for halforth.hal (the Forthright bootstrap compiler) and prims.fs.
Every compiled Forth word is then checked by Laws 1-3, by the Merkle layer,
and by the HAL-written Law 1 checker, which must agree with the Python one."""
from forth_harness import forth, forth_words, signed
from stack_check import check as l1, StackLawError
from depth_check import peaks as l2
from term_check import check as l3
from merkle import check_incremental, Store
from law1_hal_harness import hal_check_log

def run(src): h = forth(src); return signed(h), ''.join(h.out)

# ---- interpreter ---------------------------------------------------------
assert run(' 1 2 3 $ff -7 ') == ([1, 2, 3, 255, -7], '')
# one number syntax: #decimal, $hex, plain decimal, and a - or + sign first
assert run(' #10 +3 +#12 -#7 -$10 +$ff ') == ([10, 3, 12, -7, -16, 255], '')
assert run(' 1 $ 2 ')[1] != '' and run(' 1 # 2 ')[1] != ''          # a prefix with no digits
assert run(' #1f ')[1] != ''                                        # hex digits after #
assert run(' 1 ( a comment ) 2 + ') == ([3], '')
assert run(' 1 2 zork 3 ') == ([1, 2, 3], '? zork\n')          # unknown word: report, go on
assert run(' 65 emit 66 emit 10 emit ') == ([], 'AB\n')

# ---- primitives (hal0 words) run directly, and do what HAL says -------
assert run(' 5 dup * ') == ([25], '')
assert run(' 7 3 -  2 3 swap  1 2 over  1 2 nip ') == ([4, 3, 2, 1, 2, 1, 2], '')
assert run(' -3 2 <  2 -3 <  3 2 u<  -1 1 u< ') == ([1, 0, 0, 0], '')
assert run(' 6 7 um*  -1 1 um+  17 5 u/mod ') == ([0, 42, 1, 0, 2, 3], '')         # um* and um+ leave the low cell on top
assert run(' $f0 $3c and  $f0 $0f or  5 3 xor  0 invert ') == ([0x30, 0xff, 6, -1], '')
assert run(' 1 4 lshift  $80 4 rshift  -16 2 arshift ') == ([16, 8, -4], '')
assert run(' 10 20 1 select  10 20 0 select ') == ([10, 20], '')
assert run(' 1234 $3000 !  $3000 @  65 $3004 c!  $3004 c@ ') == ([1234, 65], '')
assert run(' 1 2 3 >r ') == ([1, 2, 3], '? >r\n')               # inline-only: not at the prompt

# ---- colon definitions ------------------------------------------------------
assert run(' :0 sq ([ n -- n2 ]) dup * ;0  9 sq ') == ([81], '')
assert run(' :0 t ([ a b -- a 2b ]) >r r@ r> + ;0  2 3 t ') == ([2, 6], '')
assert run(' :0 sq ([ n -- n2 ]) dup * ;0  :0 q ([ n -- n4 ]) sq sq ;0  3 q ') == ([81], '')
assert run(' :0 sq ([ n -- n2 ]) dup * ;0  :0 sq ([ n -- n ]) ;0 ')[1] == '? sq\n'   # names are unique
assert run(' :0 bad dup ;0 ')[1] == '? dup\n'                    # stack comment required

# ---- immediate words run while compiling ---------------------------------
imm = ' hal0: literal ([ n -- ]) Tl ;hal0  :0 ten ([ -- ]) 10 literal ;0 immediate  :0 use ([ -- n ]) ten ;0 '
assert run(imm + ' use use + ') == ([20], '')

# ---- the laws on compiled Forth --------------------------------------------
src = ''':0 sq ([ n -- n2 ]) dup * ;0      :0 sumsq ([ a b -- n ]) sq swap sq + ;0
         :0 cube ([ n -- n3 ]) dup sq * ;0  :0 hyp2 ([ a b c -- f ]) >r sumsq r> sq = ;0 ''' + imm
h = forth(src + ' 3 4 5 hyp2 ')
assert signed(h) == [1]
prog = forth_words(h)
eff, pk, (info, obl) = l1(prog), l2(prog), l3(prog)
by = {w['fname']: w['key'] for w in prog}
assert [eff[by[n]] for n in ('sq', 'sumsq', 'cube', 'hyp2', 'use')] == [(1, 1), (2, 1), (1, 1), (3, 1), (0, 1)]
assert all(i['finishes'] for i in info.values()) and not obl
hs, certs, n, _ = check_incremental(prog, Store(), upto=3)
assert n == len(prog)
try:
    l1(forth_words(forth(':0 sq ([ n -- n n ]) dup * ;0'))); raise AssertionError
except StackLawError as e:
    assert str(e).startswith('sq: declared ( 1 -- 2 ) but body does ( 1 -- 1 )'), e

# ---- the HAL-written Law 1 checker agrees on every compiled Forth word ------
words, err = hal_check_log(h)
for w in prog:
    assert words[w['num']] == eff[w['key']], (w['fname'], words[w['num']], eff[w['key']])
print('HALforth: all tests passed; %d compiled Forth words pass Laws 1-3, '
      'and the HAL Law 1 checker agrees on all of them' % len(prog))

# a number that doesn't fit 32 bits is an error, never cut down; and raw HAL
# in hal0 bodies takes #decimal literals too, with the same check
assert run(' 4294967295 $ffffffff ') == ([-1, -1], '')
assert run(' 4294967296 ')[1] != '' and run(' $100000000 ')[1] != ''
assert run(' hal0: k31 ([ -- n ]) #31 $1f + ;hal0  k31 ') == ([62], '')
assert run(' hal0: big ([ -- n ]) #4294967296 ;hal0 ')[1] != ''
assert run(' $3000 >a 7 !a @a  4 a+ 9 !a  $3004 @ a> ') == ([7, 9, 0x3004], '')
print('HALforth: literals checked; @a !a a+ work')
