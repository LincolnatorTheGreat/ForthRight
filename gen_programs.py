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
    # all of memory one region (Memory safety M2), so the laws tested stay the same
    words = ['([ @$0..$ffffffff:memory ])', ':aa ([ x -- x ]) ;']   # word 0: an identity, for U to leave through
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


# ---- arenas: two arenas, with descriptor cells at 0x3000 and 0x3004, and
# programs that switch them in and out under guards on the pointers --------
ARENA_HDR = ('([ @$3000..$3007:var @$2000..$203f:arena @$2100..$213f:arena ])  '
             '$00002040 $00003000 ! ([ range xp $2000..$2040 cell ]) ([ @$3000:xp @$3000:=$2040 ])  '
             '$00002140 $00003004 ! ([ range yp $2100..$2140 cell ]) ([ @$3004:yp @$3004:=$2140 ])  ')


def arena_body(r, d=None, depth=0):
    """Items for a part: mostly a well-formed switch in, work, switch out,
    with now and then a mistake; work moves items between the stacks,
    pushes and drops, calls a word that uses three items, reads a pointer,
    or nests the other arena."""
    if d is None:
        d = r.choice(['$00003000', '$00003004'])
    other = '$00003004' if d == '$00003000' else '$00003000'
    out = [d + ' Sx']
    for _ in range(r.randint(0, 4)):
        c = r.randrange(9)
        if c < 2:
            k = r.randint(1, 3)
            out.append(' '.join(['{'] * k + [r.choice([d, other]) + ' Sx'] * r.randint(1, 2) + ['}'] * k))
        elif c < 4: out.append('{ ' + d + ' Sx } ' + d + ' Sx' if r.randrange(2) else d + ' Sx { ' + d + ' Sx }')
        elif c == 4: out.append(lit(r.randrange(4)) + ' _')
        elif c == 5: out.append('t3')
        elif c == 6: out.append(r.choice([d, other]) + ' @ _')
        elif c == 7 and depth == 0 and r.randrange(2): out.append(arena_body(r, other, 1))
        elif c == 7:                  # M4: a descriptor store, or a load or store of an arena cell
            base = 0x2000 if d == '$00003000' or d == lit(0x3000) else 0x2100
            out.append(r.choice(['%s %s !' % (lit(base + 4 * r.randrange(17)), d),
                                 '%s @ _' % lit(base + 4 * r.randrange(16)),
                                 '%s %s !' % (lit(7), lit(base + 4 * r.randrange(16))),
                                 '%s @ %s + @ _' % (d, lit(4 * r.randrange(3)))]))
        else: out.append(lit(r.randrange(4)) + ' ' + d + ' Sx _ ' + d + ' Sx')
    if r.randrange(8): out.append(d + ' Sx')
    return ' '.join(out)


def balance(src):
    """A body's effect on the stack outside the arenas, as stack_check
    infers it, or none if it has none."""
    from stack_check import check_source, Diverges
    try:
        h, eff = check_source(src); e = eff[h.table['qq']]
        return (0, 0) if isinstance(e, Diverges) else (min(e[0], 6), min(e[1], 6))
    except Exception:
        return (0, 0)


def arena_src(r):
    """A program of a helper and one to three guarded parts."""
    src = [ARENA_HDR, ':t3 ([ -- ]) $00000001 $00000002 $00000003 _ _ _ ;']
    for i in range(r.randint(1, 3)):
        d = r.choice([0x3000, 0x3004]); base = 0x2000 if d == 0x3000 else 0x2100
        cmp = r.choice(['<', '='])
        bound = base + 4 * r.randrange(17)
        body = arena_body(r, lit(d))
        n_in, n_out = balance(src[0] + src[1] + f'  :qq {body} ;') if r.randrange(4) else (0, 0)
        ins, outs = ' '.join(['x'] * n_in), ' '.join(['y'] * n_out)
        zb = ' '.join(['_'] * n_in + [lit(0)] * n_out)
        pre = ' '.join([lit(1)] * n_in); post = ' '.join(['_'] * n_out)
        src.append(f':p{i} ([ {ins} -- {outs} | part ]) {body} ;  :z{i} ([ {ins} -- {outs} | part ]) {zb} ;'
                   f'  :w{i} ([ -- ]) {pre} {lit(d)} @ {lit(bound)} {cmp} Up{i} Jz{i} {post} ;')
    return '  '.join(src)


# ---- Memory safety M1: module marks, regions, imports and exports ----------
KINDS = ['var', 'buffer', 'arena', 'ring', 'memory']


def access(r, regs):
    """A load or a store at an address in or near a region memory_src
    declared, constant or a range; or nothing."""
    a = 4 * r.randrange(0x800, 0x908)
    if regs and r.randrange(5):
        st, n = r.choice(regs); a = st + 4 * r.randrange(-1, n + 1)
    at = lit(a) if r.randrange(6) else '%s %s L& %s +' % (lit(r.getrandbits(32)), lit(r.choice([4, 12, 28])), lit(a))
    return r.choice(['', '%s @ _' % at, '%s %s !' % (lit(5), at), '%s Mb _' % at, '%s %s MB' % (lit(1), at),
                     '%s A> A@ _' % at, '%s A> %s A!' % (at, lit(2))])


def memory_src(r):
    """Words between program-wide declarations: modules opened and ended
    (now and then one end too many), regions of each kind, imports and
    exports, and words with in R/S pointer inputs."""
    out, depth, mods, w, ended = [], 0, 0, 0, 0
    regs = [(4 * r.randrange(0x800, 0x900), r.randint(1, 8)) for _ in range(r.randint(1, 4))]
    todo = list(regs)
    for _ in range(r.randint(1, 12)):
        c = r.randrange(7)
        if c == 0: out.append('([ module ])'); depth += 1; mods += 1
        elif c == 1 and (depth or r.randrange(10) == 0):
            out.append('([ end-module ])'); depth -= 1; ended += depth == 0
        elif c == 2:
            if not todo: continue
            a, n = todo.pop()
            out.append('([ @$%x..$%x:%s ])' % (a, a + 4 * n - 1, r.choice(KINDS)))
        elif c == 3: out.append('([ %s $%x ])' % (r.choice(['import', 'reexport']), r.randint(1, mods + 1)))
        elif c == 4: out.append('([ export ])')
        elif c == 5 and depth == 0 and (ended or r.randrange(8) == 0): out.append('([ unload ])'); ended -= 1
        else:                         # a word: an access, maybe a call to the word before, maybe tagged
            tag = r.choice(['', '', ' | pure', ' | writes $%x' % (r.choice(regs)[0] if regs else 0x2000)])
            call = ' w' + 'abcdefghijklmnop'[(w - 1) % 16] if w and r.randrange(3) == 0 else ''
            if r.randrange(4) == 0:       # in R/S (M5): a pointer input, an access at an offset
                ra = r.choice(regs)[0] + 4 * r.randrange(2) if regs else 0x2000
                sz = r.choice(['', '/8', '/16'])
                off = r.choice([0, 4, 12, 16])
                body = '%s + @ _' % lit(off) if off else '@ _'
                out.append(':w%s ([ p:in $%x%s --%s ]) %s ;' % ('abcdefghijklmnop'[w % 16], ra, sz, tag, body))
            else: out.append(':w%s ([ --%s ]) %s%s ;' % ('abcdefghijklmnop'[w % 16], tag, access(r, regs), call))
            w += 1
    out += ['([ @$%x..$%x:%s ])' % (a, a + 4 * n - 1, r.choice(KINDS)) for a, n in todo]
    return '  '.join(out + [':zz ([ -- ]) ;'])
