"""Cross-check: the Forthright Law 2 checker (law2.fs, run inside the HAL model)
against the Python prototype (depth_check.py) on random programs that pass
Law 1. They must agree on every word's peaks, or on the first error and its word."""
import random, sys, collections
from shard import mine, case_seed, first
from hal_model import hx, run, TranslateError, SpecViolation
from program import from_log
from stack_check import check as l1, StackLawError
from depth_check import peaks as l2, DepthLawError
from law2_forth_harness import forth_law2
import crosscheck_law1 as C

def gen2(rng):
    """Programs that pass Law 1 by construction: every word is ( n -- n ), built
    from pieces that keep that shape, with calls, conditional and tail jumps,
    self-loops, and true recursion with the tag rec N (sometimes missing, or 0)."""
    words = ['zz']; out = [':zz $00000000 + ;']
    names = ['gg', 'h!', 'i2', 'j#', 'k(', 'l)', 'm;', 'n:', 'o<', 'p@', 'qq', 'rZ', 's-',
             't.', 'u%', 'v"', 'w~', 'xx', 'y?', 'H', 'K']
    rng.shuffle(names)
    for nm in names[:rng.randint(1, 8)]:
        prev = words[:]
        pieces = ['" N*', '%s +' % hx(rng.randint(0, 99)), '$00000001 $00000002 $00000003 + + +', '" { " N* } +',
                  rng.choice(prev), '" U%s $00000001 +' % rng.choice(prev)]
        body = ' '.join(rng.choice(pieces) for _ in range(rng.randint(1, 4)))
        kind = rng.random()
        if kind < .25:                       # true recursion, declared (or not)
            k = rng.choice([None, 0, 1, 3, 9, 20])
            note = '([ n -- n | rec %d ])' % k if k is not None else '([ n -- n ])'
            out.append(':%s %s " U%s $00000001 - %s %s ;' % (nm, note, rng.choice(prev), nm, body))
        elif kind < .45:                     # a self-loop with an exit
            out.append(':%s %s " U%s $00000001 - J%s ;' % (nm, body, rng.choice(prev), nm))
        elif kind < .6:                      # ends in a tail jump
            out.append(':%s %s J%s ;' % (nm, body, rng.choice(prev)))
        else:
            out.append(':%s %s ;' % (nm, body))
        words.append(nm)
    return '  '.join(out)

CODE = [('unbounded', 1), ("'X'", 2), ('at least 1', 3)]
def prototype(seed, t):
    """Case t: (src, program model, Law 1 effects, Python peaks, (error, word)),
    or None when the translator or Law 1 refuses the program."""
    rng = random.Random(case_seed(seed, t))
    src = gen2(rng) if t % 3 else C.gen(rng)
    try:
        h = run(src); prog = from_log(h); eff = l1(prog)
    except (TranslateError, SpecViolation, StackLawError):
        return None
    try:
        py = l2(prog); perr = (0, None)
    except DepthLawError as e:
        name, msg = str(e).split(': ', 1)
        perr = (next(c for k, c in CODE if k in msg), None); py = None
        perr = (perr[0], next(w['num'] for w in prog if (w['name'] or 'D%d' % w['num']) == name))
    return src, h, prog, eff, py, perr


def compare(st, src, prog, py, perr, fo, ferr):
    assert ferr == perr, ('different error', src, perr, ferr)
    if not perr[0]:
        assert {k: fo[k] for k in py} == py, ('peaks differ', src, py, fo)
        st['agree, all peaks'] += 1
        if any(op[0] == 'call' and op[1] == w['key'] for w in prog for op in w['ops']):
            st['  with true recursion'] += 1
    else:
        st['agree, error %d' % perr[0]] += 1


if __name__ == '__main__':
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (11, 600)
    st = collections.Counter()
    for t in range(count):
        if not mine(t): continue
        c = prototype(seed, t)
        if c is None:
            st['skipped (translator or Law 1)'] += 1; continue
        src, h, prog, eff, py, perr = c
        fo, ferr = forth_law2(h, eff)
        compare(st, src, prog, py, perr, fo, ferr)
    print('seed %d:' % seed, dict(sorted(st.items())))
