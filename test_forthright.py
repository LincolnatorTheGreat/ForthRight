"""Tests for forthright.fs: the real : ; with control structures, compiled by
HALforth. The compiled user words, with all their helper words, are then
checked by Laws 1-3, the Merkle layer and the HAL-written Law 1 checker."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from forth_harness import forth_on, forth, signed, dictionary_names
from program import from_log
from stack_check import check as l1, StackLawError
from depth_check import peaks as l2
from term_check import check as l3, TermLawError
from merkle import check_incremental, Store
from law1_hal_harness import hal_check_log

B = open(_HERE + '/forthright.fs').read()
def run(src): h = forth_on(B, src); return signed(h), ''.join(h.out)

# ---- behaviour -------------------------------------------------------------
TIMES = (': TIMES ([ -- ]) POSTPONE: FOR ;POSTPONE ; immediate  '
         ': END-TIMES ([ -- ]) POSTPONE: NEXT ;POSTPONE ; immediate  ')
ZAP = ': zap ([ n -- ]) drop ;  '
CLS = ': cls ([ n -- c ]) CASE 1 OF 100 ENDOF 2 OF 200 ENDOF 2 3 + OF 500 ENDOF 999 swap ENDCASE ;  '
cases = [
 (': sq ([ n -- n2 ]) dup * ;  7 sq', [49], ''),
 (': ab ([ n -- m ]) dup 0 < IF 0 swap - THEN ;  -5 ab 5 ab', [5, 5], ''),
 (': sg ([ n -- s ]) dup 0 < IF drop -1 ELSE 0 = IF 0 ELSE 1 THEN THEN ;  -7 sg 0 sg 9 sg', [-1, 0, 1], ''),
 (': mx ([ a b -- m ]) over over < IF swap THEN drop 100 + ;  3 9 mx 9 3 mx', [109, 109], ''),
 (': nest ([ a b -- c ]) IF IF 1 ELSE 2 THEN ELSE IF 3 ELSE 4 THEN THEN 10 + ;  1 1 nest 0 1 nest 1 0 nest 0 0 nest',
  [11, 12, 13, 14], ''),
 (': cnt ([ n -- | dec 1 ]) dup IF 1 - RECURSE ELSE drop THEN ;  5 cnt 7', [7], ''),
 (': cnt2 ([ n -- | dec 1 ]) dup 0 = IF drop ELSE 1 - RECURSE THEN ;  5 cnt2 8', [8], ''),
 (': fib ([ n -- f | rec 47 dec 1 ]) dup 2 u< IF ELSE dup 1 - RECURSE swap 2 - RECURSE + THEN ;  10 fib 20 fib', [55, 6765], ''),
 (': sum ([ n -- s ]) 0 swap FOR r@ + NEXT ;  10 sum 0 sum', [55, 0], ''),
 (': fct ([ n -- f ]) 1 swap FOR r@ * NEXT ;  5 fct 0 fct', [120, 1], ''),
 (': stars ([ n -- ]) FOR 42 emit NEXT 10 emit ;  5 stars', [], '*****\n'),
 (': top ([ n -- m ]) dup 10 u< IF EXIT THEN drop 99 ;  3 top', [3], '?ctl\n? top\n'),  # EXIT inside a non-tail IF: refused, and the word abandoned
 (': both ([ n -- ]) dup IF RECURSE ELSE RECURSE THEN ;', [], '?ctl\n'),            # RECURSE in both branches: refused
 (': sq ([ n -- n2 ]) dup * ;  : sq2 ([ n -- m ]) sq sq ;  3 sq2', [81], ''),
 # HAL: words, built from inline words and numbers, inlined at every use
 ('HAL: dbl ([ n -- 2n ]) dup + ;HAL  21 dbl', [42], ''),
 ('HAL: sum3 ([ a b c -- n ]) + + ;HAL  : avg3 ([ a b c -- n ]) sum3 3 u/mod nip ;  3 6 9 avg3', [6], ''),
 ('HAL: rot ([ a b c -- b c a ]) >r swap r> swap ;HAL  1 2 3 rot', [2, 3, 1], ''),
 ('HAL: inc ([ n -- n ]) 1 + ( one more ) ;HAL  HAL: inc2 ([ n -- n ]) inc inc ;HAL  40 inc2', [42], ''),
 (': sq ([ n -- n2 ]) dup * ;  HAL: bad ([ n -- n ]) sq ;HAL', [], '? sq\n'),     # only inline words allowed
 # CONSTANT VARIABLE BUFFER: -- inline literals
 ('42 CONSTANT answer  answer answer +', [84], ''),
 ('0 VARIABLE x  5 x !  x @ 1 + x !  x @', [6], ''),
 ('41 VARIABLE x  x @ 1 +', [42], ''),
 ('0 VARIABLE x  0 VARIABLE y  1 x !  2 y !  x @ y @', [1, 2], ''),
 ('3 VARIABLE x  4 VARIABLE y ([ 1..9 ])  x @ y @', [3, 4], ''),
 ('0 16 BUFFER: buf  7 buf 12 + !  buf 12 + @  65 buf c!  buf c@', [7, 65], ''),
 ('9 8 BUFFER: b2  b2 @ b2 4 + @', [9, 9], ''),
 ('0 VARIABLE n  : bump ([ -- ]) n @ 1 + n ! ;  bump bump bump n @', [3], ''),
 # CASE: a flat chain of arm words joined by tail jumps
 (CLS + '1 cls 2 cls 5 cls 7 cls', [100, 200, 500, 999], ''),
 (CLS + ': two ([ n -- c ]) cls 1 + ;  2 two 9 two', [201, 1000], ''),
 (': ar ([ n -- m ]) CASE 1 OF 10 ENDOF 2 OF 0 IF 7 ELSE 8 THEN ENDOF 0 swap ENDCASE ;  1 ar 2 ar 3 ar', [10, 8, 0], ''),
 (': lp ([ n -- m ]) CASE 1 OF 5 FOR NEXT 42 ENDOF 0 swap ENDCASE ;  1 lp 4 lp', [42, 0], ''),
 (': nc ([ a b -- c ]) CASE 1 OF CASE 1 OF 11 ENDOF 12 swap ENDCASE ENDOF 2 OF drop 20 ENDOF drop 0 swap ENDCASE ;'
  '  1 1 nc 2 1 nc 5 2 nc 7 9 nc', [11, 12, 20, 0], ''),
 (': em ([ n -- ]) CASE ENDCASE ;  5 em 6', [6], ''),
 # EXIT: a tail jump to noop, allowed wherever the rule allows it
 (': ex ([ n -- m ]) CASE 1 OF 100 EXIT ENDOF 2 OF 200 ENDOF 999 swap ENDCASE ;  1 ex 2 ex 3 ex', [100, 200, 999], ''),
 (': ti ([ n -- m ]) dup 5 u< IF 1 + EXIT ELSE drop 77 THEN ;  3 ti 9 ti', [4, 77], ''),
 (': te ([ n -- m ]) dup 5 u< IF 1 + ELSE drop 77 EXIT THEN ;  3 te 9 te', [4, 77], ''),
 (': cr ([ n -- ]) CASE 1 OF RECURSE ENDOF ENDCASE ;', [], '?ctl\n'),          # RECURSE inside CASE: refused
 # declarations ([ ... ]), plain comments, and [ ... ] LITERAL
 (': f ([ -- n ]) [ 3 4 * ] LITERAL 1 + ;  f', [13], ''),
 (': g ([ a -- b ]) ( only a comment ) [ 2 dup + ] LITERAL * ;  5 g', [20], ''),
 ('( a comment at top level )  ([ a program-wide declaration ])  7', [7], ''),
 (': h ( a -- b ) dup ;', [], '? (\n? a\n? --\n? b\n? )\n'),      # a comment is not a declaration
 # the return stack: a value saved with >r is used and taken back inside the same
 # branch, arm or loop pass; the whole word takes back all it saved. Otherwise the
 # definition is refused with ?rstack and left out, so a later use is unknown
 (': t ([ a f -- a ]) swap >r IF 1 ELSE 2 THEN drop r> ;  5 1 t', [5], ''),           # saved around an IF
 (': t ([ a f -- a ]) IF >r r@ r> THEN ;  5 1 t', [5, 5], ''),                      # all inside one branch
 (': t ([ n -- s ]) 0 swap FOR r@ dup >r + r> drop NEXT ;  4 t', [10], ''),   # inside one pass
 (': t ([ n -- m ]) CASE 1 OF 7 >r r@ r> + ENDOF 0 swap ENDCASE ;  1 t', [14], ''),  # inside one arm
 (': t ([ a f -- a ]) swap >r IF r@ drop THEN r> ;  5 1 t', [5, 1], '?rstack\n? t\n'),   # r@ inside an IF
 (': t ([ a f -- ]) >r IF r> drop THEN ;  5 1 t', [5, 1], '?rstack\n? t\n'),            # r> inside an IF
 (': t ([ a f -- a | may-end ]) swap >r BEGIN r@ WHILE AGAIN r> ;  5 3 t', [5, 3], '?rstack\n? t\n'),
 (': t ([ a n -- a ]) swap >r CASE 1 OF r@ ENDOF ENDCASE r> ;  5 1 t', [5, 1], '?rstack\n? t\n'),
 (': t ([ a f -- ]) IF >r ELSE drop THEN ;  5 1 t', [5, 1], '?rstack\n? t\n'),          # a branch left unbalanced
 (': t ([ a -- ]) >r ;  5 t', [5], '?rstack\n? t\n'),                                   # never taken back
 (': t ([ a -- ]) >r r> r> ;  5 t', [5], '?rstack\n? t\n'),                             # taken back twice
 (': t ([ a f -- a ]) swap >r IF r> EXIT THEN r> ;  5 1 t', [5, 1], '?rstack\n? t\n'),  # before EXIT
 (': t ([ a -- ]) >r ;  : t ([ a -- a ]) dup ;  3 t', [3, 3], '?rstack\n'),         # a refused name is free again
 # POSTPONE and POSTPONE: ... ;POSTPONE: new structure words as expansions
 (TIMES + ': stars ([ n -- ]) TIMES 42 emit END-TIMES ;  3 stars', [], '***'),
 (TIMES + ': d3 ([ x -- y ]) 3 TIMES 2 * END-TIMES ;  5 d3', [40], ''),
 (': 0= ([ x -- f ]) 0 = ;  : UNLESS ([ -- ]) POSTPONE 0= POSTPONE IF ; immediate'
  '  : t ([ n -- m ]) dup UNLESS drop 99 THEN ;  0 t 7 t', [99, 7], ''),               # a word, then a structure word
 (': ADD7 ([ -- ]) POSTPONE: 7 + ( a comment ) ;POSTPONE ; immediate  : t ([ n -- m ]) ADD7 ADD7 ;  1 t', [15], ''),
 (': L5 ([ -- ]) POSTPONE LITERAL ; immediate  : t ([ -- n ]) [ 5 ] L5 ;  t', [5], ''),   # an immediate word, called later
 (': BAD ([ -- ]) POSTPONE ; ; immediate', [], '? ;\n'),                                # the end of a definition: refused
 (': BAD ([ -- ]) POSTPONE: zork ;POSTPONE ; immediate', [], '? zork\n'),
 (': UNLESS ([ -- ]) POSTPONE 0= POSTPONE IF ; immediate', [], '? 0=\n'),              # postponed words must exist now
 ('5 1+ 1-', [5], ''),
 # FOR ... NEXT: the count on the return stack during the body; tested before it's decremented
 (': stars ([ n -- ]) FOR 42 emit NEXT ;  3 stars 0 stars', [], '***'),
 (': idx ([ n -- ]) FOR r@ 48 + emit NEXT ;  4 idx', [], '4321'),            # r@ reads the count
 (': dbl ([ x n -- y ]) FOR 2 * NEXT ;  5 3 dbl', [40], ''),                  # the data stack is the body's
 (': nest ([ n -- ]) FOR r@ FOR 42 emit NEXT 10 emit NEXT ;  3 nest', [], '***\n**\n*\n'),
 (': ok2 ([ a n -- a ]) swap >r FOR r@ drop NEXT r> ;  9 2 ok2', [9], ''),     # r@ in the body is the count, not 9
 (': bad ([ n -- ]) FOR r> drop NEXT ;', [], '?rstack\n'),                     # the body takes the count away
 (': bad ([ n -- ]) FOR r> 1 + >r NEXT ;', [], '?rstack\n'),                   # ... or changes it: it's read-only
 (': bad ([ n -- ]) FOR 0 IF r@ drop THEN NEXT ;', [], '?rstack\n'),          # not readable inside an IF
 # WHILE: an exit from a loop pass, as many as wanted; the count is left behind and dropped
 (': upto ([ n -- ]) FOR r@ 3 = 0 = WHILE 42 emit NEXT ;  6 upto 2 upto', [], '*****'),
 (': two ([ n -- ]) FOR r@ 5 = 0 = WHILE 42 emit r@ 2 = 0 = WHILE 46 emit NEXT ;  8 two 3 two', [], '*.*.*.*.*'),
 (': fz ([ n -- n | may-end ]) BEGIN dup 100 u< WHILE dup 7 = 0 = WHILE 1 + AGAIN ;  3 fz 50 fz', [7, 100], ''),
 (': cd ([ n -- | may-end ]) BEGIN dup WHILE 1 - AGAIN drop ;  5 cd 7', [7], ''),
 (': spin ([ -- | forever ]) BEGIN AGAIN ;  : main ([ -- | forever ]) 1 IF spin THEN ;  8', [8], ''),
 (': w ([ f -- ]) WHILE ;', [], '?ctl\n'),                                       # outside a loop
 (': w ([ n -- | may-end ]) BEGIN dup IF WHILE THEN AGAIN ;', [], '?ctl\n'),     # inside an IF in the pass
 (': m ([ n -- ]) FOR AGAIN ;', [], '?ctl\n'),                                   # FOR closes with NEXT
 (': m ([ -- | forever ]) BEGIN NEXT ;', [], '?ctl\n'),                          # BEGIN closes with AGAIN
 (': e ([ n -- ]) FOR EXIT NEXT ;', [], '?ctl\n'),                               # EXIT is for the word, not the pass
 # HLPR: ... ;HLPR, helper parts by hand, and JUMP / 0JUMP
 (ZAP + 'HLPR: st-h ([ n -- | dec 1 ]) dup 0JUMP zap 42 emit 1 - JUMP st-h ;HLPR  : stars ([ n -- ]) st-h ;  3 stars 0 stars', [], '***'),
 ('HLPR: sq ([ n -- n ]) dup * ;HLPR  : f ([ n -- n ]) sq 1 + ;  5 f  3 sq', [26, 3], '? sq\n'),   # the name is freed
 ('HLPR: sq ([ n -- n ]) dup * ;HLPR  : f ([ n -- n ]) sq 1 + ;  : g ([ n -- n ]) 1 + JUMP f ;  2 g', [10], ''),  # a tail call
 (ZAP + ': ab ([ n -- ]) dup 0 = 0JUMP zap drop 42 emit ;  0 ab 5 ab', [], '*'),
 (ZAP + ': b ([ n -- ]) dup IF JUMP zap THEN drop ;', [], '?ctl\n'),           # from a called branch: refused
 (ZAP + ': b ([ n -- ]) FOR JUMP zap NEXT ;', [], '?ctl\n'),                    # from a loop pass: refused
 (ZAP + ': b ([ n -- ]) >r 0 JUMP zap ;', [], '?rstack\n'),                     # with a value saved: refused
 (': b ([ n -- ]) JUMP nope ;', [], '? nope\n'),
 # errors and guards, decided 2026-12-23: a definition whose reading or emitting
 # added an error is abandoned, its name unlinked; misused words report, not crash
 (': cc ([ -- n ]) 5 nosuch ; 7 cc', [7], '? nosuch\n? cc\n'),               # an unknown word: cc is abandoned
 (': cc ([ -- n ]) 5 ; : cc ([ -- n ]) 6 ; cc', [5], '? cc\n'),               # a duplicate: the first stays
 (': ee ([ -- n ]) 4 ; : ff ([ -- n ]) 5 IF ; ee', [4], '?ctl\n'),            # IF with no THEN: caught before emitting
 (': ff ([ -- n ]) 5 THEN ; 7', [7], '?ctl\n'),                               # THEN with no IF
 (': ff ([ f -- n ]) BEGIN 1 NEXT ; 7', [7], '?ctl\n'),                       # BEGIN closed by NEXT
 (': dd ([ -- n ]) ( first a comment ) 9 ; dd', [9], ''),                      # a body that starts with a comment
 ("' nosuch drop 7", [7], '? nosuch\n'),                                      # ' of an unknown name
 ('END-MODULE 7', [7], '? END-MODULE\n'),                                     # no module open
 ('IMPORT nosuch 7', [7], '? nosuch\n'),
 ('IMPORT dup 7', [7], '? dup\n'),                                            # not a module: not run either
 ('MODULE m REEXPORT m END-MODULE 7', [7], '? m\n'),                          # itself: not yet ended
 ('MODULE m export END-MODULE 7', [7], '? export\n'),                         # nothing defined to export
 ('UNLOAD nosuch 7', [7], '? nosuch\n'),
 ('MODULE v ROW: r1 1 , END-MODULE IMPORT v : bb ([ -- ]) r1 ; 7', [7], '? r1\n'),  # a row has no code
]
for src, stack, out in cases:
    got = run(' ' + src + ' ')
    assert got == (stack, out), (src, got, (stack, out))

# ---- the laws on what ForthRight produced ---------------------------------------
def user_words(h, first):
    """The user's words (definition `first` on, with their helpers) plus every
    earlier word they reference, directly or not. The compiler's own words are
    untrusted and left out unless user code actually calls them."""
    prog = from_log(h)
    by_key = {w['key']: w for w in prog}
    need = {w['key'] for w in prog if w['num'] >= first}
    todo = list(need)
    while todo:
        for op in by_key[todo.pop()]['ops']:
            if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need:
                need.add(op[1]); todo.append(op[1])
    names = dictionary_names(h)
    keep = [w for w in prog if w['key'] in need]
    for w in keep: w['name'] = names.get(w['num'])
    return keep, {w['num'] for w in prog if w['num'] >= first}

def prog_ops(prog, key):
    return next(w['ops'] for w in prog if w['key'] == key)

h0 = forth(B); first = len(h0.defs)                 # where the user's words start
good = '''
HAL: sum3 ([ a b c -- n ]) + + ;HAL
HAL: rot ([ a b c -- b c a ]) >r swap r> swap ;HAL
42 CONSTANT answer
0 VARIABLE count
: f ([ -- n ]) answer 1 + ;
: bump ([ -- ]) count @ 1 + count ! ;
: cls ([ n -- c ]) CASE 1 OF 100 ENDOF 2 OF 200 ENDOF 2 3 + OF 500 ENDOF 999 swap ENDCASE ;
: ex ([ n -- m ]) CASE 1 OF 100 EXIT ENDOF 2 OF 200 ENDOF 999 swap ENDCASE ;
: ti ([ n -- m ]) dup 5 u< IF 1 + EXIT ELSE drop 77 THEN ;
: avg3 ([ a b c -- n ]) sum3 3 u/mod nip ;
: sq ([ n -- n2 ]) dup * ;
: ab ([ n -- m ]) dup 0 < IF 0 swap - THEN ;
: sg ([ n -- s ]) dup 0 < IF drop -1 ELSE 0 = IF 0 ELSE 1 THEN THEN ;
: nest ([ a b -- c ]) IF IF 1 ELSE 2 THEN ELSE IF 3 ELSE 4 THEN THEN 10 + ;
: cnt ([ n -- | dec 1 ]) dup IF 1 - RECURSE ELSE drop THEN ;
: fib ([ n -- f | rec 47 dec 1 ]) dup 2 u< IF ELSE dup 1 - RECURSE swap 2 - RECURSE + THEN ;
: sum ([ n -- s ]) 0 swap FOR r@ + NEXT ;
: stars ([ n -- ]) FOR 42 emit NEXT 10 emit ;
: upto ([ n -- ]) FOR r@ 3 = 0 = WHILE 42 emit NEXT ;
: two ([ n -- ]) FOR r@ 5 = 0 = WHILE 42 emit r@ 2 = 0 = WHILE 46 emit NEXT ;
''' + TIMES + ''': dots ([ n -- ]) TIMES 46 emit END-TIMES ;
: dbl ([ x n -- y ]) FOR 2 * NEXT ;
: nest2 ([ n -- ]) FOR r@ FOR 42 emit NEXT 10 emit NEXT ;
'''
h = forth_on(B, good)
prog, mine = user_words(h, first)
eff = l1(prog); pk = l2(prog); info, obl = l3(prog)
named = {w['name']: w['key'] for w in prog if w['num'] in mine and w['name']}
want = {'sum3': (3, 1), 'rot': (3, 3), 'avg3': (3, 1), 'answer': (0, 1), 'count': (0, 1),
        'f': (0, 1), 'bump': (0, 0), 'cls': (1, 1), 'ex': (1, 1), 'ti': (1, 1), 'sq': (1, 1), 'ab': (1, 1), 'sg': (1, 1), 'nest': (2, 1), 'cnt': (1, 0),
        'fib': (1, 1), 'sum': (1, 1), 'stars': (1, 0), 'dots': (1, 0), 'dbl': (2, 1), 'nest2': (1, 0),
        'upto': (1, 0), 'two': (1, 0)}
assert {n: eff[named[n]] for n in want} == want, {n: eff[named[n]] for n in want}
assert all(info[named[n]]['finishes'] for n in want)
helpers = len([n for n in mine]) - len(want)
# avg3 holds no call: sum3 was inlined as raw HAL
assert [op for op in prog_ops(prog, named['avg3'])] == [('add',), ('add',), ('lit', 3), ('umod',), ('nip',), ('ret',)]
# constants and variables are inlined as literals: no calls
assert prog_ops(prog, named['f']) == [('lit', 42), ('lit', 1), ('add',), ('ret',)]
assert [op[0] for op in prog_ops(prog, named['bump'])] == ['lit', 'fetch', 'lit', 'add', 'lit', 'store', 'ret']
hs, certs, nchecked, _ = check_incremental(prog, Store(), upto=3)
words, err = hal_check_log(h)
for w in prog:
    if w['num'] in mine: assert words[w['num']] == eff[w['key']], (w['name'], words[w['num']])

# ---- every FOR pass carries the witness dec 1, and it holds ------------------
from decl_table import Decls, DEC, FOREVER, MAY_END, PART
tab = Decls(prog)
fors = [w for w in prog if w['num'] in mine and DEC in tab.tags(w['key']) and PART in tab.tags(w['key'])]
assert len(fors) == 8, len(fors)              # sum stars upto two dots dbl, nest twice
assert all(tab.tags(w['key'])[DEC] == 1 and info[w['key']]['measure'] == 1 for w in fors)

# ---- loop declarations: the witness written after FOR or BEGIN ------------------
ld = '''
: sum2 ([ n -- s ]) 0 swap FOR ([ s:0..100 -- s ]) r@ + NEXT ;
: wq ([ -- | may-end ]) BEGIN ([ | A:cell ]) key 113 = 0 = WHILE AGAIN ;
: sp ([ -- | forever ]) BEGIN ([ -- ]) AGAIN ;
: lf ([ n -- ]) FOR ([ | A:cell ]) NEXT ;
'''
hl = forth_on(B, ld)
pl, ml = user_words(hl, first)
texts = [w['comment'].split() for w in pl if w['num'] in ml and not w['name']]
assert texts == ['s:0..100 count -- s count | part dec 1'.split(), '| part A:cell may-end'.split(),
                 '-- | part forever'.split(), '| part dec 1 A:cell'.split()], texts
names = {w['name']: w['comment'].split() for w in pl if w['num'] in ml and w['name']}
assert names['sum2'] == 'n -- s'.split(), names          # the word keeps its own declaration
l1(pl); l2(pl); l3(pl)
tl = Decls(pl)
assert [tl.a_rule(w['key']) for w in pl if w['num'] in ml and not w['name']] == \
    [None, (0, 0xFFFFFFFF, 2), None, (0, 0xFFFFFFFF, 2)]
assert run(ld + ' 10 sum2') == ([55], '')
# a loop declaration with the wrong effect is refused by Law 1, like any declaration
try:
    l1(user_words(forth_on(B, ': bad ([ n -- s ]) 0 swap FOR ([ s t -- s ]) r@ + NEXT ;'), first)[0])
    raise AssertionError('expected a Law 1 error')
except StackLawError as e: assert 'declared' in str(e), e

# ---- HLPR: helpers are parts; their witnesses are checked like any others -----
from range_check import check as l4
hh = forth_on(B, ZAP + '''HLPR: st-h ([ n -- | dec 1 ]) dup 0JUMP zap 42 emit 1 - JUMP st-h ;HLPR
: stars ([ n -- ]) st-h ;
HLPR: sq ([ n:..$ffff -- n ]) dup * ;HLPR
: f ([ n -- n ]) $ff and sq 1 + ;
''')
ph, mh = user_words(hh, first)
l1(ph); l2(ph); ih, _ = l3(ph); i4, _ = l4(ph)
th = Decls(ph)
helpers_by_hand = [w for w in ph if w['num'] in mh and PART in th.tags(w['key']) and w['name'] is None]
assert len(helpers_by_hand) == 2, len(helpers_by_hand)
assert [ih[w['key']]['measure'] for w in helpers_by_hand] == [1, None]
assert sorted(i4[w['key']]['checked'] for w in helpers_by_hand) == ['invariant', 'part of f'], i4
try:                                     # sq's contract is checked at its call
    l4(user_words(forth_on(B, 'HLPR: sq ([ n:..$ffff -- n ]) dup * ;HLPR  : f ([ n -- n ]) sq 1 + ;'), first)[0])
    raise AssertionError('expected a Law 4 error')
except Exception as e: assert 'needs ..65535' in str(e) or 'needs' in str(e), e

# ---- the forever loops: forever with no WHILE, may-end with one ---------------
loops = '''
: cd ([ n -- | may-end ]) BEGIN dup WHILE 1 - AGAIN drop ;
: cd2 ([ n -- ]) BEGIN ([ | dec 1 ]) dup WHILE 1 - AGAIN drop ;
: wait ([ -- | may-end ]) BEGIN key 113 = 0 = WHILE AGAIN ;
: fz ([ n -- n | may-end ]) BEGIN dup 100 u< WHILE dup 7 = 0 = WHILE 1 + AGAIN ;
: spin ([ -- | forever ]) BEGIN AGAIN ;
: main ([ -- | forever ]) 0 BEGIN 1 + dup 7 and 0 = IF 46 emit THEN AGAIN ;
: top ([ -- | may-end ]) 3 cd wait spin ;
'''
hf = forth_on(B, loops)
pf, mf = user_words(hf, first)
l1(pf); l2(pf); inf, _ = l3(pf)
names = {w['name']: w['key'] for w in pf if w['num'] in mf and w['name']}
assert {n: inf[names[n]]['class'] for n in names} == \
    {'cd': 'may-end', 'cd2': 'ends', 'wait': 'may-end', 'fz': 'may-end', 'spin': 'forever', 'main': 'forever', 'top': 'may-end'}
tf = Decls(pf)
kinds = ['forever' if FOREVER in tf.tags(w['key']) else 'may-end' for w in pf
         if w['num'] in mf and not w['name'] and (FOREVER in tf.tags(w['key']) or MAY_END in tf.tags(w['key']))]
assert kinds.count('may-end') == 4 and kinds.count('forever') == 2, kinds
# cd counts down, but Law 3 doesn't search, so with no witness it is only may-end.
# cd2 gives the witness dec 1 after BEGIN, and is proven to end: no tag needed.
# wait depends on the keyboard.

# ---- Law 3 holds a word to what its loops can do ------------------------------
def l3_error(src):
    pb, _ = user_words(forth_on(B, src), first)
    try: l3(pb)
    except TermLawError as e: return str(e)
    raise AssertionError('expected a termination error: ' + src)
assert 'may never finish' in l3_error(': wait ([ -- ]) BEGIN key 113 = 0 = WHILE AGAIN ;')
assert 'can return' in l3_error(': wait ([ -- | forever ]) BEGIN key 113 = 0 = WHILE AGAIN ;')
assert 'may never finish' in l3_error(': spin ([ -- | forever ]) BEGIN AGAIN ;  : go ([ -- ]) spin ;')

print('ForthRight: %d behaviour cases pass; %d user words + %d helper words pass Laws 1-3 '
      'with certificates; the HAL Law 1 checker agrees; FOR passes carry dec 1, and Law 3 '
      'sorts BEGIN loops into forever and may-end' % (len(cases), len(want), helpers))
