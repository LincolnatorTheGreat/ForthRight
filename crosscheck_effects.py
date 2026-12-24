"""Cross-check: Stack effects and Max stack depth in the run (effects.fs,
depth.fs) against stack_check.py and depth_check.py,
on random programs of several words: random operations, the return stack,
calls and U and J jumps to earlier words, loops (a jump back to the word
itself), recursion, words that never return, and declared effects that are
sometimes wrong. The run's effects table must equal stack_check's effects
(and the inline flag range_check's parts that don't loop), and a program
stack_check refuses must be refused by the run, at the same word, for the
same reason. Where Law 1 accepts, the run's peaks (data and return) must
equal depth_check's, and a recursion without a usable rec N must be refused
by both."""
import os, random, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from shard import mine, case_seed, first
from hal_model import run, lit, LOG_LO, SYSVARS, TranslateError
import test_run as t
from stack_check import check as check_effects, StackLawError, DIVERGES, program

OPS = ['"', '_', '%', 'O', 'Sn', '+', '-', 'L~', 'N*', 'L&', '=', 'N/', 'Nm', 'C?', '@', '!', 'Mb', 'Ik', 'Ie',
       'A>', 'A<', 'T$']
L1ERR = t.L1ERR


def names(k):
    return 'ab'[k // 26 % 2] + 'abcdefghijklmnopqrstuvwxyz'[k % 26] if k < 52 else None


def body(r, k):
    toks, rd = [], 0
    def close():                       # the return stack must be balanced at a jump
        nonlocal rd
        toks.extend(['}'] * rd); rd = 0
    for _ in range(r.randint(1, 9)):
        c = r.random()
        if c < .45: toks.append(r.choice(OPS) if r.random() < .8 else lit(r.randrange(100)))
        elif c < .55: toks.append('{'); rd += 1
        elif c < .62 and rd: toks.append(r.choice(['}', 'Sr'])); rd -= toks[-1] == '}'
        elif c < .9 and not k: toks.append(r.choice(OPS))
        elif c < .8: toks.append(names(r.randrange(k)))
        elif c < .9: close(); toks.append('U' + names(r.randrange(k)))
        elif c < .905: close(); toks.append('U' + names(k))                       # a loop
        elif c < .95 and k: close(); toks.append('J' + names(r.randrange(k))); break
        elif c < .99 or r.random() < .1: toks.append(names(k))                       # recursion
        else: close(); toks.append('J' + names(k)); break                            # a loop, maybe forever
    close()
    return ' '.join(toks)


def program_src(r):
    words = []
    for k in range(r.randint(1, 6)):
        decl = ''
        if r.random() < .5:
            i, o = r.randrange(4), r.randrange(4)
            tag = ' | rec %d' % r.randrange(5) if r.random() < .5 else ''
            decl = '([ %s -- %s%s ]) ' % (' '.join('x%d' % j for j in range(i)), ' '.join('y%d' % j for j in range(o)), tag)
        if r.random() < .15: decl = '([ | part ]) '
        if r.random() < .15:              # true recursion, x -- x, with or without a usable rec N
            tag = r.choice(['', ' | rec 0', ' | rec 1', ' | rec 3', ' | rec 7'])
            pad = r.choice(['', '"', '" { ', '%s +' % lit(1)])
            words.append(':%s ([ x -- x%s ]) %s %s %s ;' % (names(k), tag, pad, names(k),
                                                          {'"': '_', '" { ': '} _'}.get(pad, '')))
            continue
        if k and r.random() < .25:       # a counting loop that keeps the depth: x -- the exit's
            words.append(':%s %s" U%s %s - J%s ;' % (names(k), decl, names(r.randrange(k)), lit(1), names(k)))
            continue
        words.append(':%s %s%s ;' % (names(k), decl, body(r, k)))
    return '  '.join(words)


def compare(src, tally):
    try: h = run(src)
    except TranslateError: tally['not HAL'] = tally.get('not HAL', 0) + 1; return
    prog = program(h)
    try:
        from decl_table import decls_for
        tab = decls_for(prog, StackLawError)
    except StackLawError:
        tally['declaration refused'] = tally.get('declaration refused', 0) + 1; return
    try:
        eff = check_effects(prog, tab, {}); err = None
    except StackLawError as e:
        eff = None; err = str(e)
    se, s = run_effects(h)
    if err is not None:
        want = next((v for k, v in L1ERR.items() if k in err), None)
        assert want is not None, ('unclassified', err)
        assert se == want, (src, 'run', se, 'stack_check', err)
        k = 'both refuse %d' % se
    else:
        assert se == 0, (src, 'run refuses', se)
        loops = lambda w: any(op[0] in ('call', 'tj', 'tjz') and op[1] == w['key'] for op in w['ops'])
        for w in prog:
            e = eff[w['key']]
            inline = int(5 in tab.tags(w['key']) and not loops(w))
            want = (e.need, 0, 2) if e == DIVERGES else (e[0], e[1], 0)
            got = tuple(s.ld32(t.EFF + 12 * w['num'] + 4 * j) for j in range(3))
            assert got[:2] == want[:2] and got[2] & 2 == want[2], (src, w['num'], got, want)
            if inline is not None: assert got[2] & 1 == inline, (src, w['num'], 'inline', got)
        from depth_check import word_peaks, DepthLawError
        from program import label
        known, derr = {}, None
        try:
            for w in prog:
                known[w['key']] = word_peaks(w['ops'], label(w), w['key'], tab.tags(w['key']), eff, known)
        except DepthLawError as e: derr = str(e)
        s.inp += ' halforth ndef @ dp-all dp-err @ '; s.translate_all(); dp = s.pop()
        if derr is not None:
            want = 2 if 'at least 1' in derr else 1 if 'unbounded' in derr else 3
            assert dp == want, (src, 'depth', dp, derr)
            k = 'Law 2 both refuse %d' % dp
        else:
            assert dp == 0, (src, 'depth refuses', dp)
            for w in prog:
                got = tuple(s.ld32(t.PEAK + 8 * w['num'] + 4 * j) for j in range(2))
                got = tuple(v - (1 << 32) if v >> 31 else v for v in got)
                assert got == known[w['key']], (src, w['num'], 'peaks', got, known[w['key']])
            k = 'agree'
    tally[k] = tally.get(k, 0) + 1


def run_effects(h):
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)]); n = len(log) // 4
    s = t.system(); s.mem[t.LOG:t.LOG + len(log)] = log
    s.inp += (' halforth ' + t.DRIVER + ' $%x %d $%x lg-index drop $%x se-eff ! $%x dp-peak ! ' % (t.LOG, n, t.TAB, t.EFF, t.PEAK) +
              ' $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! $%x dt-rng ! decl-table '
              'ndef @ se-all se-err @ ' % (t.LOG, n, t.INDEX, t.RECS, t.PW, t.RNG))
    s.translate_all()
    return s.pop(), s


if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 2026
    n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 300
    r = random.Random(); tally = {}
    for case in range(n):
        if not mine(case): continue
        r.seed(case_seed(seed, case)); compare(program_src(r), tally)
    print('seed %d: %s' % (seed, dict(sorted(tally.items()))))
