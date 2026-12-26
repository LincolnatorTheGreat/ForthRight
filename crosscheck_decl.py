"""Cross-check: decl.fs (Forthright, run in the HAL model) against
decl_table.py (the reference), cell for cell, on random declarations that
are mostly well formed and partly broken, and on the real programs."""
import os as _os
from shard import mine, case_seed, first
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import random
import sys
import decl_table as d
from decl_table import DeclError
from decl_forth_harness import forth_table, LOG, INDEX, RECS, PW, RNG, B
from hal_model import run, TranslateError


def compare(h, what):
    try:
        t = d.Table(d.log_cells(h)); want = (0, None)
    except DeclError as e:
        t, want = None, (e.code, e.at)
    got, s = forth_table(h)
    assert got == want, (what, 'forth', got, 'reference', want)
    if t is None: return 'error %d' % want[0]
    img = t.image(LOG, INDEX, RECS, PW, RNG)
    bad = [(hex(a), v, s.ld32(a)) for a, v in sorted(img.items()) if s.ld32(a) != v]
    assert not bad, (what, bad[:5])
    return 'ok'


# pieces of declarations: good ones, and ones that break each rule
NUMS = ['0', '9', '31', '#31', '$1f', '$ffffffff', '4294967295', '4294967296', '$100000000', '1f',
        '#1f', '$', '#', '-1', '+5', '-$80', '+$7fffffff', '-$80000000', '+$80000000', '$a0']
GOOD_NUMS = ['0', '9', '31', '#31', '$1f', '$ffffffff', '4294967295', '-1', '+5', '-$80', '+$7fffffff',
             '-$80000000', '$a0']
CLEAN = [False]          # a clean program uses only well-formed pieces
def pick(r, good, bad): return r.choice(good if CLEAN[0] else good + bad)
def num(r): return r.choice(GOOD_NUMS if CLEAN[0] else NUMS)
def rng_tok(r):
    a = r.choice(['', num(r)]); b = r.choice(['', num(r)])
    return a + '..' + b
def rule(r):
    if CLEAN[0]: return r.choice(['cell', 'u8', 'sh', '0..31', '..$ff', '1..', '-5..+5', '+0..', '..-1'])
    return r.choice(['cell', rng_tok(r), rng_tok(r), 'u8', 'sh', 'i8', 'nope', ''])
def fml(r):
    toks = []
    for _ in range(r.randint(1, 5)):
        toks.append(r.choice(['a', 'n', 'p', 'x', 'A', '0', '1', '$ff', '-1', '+', '-', 'and', 'or', '=', 'u<', '<',
                              'invert', 'select', 'lshift'] + ([] if CLEAN[0] else ['zz', '--', '$100000000', '['])))
    named = [['a', '0', '='], ['n', '1', '-'], ['a', 'n', 'u<'], ['a', 'n', 'p', 'select'], ['x', 'invert'],
             ['n', '0', '=', 'a', '9', 'u<', 'or']]
    fixed = [['1', '2', '+'], ['A', '4', 'and'], ['0', 'invert'], ['A', '$ff', 'A', 'select'], ['-1', '3', 'lshift']]
    good = r.choice(fixed if CLEAN[0] and r.random() < .7 else named + fixed)
    body = good if CLEAN[0] or r.random() < .6 else toks
    end = [']'] if CLEAN[0] or r.random() < .9 else []
    return ' '.join(['['] + body + end)
def item(r):
    k = r.random()
    if k < .1: return r.choice(['f:', 'y:', '']) + fml(r)
    if k < .35: return r.choice(['a', 'b', 'x', 'n', 'cell', 'y2'])
    if k < .7: return r.choice(['a', 'n', 'p']) + ':' + rule(r)
    if k < .8: return r.choice([rng_tok(r), 'u8', 'sh', 'i8'])
    if k < .87: return tagged(r)
    if k < .93: return r.choice(['p', 'q', 'u32']) + ':in ' + pick(r, ['$2000', '$2000/16', '8192/4', '$3000/$40'],
                                                                     ['$2000/6', '$2000/0', 'x', '$2000/', '-4', '[ 1 ]'])
    return pick(r, ['z'], ['a--b', '--x', 'q:'])
# built-in tags (stage D): tag, name:tag, name:tag:rule, tag:rule, and a non-tag middle
TAGS_ = ['u32', 's32', 'addr', 'flag', 'char']
def tagged(r):
    t = r.choice(TAGS_)
    good = [t, 'a:' + t, 'n:' + t + ':' + rule(r), t + ':' + rule(r), 'x:s32:-5..+5', 'x:s32:..100',
            'c:char:..9', 'f:flag:1..', 'p:addr:cell']
    return pick(r, good, ['x:nope:..3', 'a:' + t + ':', 's32:', 'x:flag:2..', 'x:s32:$ffffffff..'])
def mem(r):
    a = pick(r, ['$2000', '8192', '$9000', '$fffffff0'], ['$2002', '', '-4', '$fffffffc'])
    n = pick(r, ['', '', '..$200f', '..8199', '..$9004', '..$ffffffff'], ['..$1ffc', '..', '+$10', '..$1ffffffff'])
    sp = pick(r, ['=0', '=-1', '=$ff', rule(r), rule(r), r.choice(['var', 'buffer', 'arena', 'ring', 'memory'])], ['='])
    return '@' + a + n + pick(r, [':'], ['']) + sp
def tag(r):
    k = r.random()
    if k < .2: return r.choice(['rec', 'dec']) + ' ' + pick(r, ['3', '#13', '$d'], ['x', '-1'])
    if k < .25: return 'dec ' + pick(r, ['a', 'n', 'p', 'x', 'cell', '1', 's32', fml(r)], ['zz', '[n'])
    if k < .3: return 'where ' + pick(r, [fml(r)], ['n', ''])
    if k < .3: return r.choice(['import', 'reexport', 'writes']) + ' ' + pick(r, ['3', '$1'], ['x', '-1'])
    if k < .35: return pick(r, ['@$2000:index $3000', 'pure', '@$2000..$2007:in $3000/8'],
                            ['@$2000:index', '@$2000:index x', '@$2000:in $3000/3', '@$2000:in', '@$2000:in [ 1 ]'])
    if k < .5: return r.choice(['forever', 'a:keep', 'part', 'may-end'])
    if k < .6: return 'A:' + pick(r, ['cell', rule(r), 'u8'], ['', 'zz'])
    if k < .9: return mem(r)
    return pick(r, ['@$3000:=7'], ['nope', '|', 'rec'])
def declaration(r):
    k = r.random()
    ins = [item(r) for _ in range(r.randint(0, 3))]
    outs = [item(r) for _ in range(r.randint(0, 2))]
    tags = [tag(r) for _ in range(r.randint(0, 3))]
    if k < .7: toks = ins + ['--'] + outs + (['|'] + tags if tags else [])
    elif k < .8: toks = ['|'] + tags
    elif k < .9 and not CLEAN[0]: toks = ins + ['--'] + outs + ['--'] + ['|'] + tags
    else: toks = tags
    sep = r.choice([' ', ' ', '  ', '\t', ' \n ', ' \r '])
    if not CLEAN[0] and r.random() < .15:              # bytes Python alone once took for spaces (issue #6)
        sep = r.choice(['\x0b', '\x0c', '\x1c', '\x85', '\xa0', ' \x0b '])
    return sep + sep.join(toks) + sep
def range_decl(r):
    name = r.choice(['u8', 'sh', 'i8', 'w'])
    rules = [rule(r) for _ in range(r.randint(0, 3))]
    if CLEAN[0]: return ' range %s %s ' % (name, rule(r))
    return ' range %s %s ' % (name, ' '.join(rules)) if r.random() < .9 else ' range '


def program(r):
    parts = ['([ range u8 0..255 ])'] if r.random() < .8 else []
    for k in range(r.randint(1, 5)):
        c = r.random()
        if c < .2: parts.append('([%s])' % range_decl(r))
        elif c < .35: parts.append('([ %s ])' % ' '.join(mem(r) for _ in range(r.randint(1, 3))))
        else: parts.append(':w%s ([%s]) ;' % ('abcdefghijklmnop'[k], declaration(r)))
    if r.random() < .3: parts.append(':zz ;')
    return ' '.join(parts)


if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 300
    r = random.Random(seed)
    tally = {}
    for _ in range(n):
        if not mine(_): continue
        r.seed(case_seed(seed, _))
        CLEAN[0] = r.random() < .5
        src = program(r)
        try: h = run(src)
        except TranslateError: tally['not HAL'] = tally.get('not HAL', 0) + 1; continue
        res = compare(h, src)
        tally[res] = tally.get(res, 0) + 1
    print('seed %d: %s' % (seed, dict(sorted(tally.items()))))
    # one program for each error code, so every code is compared at least once
    if not first: sys.exit(0)
    EACH = {1: ':aa ([ x:..1f -- ]) ;', 2: ':aa ([ x:..$100000000 -- ]) ;', 3: ':aa ([ x:5..2 -- ]) ;',
            4: ':aa ([ x:nope -- ]) ;', 5: '([ range r 0..3 5..9 ])', 6: '([ range r -10..+10 5..$fffffffa ])',
            7: ':aa ([ -- | nope ]) ;', 8: ':aa ([ -- | rec ]) ;', 9: ':aa ([ -- | part part ]) ;',
            10: '([ @$2000 ])', 11: '([ @$2002:=0 ])', 12: '([ @$2004..$2000:=0 ])',
            14: ':aa ([ a--b ]) ;', 15: ':aa ([ a -- b -- c ]) ;', 16: '([ range r 0..3 ]) ([ range r 0..4 ])',
            17: '([ range r ])', 18: ':aa ([ a -- @$2000:..9 ]) ;', 19: '([ @$2000+4:=0 ])',
            21: ':aa ([ n -- f:[ n 0 = ]) ;',
            24: ':aa ([ x:[ 1 ] -- ]) ;', 26: ':aa ([ x:nope:..3 -- ]) ;', 29: '([ range buffer 0..3 ])',
            30: ':aa ([ p:in $2000/6 -- ]) ;'}
    # a formula is only marked by the table; formula.fs reads it (test_formula.py)
    for src in (':aa ([ n -- | dec [ n 1 - ] ]) ;', ':aa ([ n -- f:[ m ] ]) ;', '([ module ]) ([ export ]) ([ end-module ]) ([ unload ])',
                '([ @$2000..$203f:buffer ]) ([ @$3000:var ]) ([ import 2 ]) ([ reexport $1 ])',
                '([ @$2000..$203f:index $3000 ]) :aa ([ -- | pure writes $2000 writes $3000 ]) ;',
                ':aa ([ x:s32:..100 c:char -- f:flag ]) ;', ':aa ([ p:in $2000/16 n -- q:in $3000 ]) ;',
                ':aa ([ -- | @$2000..$2007:in $3000/8 ]) ;', ':aa ([ s32 n:u32:1.. -- p:addr:cell ]) ;'):
        assert compare(run(src), src) == 'ok', src
    for code, src in EACH.items():
        assert compare(run(src), src) == 'error %d' % code, (code, src)
    assert compare(run('([ range in 0..3 ])'), 'range in') == 'error 29'
    print('every error code agrees: %s' % sorted(EACH))
    if '--quick' not in sys.argv:
        from forth_harness import forth_on
        print('ForthRight + the one-run checker:', compare(forth_on(B, ''.join(open(_HERE + '/' + f).read() for f in ('decl.fs', 'parts.fs', 'ivals.fs', 'effects.fs', 'depth.fs', 'term.fs', 'run.fs', 'formula.fs'))), 'one-run'))
        print('ForthRight + decl.fs:', compare(forth_on(B, open(_HERE + '/decl.fs').read()), 'decl'))
