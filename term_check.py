"""Law 3: termination and recursion depth (draft 0).

Law: every word either provably finishes, or says in its declaration that
it may not: `may-end` (it may run forever, but if it returns, it does so with
its declared effect -- a loop waiting on the outside world), or `forever` (it
never returns: a main control loop, a reset). `forever` is itself checked: no
path through the word may return. Either tag spreads upward: a word that calls
or jumps to one that may not finish must carry one of the two as well.
ForthRight tags its own loop helpers: a FOR pass `dec 1`, a BEGIN loop `forever`
with no WHILE and `may-end` with one. For recursive words,
the recursion depth is proven, not assumed: this turns Law 2's rec N from an
assumption into either a proven fact or an explicit obligation on callers.

Witness: a word with a loop or a recursive call names its MEASURE with `dec N`
(ForthRight writes `dec 1` for every FOR pass itself). The checker tests that one
slot and never searches; witness.py proposes `dec N` where it's missing.

Method: a word body is straight-line code with exits, so each path through it
can be executed SYMBOLICALLY and exactly: every stack slot holds a term built
from the word's inputs. A path that loops back (Jw, Uw) or recurses (w) must
make one input slot -- the MEASURE -- strictly smaller, using only facts the
path itself has tested (the U guards along it). The measure is the one slot
named by `dec N`. Accepted decrease rules:

    m - c      (c >= 1 a constant)   needs  m >= c   known on the path
    m >> c     (1 <= c <= 31)        needs  m != 0
    m & (m-1)  (clear lowest 1 bit)  needs  m != 0

Each rule makes an unsigned value strictly smaller, and unsigned values
can't decrease forever, so the loop or recursion must stop.
Recursion depth:  m - c       ->  at most  m0 / c + 1  levels
                  m >> c, m&(m-1) ->  at most  33 levels, whatever the input
Callees must terminate too; checking in definition order guarantees we know.
"""
from hal_model import run, SYSVARS
from stack_check import check as check_effects, DIVERGES
from depth_check import rec_bound

K = 64                 # input slots materialised per word (more is an error)


class TermLawError(Exception):
    pass


def C(v): return ('c', v & 0xFFFFFFFF)


def fold(name, a, b):
    if a[0] == 'c' and b[0] == 'c':
        x, y = a[1], b[1]
        f = {'add': x + y, 'sub': x - y, 'mul': x * y, 'and': x & y, 'or': x | y,
             'xor': x ^ y, 'eq': int(x == y), 'ult': int(x < y)}
        if name in f: return C(f[name])
        if name in ('lsh', 'rsh') and y < 32:
            return C(x << y if name == 'lsh' else x >> y)
    return ('op', name, a, b)


def lower_bounds(guards):
    """From the U tests on a path, what lower bounds hold? term -> min value."""
    lo = {}
    def at_least(t, v): lo[t] = max(lo.get(t, 0), v)
    for f, kind in guards:
        if kind == 'nz':                                  # fell through: f != 0
            at_least(f, 1)
            if f[0] == 'op' and f[1] == 'ult' and f[2][0] == 'c':
                at_least(f[3], f[2][1] + 1)               # c < a  ->  a >= c+1
            if f[0] == 'op' and f[1] == 'eq' and f[3] == C(0):          # (a < c) == 0
                g = f[2]
                if g[0] == 'op' and g[1] == 'ult' and g[3][0] == 'c':
                    at_least(g[2], g[3][1])                             #  ->  a >= c
        else:                                             # jumped: f == 0
            if f[0] == 'op' and f[1] == 'eq':
                if f[3] == C(0): at_least(f[2], 1)        # not (a == 0)
                if f[2] == C(0): at_least(f[3], 1)
            if f[0] == 'op' and f[1] == 'ult' and f[3][0] == 'c':
                at_least(f[2], f[3][1])                   # not (a < c) -> a >= c
    return lo


def decreases(new, old, guards):
    """Does `new` provably make the unsigned value `old` smaller? -> rule or None."""
    lo = lower_bounds(guards)
    if new[0] != 'op': return None
    _, name, a, b = new
    if a != old: return None
    if name == 'sub' and b[0] == 'c' and b[1] >= 1 and lo.get(old, 0) >= b[1]:
        return ('sub', b[1])
    if name == 'rsh' and b[0] == 'c' and 1 <= b[1] <= 31 and lo.get(old, 0) >= 1:
        return ('rsh', b[1])
    if name == 'and' and b == ('op', 'sub', old, C(1)) and lo.get(old, 0) >= 1:
        return ('clr', 1)
    return None


def check(h, tab=None, propose=None):
    from stack_check import program
    from program import label
    from decl_table import decls_for
    prog = program(h)
    tab = decls_for(tab if tab is not None else prog, TermLawError)
    effects = check_effects(prog, tab)            # Law 1 first
    info, obligations = {}, []
    for w in prog:
        info[w['key']] = check_word(w['ops'], label(w), w['key'], tab.tags(w['key']),
                                    effects, info, obligations, propose)
    return info, obligations


def measure_rules(p, passes):
    """The witness check: does input slot p (0 = top at entry) get provably
    smaller on every pass? -> the decrease rule of each pass, or None."""
    old, rules = ('in', p), []
    for snap, g in passes:
        new = snap[-1 - p] if p < len(snap) else None
        r = decreases(new, old, g) if new is not None else None
        if r is None: return None
        rules.append(r)
    return rules


def check_word(ops, name, entry, tags, effects, info, obligations, propose=None):
    """`tags`: the word's tags from the declaration table, {key: argument}.
    `propose`: only for witness.py, never when checking: given the passes, it
    names a slot to try where no `dec N` is declared. Its answer is checked by
    measure_rules like a declared one."""
    def fail(msg): raise TermLawError('%s: %s' % (name, msg))
    from decl_table import FOREVER, DEC, MAY_END, DECF
    if DECF in tags:
        fail('its measure is a formula, dec [ ... ]: using a formula needs Law 8 (the proof kernel)')
    forever = FOREVER in tags
    may_end = MAY_END in tags
    open_ended = forever or may_end
    d = tags.get(DEC)
    want_dec = d - 1 if d else None

    stack = [('in', p) for p in range(K - 1, -1, -1)]   # stack[-1] = top at entry
    switched = []                  # arenas switched in: [(D, the stack it came from)]
    rs, guards = [], []
    loops, recs = [], []           # (stack snapshot, guards) at each self-reference
    may_not_finish = False
    fresh = [0]
    def opq():
        fresh[0] += 1; return ('opq', fresh[0])
    def pop():
        if not stack:
            if switched: return opq()          # an item already on the arena
            fail('uses more than %d stack inputs' % K)
        return stack.pop()

    result = {'finishes': True, 'measure': None, 'rule': None, 'max_levels': None,
              'rec': None, 'name': name}
    for op in ops:
        k = op[0]
        if k == 'xchg':                # Stack effects has checked the pairing
            D = pop()[1] if stack and stack[-1][0] == 'c' else None
            if switched and switched[-1][0] == D:
                stack = switched.pop()[1]
            else:                      # an arena's items are unknown here
                switched.append((D, stack)); stack = []
            continue
        if k == 'lit': stack.append(C(op[1]))
        elif k == 'dup': a = pop(); stack += [a, a]
        elif k == 'drop': pop()
        elif k == 'swap': b = pop(); a = pop(); stack += [b, a]
        elif k == 'over': b = pop(); a = pop(); stack += [a, b, a]
        elif k == 'nip': b = pop(); pop(); stack.append(b)
        elif k == 'tor': rs.append(pop())
        elif k == 'fromr': stack.append(rs.pop())
        elif k == 'rfetch': stack.append(rs[-1])
        elif k in ('add', 'sub', 'mul', 'and', 'or', 'xor', 'eq', 'ult', 'slt', 'lsh', 'rsh', 'ash',
                   'rotl', 'rotr'):
            b = pop(); a = pop(); stack.append(fold(k, a, b))
        elif k == 'inv': stack.append(('op', k, pop(), None))
        elif k == 'select':
            f = pop(); b = pop(); a = pop()
            stack.append(a if f == C(1) else b if f == C(0) else opq())
        elif k in ('umstar', 'umplus', 'umod'):
            b = pop(); a = pop(); stack += [opq(), opq()]
        elif k in ('fetch', 'cfetch', 'wfetch'): pop(); stack.append(opq())
        elif k in ('store', 'cstore', 'wstore', 'compref', 'note'): pop(); pop()
        elif k in ('toa', 'storea', 'cstorea', 'storeat', 'adda', 'emitc', 'comma', 'complit', 'compchar'): pop()
        elif k in ('froma', 'fetcha', 'cfetcha', 'fetchat', 'key', 'sysvars', 'defn', 'addr'):
            stack.append(opq())
        elif k == 'ret':
            break
        elif k in ('call', 'tj', 'tjz'):
            f = pop() if k == 'tjz' else None
            tgt = op[1]
            if tgt == entry:
                if k == 'call':
                    recs.append((list(stack), list(guards)))
                    if effects[entry] == DIVERGES: break   # never comes back
                    i, o = effects[entry]
                    for _ in range(i): pop()
                    stack += [opq() for _ in range(o)]
                    continue
                loops.append((list(stack), guards + ([(f, 'z')] if f else [])))
                if k == 'tj': break
                guards.append((f, 'nz')); continue
            t = info[tgt]
            if not t['finishes']: may_not_finish = True
            if k == 'call':
                note_call_obligation(name, tgt, t, stack, obligations)
                eff = effects[tgt]
                if eff == DIVERGES: break
                i, o = eff
                for _ in range(i): pop()
                stack += [opq() for _ in range(o)]
            elif k == 'tj':
                note_call_obligation(name, tgt, t, stack, obligations)
                break
            else:                                   # tjz: jump side ends the path here
                note_call_obligation(name, tgt, t, stack, obligations)
                guards.append((f, 'nz'))
        elif k == 'exec':
            fail("'X' can't be checked yet")
        else:
            fail('unknown op %r' % (k,))

    found = None
    if loops or recs:
        passes = loops + recs
        p = want_dec
        if p is None and propose is not None:      # untrusted: witness.py's search
            p = propose(passes)
            if p is not None: result['proposed'] = p + 1
        rules = measure_rules(p, passes) if p is not None else None
        where = 'its loop' if loops else 'its recursion'
        if rules is None and want_dec is not None:
            fail('dec %d is given, but input %d does not get provably smaller on every '
                 'pass of %s' % (d, d, where))
        if rules is None and not open_ended:
            if p is None:
                fail('%s needs a witness: `dec N`, the input that gets smaller on every '
                     'pass (witness.py can propose one); or declare `may-end` if it waits '
                     'on something outside, or `forever` if it never returns' % where)
            fail('cannot show %s ends: no input gets provably smaller on every pass' % where)
        if rules is not None: found = (p, rules)
        if recs and (p is None or measure_rules(p, recs) is None):
            # may-end and forever excuse a loop (a jump back), never recursion: each
            # level holds a return address, so its depth must be proven for any class,
            # or rec N would be believed rather than checked
            if p is None:
                fail('its recursion needs a witness: `dec N`, the input that gets smaller '
                     'on every recursive call; may-end and forever excuse loops, not '
                     'recursion (witness.py can propose one)')
            fail('cannot show its recursion ends: input %d does not get provably smaller '
                 'on every recursive call' % (p + 1))
        if found is None and recs:
            found = (p, measure_rules(p, recs))
    if (loops or recs) and found is None:
        result['finishes'] = False
    elif loops or recs:
        p, rules = found
        result['measure'] = p + 1                       # 1 = top of stack at entry
        if recs:
            # every level shrinks the measure; the weakest rule sets the depth bound
            subs = [c for kind, c in rules if kind == 'sub']
            n = rec_bound(tags)
            result['rec'] = n
            if subs:
                c = min(subs)
                result['rule'] = ('sub', c)
                result['max_levels'] = 'measure/%d + 1' % c
                if n is not None:
                    result['needs'] = (p, (n - 1) * c)  # caller must pass measure <= this
            else:
                result['rule'] = ('shift', None)
                result['max_levels'] = 33
                if n is not None and n < 33:
                    fail('rec %d is too small: proven bound is 33 levels' % n)
    if may_not_finish and not open_ended:
        fail('calls or jumps to a word that may never finish '
             '(declare this word `may-end`, or `forever` if it never returns)')
    if may_not_finish: result['finishes'] = False
    if not result['finishes'] and not open_ended:
        fail('may never finish')
    if forever and effects[entry] != DIVERGES:
        fail('is declared `forever`, but it can return (declare `may-end` instead)')
    result['class'] = 'ends' if result['finishes'] else 'forever' if forever else 'may-end'
    return result


def note_call_obligation(caller, tgt, t, stack, obligations):
    """A call into a recursive word with rec N must pass a small enough measure."""
    need = t.get('needs')
    if not need: return
    p, limit = need
    arg = stack[-1 - p]
    if arg[0] == 'c':
        if arg[1] > limit:
            raise TermLawError('%s: passes %d to %s, but rec %d allows at most %d'
                               % (caller, arg[1], t['name'], t['rec'], limit))
        return
    obligations.append('%s -> %s: argument %d must be <= %d (needs Law 4, value ranges)'
                       % (caller, t['name'], p + 1, limit))


def check_source(src):
    h = run(src)
    info, obl = check(h)
    return h, info, obl


def info_of(src, ch):
    h, info, obl = check_source(src)
    return info[h.table[ch]], obl
