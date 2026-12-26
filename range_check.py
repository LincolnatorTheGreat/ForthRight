"""Law 4: value ranges (draft 0).

Law: every HAL precondition on a VALUE holds on every path:
    L > S      shift amount u <= 31
    /          divisor != 0
    ?          select flag is exactly 0 or 1
    @ ! F Q    cell address is a multiple of 4 (A for F and Q)
plus every caller meets its callee's input contract, and every recursion
bound from Law 3 (the tag rec N) is met by the argument actually passed.

Method: the same single left-to-right pass over each path as Law 3, but each
stack slot holds an abstract value: an unsigned interval [lo, hi] plus `tz`,
the number of low bits known to be zero (tz >= 2 means cell-aligned).
U tests refine values on each side of the jump (falling through `n 5 <`
means n <= 4). Values keep an identity, so a test on a dup'ed copy refines
the original too.

Rules are written on the stack items of the declaration itself:
    ([ x u:..31 -- y ])            u <= 31  (name:rule)
    ([ a 1.. -- q ])               the top input is >= 1 (a rule alone)
    ([ c:0..255 -- d:..9 ])        an input and an output range
    ([ a:cell -- n ])              a is a multiple of 4
    ([ x:u32 -- y:i8 ])            RANGE names, defined program-wide:
                                   RANGE i8 ([ -128..+127 ])   (signed: written with + or -)
Witnesses (witnesses.md): the checker verifies, in one pass, and never
searches. Each word is checked ONCE, from its declaration:
  - a named word from its input rules, or from any input values if it has
    none; callers then get that one summary of its outputs, never a
    re-analysis on their own arguments;
  - a loop -- a ForthRight loop part, or any word that jumps to itself -- from
    its invariant, the rules on its declaration's inputs and A:rule, which
    must hold where it is entered and again at every jump back;
  - IF and CASE parts, which have no loop, are the one exception: they are
    analysed inline, inside their parent, with the values it passes.
A:rule is the rule on A at entry, checked like an input rule. A passes
through a call unchanged when the callee's one check shows it leaves A as it
found it (computed, like its output ranges); a:keep promises that, and is
checked.
Output contracts are checked at every exit. Words without an output
contract get their computed output range (the join over all exits), so
flags and masked values carry their range to callers.
The inference this replaces -- repeating a loop body until its ranges
settle, with widening, and re-checking words at each use -- lives in the
untrusted witness tool (witness_ranges.py), which proposes witnesses.
"""
from stack_check import check as check_effects, DIVERGES
from term_check import check as check_term
import os

M32 = 0xFFFFFFFF
S_MIN, S_MAX = -(1 << 31), (1 << 31) - 1
# Tags decide (stage D, 2026-12-23). An untagged value is a machine word: its
# + - * wrap, and a result that may wrap is any value. A tagged value is a
# number, and its + - * must give the true result in its reading, signed for
# s32 and unsigned for the other tags, or the word is refused. A literal or an
# untagged operand mixed into a tagged one takes the tag and must fit it.
# A value's `t`: None untagged, 'u' a tagged unsigned, 's' an s32.


class RangeLawError(Exception):
    pass


# ---- abstract values ------------------------------------------------------
_ids = [0]


class V:
    """[lo, hi] unsigned, tz low bits known zero, `why` = how a flag was made.
    `t`: its tag's reading, None untagged, 'u' or 's'. `s`: for an s32, its
    signed interval; lo and hi stay its unsigned view, which everything else
    reads."""
    __slots__ = ('lo', 'hi', 'tz', 'why', 'id', 's', 't', 'src')

    def __init__(self, lo, hi, tz=0, why=None, id=None):
        self.s = None; self.t = None; self.src = None
        tz = min(tz, 32)
        if tz:                                   # tighten bounds to the alignment
            m = (1 << tz) - 1
            lo = (lo + m) & ~m
            hi = hi & ~m
        self.lo, self.hi, self.tz, self.why = lo, hi, tz, why
        if id is None:
            _ids[0] += 1; id = _ids[0]
        self.id = id

    def empty(self): return self.lo > self.hi
    def const(self): return self.lo == self.hi
    def __repr__(self):
        r = '%d' % self.lo if self.const() else '%d..%d' % (self.lo, self.hi)
        return r + (' cell' if self.tz >= 2 and not self.const() else '')


def SV(slo, shi, tz=0):
    """A signed value: slo..shi in -2**31..2**31-1, with its unsigned view."""
    if slo >= 0: v = V(slo, shi, tz)
    elif shi < 0: v = V(slo + (1 << 32), shi + (1 << 32), tz)
    else: v = FULL(tz)
    if tz:                                       # the same tightening as V's
        m = (1 << tz) - 1
        slo, shi = (slo + m) & ~m, shi & ~m
    v.s = (slo, shi); v.t = 's'
    return v


def retag(v, t, id=None):
    """A fresh copy of v read as t: None, 'u' or 's'."""
    if t == 's':
        n = SV(*sview(v), tz=v.tz)
    else:
        n = V(v.lo, v.hi, v.tz); n.t = t
    n.id = id if id is not None else n.id
    return n


def fresh(v, id=None): return retag(v, v.t, id)


def keep(v):
    """A copy that keeps v's identity, how its flag was made, and its tag."""
    n = V(v.lo, v.hi, v.tz, v.why, v.id)
    n.t, n.s, n.src = v.t, v.s, v.src
    return n


def sview(v):
    """A value's signed interval: its own if it has one, else from its unsigned view."""
    if v.s is not None: return v.s
    if v.hi <= S_MAX: return (v.lo, v.hi)
    if v.lo > S_MAX: return (v.lo - (1 << 32), v.hi - (1 << 32))
    return (S_MIN, S_MAX)


def _raise(msg): raise RangeLawError(msg)


def as_signed(v, fail, what):
    """A tagged unsigned value read as an s32 must mean the same number there:
    0..2**31-1 (mixed readings, decided 2026-12-23). Untagged values are bits,
    and are read as they are."""
    if v.t == 'u' and v.hi > S_MAX:
        fail('%s: a tagged unsigned %r read as an s32 must lie in 0..2147483647' % (what, v))


def as_unsigned(v, fail, what):
    """An s32 read as unsigned, by u<, must mean the same number there: 0..2**31-1
    (decided 2026-12-24, the mirror of as_signed)."""
    if v.t == 's' and sview(v)[0] < 0:
        fail('%s: an s32 %r read as unsigned must lie in 0..2147483647' % (what, v))


def exact(k, a, b, fail):
    """+ - * on a tagged operand: the true result must fit the reading, signed
    if either operand is an s32, else unsigned; the result has that tag."""
    t = min(a.tz, b.tz) if k != 'mul' else a.tz + b.tz
    if 's' in (a.t, b.t):                                  # signed reading
        for v in (a, b): as_signed(v, fail, {'add': '+', 'sub': '-', 'mul': '*'}[k])
        (x1, x2), (y1, y2) = sview(a), sview(b)
        if k == 'add': lo, hi = x1 + y1, x2 + y2
        elif k == 'sub': lo, hi = x1 - y2, x2 - y1
        else: c = (x1 * y1, x1 * y2, x2 * y1, x2 * y2); lo, hi = min(c), max(c)
        if lo < S_MIN or hi > S_MAX:
            fail('%s on an s32 may overflow: %d..%d %s %d..%d gives %d..%d; narrow an input, '
                 'or wrap on purpose with %s%%' % ({'add': '+', 'sub': '-', 'mul': '*'}[k], x1, x2,
                                         {'add': '+', 'sub': '-', 'mul': '*'}[k], y1, y2, lo, hi,
                                         {'add': '+', 'sub': '-', 'mul': '*'}[k]))
        return SV(lo, hi, t)
    if k == 'add': lo, hi = a.lo + b.lo, a.hi + b.hi
    elif k == 'sub': lo, hi = a.lo - b.hi, a.hi - b.lo
    else: lo, hi = a.lo * b.lo, a.hi * b.hi
    if lo < 0 or hi > M32:
        o = {'add': '+', 'sub': '-', 'mul': '*'}[k]
        fail('%s on a tagged number may %s: %r %s %r; narrow an input, or wrap on purpose with %s%%'
             % (o, 'go below 0' if lo < 0 else 'carry past 32 bits', a, o, b, o))
    return retag(V(lo, hi, t) if lo != hi else K(lo), 'u')


def ctz(c): return 32 if c == 0 else (c & -c).bit_length() - 1
def K(c): c &= M32; return V(c, c, ctz(c))
def FULL(tz=0): return V(0, M32, tz)
def FLAG(why=None): return V(0, 1, 0, why)
def mask_of(h): return (1 << h.bit_length()) - 1


def join(a, b, fail=_raise):
    """Either value; a tag on either side is kept, s32 first. A tagged unsigned
    meeting an s32 must mean the same number as one."""
    if 's' in (a.t, b.t):
        for v in (a, b): as_signed(v, fail, 'where paths meet')
        (x1, x2), (y1, y2) = sview(a), sview(b)
        return SV(min(x1, y1), max(x2, y2), min(a.tz, b.tz))
    v = V(min(a.lo, b.lo), max(a.hi, b.hi), min(a.tz, b.tz))
    v.t = a.t or b.t
    return v


def binop(k, a, b):
    if a.const() and b.const():                  # exact constant folding
        x, y = a.lo, b.lo
        f = {'add': x + y, 'sub': x - y, 'mul': x * y, 'and': x & y, 'or': x | y,
             'xor': x ^ y}
        if k in f: return K(f[k])
    tz = min(a.tz, b.tz)
    if k == 'add':
        return V(a.lo + b.lo, a.hi + b.hi, tz) if a.hi + b.hi <= M32 else FULL(tz)
    if k == 'sub':
        return V(a.lo - b.hi, a.hi - b.lo, tz) if a.lo >= b.hi else FULL(tz)
    if k == 'mul':
        t = a.tz + b.tz
        return V(a.lo * b.lo, a.hi * b.hi, t) if a.hi * b.hi <= M32 else FULL(t)
    if k == 'and': return V(0, min(a.hi, b.hi), max(a.tz, b.tz))
    if k == 'or':  return V(max(a.lo, b.lo), mask_of(max(a.hi, b.hi)), tz)
    if k == 'xor': return V(0, mask_of(max(a.hi, b.hi)), tz)
    raise AssertionError(k)


def compare(k, a, b, fail=_raise):
    """= < T : always a flag; decided outright when the ranges allow."""
    if k == 'slt' and 's' in (a.t, b.t):
        for v in (a, b): as_signed(v, fail, '<')
        (x1, x2), (y1, y2) = sview(a), sview(b)
        if x2 < y1: return K(1)
        if x1 >= y2: return K(0)
        return FLAG((k, a, b))
    if k == 'ult':
        for v in (a, b): as_unsigned(v, fail, 'u<')
    if k == 'slt':                                # signed: same as unsigned if both
        if a.hi > 0x7FFFFFFF or b.hi > 0x7FFFFFFF:  # are non-negative, else unknown
            return FLAG()
        k = 'ult'
    if k == 'eq':
        if a.const() and b.const(): return K(int(a.lo == b.lo))
        if a.hi < b.lo or b.hi < a.lo: return K(0)
    if k == 'ult':
        if a.hi < b.lo: return K(1)
        if a.lo >= b.hi: return K(0)
    return FLAG((k, a, b))


def shift(k, a, u):
    if not u.const():
        if k == 'lsh' or (k == 'ash' and a.hi > 0x7FFFFFFF): return FULL(a.tz if k == 'lsh' else 0)
        return V(a.lo >> min(u.hi, 31), a.hi >> u.lo)
    c = u.lo
    if k == 'lsh':
        return V(a.lo << c, a.hi << c, a.tz + c) if a.hi << c <= M32 else FULL(a.tz + c)
    if k == 'rsh' or a.hi <= 0x7FFFFFFF:          # ash on a non-negative = rsh
        return V(a.lo >> c, a.hi >> c, max(0, a.tz - c))
    return FULL()


# The rest read unsigned views and give untagged results. Two-result
# operations return (below, top): high then low, carry then sum, remainder
# then quotient.
def inv(a): return V(M32 - a.hi, M32 - a.lo)


def rot(k, a, u):
    if a.const() and u.const():
        x, r = a.lo, u.lo & 31
        if k == 'rotr': r = (32 - r) & 31
        return K(x << r | x >> (32 - r))
    return FULL()


def umul(a, b):
    lo_p, hi_p = a.lo * b.lo, a.hi * b.hi
    return V(lo_p >> 32, hi_p >> 32), (V(lo_p, hi_p, a.tz + b.tz) if hi_p <= M32 else FULL(a.tz + b.tz))


def uadd(a, b):
    s_hi, t = a.hi + b.hi, min(a.tz, b.tz)
    return (K(0) if s_hi <= M32 else K(1) if a.lo + b.lo > M32 else FLAG(),
            V(a.lo + b.lo, s_hi, t) if s_hi <= M32 else FULL(t))


def umod(a, b):
    """b.lo >= 1, which the caller checks."""
    return V(0, min(a.hi, b.hi - 1)), V(a.lo // b.hi, a.hi // b.lo)


# ---- refinement by U tests ------------------------------------------------
def narrow(v, lo=None, hi=None):
    """v as an unsigned test left it; its tag stays, and an s32 keeps the part
    of its signed interval the narrowed unsigned view still allows."""
    n = V(max(v.lo, lo if lo is not None else 0),
          min(v.hi, hi if hi is not None else M32), v.tz, v.why, v.id)
    n.t, n.src = v.t, v.src
    if v.t == 's' and n.lo <= n.hi:
        a, b = sview(n)                             # n has no interval of its own yet
        n.s = (max(v.s[0], a), min(v.s[1], b)) if v.s is not None else (a, b)
        if n.s[0] > n.s[1]: n.s = v.s
        u = SV(n.s[0], n.s[1], v.tz)                # one interval: the unsigned view is
        n.lo, n.hi = u.lo, u.hi                     # the signed one's (decided 2026-12-24)
    return n


def facts(f, nonzero):
    """What does `f != 0` (nonzero=True) or `f == 0` tell us? -> [(value, lo, hi)]"""
    out = [(f, 1, None) if nonzero else (f, 0, 0)]
    if not f.why: return out
    k, a, b = f.why
    if k == 'eq':
        if b.const():
            c = b.lo
            if nonzero:
                out.append((a, c, c))
                if c == 0 and a.why: out += facts(a, False)   # (g == 0) true: g false
            else:
                if c == a.lo: out.append((a, c + 1, None))
                if c == a.hi: out.append((a, None, c - 1))
                if c == 0 and a.why: out += facts(a, True)    # (g == 0) false: g true
        if a.const() and nonzero:
            out.append((b, a.lo, a.lo))
    if k == 'ult':
        if nonzero:                                  # a < b
            out += [(a, None, b.hi - 1), (b, a.lo + 1, None)]
        else:                                        # a >= b
            out += [(a, b.lo, None), (b, None, a.hi)]
    return out


def made(k, a, b, r):
    """r, with how it was made when that can be read back (P5): x + c,
    x - c, c - x, or invert; not when it was folded to a constant."""
    if r.const(): return r
    if k == 'add' and b.const(): r.src = ('add', a, b.lo)
    elif k == 'add' and a.const(): r.src = ('add', b, a.lo)
    elif k == 'sub' and b.const(): r.src = ('subc', a, b.lo)
    elif k == 'sub' and a.const(): r.src = ('rsub', b, a.lo)
    elif k == 'inv': r.src = ('inv', a, 0)
    return r


def back(src, n):
    """What a narrowed n = x + c, x - c, c - x or invert shows of x, when
    the operation can't have wrapped: [(x, lo, hi)] (P5, revised 2026-12-22)."""
    if src is None or n.empty(): return []
    k, x, c = src
    if k == 'add' and x.hi + c <= M32 and n.lo >= c: return [(x, n.lo - c, n.hi - c)]
    if k == 'subc' and x.lo >= c and n.hi + c <= M32: return [(x, n.lo + c, n.hi + c)]
    if k == 'rsub' and x.hi <= c and n.hi <= c: return [(x, c - n.hi, c - n.lo)]
    if k == 'inv': return [(x, M32 - n.hi, M32 - n.lo)]
    return []


def refine(state, f, nonzero):
    """Apply what a test established to every slot sharing an identity; a
    fact on a value made by +c, -c, c- or invert narrows its operand too.
    At most 32 facts, as the one run keeps."""
    st, rs, A = state
    now = {x.id: x for x in st + rs + [A]}       # current (maybe already narrowed) values
    new = {}
    todo = facts(f, nonzero)[:32]
    i = 0
    while i < len(todo):
        v, lo, hi = todo[i]; i += 1
        cur = new.get(v.id, now.get(v.id, v))
        new[v.id] = narrow(cur, lo, hi)
        todo += back(v.src, new[v.id])[:32 - len(todo)]
    sub = lambda x: new.get(x.id, x) if x is not None else None
    st2, rs2, A2 = [sub(x) for x in st], [sub(x) for x in rs], sub(A)
    dead = any(x.empty() for x in new.values())
    return (st2, rs2, A2), dead


# ---- rules: what a value may be ---------------------------------------------
class Rule:
    """A set of allowed values: unsigned intervals (a signed range that crosses
    zero is two of them) plus `tz`, low bits that must be zero (2 = cell)."""
    def __init__(self, parts=((0, M32),), tz=0, signed=False, text=None, reading=None):
        self.parts, self.tz, self.signed = tuple(sorted(parts)), tz, signed
        self.reading = 's' if signed and reading else reading   # its item's tag: None, 'u' or 's'
        self.text = text           # the declaration's own spelling, for messages

    def sparts(self):
        """The rule's values as signed intervals."""
        out = []
        for lo, hi in self.parts:
            if hi <= S_MAX: out.append((lo, hi))
            elif lo > S_MAX: out.append((lo - (1 << 32), hi - (1 << 32)))
            else: out += [(lo, S_MAX), (S_MIN, hi - (1 << 32))]
        out.sort()
        merged = [list(out[0])]
        for lo, hi in out[1:]:
            if lo <= merged[-1][1] + 1: merged[-1][1] = max(merged[-1][1], hi)
            else: merged.append([lo, hi])
        return [tuple(m) for m in merged]

    def meets(self, v):
        if self.tz and v.tz < self.tz: return False
        if self.signed:                               # an s32 item: compare signed views
            x1, x2 = sview(v)
            return any(lo <= x1 and x2 <= hi for lo, hi in self.sparts())
        return any(lo <= v.lo and v.hi <= hi for lo, hi in self.parts)

    def entry(self):
        """The value to assume: the interval, or everything when it wraps.
        An s32 item's value carries its signed interval."""
        if self.reading == 's':
            sp = self.sparts()
            lo, hi = (sp[0] if len(sp) == 1 else (S_MIN, S_MAX))
            return SV(lo, hi, self.tz)
        if len(self.parts) == 1:
            lo, hi = self.parts[0]
            v = V(lo, hi, max(self.tz, ctz(lo)) if lo == hi else self.tz)
        else:
            v = FULL(self.tz)
        v.t = self.reading
        return v

    def is_full(self): return self.parts == ((0, M32),) and self.tz == 0

    def __and__(self, o):
        parts = [(max(a, c), min(b, d)) for a, b in self.parts for c, d in o.parts
                 if max(a, c) <= min(b, d)]
        if not parts: raise RangeLawError('rules with no value in common: %s and %s' % (self, o))
        rd = 's' if 's' in (self.reading, o.reading) else (self.reading or o.reading)
        return Rule(parts, max(self.tz, o.tz), self.signed or o.signed, reading=rd)

    def __str__(self):
        if self.text: return self.text
        def sv(x): return '%+d' % (x - (1 << 32) if x > 0x7FFFFFFF else x)
        if len(self.parts) == 2 and self.parts[0][0] == 0 and self.parts[1][1] == M32:
            r = ['%s..%s' % (sv(self.parts[1][0]), sv(self.parts[0][1]))]     # signed, crossing 0
        elif self.signed:
            r = ['%s..%s' % (sv(a), sv(b)) for a, b in self.parts]
        else:
            r = ['%d..%d' % p for p in self.parts if p != (0, M32)]
        if self.tz >= 2: r.append('cell')
        return ' '.join(r) or 'any value'
    __repr__ = __str__


ANY = Rule()


def arc_rule(r, text=None):
    """A rule from the declaration table: lo up to hi, wrapping past
    $ffffffff when lo > hi, with tz low bits zero. An item's fourth cell is
    its tag: s32 makes the rule's reading signed."""
    from decl_table import S32
    lo, hi, tz = r[:3]
    tag = r[3] if len(r) > 3 else 0
    parts = ((lo, hi),) if lo <= hi else ((0, hi), (lo, M32))
    return Rule(parts, tz, signed=tag == S32, text=text,
                reading='s' if tag == S32 else 'u' if tag else None)


def item_texts(comment):
    """How each stack item's rule is spelled, in written order (for messages
    only: a range is shown as written, anything else as resolved)."""
    from stack_check import split_decl
    from decl_table import tokens
    toks = tokens(split_decl(comment)[0])
    if '--' in toks: toks.remove('--')
    out = []
    for t in toks:
        sp = t.split(':', 1)[1] if ':' in t else t
        out.append(sp if '..' in sp else None)
    return out


def rng(st, en):
    return '%#x' % st if en - st == 4 else '%#x..%#x' % (st, en - 1)


# ---- the checker ------------------------------------------------------------
class Checker:
    def __init__(self, prog, effects, term, tab, peaks=None, arenas=None, mem=None):
        """`tab`: the declaration table (decl_table.Decls) of the whole program.
        `peaks`: Max stack depth's peaks, needed only for calls made while an
        arena is switched in. `arenas`: each word's ArenaUse, from Stack effects."""
        from stack_check import NO_ARENAS
        self.peaks = peaks
        self.arenas = arenas or {}
        self.no_arenas = NO_ARENAS
        self.descs = set()                 # every arena descriptor cell named by an Sx
        for u in self.arenas.values(): self.descs |= u.enters
        from program import label
        from decl_table import ANY as ANY_ARC, MEM_RULE, MEM_START
        self.effects, self.term = effects, term
        self.words = {w['key']: w for w in prog}
        self.label = {w['key']: label(w) for w in prog}
        self.con, self.arule, self.keep = {}, {}, set()
        self.pure, self.wr = set(), {}
        from decl_table import KEEP, WHERE, FORMULA, S32
        for w in prog:
            a = tab.a_rule(w['key'])
            if a is not None: self.arule[w['key']] = arc_rule(a)
            if KEEP in tab.tags(w['key']): self.keep.add(w['key'])
            if 19 in tab.tags(w['key']): self.pure.add(w['key'])        # pure (Memory safety M3)
            self.wr[w['key']] = tab.writes(w['key']) if hasattr(tab, 'writes') else None
            if WHERE in tab.tags(w['key']):
                raise RangeLawError('%s: where [ ... ]: using a formula needs Law 8 (the proof kernel)' % label(w))
        from decl_table import INREG
        if mem is not None:                # in R/S rules (M5): resolved against the regions
            import mem_check
            recs = sorted((self.words[k]['num'], r) for k, r in tab.words.items() if r is not None)
            if mem_check.resolve_ins(mem, tab, [(r, d) for d, r in recs] + [(r, 1 << 40) for _, r in tab.pw]):
                raise RangeLawError('in R/S names an address in no region, or one smaller than S')
        for w in prog:                     # contracts: the rules on the stack items
            con, r = {}, tab.words.get(w['key'])
            if r is not None and r[0] is not None:
                n_in, n_out, items = r[0], r[1], r[2]
                texts = item_texts(w['comment'])
                for k, it in enumerate(items):
                    if it[:3] == ANY_ARC and not it[3]: continue       # a plain name, untagged: any value
                    if it[2] == INREG: continue                        # in R/S with no layout: any value
                    if it[2] == FORMULA:
                        raise RangeLawError('%s: item %d is declared by a formula: using a formula needs '
                                            'Law 8 (the proof kernel)' % (label(w), k + 1))
                    pos = ('in', n_in - 1 - k) if k < n_in else ('out', n_in + n_out - 1 - k)
                    con[pos] = arc_rule(it, texts[k] if k < len(texts) else None)
            self.con[w['key']] = con
        self.memo, self.sums, self.inline = {}, {}, set()
        # Which word each memory use and obligation belongs to, for certificates
        # (merkle.py): the word whose own check is running. An inline part counts
        # for the word it is analysed in.
        self.cur, self.mem_used, self.obl_by = [], set(), {}
        self.regions = []                  # (start, end, Rule, declared in)
        # Starting values stay as spans, never one entry per cell: a declared span
        # can be billions of cells long (issue #8), so every check below works on
        # whole spans. A span from a covers a, a+4, ... below its end.
        starts = []                        # (from, end, starting value, declared in)
        from decl_table import INDEX
        icount = {}                        # @first..last:index R: R's region's cells (M4), with a layout
        for where, r in tab.records():
            for tag in r[3]:
                if tag[0] == INDEX and mem is not None:
                    import mem_check
                    n = mem_check.index_count(mem, tag[3])
                    if not n: raise RangeLawError('%s: index names an address in no region (%#x)' % (where, tag[3]))
                    icount[tag[3]] = n
        for where, r in tab.records():     # memory rules and starting values, program-wide
            for key, a, b, x, y, z in r[3]:
                if key == MEM_START:
                    st, en = a, b or 1 << 32
                    for o_st, o_en, o_x, _ in starts:
                        c = max(st, o_st)          # same alignment, so c is a cell of both
                        if o_x != x and (st - o_st) % 4 == 0 and c < min(en, o_en):
                            raise RangeLawError('%s: memory at %#x is given two starting values, %d and %d'
                                                % (where, c, o_x, x))
                    starts.append((st, en, x, where))
                elif key == MEM_RULE:              # in R/S with no layout: any value
                    self.regions.append((a, b or 1 << 32, arc_rule((0, M32, 0) if z == INREG else (x, y, z)), where))
                elif key == INDEX:                 # an index into R's region; any value with no layout
                    hi = icount[x] - 1 if x in icount else M32
                    self.regions.append((a, b or 1 << 32, arc_rule((0, hi, 0)), where))
        # a rule needs a stated starting value, and the value must keep the rule
        for st, en, inv, where in self.regions:
            cover = sorted(s for s in starts if (s[0] - st) % 4 == 0 and s[0] < en and s[1] > st)
            c = st                                 # lowest cell not yet shown covered
            for s_st, s_en, v, s_where in cover:
                if s_st > c: break                 # a gap at c
                if not inv.meets(K(v)):
                    raise RangeLawError('%s: memory at %#x starts at %d, outside its rule %s'
                                        % (s_where, max(s_st, st), v, inv))
                c = max(c, s_st + -(-(s_en - s_st) // 4) * 4)   # one past its last cell
                if c >= en: break
            if c < en:
                raise RangeLawError('%s: memory at %#x has the rule %s but no starting value'
                                    % (where, c, inv))
        self.starts = starts
        self.obligations = set()

    # -- what a call to `key` gives: an IF or CASE part is run inline on the
    #    caller's values; any other word gives its one summary
    def use(self, key, args, A0, path, desc=None):
        if key not in self.inline:
            return self.summary(key, path)
        return self.inline_use(key, args, A0, path, desc or {})

    def a_entry(self, key):
        """A at entry: its rule, or any value; with an identity, so a:keep can be checked."""
        r = self.arule.get(key)
        v = r.entry() if r is not None else FULL()
        return fresh(v, ('A0', key))

    def summary(self, key, path):
        """Check `key` once, from its declaration: its input rules (any value
        where there are none) and A:rule. A jump back must meet them again;
        `into` checks that, as at any call."""
        if key in self.sums: return self.sums[key]
        self.cur.append(key)
        try:
            res = self.body(key, self.contract_entry(key), self.a_entry(key), path)
        finally:
            self.cur.pop()
        if self.mem is not None:                   # M3: the footprint against writes and pure
            import mem_check
            code = mem_check.fp_check(self.mem, self.wr.get(key), key in self.pure, res['fp'])
            if code: raise RangeLawError('%s: %s' % (' -> '.join(path), mem_check.ERRORS[code]))
        self.sums[key] = res
        return res

    def _mark(self, obligation=None):
        if not self.cur: return
        self.mem_used.add(self.cur[-1])
        if obligation: self.obl_by.setdefault(self.cur[-1], set()).add(obligation)

    def inline_use(self, key, args, A0, path, desc):
        # Arguments keep their identities and how each flag was made, so a test
        # made by the caller still narrows values inside the callee (ForthRight's
        # IF helpers receive the flag their caller computed). The cache key
        # includes that shape: which arguments are the same value, and what
        # each flag compares.
        dk = sorted(desc)                          # what the caller knows of descriptor cells
        ids = [v.id for v in args] + [desc[d].id for d in dk]
        def ref(x):
            return ('arg', ids.index(x.id)) if x.id in ids else ('val', x.lo, x.hi, x.tz)
        def why(v):
            return None if not v.why else (v.why[0], ref(v.why[1]), ref(v.why[2]))
        sig = (key, tuple((v.lo, v.hi, v.tz, v.t, v.s, ids.index(v.id), why(v)) for v in args),
               (A0.lo, A0.hi, A0.tz, A0.t, A0.s),
               tuple((d, desc[d].lo, desc[d].hi, desc[d].tz, ids.index(desc[d].id)) for d in dk))
        if sig not in self.memo:
            S, A = [keep(v) for v in args], A0     # fresh, with identity, flag and tag kept
            mark = ('inline', sig)                 # collect what this analysis uses...
            self.cur.append(mark)
            try:
                res = self.body(key, S, A, path, dict(desc))
            finally:
                self.cur.pop()
            assert not res['back'], 'an inline part has no loop'
            self.memo[sig] = (res, mark in self.mem_used, self.obl_by.pop(mark, set()))
            self.mem_used.discard(mark)
        res, used, obls = self.memo[sig]
        if self.cur and used:                      # ...and charge it to every word using it
            self.mem_used.add(self.cur[-1])
            self.obl_by.setdefault(self.cur[-1], set()).update(obls)
        return res

    desc_order = ()                                # descriptor cells, in the log's order (M4)

    def pointer_range(self, D):
        """The rule on descriptor cell D as one range of cell-aligned
        addresses, (lo, hi), or None: desc_rule without its refusals."""
        regs = [inv for st, en, inv, _ in self.regions if st <= D and D + 4 <= en]
        if not regs: return None
        rule = ANY
        for r in regs: rule = rule & r
        if len(rule.parts) != 1 or rule.tz < 2: return None
        return rule.parts[0]

    def desc_rule(self, D, fail):
        """An arena's pointer rule: the memory rule on its descriptor cell D."""
        self._mark()
        regs = [inv for st, en, inv, _ in self.regions if st <= D and D + 4 <= en]
        if not regs:
            fail('Sx with %#x: an arena\'s descriptor cell needs a memory rule giving the range '
                 'of its stack pointer (and a starting value)' % D)
        rule = ANY
        for r in regs: rule = rule & r
        if len(rule.parts) != 1 or rule.tz < 2:
            fail('Sx with %#x: the rule on an arena\'s descriptor cell must be one range of '
                 'cell-aligned addresses, not %s' % (D, rule))
        return rule

    def fetched(self, a):
        """A cell fetch from address range a: every region holding every cell
        it could read gives its invariant; otherwise nothing is known."""
        rule = ANY
        self._mark()
        for st, en, inv, _ in self.regions:
            if st <= a.lo and a.hi + 4 <= en: rule = rule & inv
        return rule.entry()

    def store(self, a, n, size, fail, name, lit=False, frames=(), desc=None):
        """A store must keep every memory invariant it could touch. With
        Memory safety (self.mem, M2), one that only might touch a rule's cells
        or a descriptor cell is refused, not left as an obligation."""
        first, last = a.lo, a.hi + size            # bytes that might be written
        self._mark()
        for D in self.descs:                       # only Sx, and lit D !, write a descriptor cell
            if last <= D or first >= D + 4: continue
            if lit and size == 4 and a.const() and a.lo == D and desc is not None:   # M4
                if any(f['D'] == D for f in frames):
                    fail('the arena at %#x is switched in: only Sx may write its descriptor cell now' % D)
                desc[D] = n                        # the path knows the pointer as the value stored
                continue
            if a.const() or self.mem is not None: fail('stores into %#x, the descriptor cell of an arena: only Sx may '
                               'write it' % D)
            ob = ('%s: store to %r must not hit %#x, an arena\'s descriptor cell (needs Law 5, memory)'
                  % (name.split(' -> ')[-1], a, D))
            self.obligations.add(ob); self._mark(ob)
        for st, en, inv, where in self.regions:
            if last <= st or first >= en: continue     # can't touch this region
            ok = size == 4 and inv.meets(n)
            if size < 4 and inv.is_full(): ok = True
            if ok: continue
            what = {1: 'byte ', 2: '16-bit '}.get(size, '')
            if (st <= first and last <= en) or self.mem is not None:   # it lands here, or Memory safety
                fail('stores %s%r into memory at %s, whose invariant is %s'
                     % (what, n, rng(st, en), inv))
            ob = ('%s: %sstore to %r must not hit %s (invariant %s from %s; needs Law 5, memory)'
                  % (name.split(' -> ')[-1], what, a, rng(st, en), inv, where))
            self.obligations.add(ob)
            self._mark(ob)

    def contract_entry(self, key):
        n = self.effects[key][0] if self.effects[key] != DIVERGES else self.effects[key].need
        con = self.con[key]
        return [con.get(('in', i), ANY).entry() for i in range(n - 1, -1, -1)]

    mem = None                                     # Memory safety's layout (mem_check, M2), or not checked

    def place(self, key, a, size, write, fail, fp):
        """Memory safety, M2: the access must lie inside one region key's
        module may use; M3: those regions go into the footprint fp."""
        if self.mem is None: return
        import mem_check
        m = self.mem.mod.get(self.words[key]['num'], 0)
        if not hasattr(self, '_pm'): self._pm = {}
        if m not in self._pm: self._pm[m] = mem_check.perms(self.mem, m)
        code = mem_check.place(self.mem, m, a.lo, a.hi, size, write, self._pm[m])
        if code:
            fail('%s of %d bytes at %r %s' % ('store' if write else 'load', size, a, mem_check.ERRORS[code]))
        fp[1 if write else 0].update(mem_check.held(self.mem, a.lo, a.hi + size - 1))

    # -- one pass over the body from a given entry state
    def body(self, key, st, A, path, desc=None):
        name = ' -> '.join(path)
        def fail(msg): raise RangeLawError('%s: %s' % (name, msg))
        fp = [set(), set(), 0]                         # Memory safety M3: reads, writes, impure
        def place(a, size, write):
            self.place(key, a, size, write, fail, fp)
            if self.mem is not None: arena_cells(a, size, write)

        def arena_cells(a, size, write):
            """M4: an access to an arena's cells, the addresses its pointer's
            rule allows below its empty end: none while it is switched in (48);
            a load while it is out needs a live item, at or above the pointer,
            known from the ranges or because the address is P + c, c >= 0, P
            the very value the path holds as the pointer (49)."""
            last = a.hi + size - 1
            for D in self.desc_order:
                r = self.pointer_range(D)
                if r is None or not (r[0] <= last and a.lo <= r[1] - 1): continue
                if any(f['D'] == D for f in frames):
                    fail('%s at %r: the arena at %#x is switched in: its cells are the live stack'
                         % ('store' if write else 'load', a, D))
                if not write:
                    P = desc_value(D, desc)
                    rel = a.id == P.id or (a.src is not None and a.src[0] == 'add' and a.src[1].id == P.id
                                           and a.src[2] < 0x80000000)
                    if not (P.hi <= a.lo or rel):
                        fail('load at %r may read a stale item of the arena at %#x: its pointer may be %#x..%#x'
                             % (a, D, P.lo, P.hi))
                return
        con, effects = self.con[key], self.effects
        st, rs = list(st), []
        exits, back = [], []                   # exits: (stack, A or None if unknown)

        def need(v, ok, what):
            if not ok: fail('%s, but it may be %r' % (what, v))

        def into(tgt, stack, how, A):
            """Stack and A handed to tgt must meet its input contract and
            A:rule, and rec:N. For a jump back, that's the loop invariant."""
            back = tgt == key and how == 'jumps to'
            for (side, i), rule in self.con[tgt].items():
                if side == 'in' and not rule.meets(stack[-1 - i]):
                    if back:
                        fail('at the jump back, input %d may be %r, but the invariant says %s'
                             % (i + 1, stack[-1 - i], rule))
                    fail('%s %s with argument %d = %r, but it needs %s'
                         % (how, self.label[tgt], i + 1, stack[-1 - i], rule))
            ar = self.arule.get(tgt)
            if ar is not None and not ar.meets(A):
                if back: fail('at the jump back, A may be %r, but the invariant says A:%s' % (A, ar))
                fail('%s %s with A = %r, but it needs A:%s' % (how, self.label[tgt], A, ar))
            nd = self.term[tgt].get('needs')
            if nd and tgt != key:
                p, limit = nd
                if stack[-1 - p].hi > limit:
                    fail('passes argument %d = %r to %s, but its rec N allows at most %d'
                         % (p + 1, stack[-1 - p], self.label[tgt], limit))

        # Arenas (stack-arenas-study.md §11). `desc` holds what this path
        # knows of descriptor cells it has read or switched; a value read from
        # one keeps its identity, so a test on it (room for one more?) narrows
        # what the next Sx sees. While an arena is switched in, `st` models the
        # arena: items pushed here are known, items already on it are not, and
        # its depth relative to entry is tracked in the frame.
        desc = dict(desc or {})
        frames = []

        def pop():
            if st: v = st.pop()
            elif frames: frames[-1]['below'] += 1; v = FULL()     # an item already on the arena
            else: raise AssertionError('Stack effects lets no path underflow')
            if frames:
                f = frames[-1]; f['rmin'] = min(f['rmin'], len(st) - f['below'])
            return v

        def desc_value(D, d):
            if D not in d:
                d[D] = V(*(lambda e: (e.lo, e.hi, e.tz))(self.fetched(K(D))))
            return d[D]

        def after(tgt, stack, A, d):
            """Replace tgt's inputs by its outputs; return the new A. `d`, what
            is known of descriptor cells, is updated for the arenas tgt enters."""
            i, o = effects[tgt]
            if frames and tgt != key:              # a callee's peak lands on the arena
                if self.peaks is None or tgt not in self.peaks:
                    fail('calls %s while an arena is switched in, but its stack peak is unknown '
                         '(it needs Max stack depth)' % self.label[tgt])
                f = frames[-1]
                f['rmax'] = max(f['rmax'], len(stack) - f['below'] + self.peaks[tgt][0])
            if len(stack) < i:                     # items already on the arena
                if frames and stack is st: frames[-1]['below'] += i - len(stack)
                stack[0:0] = [FULL() for _ in range(i - len(stack))]
            args = stack[len(stack) - i:]
            del stack[len(stack) - i:]
            if frames and stack is st: frames[-1]['rmin'] = min(frames[-1]['rmin'], len(st) - frames[-1]['below'])
            if tgt == key:                         # recursion: contract or nothing
                stack += [con.get(('out', j), ANY).entry() for j in range(o - 1, -1, -1)]
                return FULL()
            r = self.use(tgt, args, A, path + [self.label[tgt]], d)
            rf = r.get('fp')                      # a summary restored from a certificate
            if rf is None:                         # (merkle.py) has none until M5
                if self.mem is not None: fail('calls %s, whose summary has no footprint' % self.label[tgt])
                rf = (frozenset(), frozenset(), 0)
            fp[0].update(rf[0]); fp[1].update(rf[1]); fp[2] |= rf[2]
            stack += [fresh(v) for v in reversed(r['outs'])]
            for D in self.arenas.get(tgt, self.no_arenas).enters:
                if tgt in self.inline and D in r.get('desc', {}): d[D] = r['desc'][D]
                else: d.pop(D, None)               # it moved; the rule still holds
            if tgt in self.inline: return r['A']
            return A if r['keepsA'] else r['A']

        def refine_all(f, nz):
            dk = list(desc)
            (s2, r2, A2), dead = refine((st + [desc[x] for x in dk], rs, A), f, nz)
            return s2[:len(st)], r2, A2, dict(zip(dk, s2[len(st):])), dead

        from mem_check import IMPURE
        last_op = None
        for op in self.words[key]['ops']:
            k = op[0]
            prev_op, last_op = last_op, op
            if k in IMPURE: fp[2] = 1                # M3: what a pure word may not do
            if frames:                             # how deep the arena went with the last op
                f = frames[-1]; f['rmax'] = max(f['rmax'], len(st) - f['below'])
            if k == 'xchg':
                D = pop().lo                       # Stack effects: a literal is just before Sx
                rule = self.desc_rule(D, fail)
                lo, hi = rule.parts[0]
                if self.mem is not None:                       # M3: Sx writes its arena
                    import mem_check
                    fp[1].update(mem_check.held(self.mem, D, D + 3)); fp[1].update(mem_check.touching(self.mem, lo, hi))
                fp[2] = 1
                if frames and frames[-1]['D'] == D:            # switch out
                    f = frames.pop()
                    Q, r = f['Q'], len(st) - f['below']
                    if Q.lo - 4 * f['rmax'] < lo:
                        fail('may overflow the arena at %#x: its pointer may be %s on entry, and it '
                             'goes %d cells deeper, but the rule on %#x allows down to %#x'
                             % (D, "%#x..%#x" % (Q.lo, Q.hi), f["rmax"], D, lo))
                    if Q.hi - 4 * f['rmin'] > hi:
                        fail('may underflow the arena at %#x: it takes %d item(s) that were already '
                             'on it, but its pointer may be %s on entry, and the rule on %#x '
                             'allows up to %#x' % (D, -f["rmin"], "%#x..%#x" % (Q.lo, Q.hi), D, hi))
                    desc[D] = V(Q.lo - 4 * r, Q.hi - 4 * r, Q.tz)
                    st = f['outer']
                else:                                          # switch in
                    Q = desc_value(D, desc)
                    frames.append({'D': D, 'Q': Q, 'outer': st, 'below': 0, 'rmin': 0, 'rmax': 0})
                    st = []
                continue
            if k == 'fetch' and st and st[-1].const() and st[-1].lo in self.descs:
                D = pop().lo
                place(K(D), 4, False)
                if any(f['D'] == D for f in frames):
                    fail('reads %#x, the descriptor cell of an arena that is switched in: it holds '
                         'the way back, not the arena\'s pointer' % D)
                st.append(desc_value(D, desc))
                continue
            if k == 'lit': st.append(K(op[1]))
            elif k == 'dup': a = pop(); st += [a, a]
            elif k == 'drop': pop()
            elif k == 'swap': b = pop(); a = pop(); st += [b, a]
            elif k == 'over': b = pop(); a = pop(); st += [a, b, a]
            elif k == 'nip': b = pop(); pop(); st.append(b)
            elif k == 'tor': rs.append(pop())
            elif k == 'fromr': st.append(rs.pop())
            elif k == 'rfetch': st.append(rs[-1])
            elif k in ('add', 'sub', 'mul'):                # exact on a tagged number, else wrapping
                b = pop(); a = pop(); st.append(made(k, a, b, exact(k, a, b, fail) if a.t or b.t else binop(k, a, b)))
            elif k in ('and', 'or', 'xor'):
                b = pop(); a = pop(); st.append(binop(k, a, b))
            elif k in ('eq', 'ult', 'slt'):
                b = pop(); a = pop(); st.append(compare(k, a, b, fail))
            elif k in ('lsh', 'rsh', 'ash'):
                u = pop(); a = pop()
                need(u, u.hi <= 31, 'shift amount must be <= 31')
                st.append(shift(k, a, u))
            elif k == 'inv':
                a = pop(); st.append(made('inv', a, a, inv(a)))
            elif k in ('rotl', 'rotr'):                     # any amount: taken mod 32
                u = pop(); a = pop(); st.append(rot(k, a, u))
            elif k == 'select':
                f = pop(); b = pop(); a = pop()
                need(f, f.hi <= 1, 'select flag must be 0 or 1')
                st.append(a if f.lo == 1 else b if f.hi == 0 else join(a, b))
            elif k == 'umul':                    # low cell on top
                b = pop(); a = pop(); st.extend(umul(a, b))
            elif k == 'uadd':                    # carry below, sum on top
                b = pop(); a = pop(); st.extend(uadd(a, b))
            elif k == 'umod':
                b = pop(); a = pop()
                need(b, b.lo >= 1, 'divisor must not be 0')
                st.extend(umod(a, b))
            elif k == 'fetch':
                a = pop(); need(a, a.tz >= 2, '@ address must be a multiple of 4')
                place(a, 4, False)
                st.append(self.fetched(a))
            elif k == 'store':
                a = pop(); n = pop(); need(a, a.tz >= 2, '! address must be a multiple of 4')
                place(a, 4, True)
                self.store(a, n, 4, fail, name, lit=prev_op is not None and prev_op[0] == 'lit'
                           and (prev_op[1] & 0xFFFFFFFF) == a.lo and a.const(), frames=frames, desc=desc)
            elif k == 'cfetch': a = pop(); place(a, 1, False); st.append(V(0, 255))
            elif k == 'wfetch':
                a = pop(); need(a, a.tz >= 1, '16-bit fetch address must be even')
                place(a, 2, False); st.append(V(0, 0xFFFF))
            elif k == 'wstore':
                a = pop(); n = pop(); need(a, a.tz >= 1, '16-bit store address must be even')
                place(a, 2, True); self.store(a, n, 2, fail, name)
            elif k == 'cfetcha':
                place(A, 1, False); st.append(V(0, 255)); A = binop('add', A, K(1))
            elif k == 'cstorea':
                n = pop(); place(A, 1, True); self.store(A, n, 1, fail, name); A = binop('add', A, K(1))
            elif k == 'cstore':
                a = pop(); n = pop(); place(a, 1, True); self.store(a, n, 1, fail, name)
            elif k == 'toa': A = pop()
            elif k == 'froma': st.append(A)
            elif k == 'fetcha':
                need(A, A.tz >= 2, 'F needs A to be a multiple of 4')
                place(A, 4, False); st.append(self.fetched(A)); A = binop('add', A, K(4))
            elif k == 'fetchat':
                need(A, A.tz >= 2, '@a needs A to be a multiple of 4')
                place(A, 4, False); st.append(self.fetched(A))
            elif k == 'storeat':
                need(A, A.tz >= 2, '!a needs A to be a multiple of 4')
                n = pop(); place(A, 4, True); self.store(A, n, 4, fail, name)
            elif k == 'adda':
                A = binop('add', A, pop())
            elif k == 'storea':
                need(A, A.tz >= 2, 'Q needs A to be a multiple of 4')
                n = pop(); place(A, 4, True); self.store(A, n, 4, fail, name); A = binop('add', A, K(4))
            elif k in ('compref', 'note'): pop(); pop()
            elif k in ('emitc', 'comma', 'complit', 'compchar'): pop()
            elif k in ('key', 'sysvars', 'defn', 'addr'): st.append(FULL())
            elif k == 'ret':
                exits.append((list(st), A, dict(desc))); break
            elif k in ('call', 'tj', 'tjz'):
                tgt = op[1]
                if k == 'tjz':
                    f = pop()
                    jst, _, jA, jd, jdead = refine_all(f, False)
                    if not jdead:                            # the jump side
                        into(tgt, jst, 'jumps to', jA)
                        if tgt == key: back.append((list(jst), jA))
                        elif effects[tgt] != DIVERGES:
                            jst = list(jst); a2 = after(tgt, jst, jA, jd); exits.append((jst, a2, jd))
                    st, rs, A, desc, dead = refine_all(f, True)
                    if dead: break                          # can't fall through
                    continue
                into(tgt, st, 'calls' if k == 'call' else 'jumps to', A)
                if tgt == key: back.append((list(st), A))
                if k == 'tj':
                    if tgt != key and effects[tgt] != DIVERGES:
                        A = after(tgt, st, A, desc); exits.append((list(st), A, dict(desc)))
                    break
                if effects[tgt] == DIVERGES: break
                A = after(tgt, st, A, desc)
            elif k == 'exec':
                fail("'X' can't be checked yet (needs Law 6)")
            else:
                fail('unknown op %r' % (k,))

        for ex, _a, _d in exits:                             # output contract
            for (side, j), rule in con.items():
                if side == 'out' and not rule.meets(ex[-1 - j]):
                    fail('output %d may be %r, but the contract says %s'
                         % (j + 1, ex[-1 - j], rule))
        o = effects[key][1] if effects[key] != DIVERGES else 0
        outs = []
        for j in range(o):
            vs = [ex[-1 - j] for ex, _a, _d in exits]
            if not vs: outs.append(FULL()); continue
            v = vs[0]
            for x in vs[1:]: v = join(v, x)
            rule = con.get(('out', j))                       # a tagged output: its callers get the tag
            if rule is not None and rule.reading: v = retag(v, rule.reading)
            outs.append(v)
        keepsA = all(a is not None and a.id == ('A0', key) for _, a, _d in exits)
        if key in self.keep and not keepsA:                  # a:keep: A as it was found
            fail('is tagged a:keep, but it may leave A changed')
        Aout = exits[0][1] if exits else FULL()
        for _, a, _d in exits[1:]: Aout = join(Aout, a)
        dout = {}                                            # descriptor cells known on every exit
        for D in (exits[0][2] if exits else {}):
            if all(D in d for _, _a, d in exits):
                v = exits[0][2][D]
                for _, _a, d in exits[1:]: v = join(v, d[D])
                dout[D] = v
        return {'outs': outs, 'A': Aout, 'back': back, 'keepsA': keepsA, 'desc': dout,
                'fp': (frozenset(fp[0]), frozenset(fp[1]), fp[2])}


def check(h, roots=None, decls=None, machine=None):
    """Law 4 over a whole program.

    IF and CASE parts (parts with no loop) are analysed only inline, inside
    their parent (group_parts). Every other word is checked once, from its
    declaration: 'contract' if it has input rules, 'any input' if not, and
    'invariant' for a loop part. `roots` is accepted for older callers and
    no longer matters: every word is checked on its own.
    Memory invariants are program-wide: they're read from `decls` (normally
    the whole emission log, compile-time words included) or else from the
    words being checked.
    A starting value (@addr:=v) is a claim that memory holds v when the
    program begins. When the machine is at hand -- `machine`, or `h` itself
    when it is a translated model -- every claim is read from memory and must
    be true; otherwise it stays the loader's duty (range-law.md §4).
    Returns ({key: {'name', 'checked', 'outs'}}, obligations for Law 5)."""
    from stack_check import program
    from decl_table import decls_for
    prog = program(h)
    tab = decls_for(decls if decls is not None else prog, RangeLawError)   # declarations first
    arenas = {}
    effects = check_effects(prog, tab, arenas)       # Law 1
    term, _obl = check_term(prog, tab)               # Law 3; its rec:N obligations are discharged here
    try:                                             # Law 2's peaks, for calls made inside an arena
        from depth_check import peaks as depth_peaks, DepthLawError
        peaks = depth_peaks(prog, tab)
    except DepthLawError:
        peaks = None
    if machine is None and not isinstance(h, list): machine = h
    c = prepare(prog, tab, effects, term, machine, peaks, arenas)
    info = {w['key']: check_one(c, w['key']) for w in prog}
    return info, sorted(c.obligations)


def prepare(prog, tab, effects, term, machine=None, peaks=None, arenas=None):
    """The program-wide part of Law 4, run on every build: memory rules and
    starting values (in Checker), rec N bounds on inputs, starting values
    against the machine, and which parts are analysed inline. Returns the
    Checker; check_one then checks words one at a time."""
    c = Checker(prog, effects, term, tab, peaks, arenas)
    # rec N bounds recursion only for small enough inputs (Law 3's `needs`).
    # Every word is safe from any input its declaration allows, so that bound
    # must be in the declaration's own input rule; then every caller, the
    # prompt included, is checked against it (red-team issue #5).
    for w in prog:
        nd = term[w['key']].get('needs')
        if not nd: continue
        p, limit = nd
        rule = c.con[w['key']].get(('in', p))
        if rule is None or rule.entry().hi > limit:
            raise RangeLawError('%s: rec %d holds only if input %d is at most %d, but its declaration allows '
                                '%s: put the bound on that input, e.g. n:..%d'
                                % (c.label[w['key']], term[w['key']]['rec'], p + 1, limit,
                                   rule if rule is not None else 'any value', limit))
    if machine is not None:
        bad = None                         # the lowest cell whose claim is false
        for st, en, v, _ in c.starts:      # cells past the end of memory: only the first matters
            for cell in range(st, min(en, len(machine.mem) - 3 if st >= 0 else st), 4):
                got = machine.ld32(cell)
                if got != v:
                    if bad is None or cell < bad[0]: bad = (cell, v, '%d' % got)
                    break
            else:
                end_cells = st + -(-(en - st) // 4) * 4
                first_out = max(st, st + -(-(len(machine.mem) - 3 - st) // 4) * 4)
                if first_out < end_cells and (bad is None or first_out < bad[0]):
                    bad = (first_out, v, 'nothing (outside memory)')
        if bad is not None:
            raise RangeLawError('memory at %#x is declared to start at %d, but it holds %s: a starting '
                                'value is a claim about memory, and must be true when the program begins'
                                % bad)
    c.parts = parts = group_parts(prog, tab, c)
    def loops(w): return any(op[0] in ('call', 'tj', 'tjz') and op[1] == w['key'] for op in w['ops'])
    c.inline = {w['key'] for w in prog if w['key'] in parts and not loops(w)}
    return c


def check_one(c, k):
    """Law 4 for one word, in definition order (its callees are done)."""
    if k in c.inline:                   # analysed only inline, where its group uses it
        return {'name': c.label[k], 'checked': 'part of ' + c.label[c.parts[k]], 'outs': None}
    has_in = any(side == 'in' for side, _ in c.con[k]) or k in c.arule
    how = 'invariant' if k in c.parts else 'contract' if has_in else 'any input'
    r = c.summary(k, [c.label[k]])
    out = {'name': c.label[k], 'checked': how, 'outs': r['outs']}
    if c.mem is not None:                # Memory safety M3: the footprint, by the words owning its regions
        by_num = {w['num']: c.label[key] for key, w in c.words.items()}
        name = lambda i: by_num.get(c.mem.regions[i][4], 'region %#x' % c.mem.regions[i][0])
        out['footprint'] = {'reads': sorted(name(i) for i in r['fp'][0]),
                            'writes': sorted(name(i) for i in r['fp'][1]), 'pure': not any(r['fp'])}
    return out


def group_parts(prog, tab, c):
    """Helpers tagged  part  belong to their parent (parts.py): -> {part: parent}."""
    import parts
    try: parent = parts.of_program(prog, tab)
    except parts.PartsError as e:
        L = c.label
        if e.code == 1: raise RangeLawError('%s: a part with no parent after it' % L[e.at])
        if e.code == 2: raise RangeLawError('%s: uses %s, which is a part of %s'
                                            % (L[e.at], L[e.target], L[e.parent]))
        raise RangeLawError('%s: takes the address of %s, a part of %s' % (L[e.at], L[e.target], L[e.parent]))
    return {k: p for k, p in parent.items() if k != p}


def check_source(src, roots=None):
    from hal_model import run
    h = run(src)
    info, obl = check(h, roots)
    return h, info, obl


def info_of(src, ch):
    h, info, _ = check_source(src)
    return info[h.table[ch]]
