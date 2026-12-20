"""Stack-effect law checker (draft 0).

Law: every word has ONE static stack effect ( in -- out ), the same on every
path through it, and every call/jump site supplies what its target needs.

Runs on the *compiled* HAL code space (what actually executes), not on the
source text, so the Forth compiler above does not have to be trusted.

Why it is a single pass: a HAL word body is straight-line code whose only
exits are  ;  Jc  and the jump side of  Uc . There are no merge points
inside a word. Words can only reference earlier words or themselves, so
checking in definition order always has the target's effect available
(self-references use the word's own effect, see below).

State while scanning a word:  d = stack height relative to entry,
                              m = lowest height reached (<= 0).
An effect (i, o) applied at height d needs height d-i to exist: m = min(m, d-i),
then d = d - i + o.  An exit at (d, m) has effect ( -m -- d-m ).
"""
from hal_model import run, TranslateError

# (items consumed, items produced) for every op that isn't control flow
OP = {
    'lit': (0, 1), 'dup': (1, 2), 'drop': (1, 0), 'swap': (2, 2), 'over': (2, 3),
    'nip': (2, 1), 'tor': (1, 0), 'fromr': (0, 1), 'rfetch': (0, 1),
    'inv': (1, 1), 'umstar': (2, 2), 'umplus': (2, 2), 'umod': (2, 2),
    'select': (3, 1), 'fetch': (1, 1), 'store': (2, 0), 'cfetch': (1, 1),
    'cstore': (2, 0), 'toa': (1, 0), 'froma': (0, 1), 'fetcha': (0, 1),
    'storea': (1, 0), 'key': (0, 1), 'emitc': (1, 0), 'comma': (1, 0),
    'sysvars': (0, 1), 'defn': (0, 1), 'complit': (1, 0), 'compref': (2, 0),
    'compchar': (1, 0), 'addr': (0, 1), 'note': (2, 0),
    'depth': (0, 1), 'umdivmod': (3, 2), 'rotl': (2, 1), 'rotr': (2, 1), 'clz': (1, 1),
    'wfetch': (1, 1), 'wstore': (2, 0), 'cfetcha': (0, 1), 'cstorea': (1, 0),
    'fetchat': (0, 1), 'storeat': (1, 0), 'adda': (1, 0),
}
for b in 'add sub mul and or xor eq ult slt lsh rsh ash'.split():
    OP[b] = (2, 1)

class Diverges(str):
    """The effect of a word with no way out (e.g. an endless main loop). It
    still takes inputs: `need` is how many it needs on the stack when it's
    entered, and every caller must supply them. Compares equal to DIVERGES
    whatever its need, so `eff == DIVERGES` asks only "does it return?"."""
    def __new__(cls, need=0):
        s = str.__new__(cls, 'diverges'); s.need = need; return s
    def __reduce__(self): return (Diverges, (self.need,))
    def __repr__(self): return 'Diverges(%d)' % self.need


DIVERGES = Diverges(0)


class StackLawError(Exception):
    pass


BLANKS = ' \t\n\r'


def split_decl(text):
    """A declaration's text -> (items text, tags). The items come first; a token
    that is a lone | ends them, and the tokens after it are the word's tags."""
    if text is None: return None, []
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i] in BLANKS: i += 1
        j = i
        while j < n and text[j] not in BLANKS: j += 1
        if text[i:j] == '|':
            from decl_table import tokens
            return text[:i], tokens(text[j:])
        i = j
    return text, []


def parse_comment(text):
    """'a b -- c' -> (2, 1): every item counts, typed or not (x:u32, 0..31,
    u32). Nothing after a lone | is counted. No -- among the items: None.

    This is the Python mirror of law1.hal's own small counter, kept for the
    law1.hal cross-check. The checkers themselves read the declaration table
    (decl_table.Decls), which is stricter.

    Read one character at a time, exactly as law1.hal reads it: blanks end a
    token; the first two dashes in a row are the separator, and also end the
    token they're in; a token that is a lone | ends the items."""
    if text is None: return None
    counts, cur, sep, bar, prev_dash = [0, 0], [], False, False, False
    def end():
        nonlocal bar
        t = ''.join(cur); cur.clear()
        if t == '|': bar = True
        elif t and not bar: counts[sep] += 1
    for c in text:
        if bar: break
        if c in BLANKS:
            prev_dash = False; end(); continue
        if c == '-' and prev_dash and not sep:
            cur.pop(); end(); sep, prev_dash = True, False; continue
        prev_dash = c == '-' and not sep
        cur.append(c)
    end()
    return tuple(counts) if sep else None


def apply(state, eff):
    d, m = state
    i, o = eff
    return (d - i + o, min(m, d - i))


def exit_effect(state):
    d, m = state
    return (-m, d - m)


def program(h):
    """Accept either a translated HAL model (read its code space) or a program
    view already built by program.py (e.g. from the emission log)."""
    from program import from_code
    return h if isinstance(h, list) else from_code(h)


def check(h, tab=None, arenas=None):
    """Check every word. Returns {key: effect}; raises on violation.
    Declared effects come from the declaration table (decl_table.Decls);
    `tab` passes one already built, e.g. from the whole program.
    `arenas`, if given, is filled with each word's ArenaUse."""
    from program import label
    from decl_table import decls_for
    prog = program(h)
    tab = decls_for(tab if tab is not None else prog, StackLawError)
    effects = {}
    arenas = {} if arenas is None else arenas
    for w in prog:
        effects[w['key']] = check_word(w['ops'], label(w), w['key'], tab.effect(w['key']), effects, arenas)
    return effects


class ArenaUse(tuple):
    """What a word does with arenas, itself or through its callees:
    (descriptor cells it exchanges with, whether it uses Sd). Combined up the
    call graph like stack effects, and kept in its certificate."""
    def __new__(cls, enters=frozenset(), depth=False):
        return tuple.__new__(cls, (frozenset(enters), bool(depth)))
    enters = property(lambda s: s[0])
    depth = property(lambda s: s[1])


NO_ARENAS = ArenaUse()


def check_word(ops, name, entry, declared, effects, arenas=None):
    """`arenas`: {key: ArenaUse} for the words already checked; this word's
    own use is added to it. Arenas (stack-arenas-study.md §11): `lit D Sx`
    exchanges the data-stack pointer with the cell at D. The first exchange
    with D switches the arena in, the next switches it out again; in between,
    every operation and every call works on the arena. The exchanges must pair
    up inside the word, on every path, and an arena already switched in may not
    be entered again, here or by a callee. The effect computed here is on the
    stack that was current when the word was entered; what happens on an arena
    is checked by Value ranges, against the rule on the arena's pointer."""
    def fail(msg): raise StackLawError('%s: %s' % (name, msg))
    if arenas is None: arenas = {}
    switched = []                # [(D, state of the stack it was entered from)]
    enters, uses_depth = set(), False

    class Exits(list):  # errors are reported in text order, as soon as they appear
        def append(self, e):
            super().append(e)
            if len({o - i for i, o in self}) > 1:
                fail('paths leave different stack depths: %s' % ', '.join(
                    '( %d -- %d )' % x for x in self))
    class Loops(list):
        def append(self, st):
            if st[0] != 0:
                fail('loop changes the stack depth by %+d each pass' % st[0])
            super().append(st)
    exits = Exits()     # effects of each way out of the word
    stops = []          # inputs needed where a path enters a word that never returns
    self_jumps = Loops()  # states at each jump back to this word's own start
    self_calls = False
    state = (0, 0)
    prev = None
    for op in ops:
        k = op[0]
        if switched and k in ('ret', 'tj', 'tjz') or switched and k == 'call' and op[1] == entry:
            fail('leaves the word, or calls itself, while the arena at %#x is switched in: '
                 'switch it out first' % switched[-1][0] if k != 'call' else
                 'calls itself while the arena at %#x is switched in' % switched[-1][0])
        if k == 'xchg':
            if prev is None or prev[0] != 'lit':
                fail('Sx needs the arena\'s descriptor cell as a literal just before it')
            D = prev[1] & 0xFFFFFFFF
            state = apply(state, (1, 0))                       # the literal
            enters.add(D)
            if switched and switched[-1][0] == D:              # switch out
                state = switched.pop()[1]
            elif any(D == x for x, _ in switched):
                fail('enters the arena at %#x, which is already switched in' % D)
            else:                                              # switch in
                switched.append((D, state)); state = (0, 0)
            prev = op; continue
        prev = op
        if k == 'depth':
            uses_depth = True
            if switched: fail('Sd while the arena at %#x is switched in: it measures the main stack'
                              % switched[-1][0])
        if k in ('call', 'tj', 'tjz') and op[1] != entry:
            u = arenas.get(op[1], NO_ARENAS)
            enters |= u.enters; uses_depth = uses_depth or u.depth
            if switched:
                again = u.enters & {x for x, _ in switched}
                if again: fail('calls a word that enters the arena at %#x, which is already switched in'
                               % min(again))
                if u.depth: fail('calls a word that uses Sd while the arena at %#x is switched in'
                                 % switched[-1][0])
        if k in OP:
            state = apply(state, OP[k])
        elif k == 'ret':
            exits.append(exit_effect(state))
            break                                  # rest of the word is unreachable
        elif k in ('call', 'tj', 'tjz'):
            if k == 'tjz':
                state = apply(state, (1, 0))       # the flag
            tgt = op[1]
            if tgt == entry:
                if k == 'call':
                    self_calls = True
                    if declared is None:
                        fail('non-tail self-call needs a declared stack effect ( ... -- ... )')
                    state = apply(state, declared)
                    continue
                self_jumps.append(state)
            else:
                eff = effects.get(tgt)
                if eff is None: fail('reference to unchecked address %#x' % tgt)
                if eff == DIVERGES:
                    # it never comes back, but it takes its inputs from this stack
                    stops.append(-apply(state, (eff.need, 0))[1])
                    if k == 'tjz': continue        # only the fall-through goes on
                    break                          # call/jump never comes back
                after = apply(state, eff)
                if k == 'call': state = after
                else: exits.append(exit_effect(after))
            if k == 'tj': break                    # unconditional: nothing after it runs
        elif k == 'exec':
            fail("'X' (execute an address from the stack) can't be checked yet")
        else:
            fail('unknown op %r' % (k,))

    arenas[entry] = ArenaUse(enters, uses_depth)

    # ---- all exits must agree on the net change ----
    nets = {o - i for i, o in exits}
    if len(nets) > 1:
        fail('paths leave different stack depths: %s' % ', '.join(
            '( %d -- %d )' % e for e in exits))
    if not exits:                                  # no way out: an endless loop
        for d, m in self_jumps:
            if d != 0: fail('loop changes the stack depth by %+d each pass' % d)
        need = max([0] + stops + [-m for d, m in self_jumps])
        if declared is not None:
            if declared[0] < need:
                fail('declared ( %d -- %d ) but body needs %d input(s)' % (declared + (need,)))
            need = declared[0]
        return Diverges(need)
    net = nets.pop()
    need = max([i for i, o in exits] + stops)

    # ---- loops: each pass must leave the stack exactly as it found it ----
    for d, m in self_jumps:
        if d != 0:
            fail('loop changes the stack depth by %+d each pass' % d)
        need = max(need, -m)
    eff = (need, need + net)

    if declared is not None:
        if declared[1] - declared[0] != net:
            fail('declared ( %d -- %d ) but body does ( %d -- %d )' % (declared + eff))
        if declared[0] < need:
            fail('declared ( %d -- %d ) but body needs %d input(s)' % (declared + (need,)))
        eff = declared        # a wider declared input is fine: the extra items pass through
    return eff


def check_source(src):
    h = run(src)
    return h, check(h)


def effect_of(src, ch):
    h, eff = check_source(src)
    return eff[h.table[ch]]
