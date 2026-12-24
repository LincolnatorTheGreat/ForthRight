"""Tests for decl_table.py, the reference for the declaration table."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import itertools
import random
import decl_table as d
from decl_table import DeclError, M32, ANY, CELL


def err(f, code, *a):
    try: f(*a)
    except DeclError as e:
        assert e.code == code, (a, e.code, str(e)); return
    raise AssertionError('accepted %r' % (a,))


# numbers: $hex, #decimal, decimal, a sign first
assert d.number('31') == (31, 0) and d.number('#31') == (31, 0) and d.number('$1f') == (31, 0)
assert d.number('-$80') == (0x80, 2) and d.number('+#127') == (127, 1)
assert d.number('$ffffffff') == (M32, 0) and d.number('4294967295') == (M32, 0)
for t in ('', '$', '#', '+', '1f', '#1f', '$1g', '--1', '1.5', '$-1', 'x'): err(d.number, 1, t)
err(d.number, 2, '4294967296'); err(d.number, 2, '$100000000')

# ranges
assert d.a_range('0..31') == (0, 31, 0) and d.a_range('..$1f') == (0, 31, 0)
assert d.a_range('1..') == (1, M32, 0)
assert d.a_range('-128..+127') == (0xffffff80, 0x7f, 0)        # wraps through 0: 256 values
assert d.a_range('-5..-1') == (M32 - 4, M32, 0)
assert d.a_range('+0..') == (0, 0x7fffffff, 0) and d.a_range('..-1') == (0x80000000, M32, 0)
assert d.a_range('-$80000000..+$7fffffff') == (0x80000000, 0x7fffffff, 0)
err(d.a_range, 3, '5..2'); err(d.a_range, 3, '+1..-1')
err(d.a_range, 2, '-1..+$80000000'); err(d.a_range, 2, '-$80000001..'); err(d.a_range, 2, '-1..$ffffffff')
err(d.a_range, 1, '0..1f')

# meet: checked against sets of values on a small circle of 16, every pair of arcs
def values(r, mask):
    return {(r[0] + k) & mask for k in range(((r[1] - r[0]) & mask) + 1)}

def one_arc(vs, mask):
    if len(vs) == mask + 1: return True
    return sum(1 for v in vs if (v - 1) & mask not in vs) == 1

MASK = 15
arcs = [(a, b, 0) for a in range(16) for b in range(16)]
n = 0
for r, s in itertools.product(arcs, arcs):
    want = values(r, MASK) & values(s, MASK)
    try:
        got = d.meet(r, s, MASK)
        assert want and one_arc(want, MASK) and values(got, MASK) == want, (r, s, got)
    except DeclError as e:
        assert (e.code == 5 and not want) or (e.code == 6 and want and not one_arc(want, MASK)), (r, s, e.code)
    n += 1
assert d.meet((0, M32, 0), CELL) == CELL and d.meet((0, 31, 0), (16, M32, 2)) == (16, 31, 2)
err(d.meet, 5, (0, 3, 0), (5, 9, 0))
err(d.meet, 6, d.a_range('-10..+10'), (5, 0xfffffffa, 0))        # overlaps at both ends

# only space, tab, LF and CR separate tokens, as in decl.fs, law1.hal and the
# HAL translator; other control bytes are part of a token (red-team issue #6)
assert d.tokens(' a\tb\nc\r d ') == ['a', 'b', 'c', 'd']
assert d.tokens('a\x0bb \x0c\x85\xa0') == ['a\x0bb', '\x0c\x85\xa0']
assert d.declaration(' a\x0bb -- c ', {})[:2] == (1, 1)

# items
R = {'u8': (0, 255, 0), 'sh': (0, 31, 0)}
def it(rule, tag=0): return rule + (tag,)                          # an item: its rule and its tag
AI = it(ANY)
assert d.item('x', R) == AI and d.item('cell', R) == AI            # a bare cell is a name
assert d.item('a:cell', R) == it(CELL) and d.item('n:sh', R) == it((0, 31, 0)) and d.item('u8', R) == it((0, 255, 0))
assert d.item('0..9', R) == it((0, 9, 0)) and d.item('y:-1..+1', R) == it((M32, 1, 0))
err(d.item, 4, 'x:nope', R); err(d.item, 4, 'x:', R); err(d.item, 18, '@$2000:..9', R)
# built-in tags (stage D): the tag's own rule, met with any written after it; under s32 a range is signed
assert d.item('x:s32', R) == it(ANY, 2) and d.item('s32', R) == it(ANY, 2) and d.item('n:u32', R) == it(ANY, 1)
assert d.item('f:flag', R) == it((0, 1, 0), 4) and d.item('c:char:..9', R) == it((0, 9, 0), 5)
assert d.item('x:s32:..100', R) == it((0x80000000, 100, 0), 2) and d.item('s32:0..', R) == it((0, 0x7fffffff, 0), 2)
assert d.item('p:addr:cell', R) == it((0, 0xFFFFF, 2), 3) and d.item('x:u32:sh', R) == it((0, 31, 0), 1)
assert d.item_name('s32', R) is None and d.item_name('flag:0..1', R) is None and d.item_name('x:s32', R) == 'x'
err(d.item, 26, 'x:nope:..3', R); err(d.item, 4, 's32:', R); err(d.item, 5, 'x:flag:2..9', R)

# declarations
assert d.declaration(' a b -- c ', R) == (2, 1, [AI] * 3, [])
assert d.declaration(' -- ', R) == (0, 0, [], [])
assert d.declaration(' x u:..31 -- y | rec 13 forever ', R) == \
    (2, 1, [AI, it((0, 31, 0)), AI], [(1, 13, 0, 0, 0, 0), (3, 0, 0, 0, 0, 0)])
assert d.declaration(' | part ', R) == (None, 0, [], [(5, 0, 0, 0, 0, 0)])
assert d.declaration(' @$2000..$200f:..9 @$2000..$200f:=0 @8192:=-1 ', R) == \
    (None, 0, [], [(6, 0x2000, 0x2010, 0, 9, 0), (7, 0x2000, 0x2010, 0, 0, 0), (7, 0x2000, 0x2004, M32, 0, 0)])
assert d.declaration(' -- | @$9000..$9004:cell ', R)[3] == [(6, 0x9000, 0x9008, 0, M32, 2)]
assert d.declaration(' x n:..9 -- y | dec n ', R)[3] == [(2, 1, 0, 0, 0, 0)]      # dec by name
assert d.declaration(' a b n -- | dec a ', R)[3] == [(2, 3, 0, 0, 0, 0)]
assert d.declaration(' n n -- | dec n ', R)[3] == [(2, 1, 0, 0, 0, 0)]             # the top-most
# formulas: only marked here -- start (after the [ token), end (the ] token), offsets
# into the text -- and read by formulas(), as formula.fs does
F1 = ' n -- f:[ n 0 = n 100 u< 0 = or ] '
assert d.declaration(F1, R) == (1, 1, [AI, (9, 32, d.FORMULA, 0)], [])
assert F1[9:32] == ' n 0 = n 100 u< 0 = or '
F2 = ' src dst n -- | where [ src dst u< ] dec [ n 1 - ] '
r2 = d.declaration(F2, R)
assert r2[3] == [(d.WHERE, 23, 35, 0, 0, 0), (d.DECF, 42, 49, 0, 0, 0)] and F2[23:35] == ' src dst u< ' and F2[42:49] == ' n 1 - ', r2
for text in (F1, F2, ' a b f -- x:[ a b f select ] '): d.formulas(text, d.declaration(text, R), R)
for text, code in [(' n -- f:[ m ] ', 22), (' n -- f:[ n n ] ', 23), (' n -- f:[ = ] ', 23),
                   (' n -- f:[ $100000000 ] ', 2), (' A -- f:[ 1 ] ', 27), (' and -- | dec [ 1 ] ', 27),
                   (' n -- | where [ 1 2 ] ', 23)]:
    err(lambda t, R: d.formulas(t, d.declaration(t, R), R), code, text, R)
assert d.input_names(' a u8 b:0..9 -- | x ', R) == ['a', None, 'b'] and d.input_names(' | a -- ', R) == []
err(d.declaration, 9, ' n -- | dec 1 dec [ n ] ', R)                              # one dec, either form
assert d.declaration(' n -- | dec 1 a:keep ', R)[3] == [(2, 1, 0, 0, 0, 0), (4, 0, 0, 0, 0, 0)]
assert d.declaration(' n -- | A:cell may-end ', R)[3] == [(9, 0, d.M32, 2, 0, 0), (8, 0, 0, 0, 0, 0)]
assert d.declaration('| A:0..99', R)[3] == [(9, 0, 99, 0, 0, 0)]
for text, code in [(' a--b ', 14), (' a -- b -- c ', 15), (' cell ', 7), (' -- | nope ', 7),
                   (' -- | rec ', 8), (' -- | rec x ', 8), (' -- | rec -3 ', 8), (' -- | rec 2 rec 3 ', 9),
                   (' @$2002:..9 ', 11), (' @$2004..$2000:..9 ', 12), (' @$2000 ', 10), (' @:..9 ', 10),
                   (' @$2000: ', 10), (' @-4:=0 ', 1), (' @$fffffffc..$1ffffffff:=0 ', 2),
                   (' @$2000+$10:..9 ', 19), (' n -- | dec m ', 8),
                   (' n -- f:[ n 0 = ', 21),
                   (' x:[ 1 ] -- ', 24), (' n -- | where n ', 24), (' n -- | where ', 24), (' n -- | rec [ 1 ] ', 24),
                   (' n -- | [ 1 ] ', 24), (' -- | @$2000:[ 1 ] ', 24),
                   (' x:..1f -- ', 1), (' -- y:5..2 ', 3)]:
    err(d.declaration, code, text, R)

# RANGE declarations
rr = {}
assert d.range_decl(' range ptr 0..$ffffffff cell ', rr) == ('ptr', CELL)
rr['u8'] = (0, 255, 0)
assert d.range_decl(' range small u8 ..9 ', rr) == ('small', (0, 9, 0))
err(d.range_decl, 17, ' range x ', rr); err(d.range_decl, 4, ' range x later ', rr)
err(d.range_decl, 16, ' range u8 0..127 ', rr)
assert d.range_decl(' range u8 0..255 ', rr) == ('u8', (0, 255, 0))   # the same again is fine

# ---- whole logs, from HAL source -----------------------------------------------
from hal_model import run
h = run('([ range u8 0..255 ]) :ss ([ x:u8 n:sh -- y ]) L< ; ([ range sh 0..31 ]) '
        '([ @$2000:sh @$2000:=3 ]) :tt ([ -- ]) ; :uu ;')
t = d.table(h)
names = {x['name']: n for n, x in enumerate(h.defs)}
assert t.words[names['ss']] == (2, 1, [it((0, 255, 0)), it((0, 31, 0)), AI], [])    # sh is defined later: fine
assert t.words[names['tt']] == (0, 0, [], []) and names['uu'] not in t.words
assert t.pw == [(None, 0, [], [(6, 0x2000, 0x2004, 0, 31, 0), (7, 0x2000, 0x2004, 3, 0, 0)])]
assert [(x[0], x[1]) for x in t.ranges] == [('u8', (0, 255, 0)), ('sh', (0, 31, 0))]
cells = d.log_cells(h)
from hal_model import LOG_LO
for name, rule, off, ln in t.ranges:                     # the names point into the log
    assert bytes(h.mem[LOG_LO + off:LOG_LO + off + ln]).decode() == name
# errors carry the log cell of the declaration
try: d.table(run(':aa ; ([ range r 5..2 ])')); raise AssertionError
except DeclError as e:
    assert e.code == 3 and d.log_cells(run(':aa ; ([ range r 5..2 ])'))[e.at] >> 28 == 2

# the image: every cell decl.fs will write
img = t.image(log=0x80000, index=0x60000, recs=0x61000, pw=0x62000, rng=0x63000)
assert img[0x60000 + 4 * names['ss']] == 0x61000
assert [img[0x61000 + 4 * k] for k in range(15)] == [2, 1, 0, 0, 255, 0, 0, 0, 31, 0, 0, 0, M32, 0, 0]   # 4 cells an item: lo hi tz tag
assert img[0x62000] == 1 and img[0x63000] == 2

# ---- agreement: the log table, the checkers' view of it, and law1.hal's counting ------
from stack_check import parse_comment          # the Python mirror of law1.hal's own counter


def agree(h):
    """Table (from the log, as decl.fs builds it) and Decls (from the program
    view, as the Python checkers use it) give the same records; and law1.hal's
    lenient counter agrees with the table's item counts."""
    t = d.table(h)
    from program import from_log
    prog = from_log(h)
    view = d.Decls(prog)
    assert dict(view.rmap) == {n: r for n, r, _, _ in t.ranges}
    for w in prog:
        assert view.words[w['key']] == t.words.get(w['num']), w['comment']
        if w['comment'] is not None:
            n_in, n_out = t.words[w['num']][:2]
            assert parse_comment(w['comment']) == (None if n_in is None else (n_in, n_out)), w['comment']
    assert [r for _, r in view.pw] == t.pw
    return len(t.words), len(t.pw)


law1 = run(open(_HERE + '/law1.hal').read())
print('law1.hal: %d word declarations, %d program-wide' % agree(law1))
from forth_harness import forth_on
B = open(_HERE + '/forthright.fs').read()
hf = forth_on(B, open(_HERE + '/decl.fs').read() + open(_HERE + '/law2.fs').read())
print('ForthRight + law2.fs: %d word declarations, %d program-wide' % agree(hf))
parts = sum(1 for r in d.table(hf).words.values() if (5, 0, 0, 0, 0, 0) in r[3])
assert parts > 20, parts

# random declarations: the table and the checkers' parsers agree whenever the table accepts
rng = random.Random(7)
ITEMS = ['a', 'b', 'x:u8', 'n:sh', '0..31', 'u8', 'cell', 'p:cell', 'y:-5..+5', '..$ff', '1..', 'z:#10..#20',
         'f:[ a b + ]', '[ a 0 = ]', 'q:[ $ff a and ]']
TAGS = ['rec 3', 'dec 1', 'forever', 'a:keep', 'part', '@$2000:..9', '@$2000:=1', 'may-end', 'A:cell', 'A:u8',
        'where [ a b u< ]', 'dec [ a 1 - ]', 'dec a']
ok = rej = 0
for _ in range(400):
    ins = rng.sample(ITEMS, rng.randint(0, 3)); outs = rng.sample(ITEMS, rng.randint(0, 2))
    tg = rng.sample(TAGS, rng.randint(0, 2))
    text = ' '.join(ins + ['--'] + outs + (['|'] + tg if tg else []))
    src = '([ range u8 0..255 ]) ([ range sh 0..31 ]) :ww ([ %s ]) ;' % text
    try:
        agree(run(src)); ok += 1
    except DeclError: rej += 1
print('test_decl_table: meet agrees with sets on all %d arc pairs; %d random declarations: the log table, '
      'the checkers\' view and law1.hal\'s count agree; %d rejected'
      % (n, ok, rej))

# law1.hal itself counts a formula as one item: run it on words whose declarations hold formulas
import law1_hal_harness as L1
from stack_check import check as l1_check, program as l1_program
for src in [':aa ([ n -- f:[ n 0 = n 100 u< 0 = or ] ]) " $00000000 = % $00000064 < $00000000 = L| ;',
            ':bb ([ a b -- c:[ a b + ] ]) + ;  :cc ([ x -- y | where [ x 5 u< ] dec [ x 1 - ] ]) ;',
            ':dd ([ a b f -- x:[ a b f select ] ]) C? ;  :ee ([ a -- [ a 1 - ] ]) ;']:
    h = run(src)
    hal_words, hal_err = L1.hal_check(src)
    py = l1_check(l1_program(h))
    for w in l1_program(h):
        assert hal_words[w['num']] == py[w['key']], (src, w['num'], hal_words[w['num']], py[w['key']])
print('law1.hal counts formulas as one item each, as the table does')
