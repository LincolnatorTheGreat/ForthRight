"""ring.fs: ring arenas with counters modulo 2N (abstract-machine-study.md §20).

The model must give first-in-first-out order through many wraps of the
counters, refuse nothing it shouldn't, and the words that use a ring must pass
Laws 1-4: every address formed from a ring and a stage is known, and every
counter store stays within 0 .. 2N-1."""
import os as _os, sys as _sys, random
from collections import deque
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from forth_harness import forth_on, signed, dictionary_names
from program import from_log
from merkle import check_incremental, Store

B = open(_HERE + '/forthright.fs').read()
R = open(_HERE + '/ring.fs').read()
r = random.Random(7)

# a two-stage ring of 8 one-cell elements, and a three-stage ring of 4 two-cell
# elements whose middle stage works in place
USER = '''
3 4 2 RING: q
: put   ([ v -- f ]) q ring-room IF q 0 ring-slot ! q 0 ring-pass 1 ELSE drop 0 THEN ;
: take  ([ -- v f ]) q 1 ring-ready IF q 1 ring-slot @ q 1 ring-pass 1 ELSE 0 0 THEN ;
2 8 3 RING: p
: put2  ([ v -- f ]) p ring-room IF dup p 0 ring-slot !  p 0 ring-slot 4 + !  p 0 ring-pass 1 ELSE drop 0 THEN ;
: work  ([ -- f ]) p 1 ring-ready IF p 1 ring-slot @ 3 *  p 1 ring-slot 4 + !  p 1 ring-pass 1 ELSE 0 THEN ;
: take2 ([ -- a b f ]) p 2 ring-ready IF p 2 ring-slot @  p 2 ring-slot 4 + @  p 2 ring-pass 1 ELSE 0 0 0 THEN ;
'''
USERS = ('put', 'take', 'put2', 'work', 'take2')

# ---- two stages: first in, first out, full and empty, through many wraps
calls, want, fifo = [], [], deque()
for i in range(400):
    if r.random() < 0.5:
        v = r.randrange(1, 1000); calls.append('%d put' % v)
        ok = len(fifo) < 8; want.append(int(ok))
        if ok: fifo.append(v)
    else:
        calls.append('take')
        want += [fifo.popleft(), 1] if fifo else [0, 0]
h = forth_on(B, R + USER + ' '.join(calls))
assert signed(h) == want, 'two-stage ring disagrees with a queue'

# ---- three stages: the middle one writes its result into the element's second cell
calls, want, a, b = [], [], deque(), deque()
for i in range(400):
    k = r.randrange(3)
    if k == 0:
        v = r.randrange(1, 1000); calls.append('%d put2' % v)
        ok = len(a) + len(b) < 4; want.append(int(ok))
        if ok: a.append(v)
    elif k == 1:
        calls.append('work'); want.append(int(bool(a)))
        if a: b.append(a.popleft())
    else:
        calls.append('take2')
        if b: v = b.popleft(); want += [v, 3 * v, 1]
        else: want += [0, 0, 0]
h = forth_on(B, R + USER + ' '.join(calls))
assert signed(h) == want, 'three-stage pipeline disagrees with the reference'


# ---- Laws 1-4 on the words that use rings, and what they call
def laws(src, names):
    h = forth_on(B, R + src)
    prog = from_log(h); nm = dictionary_names(h)
    by = {w['key']: w for w in prog}
    need = {w['key'] for w in prog if nm.get(w['num']) in names}
    todo = list(need)
    while todo:
        for op in by[todo.pop()]['ops']:
            if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
    try:
        hs, certs, n, obl = check_incremental([w for w in prog if w['key'] in need], Store(), decls=prog)
        return 'ok' if not obl else str(obl)
    except Exception as e:
        return str(e)


assert laws(USER, USERS) == 'ok', laws(USER, USERS)
# a counter stored outside 0 .. 2N-1 is refused: the rule RING: wrote holds
bad = laws('3 4 2 RING: q  : bad ([ -- ]) 16 q 20 + ! ;', ('bad',))
assert 'whose invariant is 0..15' in bad, bad
# so is a store into the descriptor's constants
bad = laws('3 4 2 RING: q  : bad ([ -- ]) 8 q 8 + ! ;', ('bad',))
assert 'stores 8' in bad, bad
# ---- stack arenas: ARENA:, guarded pushes and pops pass, an unguarded push is refused
AU = """3 ARENA: st
: apush ([ x -- f ]) st @ st arena-lo 8 + < IF drop 0 ELSE >r st switch r> st switch 1 THEN ;
: apop  ([ -- x f ]) st @ st arena-hi < IF st switch >r st switch r> 1 ELSE 0 0 THEN ;
"""
h = forth_on(B, R + AU + '5 apush 6 apush 7 apush 8 apush apop apop apop apop')
assert signed(h) == [1, 1, 1, 0, 7, 1, 6, 1, 5, 1, 0, 0], signed(h)
assert laws(AU, ('apush', 'apop')) == 'ok'
bad = laws(AU + ': bpush ([ x -- ]) >r st switch r> st switch ;', ('bpush',))
assert 'may overflow the arena' in bad, bad

print('ring: 400 random two-stage and 400 three-stage operations match a queue through many wraps; '
      'the %d words using rings pass Laws 1-4; bad counter and descriptor stores are refused; ARENA: guarded pushes and pops pass, an unguarded push is refused' % len(USERS))
