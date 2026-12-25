"""run.fs, the run, with every law in it (run_harness.py): random
straight-line HAL words, with typed and tagged input rules, and groups of
parts and their parents, each judged against the Python oracles (Stack
effects, Max stack depth, Termination, Value ranges: every output's interval
equal to range_check's cell for cell, and every refusal for the same reason
at the same word). Also by hand: equal expressions are one node, narrowing
past a test, and the run's own words pass Laws 1-4. crosscheck_run.py runs
the same judge on more programs, natively too (native_run.py)."""
import os, random, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from hal_model import run, lit, LOG_LO, SYSVARS, TranslateError
import run_harness as RH
from run_harness import system, LOG
from test_ivals import cells


def compare(src, tally):
    from crosscheck_run import prepared
    h = prepared(src)
    if h is None: tally['not HAL'] = tally.get('not HAL', 0) + 1; return
    k = RH.judge(src, h, RH.model(h)); tally[k] = tally.get(k, 0) + 1


# Memory safety (M2): every access must lie in a declared region. These
# programs test Value ranges, so all of memory is one region: placement
# always holds, and the ranges are what is tested
ALLMEM = '([ @$0..$ffffffff:memory ])  '
RULES = ['', '0..100', '0..$ff', '1..9', '-5..+5', 's32', 'u32', 'u32:0..1000', 's32:-100..+100',
         'flag', 'char', '$fffffff0..$ffffffff', '-$80000000..-1']
BIN = ['+', '-', 'N*', 'L&', 'L|', 'L^', '=', '<', 'Cs', 'Ll', 'Lr']
SHIFT = ['L<', 'L>', 'Ls']
TWO = ['Nm', 'Nc', 'N/']
SHUF = ['"', '_', '%', 'O', 'Sn']


def word(r):
    """A straight-line word: its source, and how many inputs it takes."""
    nin = r.randint(0, 3)
    items = ' '.join('x%d%s' % (i, ':' + rl if rl else '') for i, rl in
                     ((i, r.choice(RULES)) for i in range(nin)))
    d, body, rd = nin, [], 0
    for _ in range(r.randint(1, 10)):
        c = r.random()
        if r.random() < .3:                              # the return stack, A, opaque values
            x = r.random()
            if x < .15 and d >= 1: body.append('{'); rd += 1
            elif x < .3 and rd: body.append(r.choice(['}', 'Sr'])); rd -= body[-1] == '}'
            elif x < .4 and d >= 1: body.append('A>')
            elif x < .5: body.append('A<')
            elif x < .6 and d >= 1: body.append('A+')
            elif x < .65: body.append('Ab')
            elif x < .7: body.append(r.choice(['Ik', 'T$']))
            elif x < .8 and d >= 1: body.append('Mb')
            elif x < .9 and d >= 1: body.append((lit(0xFFFFFFFE) + ' L& ' if r.random() < .8 else '') + 'Mw')
            elif d >= 1: body.append('Ie')
            d = depth(body, nin)
            continue
        if d == 0 or c < .2:
            body.append(lit(r.choice([0, 1, 2, 3, 7, 31, 32, 100, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                                      r.getrandbits(32)]))); d += 1
        elif c < .3 and d >= 1: body.append('L~')
        elif c < .45 and d >= 1: body.append(r.choice(SHUF[:2]))
        elif c < .5 and d >= 2: body.append(r.choice(SHUF[2:]))
        elif c < .7 and d >= 2: body.append(r.choice(BIN))
        elif c < .8 and d >= 2:
            if r.random() < .7: body.append(lit(31) + ' L&')
            body.append(r.choice(SHIFT))
        elif c < .9 and d >= 2:
            op = r.choice(TWO)
            if op == 'N/' and r.random() < .7: body.append(lit(1) + ' L|')
            body.append(op)
        elif d >= 3:
            if r.random() < .7: body.append(lit(1) + ' L&')
            body.append('C?')
        else:
            body.append(lit(r.randrange(8)))
        d = depth(body, nin)
    body.append(' '.join(['}'] * rd)); d = depth(body, nin)
    outs = ' '.join('y%d' % j for j in range(d))
    return ALLMEM + ':wz ([ %s -- %s ]) %s ;' % (items, outs, ' '.join(body)), nin


L = lit
ONE = [L(5) + ' +', 'L~', L(0xff) + ' L&', L(3) + ' N*', '" N*', L(2) + ' L>', L(1) + ' L|', '" +',
       L(7) + ' -', L(0) + ' +', L(0x7FFFFFFF) + ' L&', L(100) + ' % -', '" A>', L(1) + ' A+ " A>']
MEM = [L(0x2000) + ' @ +', L(0x2004) + ' @ +', L(0x2008) + ' @ +', '" %s !' % L(0x2000), '" %s !' % L(0x3000),
       '" %s MB' % L(0x2001), '" %s MB' % L(0x3001), '%s A> Ac +' % L(0x2004), '" %s A> AC' % L(0x2000),
       '" %s L& %s + @ +' % (L(4), L(0x2000)), '" %s L& %s + !' % (L(4), L(0x2000)), L(0x2000) + ' A> A@ + A< _',
       '" %s L& %s +  @ +' % (L(12), L(0x1ff8))]
# the regions MEM's accesses use, and memory rules on $2000..$2007 with a
# starting value inside them; a store to $3001 lands in a region, $1ff8 + 12
# reaches only the first
MEMREG = '([ @$1ff0..$200f:memory @$3000..$3003:memory ])'
MEMDECL = ':vv ([ -- | @$2000..$2007:0..100 @$2004:cell @$2000..$2007:=4 ]) ;'
MEMBAD = [':vv ([ -- | @$2000..$2007:0..100 @$2000:=4 ]) ;',                  # $2004 has no starting value
          ':vv ([ -- | @$2000..$2007:0..100 @$2000..$2007:=400 ]) ;',         # a start outside the rule
          ':vv ([ -- | @$2000..$2007:0..100 @$2000..$2007:=4 @$2004:=5 ]) ;',  # two starts for one cell
          ':vv ([ -- | @$2000..$2007:0..100 @$2000..$2003:=4 @$2004..$2007:=5 ]) ;',   # two, and fine
          ':vv ([ -- | @$1ffe..$2007:0..100 @$1ffc..$2007:=4 ]) ;']           # a start on cells, around
FLAG = ['" %s <' % L(10), '" %s =' % L(0), '" %s %% <' % L(100), '" %s L& %s =' % (L(5), L(0)),
        '" %s Cs' % L(7), '" %s = %s =' % (L(0), L(0)), '" %s <' % L(200), L(0), L(1)]


def group(r):
    """A program of normal words, then a group: parts and their parent ww, as
    ForthRight compiles them. Normal words: fa (x -- y), with rules on its
    input, its output and sometimes A; no, an empty word; zz, x -- x; rc, a
    recursion. The group: called selectors qX (U to an else part pX, then the
    then part), a FOR-style loop part lp with an invariant (as ForthRight's
    FOR helper: U to no, the pass with the count on the return stack, 1 -,
    jump back), calls to fa and rc, and at the end a tail IF (U to an else
    part ez), a U to fa, or a tail jump to fa. HAL names are two letters."""
    rule = lambda: r.choice(RULES)
    item = lambda n: n + (':' + rule() if r.random() < .7 else '')
    one = lambda: ' '.join(r.choice(MEM if r.random() < .2 else ONE) for _ in range(r.randint(0, 2)))
    oitem = lambda n: n + (':' + r.choice(['u32', 's32', 'flag', '0..$ffffffff', rule()]) if r.random() < .4 else '')
    arule = ' | A:%s' % r.choice(['0..$ff', 'cell', '0..$ffffffff']) if r.random() < .15 else ''
    rec = r.choice(['', '', ' rec 11', ' rec 20', ' rec 5'])
    keep = ' a:keep' if r.random() < .1 else ''
    tags = (arule + keep) if arule else (' |' + keep if keep else '')
    src = [MEMREG, r.choice(MEMBAD) if r.random() < .2 else MEMDECL, ':no ([ -- ]) ;', ':zz ([ x -- x ]) ;',
           ':rc ([ n:0..10 -- m | dec 1%s ]) " Uzz %s - rc %s %s ;' % (rec, L(1), one(), L(1) + ' +'),
           ':fa ([ %s -- %s%s ]) %s ;' % (item('x'), oitem('y'), tags, one())]
    body, parts, k = [one()], [], 0
    for _ in range(r.randint(1, 3)):
        c = r.random()
        if c < .35:
            x = 'abc'[k]
            parts.append(':p%s ([ | part ]) %s ;' % (x, one()))
            parts.append(':q%s ([ | part ]) Up%s %s ;' % (x, x, one()))
            body.append('%s q%s %s' % (r.choice(FLAG), x, one())); k += 1
        elif c < .55: body.append('fa ' + one())
        elif c < .65: body.append('%s L& rc %s' % (L(7), one()))
        elif c < .8 and 'lp' not in ' '.join(parts):
            inv = r.choice(['0..100', '0..$ff', 'u32', 's32:-100..+100', ''])
            parts.insert(0, ':lp ([ s%s c -- s c | part dec 1 ]) " Uno { %s } %s - Jlp ;'
                         % (':' + inv if inv else '', one(), L(1)))
            body.append('%s L& %s lp _ %s' % (L(r.choice([63, 100, 255])), L(r.randrange(5)), one()))
        else: body.append(one())
    tail = r.random()
    if tail < .4:
        parts.append(':ez ([ | part ]) %s ;' % one())
        body.append('%s Uez %s' % (r.choice(FLAG), one()))
    elif tail < .6: body.append('%s Ufa %s' % (r.choice(FLAG), one()))
    elif tail < .7: body.append('Jfa')
    src += parts + [':ww ([ %s -- %s ]) %s ;' % (item('x'), oitem('y'), ' '.join(body))]
    return '  '.join(src)


def depth(body, nin):
    d = nin
    eff = {'"': (1, 2), '_': (1, 0), '%': (2, 2), 'O': (2, 3), 'Sn': (2, 1), 'L~': (1, 1), 'C?': (3, 1),
           '{': (1, 0), '}': (0, 1), 'Sr': (0, 1), 'A>': (1, 0), 'A<': (0, 1), 'A+': (1, 0), 'Ab': (0, 1),
           'Ik': (0, 1), 'T$': (0, 1), 'Mb': (1, 1), 'Mw': (1, 1), 'Ie': (1, 0)}
    for t in ' '.join(body).split():
        if t[0] in '$#': d += 1
        elif t in eff: d += eff[t][1] - eff[t][0]
        elif t in TWO: d += 0
        else: d -= 1
    return d


if __name__ == '__main__':
    from shard import mine, case_seed, first
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 150
    r = random.Random()
    tally, gt = {}, {}
    for case in range(n):
        if not mine(case): continue
        r.seed(case_seed(seed, case)); compare(word(r)[0], tally)
        r.seed(case_seed(seed, case) + 500009); compare(group(r), gt)
    if not first:
        print('run: straight-line words %s; with branches, parts and calls %s' % (dict(sorted(tally.items())),
                                                                              dict(sorted(gt.items()))))
        sys.exit(0)

    # equal expressions are one node: x0 3 + computed twice
    h = run(':wz ([ x0:0..9 -- y0 y1 ]) " #03 + % #03 + ;')
    s = system(); log = RH.log_of(h); s.mem[LOG:LOG + len(log)] = log
    s.inp += ' halforth %d one-run rn-sp 0 rn-node 1 rn-node' % (len(log) // 4)
    s.translate_all()
    n1, n0, d, c, w, st = [s.pop() for _ in range(6)]
    assert st == 0 and d == 65 and n0 == n1, ('interning', st, c, d, hex(n0), hex(n1))   # 64 inputs, x0 taken, 2 outputs

    # narrowing matters: past x < 10 on the jump side, x - 10 can't wrap, so
    # ww gives 0..90; without narrowing it would be every value
    src = ':ez ([ | part ]) %s - ;  :ww ([ x:0..100 -- y ]) " %s < Uez %s + ;' % (L(10), L(10), L(0))
    h = run(src); res = RH.model(h)
    assert RH.judge(src, h, res) == 'agree'
    assert res.summary(1) == ([(0, 90, 0, 0)], (0, 0xFFFFFFFF, 0, 0)), res.summary(1)

    # narrowing back (P5): past x + 10 < 50 on the jump side, x is at least
    # 40, so x - 40 can't wrap and ww gives 0..60; the same read back
    # through 200 - x (past 160 < 200 - x) and invert (past ~40 < ~x)
    for body, want in (('" %s + %s < Uez %s +' % (L(10), L(50), L(0)), 60),
                       ('" %s %% - %s %% < Uez %s +' % (L(200), L(160), L(0)), 60),
                       ('" L~ %s %% < Uez %s +' % (L(0xFFFFFFD7), L(0)), 60)):
        src = ':ez ([ | part ]) %s - ;  :ww ([ x:0..100 -- y ]) %s ;' % (L(40), body)
        h = run(src); res = RH.model(h)
        assert RH.judge(src, h, res) == 'agree', src
        assert res.summary(1)[0] == [(0, want, 0, 0)], (src, res.summary(1))

    # run.fs's own words pass Laws 1-4
    from program import from_log
    from merkle import check_incremental, Store
    from forth_harness import dictionary_names
    g = system(); prog = from_log(g); names = dictionary_names(g)
    by = {w['key']: w for w in prog}
    need = {w['key'] for w in prog if (names.get(w['num']) or '').startswith(('rn-', 'nd-', 'se-', 'dp-', 'te-', 'fo-', 'ms-'))}; todo = list(need)
    while todo:
        for op_ in by[todo.pop()]['ops']:
            if op_[0] in ('call', 'tj', 'tjz', 'addr') and op_[1] not in need: need.add(op_[1]); todo.append(op_[1])
    keep = [w for w in prog if w['key'] in need]
    _, _, _, obl = check_incremental(keep, Store(), decls=prog)
    assert all('needs Law 5' in o for o in obl), [o for o in obl if 'needs Law 5' not in o][:3]
    print('run: straight-line words %s; with branches, parts and calls %s; every summary equal to '
          'range_check\'s cell for cell; equal expressions are one node; its %d words pass Laws 1-4 '
          '(%d stores left for Law 5)' % (dict(sorted(tally.items())), dict(sorted(gt.items())), len(keep), len(obl)))
