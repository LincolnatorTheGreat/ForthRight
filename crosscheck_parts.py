"""Cross-check: parts.fs (Forthright, run in the HAL model) against parts.py
(the reference), on random programs with parts, references and ticks, and
on the real programs. On success every parent cell must match; on failure,
the error code and the definition it's in."""
import os as _os
from shard import mine, case_seed, first
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import random
import sys
import decl_table as d
import parts
from decl_forth_harness import forth_parts, PARENT, B
from hal_model import run, TranslateError


def compare(h, what):
    cells = d.log_cells(h)
    t = d.Table(cells)                        # these programs' declarations are all well formed
    try:
        want, perr = parts.parents(t, cells), (0, None)
    except parts.PartsError as e:
        want, perr = None, (e.code, e.at)
    derr, got, s = forth_parts(h)
    assert derr == (0, None), (what, derr)
    assert got == perr, (what, 'forth', got, 'reference', perr)
    if want is None: return 'error %d' % perr[0]
    bad = [(k, p, s.ld32(PARENT + 4 * k)) for k, p in enumerate(want) if s.ld32(PARENT + 4 * k) != p]
    assert not bad, (what, bad[:5])
    return 'ok, %d parts' % sum(1 for k, p in enumerate(want) if p != k)


def program(r):
    """Words named w0, w1, ...; some tagged part. Each body uses earlier
    words: usually ones its own group may use, sometimes others, sometimes
    by address."""
    n = r.randint(2, 9)
    tags = ['part' if r.random() < .45 else None for _ in range(n)]
    if r.random() < .8: tags[-1] = None            # usually the last word is a parent
    src, names = [], []
    for k in range(n):
        body = []
        for _ in range(r.randint(0, 3)):
            if not names: break
            tgt = r.choice(names)
            how = r.random()
            if how < .1: body.append("'%s _" % tgt)
            elif how < .3: body.append('$00000000 U%s' % tgt)
            else: body.append(tgt)
        nm = 'w' + 'abcdefghij'[k]
        decl = '([ | part ])' if tags[k] else r.choice(['', '([ -- ])'])
        src.append(':%s %s %s ;' % (nm, decl, ' '.join(body)))
        names.append(nm)
    return '  '.join(src)


if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 300
    r = random.Random(seed); tally = {}
    for _ in range(n):
        if not mine(_): continue
        r.seed(case_seed(seed, _))
        src = program(r)
        try: h = run(src)
        except TranslateError: tally['not HAL'] = tally.get('not HAL', 0) + 1; continue
        res = compare(h, src).split(',')[0]
        tally[res] = tally.get(res, 0) + 1
    print('seed %d: %s' % (seed, dict(sorted(tally.items()))))
    if '--quick' not in sys.argv and first:
        from forth_harness import forth_on
        for name, src in [('ForthRight + the one-run checker', ''.join(open(_HERE + '/' + f).read() for f in ('decl.fs', 'parts.fs', 'ivals.fs', 'effects.fs', 'depth.fs', 'term.fs', 'run.fs', 'formula.fs'))),
                          ('ForthRight + decl.fs', open(_HERE + '/decl.fs').read())]:
            print('%s: %s' % (name, compare(forth_on(B, src), name)))
