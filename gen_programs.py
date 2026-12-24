"""Programs of several words for the one-run checker (crosscheck_run.py):
random operations, the return stack, calls and U and J jumps to earlier
words, loops (a jump back to the word itself), recursion, words that never
return, and declared effects that are sometimes wrong. Until stage F6 this
file also compared Stack effects, Max stack depth and Termination with
their oracles; run_harness.judge now does that, with every other law."""
import os, random, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from hal_model import lit

OPS = ['"', '_', '%', 'O', 'Sn', '+', '-', 'L~', 'N*', 'L&', '=', 'N/', 'Nm', 'C?', '@', '!', 'Mb', 'Ik', 'Ie',
       'A>', 'A<', 'T$']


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


TAG = ['', '', '', ' | may-end', ' | forever', ' | dec 1', ' | dec 2']


def program_src(r):
    words = [':aa ([ x -- x ]) ;']                 # word 0: an identity, for U to leave through
    recs = []
    for k in range(1, r.randint(2, 7)):
        decl = ''
        if r.random() < .5:
            i, o = r.randrange(4), r.randrange(4)
            tag = ' | rec %d' % r.randrange(5) if r.random() < .5 else ''
            decl = '([ %s -- %s%s ]) ' % (' '.join('x%d' % j for j in range(i)), ' '.join('y%d' % j for j in range(o)), tag)
        if r.random() < .15: decl = '([ | part ]) '
        if recs and r.random() < .2:      # a call to a bounded recursion, with a constant
            words.append(':%s ([ x -- x ]) _ %s %s ;' % (names(k), lit(r.choice([0, 1, 3, 6, 20])), r.choice(recs)))
            continue
        if r.random() < .15:              # a recursion that shrinks its measure: rec N bounds it
            n = r.choice([1, 2, 4, 40])
            words.append(':%s ([ x -- x | rec %d dec 1 ]) " Uaa %s - %s %s + ;' % (names(k), n, lit(1), names(k), lit(1)))
            recs.append(names(k)); continue
        if r.random() < .15:              # true recursion, x -- x, with or without a usable rec N
            tag = r.choice(['', ' | rec 0', ' | rec 1', ' | rec 3', ' | rec 7'])
            pad = r.choice(['', '"', '" { ', '%s +' % lit(1)])
            words.append(':%s ([ x -- x%s ]) %s %s %s ;' % (names(k), tag, pad, names(k),
                                                          {'"': '_', '" { ': '} _'}.get(pad, '')))
            continue
        if k and r.random() < .25:       # a counting loop that keeps the depth: x -- the exit's
            words.append(':%s ([ | %s ]) " U%s %s - J%s ;' % (names(k), r.choice(['dec 1', 'dec 1', 'may-end', 'forever', 'dec 2', 'part']),
                                                       names(r.randrange(k)), lit(r.choice([1, 1, 2])), names(k)))
            continue
        if r.random() < .2:
            decl = decl[:-3] + r.choice(TAG) + ' ]) ' if decl.endswith(']) ') and '|' not in decl else decl
        words.append(':%s %s%s ;' % (names(k), decl, body(r, k)))
    return '  '.join(words)
