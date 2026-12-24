"""Cross-check: the log reader (forthright.fs, module logs) and the group
reader (parts.fs, gr-span), run in the HAL model, against program.py's
from_log and parts.py, on random programs with parts, references, ticks,
literals and notes, and on the real programs.

The Forth side decides the structure: for each log cell, lg-item's payload
and kind; for each definition, lg-index's head address; for each group,
gr-span. Python only puts the words back together from that and compares
them with from_log, and the groups with parts.py's parents."""
import os as _os
from shard import mine, case_seed, first
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import random
import sys
import decl_table as d
import parts
from program import from_log
from crosscheck_parts import program
from decl_forth_harness import system, log_bytes, LOG, INDEX, RECS, PW, RNG, PARENT, B
from hal_model import run, TranslateError, OPCODES

TAB, GROUPS, OUT = 0x5a000, 0x5c000, 0x5e000     # the definition index, the groups, the item dump

DRIVER = r'''
IMPORT logs
0 VARIABLE t-out   0 VARIABLE t-nd
: t-put    ([ pay kind -- ]) t-out @ ! t-out @ 4 + ! 8 t-out +! ;
: t-dump   ([ log n out -- f ]) t-out ! lg-start FOR ([ x1 -- y1 ]) dup lg-item t-put 4 + NEXT drop lg-ok ;
: t-g1     ([ s -- s' ]) dup t-nd @ u< IF gr-span dup >r t-put t-out @ ! 4 t-out +! r> 1 + THEN ;
: t-groups ([ nd out -- ]) t-out ! dup t-nd ! 0 swap FOR ([ x1 -- y1 ]) t-g1 NEXT drop ;
'''


def forth_side(prog_h, dump=True):
    log = log_bytes(prog_h); n = len(log) // 4
    assert len(log) <= INDEX - LOG, 'log too long for the copy area'
    assert not dump or OUT + 8 * n <= 0x6e000, 'log too long to dump'
    h = system()
    h.mem[LOG:LOG + len(log)] = log
    h.inp += ' halforth ' + DRIVER + (
        ' $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! $%x dt-rng ! '
        '$%x pt-parent ! decl-table dt-here @ $%x u< 0 = IF 99 ELSE dt-err @ THEN part-table pt-err @ '
        '$%x %d $%x lg-index dup $%x t-groups lg-ok ' % (LOG, n, INDEX, RECS, PW, RNG, PARENT, PW + 1, LOG, n, TAB, GROUPS))
    if dump: h.inp += '$%x %d $%x t-dump ' % (LOG, n, OUT)
    h.translate_all()
    dok = h.pop() if dump else None
    iok, nd, perr, derr = h.pop(), h.pop(), h.pop(), h.pop()
    assert derr == 0 and perr == 0, ('decl/parts error', derr, perr)
    groups = []
    for a in range(GROUPS, GROUPS + 12 * nd, 12):
        groups.append((h.ld32(a + 8), h.ld32(a + 4), h.ld32(a)))
        if groups[-1][2] == nd - 1: break
    index = [h.ld32(TAB + 4 * k) for k in range(nd + 1)]
    items = [(h.ld32(OUT + 8 * i), h.ld32(OUT + 8 * i + 4)) for i in range(n)] if dump else None
    return dict(iok=iok, nd=nd, index=index, groups=groups, items=items, dok=dok, n=n)


def words_from(items, cells):
    """Words put back together from lg-item's output: [(num, ops)]."""
    out, w = [], None
    for i, (kind, pay) in enumerate(items):
        if kind == 0: continue
        if kind == 1: w = (pay, []); out.append(w)
        elif kind == 2: pass
        elif kind == 3: w[1].append((OPCODES[pay],))
        elif kind == 4: w[1].append(('lit', cells[i + 1]))
        elif kind == 5: w[1].append(('call', pay))
        elif kind == 6: w[1].append(('tj', pay))
        elif kind == 7: w[1].append(('tjz', pay))
        elif kind == 8: w[1].append(('ret',))
        elif kind == 9: w[1].append(('addr', pay))
    return out


def compare(h, what, dump=True):
    cells = d.log_cells(h)
    par = parts.parents(d.Table(cells), cells)        # a PartsError: no groups to compare
    f = forth_side(h, dump)
    assert f['iok'] == 1, (what, 'lg-index not ok')
    base = LOG
    # the heads, independently: where each DEF is, from from_log's own count
    prog = from_log(h)
    assert f['nd'] == len(prog), (what, 'definitions', f['nd'], len(prog))
    if dump:
        assert f['dok'] == 1, (what, 'lg-ok after the dump')
        got = words_from(f['items'], cells)
        want = [(w['num'], w['ops']) for w in prog]
        assert got == want, (what, 'words differ', next((g, w) for g, w in zip(got, want) if g != w))
        heads = [base + 4 * i for i, (k, _) in enumerate(f['items']) if k == 1]
        assert f['index'][:-1] == heads, (what, 'index')
    assert f['index'][-1] == base + 4 * len(cells), (what, 'index end')
    # the groups: parts.py's parents, as runs of definitions
    want, s = [], 0
    while s < len(par):
        p = par[s]; want.append((f['index'][s], f['index'][p + 1], p)); s = p + 1
    assert f['groups'] == want, (what, 'groups', f['groups'][:4], want[:4])
    return 'ok, %d words, %d groups' % (f['nd'], len(want))


if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 200
    r = random.Random(seed); tally = {}
    for _ in range(n):
        if not mine(_): continue
        r.seed(case_seed(seed, _))
        src = program(r)
        try: h = run(src)
        except TranslateError: tally['not HAL'] = tally.get('not HAL', 0) + 1; continue
        try: res = compare(h, src).split(',')[0]
        except parts.PartsError: res = 'parts error'
        tally[res] = tally.get(res, 0) + 1
    print('seed %d: %s' % (seed, dict(sorted(tally.items()))))
    if '--quick' not in sys.argv and first:
        from forth_harness import forth_on
        for name, src in [('ForthRight + decl.fs', open(_HERE + '/decl.fs').read()),
                          ('ForthRight + decl.fs + parts.fs', open(_HERE + '/decl.fs').read() + open(_HERE + '/parts.fs').read())]:
            print('%s: %s' % (name, compare(forth_on(B, src), name, dump=False)))
