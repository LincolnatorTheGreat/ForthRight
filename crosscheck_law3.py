"""Cross-check: the Forthright Law 3 checker (law3.fs, run inside the HAL
model) against the Python prototype (term_check.py) on random programs that
pass Law 1. They must agree on the first error and its word, or, with no
error, on every word's class, measure, rule, rec N and limit, and on the
obligations, in order.

Programs are ( n -- n ) words: loops and recursions with the guards and
decreases Law 3 knows (and some it doesn't), right and wrong `dec N`,
`rec N`, `may-end` and `forever`, calls with constant arguments into words
with a rec limit, and arena switches."""
import random, sys, collections
from shard import mine, case_seed
from hal_model import hx, run, TranslateError, SpecViolation
from program import from_log
from stack_check import check as l1, StackLawError
import law3_forth_harness as T

GUARDS = ['" Uzz', '%s O < Uzz', '" %s < $00000000 = Uzz', '" $00000000 = L~ $00000001 L& Uzz', '$00000001 Uzz']
SHRINK = ['%s -', '%s L>', '" $00000001 - L&', '$00000001 +', '" N*', '$00000000 +', '%s L& ', '$00000003 L^']
PLAIN = ['" N*', '%s +', '$00000001 $00000002 + +', '" { " N* } +', '$00000007 L^', '%s L>', '" L~ _',
         '$00000004 Sx $00000004 Sx', '$00000006 Sx $00000001 $00000006 Sx']


def small(rng): return hx(rng.choice([0, 1, 1, 2, 3, 5, 31, 32, rng.randint(0, 40)]))


def fill(rng, s):
    while '%s' in s: s = s.replace('%s', small(rng), 1)
    return s


def tags(rng, loop):
    t = []
    r = rng.random()
    if r < .55: t.append('dec %d' % rng.choice([1, 1, 1, 2, 0]))
    if loop:
        r = rng.random()
        if r < .2: t.append('may-end')
        elif r < .27: t.append('forever')
    else:
        if rng.random() < .8: t.append('rec %d' % rng.choice([0, 1, 3, 9, 20, 33, 40]))
        if rng.random() < .1: t.append('may-end')
    return '([ n -- n | %s ])' % ' '.join(t) if t else '([ n -- n ])'


def good(rng):
    """A guard and a decrease that Law 3 accepts together, on input 1."""
    c = rng.choice([1, 2, 3, 5])
    return rng.choice([
        '" Uzz $00000001 -', '" Uzz %s L>' % hx(rng.choice([1, 2, 7, 31])), '" Uzz " $00000001 - L&',
        '%s O < Uzz %s -' % (hx(c), hx(rng.randint(1, c + 1))),
        '" %s < $00000000 = Uzz %s -' % (hx(c), hx(rng.randint(1, c)))])


def keep(rng, words):
    """Something that leaves the top item alone: a call on a copy or a constant."""
    w = rng.choice(words)
    return rng.choice(['" %s _' % w, '%s %s _' % (small(rng), w), '$00000005 Sx $00000005 Sx', ''])


def gen(rng):
    names = ['gg', 'h!', 'i2', 'j#', 'k(', 'l)', 'm;', 'n:', 'o<', 'p@', 'qq', 'rZ', 's-', 't.']
    rng.shuffle(names)
    words, out = ['zz'], [':zz ;']
    for nm in names[:rng.randint(1, 7)]:
        pre = ' '.join(fill(rng, rng.choice(PLAIN)) for _ in range(rng.randint(0, 2)))
        call = ''
        if rng.random() < .4:
            call = (fill(rng, '_ %s ') if rng.random() < .6 else '') + rng.choice(words)
        kind = rng.random()
        if rng.random() < .85:                          # well formed, mostly
            k = keep(rng, words)
            if kind < .45:
                t = rng.choice(['dec 1'] * 6 + ['dec 1 may-end', 'may-end', 'dec 2', ''])
                out.append(':%s ([ n -- n | %s ]) %s %s %s J%s ;' % (nm, t, k, good(rng), k, nm))
            elif kind < .85:
                t = rng.choice(['dec 1 rec %d' % n for n in (3, 9, 20, 33, 40)] + ['dec 1', 'rec 9'])
                out.append(':%s ([ n -- n | %s ]) %s %s %s ;' % (nm, t, good(rng), nm, call))
            else:
                out.append(':%s ([ n -- n ]) %s %s ;' % (nm, pre, call))
            words.append(nm); continue
        g = fill(rng, rng.choice(GUARDS)); s = fill(rng, rng.choice(SHRINK))
        if kind < .35:                                  # a loop
            out.append(':%s %s %s %s %s %s J%s ;' % (nm, tags(rng, True), pre, g, call, s, nm))
        elif kind < .6:                                 # a recursion
            out.append(':%s %s %s %s %s %s %s ;' % (nm, tags(rng, False), g, s, nm, pre, call))
        elif kind < .65:                                # never returns
            out.append(':%s ([ n -- n | forever ]) %s J%s ;' % (nm, pre, nm))
        else:
            t = ' ([ n -- n | may-end ])' if rng.random() < .1 else ''
            out.append(':%s%s %s %s ;' % (nm, t, pre, call))
        words.append(nm)
    return '  '.join(out)


def prototype(seed, t):
    """Case t: (src, program model, Law 1 effects, the prototype's answer), or
    None when the translator or Law 1 refuses the program."""
    rng = random.Random(case_seed(seed, t))
    src = gen(rng)
    try:
        h = run(src); prog = from_log(h); eff = l1(prog)
    except (TranslateError, SpecViolation, StackLawError):
        return None
    return src, h, eff, T.python_law3(h, prog)


def tally(st, py):
    err = py[2][0]
    if err: st['agree, error %d' % err] += 1; return
    st['agree, all results'] += 1
    w = py[0]
    if any(v[2] for v in w.values()): st['  with a measure rule'] += 1
    if any(v[0] for v in w.values()): st['  with may-end or forever'] += 1
    if py[1]: st['  with obligations'] += 1


if __name__ == '__main__':
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (3, 400)
    st = collections.Counter()
    for t in range(count):
        if not mine(t): continue
        c = prototype(seed, t)
        if c is None:
            st['skipped (translator or Law 1)'] += 1; continue
        src, h, eff, py = c
        fo = T.forth_law3(h, eff)
        assert T.agree(py, fo), ('law3.fs and term_check.py differ', src, py, fo)
        tally(st, py)
    print('seed %d:' % seed, dict(sorted(st.items())))
