"""Cross-check: the HAL-written Law 1 checker (law1.hal draft 1, reading the
emission log, run inside the HAL model) against the Python prototype
(stack_check.py) on random programs, including scopes, run-time-built words,
tick, [ ], and stack-comment declarations of many shapes.
They must agree on every word's effect, on which word fails first, and why."""
import random
from shard import mine, case_seed, first
from hal_model import hx, run, TranslateError, SpecViolation
from program import from_log
from stack_check import check_word, parse_comment, StackLawError, DIVERGES
from law1_hal_harness import hal_check_log

CODE = [('paths leave different', 1), ('loop changes', 2), ('non-tail self-call', 3),
        ("'X'", 4), ('but body does', 6), ('but body needs', 7)]

def python_view(h):
    """Effects of words up to the first failing one, plus (code, def number)."""
    effects, words = {}, {}
    for w in from_log(h):
        try:
            e = check_word(w['ops'], 'ww', w['key'], parse_comment(w['comment']), effects)
        except StackLawError as ex:
            code = next(c for k, c in CODE if k in str(ex))
            return words, (code, w['num'])
        effects[w['key']] = e
        words[w['num']] = ('diverges', e.need) if e == DIVERGES else e
    return words, (0, None)

from hal_model import NAME2CHAR
# every simple op's spelling (single character, or prefix + character), except
# the return stack, X and the compiler's translator access, which are generated apart
SIMPLE = [NAME2CHAR[o] for o in NAME2CHAR
          if o not in ('tor', 'fromr', 'rfetch', 'exec', 'defn', 'complit', 'compref', 'compchar', 'note',
                       'xchg', 'rpick', 'rewind')]
# names: a lowercase prefix with any printable second character, or one character
NAMES = ['gg', 'h!', 'i2', 'j#', 'k(', 'l)', 'm;', 'n:', 'o<', 'p@', 'qq', 'rZ', 's-', 't.',
         'u%', 'v"', 'w~', 'xx', 'y?', 'z/', '2', 'H', 'K', '&']
NOTES = ['', '([ a -- b ])', '([ a b -- c | rec 5 ])', '([ -- | forever ])', '([ x -- ])',
         '([ a--b c ])', '([ --- ])', '([ a- -b ])', '([ y -- z | x:1 w:2 ])', '([ a b c -- a b c ])',
         '([ -- ])', '([ n -- n! | rec 9 ])', '([ a -- ])', '([ -- a b ])', '([ one two -- ])',
         '( only a comment )',
         # typed items count like any other; a lone bar ends the items
         '([ x:u32 sh:0..31 -- y:u32 ])', '([ 0..9 cell -- u8 ])', '([ a -- b | c d e ])',
         '([ a | -- b ])', '([ a -- b|c d ])', '([ |a -- b ])', '([ a -- | -- b c ])',
         '([ a b -- c | rec 3 a:keep ])', '([ a -- b c | ])', '([ a --| b ])']

def gen(rng):
    parts, defined = [], []
    def body(nm):
        toks = []
        for _ in range(rng.randint(0, 8)):
            r = rng.random()
            if r < .42: toks.append(rng.choice(SIMPLE))
            elif r < .55: toks.append('%s' % hx(rng.randint(0, 300)))
            elif r < .64 and defined: toks.append(rng.choice(defined))
            elif r < .76: toks.append(rng.choice('JU') + rng.choice(defined + [nm]))
            elif r < .8: toks.append('{ %s }' % rng.choice(SIMPLE))
            elif r < .84 and defined: toks.append("'" + rng.choice(defined) + ' _')
            elif r < .87: toks.append('[ %s Tl ]' % hx(rng.randint(0, 99)))
            elif r < .91: toks.append(nm)                       # self-call
            elif r < .93: toks.append('X')
            else: toks.append('$00000001 $00000002')
        return ' '.join(toks)
    for i in range(rng.randint(1, 6)):
        r = rng.random()
        if r < .15:
            inner = []
            for nm in rng.sample(NAMES, 2):
                inner.append(':%s %s %s ;' % (nm, rng.choice(NOTES), body(nm))); defined.append(nm)
            parts.append('B ' + ' '.join(inner) + ' E')
        elif r < .25:
            parts.append('Td %s Tl $00000022 Th $0000004N Th $0000002J Th $0000003K Th' % hx(rng.randint(0, 50)))
        else:
            nm = rng.choice(NAMES)
            parts.append(':%s %s %s ;' % (nm, rng.choice(NOTES), body(nm))); defined.append(nm)
    return '  '.join(parts)

if __name__ == '__main__':
    import collections, sys
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (2026, 1500)
    rng = random.Random(seed); stats = collections.Counter()
    for t in range(count):
        if not mine(t): continue
        rng.seed(case_seed(seed, t))
        src = gen(rng)
        try: h = run(src)
        except (TranslateError, SpecViolation): stats['skipped'] += 1; continue
        pw, perr = python_view(h)
        hw, herr = hal_check_log(h)
        assert herr == perr, ('different first error', src, perr, herr)
        n = perr[1] if perr[0] else len(hw)
        hw = {k: ('diverges', v.need) if v == DIVERGES else v for k, v in hw.items()}
        assert {k: v for k, v in hw.items() if k < n} == pw, ('effects differ', src, pw, hw)
        stats['agree, error %d' % perr[0] if perr[0] else 'agree, all ok'] += 1
        # law1.hal keeps its own lenient counter; wherever the declaration table
        # accepts a declaration, the two must count the same items
        import decl_table as d
        try: tab = d.Decls(from_log(h))
        except d.DeclError: stats['  table refuses a declaration'] += 1; continue
        for w in from_log(h):
            if w['comment'] is not None:
                assert parse_comment(w['comment']) == tab.effect(w['key']), ('counts differ', w['comment'])
        stats['  table agrees on every count'] += 1
        if '--' in src and not perr[0]: stats['  of the ok: with declarations'] += 1
    print('seed %d:' % seed, dict(sorted(stats.items())))
