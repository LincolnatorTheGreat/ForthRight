"""formula.fs, the formula reader (stage F5), against decl_table.py.

Random programs whose declarations hold formulas, mostly well formed and
partly broken (crosscheck_decl's pieces), are read by decl-table and then
fo-all; the first formula error and its declaration's log cell must equal
Table.formulas()'s. Also by hand: every error code, and that a formula is
read into the run's nodes by its step."""
import os, random, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from shard import mine, case_seed, first
import decl_table as d
from decl_table import DeclError
from hal_model import run, TranslateError, LOG_LO, SYSVARS
import crosscheck_decl as cd
from test_run import system, LOG, INDEX, RECS, PW, RNG, DRIVER


def reference(h):
    """-> None if the table itself refuses, else (code, log cell) or (0, None)."""
    try: t = d.Table(d.log_cells(h))
    except DeclError: return None
    try: t.formulas()
    except DeclError as e: return e.code, e.at
    return 0, None


def forth(h, extra=''):
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)]); n = len(log) // 4
    s = system(); s.mem[LOG:LOG + len(log)] = log
    s.inp += (' halforth ' + DRIVER + ' $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! '
              '$%x dt-rng ! decl-table dt-err @ fo-all fo-err @ fo-at @ ' % (LOG, n, INDEX, RECS, PW, RNG) + extra)
    s.translate_all()
    return s


def compare(src, tally):
    try: h = run(src)
    except TranslateError: tally['not HAL'] = tally.get('not HAL', 0) + 1; return
    want = reference(h)
    if want is None: tally['table refuses'] = tally.get('table refuses', 0) + 1; return
    s = forth(h)
    at, err, de = s.pop(), s.pop(), s.pop()
    assert de == 0, (src, 'decl-table refuses what the table reads', de)
    got = (err, at if err else None)
    assert got == want, (src, 'forth', got, 'reference', want)
    k = 'ok' if not err else 'error %d' % err
    tally[k] = tally.get(k, 0) + 1


def fword(r):
    """A word whose declaration holds formulas."""
    ins = r.sample(['a', 'n', 'p', 'x', 'x:0..9', 'cell', 'u8', 'n:s32'], r.randint(0, 3))
    if r.random() < .05: ins.append(r.choice(['A', '+', 'and', 'A:cell']))
    outs = [r.choice(['f:', 'y:', '']) + cd.fml(r) for _ in range(r.randint(0, 2))] + r.sample(['b', 'u8'], r.randint(0, 1))
    tags = [r.choice(['dec ', 'where ']) + cd.fml(r) for _ in range(r.randint(0, 2))]
    toks = ins + ['--'] + outs + (['|'] + tags if tags else [])
    if r.random() < .1: toks = ['|'] + tags
    return ' '.join(toks)


def program(r):
    parts = ['([ range u8 0..255 ])']
    for k in range(r.randint(1, 4)):
        if r.random() < .2: parts.append('([ | %s ])' % ' '.join(r.choice(['dec ', 'where ']) + cd.fml(r) for _ in range(r.randint(1, 2))))
        else: parts.append(':w%s ([ %s ]) ;' % ('abcdefgh'[k], fword(r)))
    return ' '.join(parts)


if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 300
    r = random.Random(seed); tally = {}
    for case in range(n):
        if not mine(case): continue
        r.seed(case_seed(seed, case)); cd.CLEAN[0] = r.random() < .3
        compare(program(r), tally)
    print('seed %d: %s' % (seed, dict(sorted(tally.items()))))
    if not first: sys.exit(0)

    # every code, by hand
    EACH = {2: ':aa ([ n -- f:[ $100000000 ] ]) ;', 22: ':aa ([ n -- f:[ m ] ]) ;', 23: ':aa ([ n -- f:[ n n ] ]) ;',
            27: ':aa ([ A n -- f:[ n ] ]) ;'}
    for code, src in EACH.items():
        h = run(src); want = reference(h); assert want and want[0] == code, (code, want)
        t = {}; compare(src, t); assert t == {'error %d' % code: 1}, (code, t)
    for src in (':aa ([ n -- f:[ n 1 + ] | dec [ n ] ]) ;', '([ | where [ A 4 and 0 = ] ])',
                ':aa ([ a b c -- | dec [ a b c select ] ]) ;', ':aa ([ + -- ]) ;',
                ':aa ([ -- f:[ 0 ' + ' '.join('%d +' % i for i in range(1, 400)) + ' ] ]) ;'):
        t = {}; compare(src, t); assert t == {'ok': 1}, (src, t)
    # 33 values at once is too many; 32 is not
    for k, code in ((32, 0), (33, 23)):
        src = ':aa ([ -- f:[ %s %s ] ]) ;' % (' '.join(['1'] * k), ' '.join(['+'] * (k - 1)))
        h = run(src); assert reference(h)[0] == code, k
        t = {}; compare(src, t); assert t == {('error %d' % code if code else 'ok'): 1}, (k, t)
    print('every formula error code agrees: %s' % sorted(EACH))

    # read into the run's nodes, by its step: 5 3 + is the constant 8; n 1 + leaves one node
    src = ':aa ([ n -- f:[ 5 3 + ] g:[ n 1 + ] ]) ;'
    h = run(src); t = d.Table(d.log_cells(h)); t.formulas()
    base = LOG + next(off for at, owner, off, _ in t._order if owner == 0)
    (a1, b1), (a2, b2) = [(base + it[0], base + it[1]) for it in t.words[0][2] if it[2] == d.FORMULA]
    s = forth(h, ' $%x $%x $%x fo-read rn-err @ rn-sp 0 rn-out  $%x $%x $%x fo-read rn-err @ rn-sp '
              % (a1, b1, base, a2, b2, base))
    sp2, e2, rd, tz, hi, lo, sp1, e1 = [s.pop() for _ in range(8)]
    assert (e1, sp1, lo, hi, e2, sp2) == (0, 1, 8, 8, 0, 1), (e1, sp1, lo, hi, e2, sp2)
    print('formulas are read into the run\'s nodes by its step')
