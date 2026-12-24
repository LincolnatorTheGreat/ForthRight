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
LOG, TAB, ARENA, HASH = 0x20000, 0x30000, 0x40000, 0x50000
DRIVER = ''' IMPORT run IMPORT logs
$%x rn-arena !  $10000 rn-size !  $%x rn-hash !  10 rn-hbits ! ''' % (ARENA, HASH)
_sys = None


def system():
    global _sys
    if _sys is None:
        _sys = layered(HALFORTH + PRIMS, B, I, R)
        assert _sys.ld32(0x7000c) < LOG, 'data space has grown into the copy area'
    return copy.deepcopy(_sys)


ERR = {'shift amount': 3, 'divisor': 3, 'select flag': 3, 'must be even': 3, 'exact': 4, 'wrap': 4, 'reading': 4, 'read as': 4}


def forth_run(h, key, entry):
    """Run word `key` of program h from the input values `entry` (deepest
    first): -> (error, [output cells, top first])."""
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)]); n = len(log) // 4
    s = system(); s.mem[LOG:LOG + len(log)] = log
    s.inp += ' halforth ' + DRIVER + ' $%x %d $%x lg-index drop rn-start ' % (LOG, n, TAB)
    k = len(entry)
    for i, v in enumerate(entry):                       # deepest first; input number counts from the top
        lo, hi, tz, rd = cells(v)
        s.inp += ' $%x $%x %d %d %d rn-input' % (lo, hi, tz, rd, k - 1 - i)
    s.inp += ' %d lg-def@ %d lg-def@ rn-word rn-a rn-err @ rn-sp ' % (key, key + 1)
    s.translate_all()
    depth = s.pop(); err = s.pop()
    ard = s.pop(); atz = s.pop(); ahi = s.pop(); alo = s.pop()
    outs = []
    for j in range(depth):
        s.inp += ' halforth %d rn-out ' % j; s.translate_all()
        rd = s.pop(); tz = s.pop(); hi = s.pop(); lo = s.pop()
        outs.append((lo, hi, tz, rd))
    return err, outs, (alo, ahi, atz, ard)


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


def check(src):
    """-> ('ok', [outs]) or ('err', code) or None when Laws 1-3 refuse it."""
    try: h = run(src)
    except TranslateError: return None, None
    from stack_check import program
    from range_check import check_effects, check_term
    from decl_table import decls_for
    try:
        prog = program(h); tab = decls_for(prog, RangeLawError)
        effects = check_effects(prog, tab, {}); term, _ = check_term(prog, tab)
    except Exception:
        return None, None
    c = rc.prepare(prog, tab, effects, term)
    key = prog[-1]['key']
    entry = c.contract_entry(key)
    try:
        r = c.summary(key, ['wz'])
        want = ('ok', [cells(v) for v in r['outs']], cells(r['A']))
    except RangeLawError as e:
        m = str(e)
        code = next((v for k, v in ERR.items() if k in m), None)
        want = ('err', code, m)
    return want, (h, prog[-1]['num'], entry)


if __name__ == '__main__':
    r = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 24)
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 150
    tally = {}
    for case in range(n):
        src, nin = word(r)
        want, ctx = check(src)
        if want is None: tally['skipped'] = tally.get('skipped', 0) + 1; continue
        h, key, entry = ctx
        err, outs, a = forth_run(h, key, entry)
        if want[0] == 'ok':
            assert err == 0, (src, 'run refused', err)
            assert outs == want[1], (src, 'outputs', outs, want[1])
            assert a == want[2], (src, 'A', a, want[2])
            tally['agree'] = tally.get('agree', 0) + 1
        else:
            assert want[1] is not None, (src, 'unclassified refusal', want[2])
            assert err == want[1], (src, 'error', err, 'range_check', want[2])
            tally['both refuse %d' % err] = tally.get('both refuse %d' % err, 0) + 1

    # equal expressions are one node: x0 3 + computed twice
    h = run(':wz ([ x0:0..9 -- y0 y1 ]) " #03 + % #03 + ;')
    s = system()
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])
    s.mem[LOG:LOG + len(log)] = log
    s.inp += (' halforth ' + DRIVER + ' $%x %d $%x lg-index drop rn-start 0 9 0 0 0 rn-input'
              ' 0 lg-def@ 1 lg-def@ rn-word rn-err @ rn-sp 0 rn-node 1 rn-node' % (LOG, len(log) // 4, TAB))
    s.translate_all()
    n1, n0, d, e = s.pop(), s.pop(), s.pop(), s.pop()
    assert e == 0 and d == 2 and n0 == n1, ('interning', e, d, hex(n0), hex(n1))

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
    print('run: %s on straight-line words, every output equal to range_check\'s cell for cell; equal '
          'expressions are one node; its %d words pass Laws 1-4 (%d stores left for Law 5)'
          % (dict(sorted(tally.items())), len(keep), len(obl)))
