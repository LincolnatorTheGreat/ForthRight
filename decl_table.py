"""The declaration table: reference implementation (decl-table.md).

Reads every declaration (NOTE record) in an emission log once and builds
fixed-size records. decl.fs builds the same table, cell for cell, inside
Forthright; crosscheck_decl.py compares the two. Every function here is one
small step, matching one Forthright word or a few.

A rule is (lo, hi, tz): the values from lo counting upward to hi, wrapping
past $ffffffff to 0 when lo > hi, whose low tz bits are zero.
"""
M32 = 0xFFFFFFFF
BLANKS = ' \t\n\r'       # the only separators, as in the HAL translator, decl.fs and law1.hal


def tokens(text):
    """Split on BLANKS only. Python's own split() also treats other control
    bytes (vertical tab, form feed, 0x1c-0x1f, 0x85, 0xa0) as spaces, which the
    Forthright and HAL readers don't: red-team issue #6."""
    out, cur = [], []
    for ch in text:
        if ch in BLANKS:
            if cur: out.append(''.join(cur)); cur = []
        else:
            cur.append(ch)
    if cur: out.append(''.join(cur))
    return out
ANY = (0, M32, 0)
CELL = (0, M32, 2)

# error codes, shared with decl.fs
ERRORS = {
    1: 'cannot read the number',
    2: 'a number is outside 32-bit values',
    3: 'the low bound is above the high bound',
    4: 'not a range, cell, or a RANGE name',
    5: 'rules with no value in common',
    6: 'rules whose overlap is two separate pieces',
    7: 'unknown tag',
    8: 'the tag needs a number after it',
    9: 'a tag given twice',
    10: 'a memory rule needs @address:rule',
    11: 'a memory address that is not a multiple of 4',
    12: 'an empty memory region',
    13: 'a second declaration for one word',
    14: 'write -- apart from other characters',
    15: 'a second --',
    16: 'a range defined twice, differently',
    17: 'a range needs a name and at least one rule',
    18: 'a memory rule among the stack items: put it after the |',
    19: 'write a memory region as @lo..hi, not with +',
    20: 'measure formulas are reserved: write dec with an input, by number or name',
}

# tag keys
REC, DEC, FOREVER, KEEP, PART = 1, 2, 3, 4, 5
MEM_RULE, MEM_START = 6, 7
MAY_END = 8
A_RULE = 9      # A:rule  -- the rule on the A register; its argument is a rule
# tags: keyword -> (key, takes a number)
TAGS = {'rec': (1, True), 'dec': (2, True), 'forever': (3, False), 'a:keep': (4, False),
        'part': (5, False), 'may-end': (8, False)}


class DeclError(Exception):
    def __init__(self, code, tok=''):
        self.code, self.tok, self.at = code, tok, None
        Exception.__init__(self, '%s: %r' % (ERRORS[code], tok))


# ---- numbers ------------------------------------------------------------------
def number(tok):
    """$hex, #decimal or decimal, after an optional sign -> (magnitude, sign),
    sign 0 none, 1 '+', 2 '-'."""
    s, sign = tok, 0
    if s[:1] == '+': s, sign = s[1:], 1
    elif s[:1] == '-': s, sign = s[1:], 2
    base = 16 if s[:1] == '$' else 10
    if s[:1] in ('$', '#'): s = s[1:]
    digits = '0123456789abcdef'[:base]
    if not s or any(c not in digits for c in s): raise DeclError(1, tok)
    v = int(s, base)
    if v > M32: raise DeclError(2, tok)
    return v, sign


def unsigned(tok, code=None):
    """A number with no sign. With `code`, any failure is reported as that code."""
    try: v, sign = number(tok)
    except DeclError as e: raise DeclError(code or e.code, tok)
    if sign: raise DeclError(code or 1, tok)
    return v


# ---- rules ----------------------------------------------------------------------
def bound(tok, signed, whole):
    """One end of a range as an integer (negative for a signed minus)."""
    v, sign = number(tok)
    v = -v if sign == 2 else v
    lo, hi = (-(1 << 31), (1 << 31) - 1) if signed else (0, M32)
    if not lo <= v <= hi: raise DeclError(2, whole)
    return v


def a_range(tok):
    """lo..hi, either end left out. A bound written with + or - makes it signed."""
    a, b = tok.split('..', 1)
    signed = a[:1] in ('+', '-') or b[:1] in ('+', '-')
    lo = bound(a, signed, tok) if a else (-(1 << 31) if signed else 0)
    hi = bound(b, signed, tok) if b else ((1 << 31) - 1 if signed else M32)
    if lo > hi: raise DeclError(3, tok)
    return (lo & M32, hi & M32, 0)


def meet(r, s, mask=M32):
    """Values allowed by both rules. Each is an arc on the circle of 2**32
    values (mask + 1 of them: tests use a small circle); the overlap must be
    one arc. All arithmetic is mod 2**32, as in decl.fs."""
    tz = max(r[2], s[2])
    lr, ls = (r[1] - r[0]) & mask, (s[1] - s[0]) & mask   # each arc's length - 1
    if lr == mask: return (s[0], s[1], tz)
    if ls == mask: return (r[0], r[1], tz)
    o_s, o_r = (s[0] - r[0]) & mask, (r[0] - s[0]) & mask   # each start, measured in the other
    s_in_r, r_in_s = o_s <= lr, o_r <= ls
    if s_in_r and o_s + ls <= lr: return (s[0], s[1], tz)   # s lies inside r
    if r_in_s and o_r + lr <= ls: return (r[0], r[1], tz)   # r lies inside s
    if s_in_r and r_in_s: raise DeclError(6)
    if s_in_r: return (s[0], r[1], tz)                       # from s's start to r's end
    if r_in_s: return (r[0], s[1], tz)
    raise DeclError(5)


def spec(tok, ranges):
    """One rule: cell, a range, or a RANGE name."""
    if tok == 'cell': return CELL
    if '..' in tok: return a_range(tok)
    if tok in ranges: return ranges[tok]
    raise DeclError(4, tok)


def item(tok, ranges):
    """A stack item: name (any value), rule, or name:rule."""
    if tok[:1] == '@': raise DeclError(18, tok)
    if ':' in tok: return spec(tok.split(':', 1)[1], ranges)
    if '..' in tok or tok in ranges: return spec(tok, ranges)
    return ANY


# ---- tags -------------------------------------------------------------------------
def memory(tok, ranges):
    """@A:rule  @A..B:rule  @A:=v  @A..B:=v  ->  a tag (key, a, b, c, d, e).
    A region is an inclusive range of byte addresses, written like a value
    range; it covers every cell it touches, and may not wrap past zero."""
    if ':' not in tok: raise DeclError(10, tok)
    where, sp = tok[1:].split(':', 1)
    if '+' in where: raise DeclError(19, tok)
    a, b = where.split('..', 1) if '..' in where else (where, None)
    if not a or not sp or b == '': raise DeclError(10, tok)
    start = unsigned(a)
    last = unsigned(b) if b is not None else (start + 3) & M32
    if start % 4: raise DeclError(11, tok)
    if last < start: raise DeclError(12, tok)
    end = ((last + 4) & ~3) & M32
    if sp[0] == '=':
        v, sign = number(sp[1:])
        return (MEM_START, start, end, (-v if sign == 2 else v) & M32, 0, 0)
    lo, hi, tz = spec(sp, ranges)
    return (MEM_RULE, start, end, lo, hi, tz)


def item_name(tok, ranges):
    """The name a stack item is written with, or None for a bare rule."""
    if ':' in tok: return tok.split(':', 1)[0]
    if '..' in tok or tok in ranges: return None
    return tok


def tags(toks, ranges, names=()):
    """`names`: the input items' names, deepest first, so `dec n` can name one."""
    out, seen, i = [], set(), 0
    while i < len(toks):
        t = toks[i]; i += 1
        if t[:1] == '@': out.append(memory(t, ranges)); continue
        if t[:2] == 'A:':
            if A_RULE in seen: raise DeclError(9, t)
            seen.add(A_RULE)
            out.append((A_RULE,) + spec(t[2:], ranges) + (0, 0)); continue
        if t not in TAGS: raise DeclError(7, t)
        key, takes = TAGS[t]
        if key in seen: raise DeclError(9, t)
        seen.add(key)
        if takes:
            if i >= len(toks): raise DeclError(8, t)
            t2 = toks[i]; i += 1
            if key == DEC and t2[:1] == '[': raise DeclError(20, t2)
            hits = [k for k, n in enumerate(names) if n == t2] if key == DEC else []
            v = len(names) - hits[-1] if hits else unsigned(t2, 8)   # the top-most input of that name
            out.append((key, v, 0, 0, 0, 0))
        else:
            out.append((key, 0, 0, 0, 0, 0))
    return out


# ---- a whole declaration ------------------------------------------------------------
def declaration(text, ranges):
    """-> (n_in, n_out, items, tags); n_in is None when there is no --, and
    then the whole declaration is tags."""
    toks = tokens(text)
    for t in toks:
        if '--' in t and t != '--': raise DeclError(14, t)
    bar = toks.index('|') if '|' in toks else len(toks)
    left, right = toks[:bar], toks[bar + 1:]
    if left.count('--') > 1: raise DeclError(15)
    if '--' not in left:
        return None, 0, [], tags(left + right, ranges)
    k = left.index('--')
    ins = [item(t, ranges) for t in left[:k]]
    outs = [item(t, ranges) for t in left[k + 1:]]
    names = [item_name(t, ranges) for t in left[:k]]
    return len(ins), len(outs), ins + outs, tags(right, ranges, names)


def range_decl(text, ranges):
    """range NAME rules...  -> (name, rule)."""
    toks = tokens(text)
    if len(toks) < 3: raise DeclError(17)
    name, rule = toks[1], ANY
    for t in toks[2:]: rule = meet(rule, spec(t, ranges))
    if name in ranges and ranges[name] != rule: raise DeclError(16, name)
    return name, rule


def is_range(text):
    t = tokens(text)
    return bool(t) and t[0] == 'range'


# ---- the log ----------------------------------------------------------------------------
LOG_DEF, LOG_NOTE, LOG_LIT, LOG_END = 1, 2, 4, 8


def notes(cells):
    """Every NOTE in the log -> (cell index, owner def number or None, byte offset, text)."""
    i, cur = 0, None
    while i < len(cells):
        c = cells[i]; kind, pay = c >> 28, c & 0x0FFFFFFF
        if kind == LOG_DEF: cur = pay & 0xFFFFF
        elif kind == LOG_END: cur = None
        elif kind == LOG_LIT: i += 1
        elif kind == LOG_NOTE:
            b = b''.join(x.to_bytes(4, 'little') for x in cells[i + 1:i + 1 + (pay + 3) // 4])
            yield i, cur, 4 * (i + 1), b[:pay].decode('latin-1')
            i += (pay + 3) // 4
        i += 1


def ndefs(cells):
    n, i = 0, 0
    while i < len(cells):
        c = cells[i]; kind, pay = c >> 28, c & 0x0FFFFFFF
        if kind == LOG_DEF: n = max(n, (pay & 0xFFFFF) + 1)
        elif kind == LOG_LIT: i += 1
        elif kind == LOG_NOTE: i += (pay + 3) // 4
        i += 1
    return n


class Table:
    """words: {def number: record}; pw: [record]; ranges: [(name, rule, byte offset, length)].
    A record is (n_in, n_out, items, tags)."""

    def __init__(self, cells):
        self.n = ndefs(cells)
        self.ranges, rmap = [], {}
        for at, owner, off, text in notes(cells):              # pass 1: RANGE names
            if owner is None and is_range(text):
                try: name, rule = range_decl(text, rmap)
                except DeclError as e: e.at = at; raise
                if name not in rmap:
                    # where the name sits in the log: after the blanks, range, the blanks
                    k = len(text) - len(text.lstrip(BLANKS)) + len('range')
                    k += len(text[k:]) - len(text[k:].lstrip(BLANKS))
                    self.ranges.append((name, rule, off + k, len(name)))
                rmap[name] = rule
        self.rmap = rmap
        self.words, self.pw = {}, []
        for at, owner, off, text in notes(cells):              # pass 2: everything else
            if owner is None and is_range(text): continue
            try:
                if owner in self.words: raise DeclError(13)
                r = declaration(text, rmap)
            except DeclError as e: e.at = at; raise
            if owner is None: self.pw.append(r)
            else: self.words[owner] = r
        self._order = [(at, owner) for at, owner, _, text in notes(cells)
                       if not (owner is None and is_range(text))]

    def image(self, log, index, recs, pw, rng):
        """The cells decl.fs writes: {address: value}. `log` is where the log
        copy starts (range names point into it)."""
        m = {}
        for i in range(self.n): m[index + 4 * i] = 0
        a, k = recs, 0
        addrs = []
        for at, owner in self._order:                          # records in log order
            r = self.words[owner] if owner is not None else self.pw[k]
            if owner is None: k += 1
            n_in, n_out, items, tg = r
            cells = [M32 if n_in is None else n_in, n_out, len(tg)]
            for it in items: cells += list(it)
            for t in tg: cells += list(t)
            for j, v in enumerate(cells): m[a + 4 * j] = v
            if owner is None: addrs.append(a)
            else: m[index + 4 * owner] = a
            a += 4 * len(cells)
        m[pw] = len(addrs)
        for j, x in enumerate(addrs): m[pw + 4 + 4 * j] = x
        m[rng] = len(self.ranges)
        for j, (name, rule, off, ln) in enumerate(self.ranges):
            for q, v in enumerate((log + off, ln) + rule): m[rng + 4 + 20 * j + 4 * q] = v
        return m


# ---- for the Python checkers: the same table, for a program view -------------------
class Decls:
    """Every declaration of a program view (words in order, and .decls, the
    program-wide ones), parsed the same way as Table. words: {key: record or
    None}; pw: [(where, record)]; rmap: RANGE names. An error is a DeclError
    whose .where names the word or the declaration."""

    def __init__(self, prog):
        from program import label
        texts = list(getattr(prog, 'decls', ()))
        self.rmap = {}
        for i, text in enumerate(texts):                   # RANGE names first
            if is_range(text):
                try: name, rule = range_decl(text, self.rmap)
                except DeclError as e: e.where = 'declaration %d' % (i + 1); raise
                self.rmap[name] = rule
        self.words, self.order = {}, []
        for w in prog:
            r = None
            if w.get('comment') is not None:
                try: r = declaration(w['comment'], self.rmap)
                except DeclError as e: e.where = label(w); raise
            self.words[w['key']] = r
            self.order.append((label(w), r))
        self.pw = []
        for i, text in enumerate(texts):
            if is_range(text): continue
            try: self.pw.append(('declaration %d' % (i + 1), declaration(text, self.rmap)))
            except DeclError as e: e.where = 'declaration %d' % (i + 1); raise

    def effect(self, key):
        """(n_in, n_out), or None when the word declares no stack effect."""
        r = self.words.get(key)
        return None if r is None or r[0] is None else (r[0], r[1])

    def tags(self, key):
        """{tag key: first argument} for the word's tags other than memory rules."""
        r = self.words.get(key)
        return {} if r is None else {t[0]: t[1] for t in r[3] if t[0] not in (MEM_RULE, MEM_START, A_RULE)}

    def a_rule(self, key):
        """The rule on A, (lo, hi, tz), from the tag A:rule, or None."""
        r = self.words.get(key)
        for t in (r[3] if r else ()):
            if t[0] == A_RULE: return t[1:4]
        return None

    def records(self):
        """Every record with where it was declared: words first, then program-wide."""
        return [(w, r) for w, r in self.order if r is not None] + self.pw


def decls_for(prog, error):
    """Decls(prog), with a declaration error raised as the given law's error."""
    if isinstance(prog, Decls): return prog
    try: return Decls(prog)
    except DeclError as e: raise error('%s: %s' % (e.where, e))


def log_cells(h):
    from hal_model import LOG_LO, SYSVARS
    end = h.ld32(SYSVARS + 8)
    return [h.ld32(a) for a in range(LOG_LO, end, 4)]


def table(h):
    return Table(log_cells(h))
