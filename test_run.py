"""run.fs, the run (stage F2): the generic step for pure operations, against
range_check on straight-line words.

Random straight-line HAL words, with typed and tagged input rules, are
checked by range_check. The same word is then run by run.fs from its log,
from the same input values: every output's interval must equal range_check's
cell for cell, and a word range_check refuses for a precondition or for
exactness must be refused by the run with the matching error. Also: equal
expressions are one node, and run.fs's own words pass Laws 1-4."""
import os, random, sys, copy
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from forth_harness import HALFORTH, PRIMS
from build_cache import layered
from hal_model import run, lit, LOG_LO, SYSVARS, TranslateError
import range_check as rc
from range_check import RangeLawError, DIVERGES
from test_ivals import cells

B = open(_HERE + '/forthright.fs').read()
I = open(_HERE + '/ivals.fs').read()
R = open(_HERE + '/run.fs').read()
D = open(_HERE + '/decl.fs').read()
E = open(_HERE + '/effects.fs').read()
P = open(_HERE + '/depth.fs').read()
T = open(_HERE + '/term.fs').read()
# the copy area: the log, its definition index, the declaration table (index,
# records, program-wide, RANGE), the arena and its interning table, the
# stack effects, the summaries. decl.fs's term store is at $6e000
LOG, TAB, INDEX, RECS, ARENA, HASH = 0x30000, 0x38000, 0x3a000, 0x3c000, 0x40000, 0x50000
# below $6e000, decl.fs's term store; from $70000, HALforth's and ForthRight's own variables
PW, RNG, PEAK, TTAB, TARENA, THASH = 0x52000, 0x53000, 0x54000, 0x56000, 0x68000, 0x6d000
DRIVER = ''' IMPORT run IMPORT logs IMPORT effects IMPORT depth IMPORT term
$%x rn-arena !  $10000 rn-size !  $%x rn-hash !  10 rn-hbits ! ''' % (ARENA, HASH)
_sys = None


def system():
    global _sys
    if _sys is None:
        _sys = layered(HALFORTH + PRIMS, B, D, I, E, P, T, R)
        assert _sys.ld32(0x7000c) < LOG, 'data space has grown into the copy area'
        assert ''.join(_sys.out).strip() == '', ''.join(_sys.out)
    return copy.deepcopy(_sys)


PREP = {'where [': 21, 'declared by a formula': 16, 'two starting values': 22, 'but no starting value': 23,
        'outside its rule': 24, 'holds only if': 25}
ERR = {'is tagged a:keep': 20, 'at the jump back': 13, 'with argument': 12, 'but it needs A:': 14, 'the contract says': 15,
       'formula': 16, 'into memory at': 18, 'no value in common': 19, 'multiple of 4': 3, 'shift amount': 3, 'divisor': 3, 'select flag': 3, 'must be even': 3, 'exact': 4, 'wrap': 4,
       'reading': 4, 'read as': 4, 'where paths meet': 4}
EFF, SUMS, SARENA = 0x58000, 0x5c000, 0x60000


def reference(src):
    """range_check on a program: -> (h, prog, checker, [(num, result)]) for
    the words checked from their declarations, in order, up to the first
    refusal; a result is ('ok', outs top first, A) or ('err', code, message).
    None when the translator or Laws 1-3 refuse it, or a word diverges."""
    try: h = run(src)
    except TranslateError: return None
    from stack_check import program
    from range_check import check_effects, check_term, DIVERGES
    from decl_table import decls_for
    from stack_check import StackLawError
    try:
        prog = program(h); tab = decls_for(prog, RangeLawError)
    except Exception:
        return None
    try: effects = check_effects(prog, tab, {})
    except StackLawError as e: return 'law1', h, prog, str(e)
    try: term, _ = check_term(prog, tab)
    except Exception: return None
    try: c = rc.prepare(prog, tab, effects, term)
    except RangeLawError as e: return 'prep', h, prog, str(e)
    out = []
    for w in prog:
        k = w['key']
        if k in c.inline: continue
        try:
            r = c.summary(k, [c.label[k]])
            out.append((w['num'], ('ok', [cells(v) for v in r['outs']], cells(r['A']))))
        except RangeLawError as e:
            m = str(e)
            out.append((w['num'], ('err', next((v for kk, v in ERR.items() if kk in m), None), m)))
            break
    return h, prog, c, out


def forth_program(h, prog, c, words):
    """The run on the same program: each word checked from its declaration
    run in order, from range_check's own entry values. -> [(error, outs top
    first, A)]"""
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)]); n = len(log) // 4
    s = system(); s.mem[LOG:LOG + len(log)] = log
    s.inp += (' halforth ' + DRIVER + ' $%x %d $%x lg-index drop rn-program $%x se-eff ! $%x rn-sums ! '
              '$%x rn-sarena ! $8000 rn-ssize ! ' % (LOG, n, TAB, EFF, SUMS, SARENA) +
              ' $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! $%x dt-rng ! decl-table dt-err @ rn-regions ndef @ se-all se-err @ '
              % (LOG, n, INDEX, RECS, PW, RNG) +
              ' $%x te-tab ! $%x te-arena ! $5000 te-size ! $%x te-hash ! ' % (TTAB, TARENA, THASH))
    s.translate_all()
    se = s.pop()
    assert s.pop() == 0, 'the declaration table refuses what range_check read'
    if se: return se, None
    s.inp += ' halforth ndef @ te-all te-err @ rn-prog rn-err @ '; s.translate_all()
    pe = s.pop(); te = s.pop()
    assert te == 0, ('Termination refuses what term_check accepts', te)
    if c is None: return se, pe
    assert pe == 0, ('the program-wide check refuses what range_check accepts', pe)
    assert se == 0, ('Stack effects refuses what stack_check accepts', se)
    for w in prog:                        # the run's effects and inline parts, against stack_check and range_check
        e = c.effects[w['key']]
        want = (e.need, 0, 2) if e == DIVERGES else (e[0], e[1], 0)
        want = want[:2] + (want[2] | int(w['key'] in c.inline),)
        got = tuple(s.ld32(EFF + 12 * w['num'] + 4 * j) for j in range(3))
        assert got == want, ('effects of', w['num'], got, want)
    got = []
    for num, _ in words:                  # each from its own declaration, read by the run
        s.inp += ' halforth %d rn-check rn-err @ ' % num
        s.translate_all()
        err = s.pop()
        if err: got.append((err, None, None)); break
        a = s.ld32(SUMS + 4 * num)
        o = s.ld32(a)
        A = tuple(s.ld32(a + 8 + 4 * j) for j in range(4))
        outs = [tuple(s.ld32(a + 24 + 16 * k + 4 * j) for j in range(4)) for k in range(o)][::-1]
        got.append((0, outs, A))
    return got


L1ERR = {'paths leave different': 1, 'loop changes': 2, 'self-call needs': 3, 'but body does': 4,
         'but body needs': 5, "'X'": 6, 'unchecked': 7}


def compare(src, tally):
    ref = reference(src)
    if ref is None: tally['skipped'] = tally.get('skipped', 0) + 1; return
    if ref[0] == 'prep':                  # the program-wide part of Value ranges refuses
        _, h, prog, msg = ref
        _, pe = forth_program(h, prog, None, [])
        want = next((v for k, v in PREP.items() if k in msg), None)
        assert want is not None, ('unclassified program-wide refusal', msg)
        assert pe == want, (src, 'program-wide', pe, msg)
        k = 'program both refuse %d' % pe; tally[k] = tally.get(k, 0) + 1
        return
    if ref[0] == 'law1':                  # Stack effects refuses: the run's must too, for the same reason
        _, h, prog, msg = ref
        se, _ = forth_program(h, prog, None, [])
        want = next((v for k, v in L1ERR.items() if k in msg), None)
        assert want is not None, ('unclassified Law 1 refusal', msg)
        assert se == want, (src, 'Stack effects', se, msg)
        k = 'Law 1 both refuse %d' % se; tally[k] = tally.get(k, 0) + 1
        return
    h, prog, c, words = ref
    got = forth_program(h, prog, c, words)
    for (num, want), (err, outs, a) in zip(words, got):
        if want[0] == 'ok':
            assert err == 0, (src, num, 'run refused', err)
            assert outs == want[1], (src, num, 'outputs', outs, want[1])
            assert a == want[2], (src, num, 'A', a, want[2])
        else:
            assert want[1] is not None, (src, 'unclassified refusal', want[2])
            assert err == want[1], (src, num, 'error', err, 'range_check', want[2])
    if len(got) < len(words): return
    last = words[-1][1]
    k = 'agree' if last[0] == 'ok' else 'both refuse %d' % last[1]
    tally[k] = tally.get(k, 0) + 1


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
    return ':wz ([ %s -- %s ]) %s ;' % (items, outs, ' '.join(body)), nin


L = lit
ONE = [L(5) + ' +', 'L~', L(0xff) + ' L&', L(3) + ' N*', '" N*', L(2) + ' L>', L(1) + ' L|', '" +',
       L(7) + ' -', L(0) + ' +', L(0x7FFFFFFF) + ' L&', L(100) + ' % -', '" A>', L(1) + ' A+ " A>']
MEM = [L(0x2000) + ' @ +', L(0x2004) + ' @ +', L(0x2008) + ' @ +', '" %s !' % L(0x2000), '" %s !' % L(0x3000),
       '" %s MB' % L(0x2001), '" %s MB' % L(0x3001), '%s A> Ac +' % L(0x2004), '" %s A> AC' % L(0x2000),
       '" %s L& %s + @ +' % (L(4), L(0x2000)), '" %s L& %s + !' % (L(4), L(0x2000)), L(0x2000) + ' A> A@ + A< _',
       '" %s L& %s +  @ +' % (L(12), L(0x1ff8))]
# memory rules on $2000..$2007, a starting value inside them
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
    src = [r.choice(MEMBAD) if r.random() < .2 else MEMDECL, ':no ([ -- ]) ;', ':zz ([ x -- x ]) ;',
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
    s = system()
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])
    s.mem[LOG:LOG + len(log)] = log
    s.inp += (' halforth ' + DRIVER + ' $%x %d $%x lg-index drop rn-program $%x se-eff ! $%x rn-sums ! '
              '$%x rn-sarena ! $8000 rn-ssize ! ' % (LOG, len(log) // 4, TAB, EFF, SUMS, SARENA) +
              ' $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! $%x dt-rng ! decl-table '
              % (LOG, len(log) // 4, INDEX, RECS, PW, RNG) +
              ' rn-regions ndef @ se-all 0 rn-check rn-err @ rn-sp 0 rn-node 1 rn-node')
    s.translate_all()
    n1, n0, d, e = s.pop(), s.pop(), s.pop(), s.pop()
    assert e == 0 and d == 2 and n0 == n1, ('interning', e, d, hex(n0), hex(n1))

    # narrowing matters: past x < 10 on the jump side, x - 10 can't wrap, so
    # ww gives 0..90; without narrowing it would be every value
    src = ':ez ([ | part ]) %s - ;  :ww ([ x:0..100 -- y ]) " %s < Uez %s + ;' % (L(10), L(10), L(0))
    ref = reference(src); h, prog, c, words = ref
    assert words[-1][1] == ('ok', [(0, 90, 0, 0)], (0, 0xFFFFFFFF, 0, 0)), words
    got = forth_program(h, prog, c, words)
    assert got[-1] == (0, [(0, 90, 0, 0)], (0, 0xFFFFFFFF, 0, 0)), got

    # run.fs's own words pass Laws 1-4
    from program import from_log
    from merkle import check_incremental, Store
    from forth_harness import dictionary_names
    g = system(); prog = from_log(g); names = dictionary_names(g)
    by = {w['key']: w for w in prog}
    need = {w['key'] for w in prog if (names.get(w['num']) or '').startswith(('rn-', 'se-', 'dp-', 'te-'))}; todo = list(need)
    while todo:
        for op_ in by[todo.pop()]['ops']:
            if op_[0] in ('call', 'tj', 'tjz', 'addr') and op_[1] not in need: need.add(op_[1]); todo.append(op_[1])
    keep = [w for w in prog if w['key'] in need]
    _, _, _, obl = check_incremental(keep, Store(), decls=prog)
    assert all('needs Law 5' in o for o in obl), [o for o in obl if 'needs Law 5' not in o][:3]
    print('run: straight-line words %s; with branches, parts and calls %s; every summary equal to '
          'range_check\'s cell for cell; equal expressions are one node; its %d words pass Laws 1-4 '
          '(%d stores left for Law 5)' % (dict(sorted(tally.items())), dict(sorted(gt.items())), len(keep), len(obl)))
