"""The declaration table: reference implementation (decl-table.md).

Reads every declaration (NOTE record) in an emission log once and builds
fixed-size records. decl.fs builds the same table, cell for cell, inside
Forthright; crosscheck_decl.py compares the two. Every function here is one
small step, matching one Forthright word or a few.

A rule is (lo, hi, tz): the values from lo counting upward to hi, wrapping
past $ffffffff to 0 when lo > hi, whose low tz bits are zero. A stack item is
a rule and its tag, (lo, hi, tz, tag): 0 none, or one of TAG_NAMES (study
§23, stage D): the tag gives the value's reading, signed for s32.
"""
M32 = 0xFFFFFFFF
BLANKS = ' \t\n\r'       # the only separators, as in the HAL translator and decl.fs


def tokens_at(text):
    """Split on BLANKS only -> [(token, its first byte's offset)]. Python's own
    split() also treats other control bytes (vertical tab, form feed,
    0x1c-0x1f, 0x85, 0xa0) as spaces, which the Forthright and HAL readers
    don't: red-team issue #6."""
    out, start = [], None
    for k, ch in enumerate(text):
        if ch in BLANKS:
            if start is not None: out.append((text[start:k], start)); start = None
        elif start is None:
            start = k
    if start is not None: out.append((text[start:], start))
    return out


def tokens(text):
    return [t for t, _ in tokens_at(text)]
ANY = (0, M32, 0)
CELL = (0, M32, 2)
# built-in tags (stage D, 2026-12-23): number -> name, and each one's own rule
TAG_NAMES = {'u32': 1, 's32': 2, 'addr': 3, 'flag': 4, 'char': 5}
# addr: an address inside memory, 0 up to the memory top. The build's top; for
# now the model's 1 MB, and a port will give its own.
MEM_TOP = 0xFFFFF
TAG_RULES = {1: ANY, 2: ANY, 3: (0, MEM_TOP, 0), 4: (0, 1, 0), 5: (0, 255, 0)}
S32 = 2                         # the one signed reading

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
    20: '(retired: dec [ ] was reserved until formulas were added)',
    21: 'a formula needs ] to end it',
    22: 'in a formula: not an input name, a number or an operation',
    23: 'a formula must leave exactly one value',
    24: 'a formula where none may go',
    25: '(retired: the term store; formulas are read into the run\'s nodes)',
    26: 'not a tag: the middle of name:tag:rule',
    27: 'an input named like a formula word: an operation or A',
    28: 'no room in the run for the formula',
    29: 'a range named like a region kind, index or in: var buffer arena ring memory index in',
    30: 'in R/S: S must be a positive multiple of 4',
}

# tag keys
REC, DEC, FOREVER, KEEP, PART = 1, 2, 3, 4, 5
MEM_RULE, MEM_START = 6, 7
REGION, IMPORT, REEXPORT, PURE, WRITES, INDEX = 16, 17, 18, 19, 20, 21
# region kinds (Memory safety M1, 2026-12-24): @first..last:kind
KINDS = {'var': 1, 'buffer': 2, 'arena': 3, 'ring': 4, 'memory': 5}
WHERE, DECF = 10, 11            # where [ ... ], and dec [ ... ]: a formula's start, end, and text start
FORMULA = 0xFFFFFFFF            # in an item's tz cell: the item is a formula: start end -1 text-start
INREG = 0xFFFFFFFE              # in a tz cell: in R/S, the rule unresolved: a S -2 (Memory safety M5);
                                # mem_check.resolve_ins makes it start, end-S, 2 once the regions are known
MAY_END = 8
A_RULE = 9      # A:rule  -- the rule on the A register; its argument is a rule
# tags: keyword -> (key, takes a number)
TAGS = {'where': (10, True), 'rec': (1, True), 'dec': (2, True), 'forever': (3, False), 'a:keep': (4, False),
        'part': (5, False), 'may-end': (8, False),
        # what the log records about modules (2026-12-23); program-wide, no effect on the laws yet
        # keys 12-15: 11 is dec [ ... ]'s, DECF (fixed 2026-12-23)
        'module': (12, False), 'end-module': (13, False), 'export': (14, False), 'unload': (15, False),
        # a module's imports, by the number of its module mark, from 1 (Memory safety M1)
        'import': (17, True), 'reexport': (18, True),
        # Memory safety M3: pure, an empty footprint; writes $n, the regions of definition n (repeatable)
        'pure': (19, False), 'writes': (20, True)}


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


def a_range(tok, signed=False):
    """lo..hi, either end left out. A bound written with + or - makes it
    signed, as does the tag s32 (`signed`)."""
    a, b = tok.split('..', 1)
    signed = signed or a[:1] in ('+', '-') or b[:1] in ('+', '-')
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


def spec(tok, ranges, signed=False):
    """One rule: cell, a range, or a RANGE name."""
    if tok == 'cell': return CELL
    if '..' in tok: return a_range(tok, signed)
    if tok in ranges: return ranges[tok]
    raise DeclError(4, tok)


def tagged(tag, rest, ranges):
    """A tag, and the rule written after it if any: the tag's own rule met
    with it. Under s32 a range is read as signed."""
    r = TAG_RULES[tag]
    return (meet(r, spec(rest, ranges, tag == S32)) if rest is not None else r) + (tag,)


def item(tok, ranges):
    """A stack item -> (lo, hi, tz, tag): name (any value), rule, tag,
    name:rule, name:tag, name:tag:rule or tag:rule."""
    if tok[:1] == '@': raise DeclError(18, tok)
    parts = tok.split(':', 2)
    if parts[0] in TAG_NAMES:                            # tag  or  tag:rule
        return tagged(TAG_NAMES[parts[0]], ':'.join(parts[1:]) if len(parts) > 1 else None, ranges)
    if len(parts) == 1:
        return (spec(tok, ranges) if '..' in tok or tok in ranges else ANY) + (0,)
    if parts[1] in TAG_NAMES:                            # name:tag  or  name:tag:rule
        return tagged(TAG_NAMES[parts[1]], parts[2] if len(parts) == 3 else None, ranges)
    if len(parts) == 3: raise DeclError(26, tok)
    return spec(parts[1], ranges) + (0,)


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
    if sp in KINDS: return (REGION, start, end, KINDS[sp], 0, 0)
    if sp == 'index': return (INDEX, start, end, None, 0, 0)     # R follows (tags)
    if sp == 'in': return (MEM_RULE, start, end, None, 0, INREG)  # R/S follows (tags)
    lo, hi, tz = spec(sp, ranges)
    return (MEM_RULE, start, end, lo, hi, tz)


def in_arg(tok, at):
    """R/S after `in` (M5): (R, S); S is 4 when not given."""
    if tok is None or isinstance(tok, Formula): raise DeclError(8, at)
    r, sl, sz = tok.partition('/')
    a, n = unsigned(r, 8), unsigned(sz, 8) if sl else 4
    if n == 0 or n % 4: raise DeclError(30, tok)
    return a, n


def in_item(tok):
    """Is tok `name:in`, a stack item whose rule, in R/S, is the next token."""
    return tok[-3:] == ':in' and ':' not in tok[:-3]


def item_name(tok, ranges):
    """The name a stack item is written with, or None for a bare rule or tag."""
    if tok.split(':', 1)[0] in TAG_NAMES: return None
    if ':' in tok: return tok.split(':', 1)[0]
    if '..' in tok or tok in ranges: return None
    return tok


# ---- formulas (stage F5, 2026-12-24) ---------------------------------------------
# A formula, [ ... ], is only marked while the table is built: its start (the
# first byte after the [ token), its end (the ] token's first byte), and the
# start of the declaration's text, where the input names are; offsets into
# the text, made addresses by Table.image. formulas() then reads each one, as
# formula.fs does into the run's nodes. Using one still needs Law 8.
FOPS = {'+': (8, 2), '-': (9, 2), '*': (10, 2), 'and': (14, 2), 'or': (15, 2), 'xor': (16, 2),
        'invert': (17, 1), 'lshift': (18, 2), 'rshift': (19, 2), 'arshift': (20, 2), '=': (21, 2),
        'u<': (22, 2), '<': (23, 2), 'select': (24, 3)}
FDEPTH = 32               # values a formula may hold at once


class Formula:
    """[ ... ] in a declaration, grouped as one token: what came before the
    [ (e.g. 'f:'), the tokens inside, and where they are in the text."""
    def __init__(self, head, toks, start, end): self.head, self.toks, self.start, self.end = head, toks, start, end


def group(toks):
    """[(token, offset)] -> tokens, with every [ ... ] made one Formula. A
    formula opens with a token ending in [ and closes with the token ] (no
    nesting)."""
    out, i = [], 0
    while i < len(toks):
        t, at = toks[i]
        if t.endswith('['):
            j = i + 1
            while j < len(toks) and toks[j][0] != ']': j += 1
            if j == len(toks): raise DeclError(21, t)
            out.append(Formula(t[:-1], [x for x, _ in toks[i + 1:j]], at + len(t), toks[j][1])); i = j + 1
        else:
            out.append(t); i += 1
    return out


def input_names(text, ranges):
    """The input names of a declaration, deepest first: the tokens before the
    first --, unless a | or a formula comes first; then there are none."""
    names = []
    for t in tokens(text):
        if t == '--': return [item_name(x, ranges) for x in names]
        if t == '|' or t.endswith('['): return []
        names.append(t)
    return []


def read_formula(toks, names):
    """RPN over the inputs' names, A, numbers and FOPS: exactly one value
    must be left."""
    for n in names:
        if n is not None and (n in FOPS or n == 'A'): raise DeclError(27, n)
    depth = 0
    for t in toks:
        if t in names or t == 'A': k, o = 0, 1
        elif t in FOPS: k, o = FOPS[t][1], 1
        else:
            try: number(t)
            except DeclError as e: raise DeclError(2 if e.code == 2 else 22, t)
            k, o = 0, 1
        if depth < k: raise DeclError(23, t)
        depth -= k
        if depth >= FDEPTH: raise DeclError(23, t)
        depth += o
    if depth != 1: raise DeclError(23)


def formulas(text, record, ranges):
    """Read every formula of one declaration: output items, then tags."""
    names = input_names(text, ranges)
    spans = [(it[0], it[1]) for it in record[2] if it[2] == FORMULA]
    spans += [(t[1], t[2]) for t in record[3] if t[0] in (DECF, WHERE)]
    for a, b in spans: read_formula(tokens(text[a:b]), names)


def tags(toks, ranges, names=()):
    """`names`: the input items' names, deepest first, so `dec n` can name one."""
    out, seen, i = [], set(), 0
    while i < len(toks):
        t = toks[i]; i += 1
        if isinstance(t, Formula): raise DeclError(24, t.head + '[')
        if t[:1] == '@':
            m = memory(t, ranges)
            if m[0] == INDEX:                     # @first..last:index R (Memory safety M4)
                if i >= len(toks): raise DeclError(8, t)
                t2 = toks[i]; i += 1
                if isinstance(t2, Formula): raise DeclError(24, t)
                m = (INDEX, m[1], m[2], unsigned(t2, 8), 0, 0)
            elif m[0] == MEM_RULE and m[5] == INREG:   # @first..last:in R/S (M5)
                if i < len(toks) and isinstance(toks[i], Formula): raise DeclError(24, t)
                a, n = in_arg(toks[i] if i < len(toks) else None, t); i += 1
                m = (MEM_RULE, m[1], m[2], a, n, INREG)
            out.append(m); continue
        if t[:2] == 'A:':
            if A_RULE in seen: raise DeclError(9, t)
            seen.add(A_RULE)
            out.append((A_RULE,) + spec(t[2:], ranges) + (0, 0)); continue
        if t not in TAGS: raise DeclError(7, t)
        key, takes = TAGS[t]
        if key in seen and key != WRITES: raise DeclError(9, t)
        seen.add(key)
        if takes:
            if i >= len(toks): raise DeclError(24 if key == WHERE else 8, t)
            t2 = toks[i]; i += 1
            if isinstance(t2, Formula):
                if key not in (DEC, WHERE): raise DeclError(24, t)
                out.append((DECF if key == DEC else WHERE, t2.start, t2.end, 0, 0, 0)); continue
            if key == WHERE: raise DeclError(24, t2)
            hits = [k for k, n in enumerate(names) if n == t2] if key == DEC else []
            v = len(names) - hits[-1] if hits else unsigned(t2, 8)   # the top-most input of that name
            out.append((key, v, 0, 0, 0, 0))
        else:
            out.append((key, 0, 0, 0, 0, 0))
    return out


# ---- a whole declaration ------------------------------------------------------------
def declaration(text, ranges):
    """-> (n_in, n_out, items, tags); n_in is None when there is no --, and
    then the whole declaration is tags. A formula is marked by its offsets."""
    at = tokens_at(text)
    for t, _ in at:
        if '--' in t and t != '--': raise DeclError(14, t)
    toks = group(at)
    bar = next((j for j, t in enumerate(toks) if t == '|'), len(toks))
    left, right = toks[:bar], toks[bar + 1:]
    if sum(1 for t in left if t == '--') > 1: raise DeclError(15)
    if '--' not in left:
        return None, 0, [], tags(left + right, ranges, ())
    k = left.index('--')
    ins, outs, names, j = [], [], [], 0
    while j < len(left):                       # name:in R/S takes the next token as its rule (M5)
        t = left[j]; j += 1
        if t == '--': continue
        side = ins if j <= k else outs
        if isinstance(t, Formula):
            if side is ins: raise DeclError(24, t.head + '[')
            outs.append((t.start, t.end, FORMULA, 0)); continue
        if in_item(t):
            a, n = in_arg(left[j] if j < len(left) else None, t); j += 1
            side.append((a, n, INREG, 0))
        else: side.append(item(t, ranges))
        if side is ins: names.append(item_name(t, ranges))
    return len(ins), len(outs), ins + outs, tags(right, ranges, names)


def range_decl(text, ranges):
    """range NAME rules...  -> (name, rule)."""
    toks = tokens(text)
    if len(toks) < 3: raise DeclError(17)
    name, rule = toks[1], ANY
    if name in KINDS or name in ('index', 'in'): raise DeclError(29, name)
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
        self._order = [(at, owner, off, text) for at, owner, off, text in notes(cells)
                       if not (owner is None and is_range(text))]

    def formulas(self):
        """Read every formula, in log order (formula.fs's fo-all): a
        DeclError, with .at its declaration's log cell, for the first bad one."""
        k = 0
        for at, owner, off, text in self._order:
            r = self.words[owner] if owner is not None else self.pw[k]
            if owner is None: k += 1
            try: formulas(text, r, self.rmap)
            except DeclError as e: e.at = at; raise

    def image(self, log, index, recs, pw, rng):
        """The cells decl.fs writes: {address: value}. `log` is where the log
        copy starts: range names and formulas point into it."""
        m = {}
        for i in range(self.n): m[index + 4 * i] = 0
        a, k = recs, 0
        addrs = []
        for at, owner, off, _ in self._order:                  # records in log order
            r = self.words[owner] if owner is not None else self.pw[k]
            if owner is None: k += 1
            n_in, n_out, items, tg = r
            base = log + off                                   # the declaration's text
            cells = [M32 if n_in is None else n_in, n_out, len(tg)]
            for it in items: cells += [base + it[0], base + it[1], FORMULA, base] if it[2] == FORMULA else list(it)
            for t in tg: cells += [t[0], base + t[1], base + t[2], base, 0, 0] if t[0] in (DECF, WHERE) else list(t)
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
        # then every formula is read (Table.formulas, fo-all)
        for w in prog:
            r = self.words[w['key']]
            if r is None: continue
            try: formulas(w['comment'], r, self.rmap)
            except DeclError as e: e.where = label(w); raise
        pws = iter(self.pw)
        for i, text in enumerate(texts):
            if is_range(text): continue
            where, r = next(pws)
            try: formulas(text, r, self.rmap)
            except DeclError as e: e.where = where; raise

    def effect(self, key):
        """(n_in, n_out), or None when the word declares no stack effect."""
        r = self.words.get(key)
        return None if r is None or r[0] is None else (r[0], r[1])

    def tags(self, key):
        """{tag key: first argument} for the word's tags other than memory rules."""
        r = self.words.get(key)
        return {} if r is None else {t[0]: t[1] for t in r[3] if t[0] not in (MEM_RULE, MEM_START, A_RULE)}

    def writes(self, key):
        """The definitions a word's `writes` tags name, in order, or None if it has none."""
        r = self.words.get(key)
        w = [t[1] for t in (r[3] if r else ()) if t[0] == WRITES]
        return w or None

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
