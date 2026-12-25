"""Every Law 4 refusal in each trusted source set, at once (untrusted aid).

The law tests stop at the first refusal; tagging a source, or changing it,
is quicker with the whole list. A refused word gets 'any value' outputs, so
its callers are still checked. Run:  python3 exact_audit.py [set ...]
Sets: decl run reader arith."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
import range_check as rc
from range_check import prepare, check_one, RangeLawError, FULL
from forth_harness import forth_on, dictionary_names
from program import from_log, Program
from stack_check import check as l1, DIVERGES
from depth_check import peaks as l2
from term_check import check as l3
from decl_table import decls_for

src = lambda f: open(os.path.join(_HERE, f)).read()
B = src('forthright.fs')
SETS = {
    'decl': (lambda: src('decl.fs') + src('parts.fs'), ('decl-table', 'part-table')),
    'run': (lambda: ''.join(src(f) for f in ('decl.fs', 'parts.fs', 'ivals.fs', 'nodes.fs', 'effects.fs', 'depth.fs',
                                             'term.fs', 'mem.fs', 'run.fs', 'formula.fs')),
            ('decl-table', 'rn-regions', 'rn-prog', 'rn-all', 'fo-all', 'part-table', 'ms-gather')),
    'reader': (lambda: '', ('rd-blank?', 'rd-span', 'rd-token', 'rd-tok', 'rd-number', 'rd-look', 'rd-find')),
    'arith': (lambda: src('arith.fs'), ('clz', 'um/mod')),
}


def audit(name):
    text, roots = SETS[name]
    h = forth_on(B, text())
    prog = from_log(h); names = dictionary_names(h)
    by = {w['key']: w for w in prog}
    found = {names.get(w['num']) for w in prog}
    missing = [r for r in roots if r not in found]
    if missing: raise SystemExit('exact_audit %s: roots not defined: %s' % (name, ' '.join(missing)))
    need = {w['key'] for w in prog if names.get(w['num']) in roots}; todo = list(need)
    while todo:
        for op in by[todo.pop()]['ops']:
            if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
    keep = Program([w for w in prog if w['key'] in need]); keep.decls = prog.decls
    for w in keep: w['name'] = names.get(w['num']) or w['name']
    tab = decls_for(prog, RangeLawError)
    arenas = {}
    eff = l1(keep, tab, arenas); term, _ = l3(keep, tab)
    try: pk = l2(keep, tab)
    except Exception: pk = None
    c = prepare(keep, tab, eff, term, None, pk, arenas)
    bad = []
    for w in keep:
        k = w['key']
        try: check_one(c, k)
        except RangeLawError as e:
            bad.append(str(e))
            e_ = eff.get(k)
            n_out = 0 if e_ is None or e_ == DIVERGES else e_[1]
            c.sums[k] = {'outs': [FULL() for _ in range(n_out)], 'A': FULL(), 'back': [], 'keepsA': False}
    return len(keep), bad


if __name__ == '__main__':
    for name in sys.argv[1:] or list(SETS):
        n, bad = audit(name)
        print('== %s: %d words, %d refused' % (name, n, len(bad)))
        for b in bad: print('   ' + b)
