"""Cross-check: Law 3 in the walker (walker.fs) against the frozen Python
Laws 3 and 4 (term_check.py inside range_check.py), on crosscheck_law3.py's
random programs: loops and recursions with right and wrong `dec N`, `rec N`,
`may-end`, `forever`, calls into words with a rec limit, arenas. Rec words
sometimes bound their measure input (n:..L), so the old checker accepts more.

Oracles:
  - regression: whatever the old Laws 3 and 4 accept, the walker accepts;
  - agreement: then every word's Law 3 results are the same (class, measure,
    rule, its c, rec N, what callers must respect);
  - termination: words the walker says end are run in the model on inputs
    meeting their rules, and must halt within a step budget.

    python3 crosscheck_walker3.py [seed count]"""
import random, re, sys, collections
from shard import mine, case_seed
from hal_model import hx, run, HAL, TranslateError, SpecViolation
from program import from_log
from stack_check import check as l1, StackLawError
from range_check import check as l4, RangeLawError
from term_check import TermLawError
from depth_check import DepthLawError
import crosscheck_law3 as G
import law3_forth_harness as T
import walker_harness as W


def bounded(rng, src):
    """Give some words an input rule on n, often small enough for their rec N."""
    def one(m):
        if rng.random() < .5: return m.group(0)
        return '([ n:..%d -- n' % rng.choice([0, 5, 8, 19, 40, 1000])
    return re.sub(r'\(\[ n -- n', one, src)


def at_least(got, want):
    """The walker's Law 3 result is the old one, or sharper: it leaves out passes
    the ranges show can't happen. With none left, no rule and no limit; with
    fewer, a c no smaller and a callers' limit no smaller."""
    if got == want: return True
    gcl, gm, gr, gc, grec, gnp, gnl = got
    wcl, wm, wr, wc, wrec, wnp, wnl = want
    if (gcl, gm) != (wcl, wm): return False
    if gr == 0: return gc == gnp == gnl == 0
    return gr == wr and gc >= wc and grec == wrec and gnp == wnp and gnl >= wnl


def case(seed, t):
    rng = random.Random(case_seed(seed, t))
    src = bounded(rng, G.gen(rng))
    if 'Sx' in src: return None                     # arenas come later in the walker
    try:
        h = run(src); prog = from_log(h); eff = l1(prog)
    except (TranslateError, SpecViolation, StackLawError):
        return None
    try:
        l4(h); old = T.python_law3(h, prog)
    except (RangeLawError, TermLawError, DepthLawError):
        old = None
    return src, h, prog, eff, old, rng


if __name__ == '__main__':
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (3, 400)
    st = collections.Counter()
    for t in range(count):
        if not mine(t): continue
        c = case(seed, t)
        if c is None: st['skipped (arenas, translator or Law 1)'] += 1; continue
        src, h, prog, eff, old, rng = c
        (err, ew), sums = W.walk(h, eff)
        if old is not None:
            assert err == 0, ('the old Laws 3 and 4 accept, the walker refuses', src, err, W.ERRORS.get(err), ew)
            words, _, _ = old
            for k, want in words.items():
                got = sums[k][3]
                assert at_least(got, want), ('Law 3 results differ', src, k, want, got)
                st['  words equal' if got == want else '  words sharper (dead passes left out)'] += 1
            st['both accept, Law 3 agrees'] += 1
        elif err: st['both refuse'] += 1; continue
        else: st['walker accepts, old refuses'] += 1
        for w in prog:                               # words that end must halt
            k = w['num']
            if k not in sums or sums[k][3][0] != 0 or not w['name']: continue
            lim = re.search(r':%s \(\[ n:\.\.(\d+)' % re.escape(w['name']), src)
            for x in [0, 1, 2, 5, rng.getrandbits(5)]:
                if lim and x > int(lim.group(1)): continue     # outside its input rule
                m = HAL(src + ' %s %s' % (hx(x), w['name'])); m.step_limit = 20000
                try: m.translate_all()
                except SpecViolation as e:
                    assert 'step limit' not in str(e), ('a word said to end ran on', src, w['name'], x)
                    continue                          # an input outside its rule
                st['  runs that halt'] += 1
    print('seed %d:' % seed, dict(sorted(st.items())))
