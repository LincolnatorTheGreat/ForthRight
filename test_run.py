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
from range_check import RangeLawError
from test_ivals import cells

B = open(_HERE + '/forthright.fs').read()
I = open(_HERE + '/ivals.fs').read()
R = open(_HERE + '/run.fs').read()
LOG, TAB, ARENA, HASH = 0x30000, 0x38000, 0x40000, 0x50000
DRIVER = ''' IMPORT run IMPORT logs
$%x rn-arena !  $10000 rn-size !  $%x rn-hash !  10 rn-hbits ! ''' % (ARENA, HASH)
_sys = None


def system():
    global _sys
    if _sys is None:
        _sys = layered(HALFORTH + PRIMS, B, I, R)
        assert _sys.ld32(0x7000c) < LOG, 'data space has grown into the copy area'
    return copy.deepcopy(_sys)


ERR = {'shift amount': 3, 'divisor': 3, 'select flag': 3, 'must be even': 3, 'exact': 4, 'wrap': 4,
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
    try:
        prog = program(h); tab = decls_for(prog, RangeLawError)
        effects = check_effects(prog, tab, {}); term, _ = check_term(prog, tab)
        c = rc.prepare(prog, tab, effects, term)
    except Exception:
        return None
    if any(effects[w['key']] == DIVERGES for w in prog): return None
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
    for w in prog:
        i, o = c.effects[w['key']]
        for j, v in enumerate((i, o, int(w['key'] in c.inline))): s.st32(EFF + 12 * w['num'] + 4 * j, v)
    s.inp += (' halforth ' + DRIVER + ' $%x %d $%x lg-index drop rn-program $%x rn-eff ! $%x rn-sums ! '
              '$%x rn-sarena ! $10000 rn-ssize ! ' % (LOG, n, TAB, EFF, SUMS, SARENA))
    s.translate_all()
    key = {w['num']: w['key'] for w in prog}
    got = []
    for num, _ in words:
        entry = c.contract_entry(key[num])
        s.inp += ' halforth rn-start'
        for i, v in enumerate(entry):
            s.inp += ' $%x $%x %d %d %d rn-input' % (cells(v) + (len(entry) - 1 - i,))
        s.inp += ' %d rn-run rn-err @ ' % num
        s.translate_all()
        err = s.pop()
        if err: got.append((err, None, None)); break
        a = s.ld32(SUMS + 4 * num)
        o = s.ld32(a)
        A = tuple(s.ld32(a + 8 + 4 * j) for j in range(4))
        outs = [tuple(s.ld32(a + 24 + 16 * k + 4 * j) for j in range(4)) for k in range(o)][::-1]
        got.append((0, outs, A))
    return got


def compare(src, tally):
    ref = reference(src)
    if ref is None: tally['skipped'] = tally.get('skipped', 0) + 1; return
    h, prog, c, words = ref
    got = forth_program(h, prog, c, words)
    if words[-1][1][0] == 'err' and words[-1][1][1] is None and ('with argument' in words[-1][1][2]
                                                               or 'contract says' in words[-1][1][2]):
        words = words[:-1]                       # a contract refusal: Value ranges, F4
        tally['contract refusal (F4)'] = tally.get('contract refusal (F4)', 0) + 1
        if not words: return
        got = got[:len(words)]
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
       L(7) + ' -', L(0) + ' +', L(0x7FFFFFFF) + ' L&', L(100) + ' % -']
FLAG = ['" %s <' % L(10), '" %s =' % L(0), '" %s %% <' % L(100), '" %s L& %s =' % (L(5), L(0)),
        '" %s Cs' % L(7), '" %s = %s =' % (L(0), L(0)), '" %s <' % L(200), L(0), L(1)]


def group(r):
    """A program of a normal word fa, then a group: IF parts and their parent
    ww, as ForthRight compiles them: a called selector qX (U to its else
    part pX, then the then part), a call to fa, and at the end a tail IF (U
    to an else part ez), a U to fa, or a tail jump to fa. HAL names are two
    letters."""
    rule = r.choice(RULES)
    one = lambda: ' '.join(r.choice(ONE) for _ in range(r.randint(0, 2)))
    src = [':fa ([ x%s -- y ]) %s ;' % (':' + rule if rule else '', one())]
    body, parts, k = [one()], [], 0
    for _ in range(r.randint(1, 3)):
        c = r.random()
        if c < .45:
            x = 'abc'[k]
            parts.append(':p%s ([ | part ]) %s ;' % (x, one()))
            parts.append(':q%s ([ | part ]) Up%s %s ;' % (x, x, one()))
            body.append('%s q%s %s' % (r.choice(FLAG), x, one())); k += 1
        elif c < .75: body.append('fa ' + one())
        else: body.append(one())
    tail = r.random()
    if tail < .4:
        parts.append(':ez ([ | part ]) %s ;' % one())
        body.append('%s Uez %s' % (r.choice(FLAG), one()))
    elif tail < .6: body.append('%s Ufa %s' % (r.choice(FLAG), one()))
    elif tail < .7: body.append('Jfa')
    rule = r.choice(RULES)
    src += parts + [':ww ([ x%s -- y ]) %s ;' % (':' + rule if rule else '', ' '.join(body))]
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
    r = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 24)
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 150
    tally = {}
    for case in range(n):
        compare(word(r)[0], tally)
    gt = {}
    for case in range(n):
        compare(group(r), gt)

    # equal expressions are one node: x0 3 + computed twice
    h = run(':wz ([ x0:0..9 -- y0 y1 ]) " #03 + % #03 + ;')
    s = system()
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])
    s.mem[LOG:LOG + len(log)] = log
    for j, v in enumerate((1, 2, 0)): s.st32(EFF + 4 * j, v)
    s.inp += (' halforth ' + DRIVER + ' $%x %d $%x lg-index drop rn-program $%x rn-eff ! $%x rn-sums ! '
              '$%x rn-sarena ! $10000 rn-ssize ! rn-start 0 9 0 0 0 rn-input'
              ' 0 rn-run rn-err @ rn-sp 0 rn-node 1 rn-node' % (LOG, len(log) // 4, TAB, EFF, SUMS, SARENA))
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
    need = {w['key'] for w in prog if (names.get(w['num']) or '').startswith('rn-')}; todo = list(need)
    while todo:
        for op_ in by[todo.pop()]['ops']:
            if op_[0] in ('call', 'tj', 'tjz', 'addr') and op_[1] not in need: need.add(op_[1]); todo.append(op_[1])
    keep = [w for w in prog if w['key'] in need]
    _, _, _, obl = check_incremental(keep, Store(), decls=prog)
    assert all('needs Law 5' in o for o in obl), [o for o in obl if 'needs Law 5' not in o][:3]
    print('run: straight-line words %s; with branches, parts and calls %s; every summary equal to '
          'range_check\'s cell for cell; equal expressions are one node; its %d words pass Laws 1-4 '
          '(%d stores left for Law 5)' % (dict(sorted(tally.items())), dict(sorted(gt.items())), len(keep), len(obl)))
