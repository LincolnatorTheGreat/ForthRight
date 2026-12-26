"""Memory safety (Law 5), the Python oracle for mem.fs. See
memory-safety-design.md.

M1 (2026-12-24): gather, from the emission log, the regions, their owners
and each module's imports; a full table or module marks that don't nest are
codes 33-37, as mem.fs. An unload mark releases the newest loaded module's
regions and those of the modules inside it: their kind becomes 0 (M2), 43
when there is none to unload.

M2 (2026-12-25): `place` -- each access must lie inside one region the
word's module may use (38-41); `rules` -- each memory rule inside one
region (42). range_check calls them from its Value ranges pass.

M3 (2026-12-25): footprints -- the regions a word reads and writes, by
their place in the table, and whether it does anything else a pure word
may not (IMPURE operations). `held` gives the regions an access adds;
`fp_check` checks a word's footprint against its `writes` and `pure` tags
(46, 44, 45).

Modules are numbered by their module marks in the log, from 1; 0 is
everything outside every module. A region, @first..last:kind, is owned by
the innermost module open where the log has it, belongs to the definition
just before it, and is exported when that definition is.
"""
from decl_table import Table, is_range, LOG_DEF, LOG_NOTE, LOG_LIT, LOG_END, REGION, IMPORT, REEXPORT

MODULE, END_MODULE, EXPORT, UNLOAD, MEM_RULE = 12, 13, 14, 15, 6
M32 = 0xFFFFFFFF
CAPS = dict(defs=1024, regions=256, imports=128, modules=255)
ERRORS = {33: 'more regions than the table holds', 34: 'more modules than the table holds',
          35: 'more imports than the table holds', 36: 'more definitions than the table holds',
          37: 'end-module with no module open, or more than 32 open',
          38: 'touches no region', 39: 'is not inside one region',
          40: 'stores into a region another module owns', 41: 'reads a region its module may not read',
          42: 'a memory rule not inside one region', 43: 'unload with no module to unload',
          44: "writes a region its declaration's writes doesn't name",
          45: 'is tagged pure, but touches memory or does I/O',
          46: 'writes names an address in no region',
          51: 'in R/S names an address in no region, or one smaller than S'}
# operations a pure word may not use: their rows' effect bits 16 input, 32
# output, 64 translator, 128 X, 256 Sx (decided 2026-12-25)
IMPURE = {'key', 'emitc', 'exec', 'comma', 'sysvars', 'defn', 'complit', 'compref', 'compchar', 'note',
          'xchg', 'rewind'}


class MemError(Exception):
    def __init__(self, code, at):
        self.code, self.at = code, at
        Exception.__init__(self, '%s (log cell %d)' % (ERRORS[code], at))


class Layout:
    """mod: {def number: module}; regions: [[start, end, kind, owner, def, exported]];
    imports: [(module, imported, reexport)]; up: {module: the module it is inside}."""
    def __init__(self):
        self.mod, self.regions, self.imports, self.up = {}, [], [], {0: 0}

    @property
    def nmods(self): return len(self.up) - 1


def gather(cells, table=None, caps=CAPS):
    """-> Layout; raises MemError for the first error in log order."""
    t = table or Table(cells)
    L, opens, cur, last, k, i = Layout(), [], None, -1, 0, 0
    ends, gone = [], set()                  # modules ended, in order; those unloaded
    top = lambda: opens[-1] if opens else 0
    while i < len(cells):
        c = cells[i]; kind, pay = c >> 28, c & 0x0FFFFFFF
        if kind == LOG_DEF:
            cur = last = pay & 0xFFFFF
            if last >= caps['defs']: raise MemError(36, i)
            L.mod[last] = top()
        elif kind == LOG_END: cur = None
        elif kind == LOG_LIT: i += 1
        elif kind == LOG_NOTE:
            b = b''.join(x.to_bytes(4, 'little') for x in cells[i + 1:i + 1 + (pay + 3) // 4])
            text = b[:pay].decode('latin-1')
            if cur is None and not is_range(text) and k < len(t.pw):
                for tag in t.pw[k][3]:
                    key = tag[0]
                    if key == MODULE:
                        if len(opens) >= 32: raise MemError(37, i)
                        if L.nmods >= caps['modules']: raise MemError(34, i)
                        m = L.nmods + 1; L.up[m] = top(); opens.append(m)
                    elif key == END_MODULE:
                        if not opens: raise MemError(37, i)
                        ends.append(opens.pop())
                    elif key == UNLOAD:
                        u = next((m for m in reversed(ends) if L.up[m] == top() and m not in gone), None)
                        if u is None: raise MemError(43, i)
                        gone.add(u)
                        for r in L.regions:
                            if inside(L, r[3], u): r[2] = 0
                    elif key == EXPORT:
                        for r in reversed(L.regions):
                            if r[4] != last: break
                            r[5] = 1
                    elif key == REGION:
                        if len(L.regions) >= caps['regions']: raise MemError(33, i)
                        L.regions.append([tag[1], tag[2], tag[3], top(), last, 0])
                    elif key in (IMPORT, REEXPORT):
                        if len(L.imports) >= caps['imports']: raise MemError(35, i)
                        L.imports.append((top(), tag[1], int(key == REEXPORT)))
                k += 1
            i += (pay + 3) // 4
        i += 1
    return L


def inside(L, m, u):
    """Whether module m is u or a module inside it."""
    for _ in range(33):
        if m == u: return True
        if m == 0: return False
        m = L.up[m]
    return False


def perms(L, m):
    """What module m may read: (every region of these modules -- m and the
    modules around it, out to 0 --, the exported regions of these: what any
    of those imports, and what an imported module reexports, in turn).
    Import numbers above 255 name no module."""
    anc, a = set(), m
    for _ in range(33):
        anc.add(a)
        if a == 0: break
        a = L.up[a]
    exp = set()
    for _ in range(len(L.imports) + 1):
        more = False
        for a, b, re in L.imports:
            if b > 255 or b in exp: continue
            if a in anc or (re and a in exp): exp.add(b); more = True
        if not more: break
    return anc, exp


def place(L, m, lo, hi, size, write, pm=None):
    """An access of size bytes at an address in lo..hi, by a word of module m:
    None, or the Memory safety code that refuses it."""
    last = hi + size - 1
    if last > M32: return 38
    live = [r for r in L.regions if r[2]]
    held = [r for r in live if r[0] <= lo and last <= (r[1] - 1) & M32]
    if not held:
        return 39 if any(not (last < r[0] or lo > (r[1] - 1) & M32) for r in live) else 38
    i = inner(L, lo, last)
    if i is None: return 39                    # held by regions that overlap without nesting
    r = L.regions[i]                           # the innermost decides (M5, 2026-12-25)
    anc, exp = pm or perms(L, m)
    if write and r[3] != m: return 40
    if not write and r[3] not in anc and not (r[5] and r[3] in exp): return 41
    return None


def inner(L, lo, last, d=None):
    """The innermost live region holding lo..last, by its place in the table:
    the smallest (the first of equal ones), if every other region holding it
    holds it too; None if there is none, or regions overlap without nesting."""
    ok = (lambda r: r[2]) if d is None else (lambda r: r[4] <= d)     # d: definitions up to d, live or not
    held = [i for i, r in enumerate(L.regions) if ok(r) and r[0] <= lo and last <= (r[1] - 1) & M32]
    if not held: return None
    span = lambda i: ((L.regions[i][1] - 1) & M32) - L.regions[i][0]
    s = min(held, key=span)
    st, sl = L.regions[s][0], (L.regions[s][1] - 1) & M32
    if any(L.regions[i][0] > st or (L.regions[i][1] - 1) & M32 < sl for i in held): return None
    return s


def resolve_ins(L, t, recs=None):
    """Memory safety M5: each in R/S rule, a S INREG, becomes start, end-S, 2:
    the innermost region holding R's cell among those of definitions up to the
    rule's own (all of them, program-wide), live or not. In place, in the
    table; 51 for the first that can't be, in definition order, then
    program-wide; None when all are. recs: [(record, definition number)]
    in that order, for another kind of table (range_check's Decls)."""
    from decl_table import INREG
    def fix(a, n, d):
        i = inner(L, a, (a + 3) & M32, d)
        if i is None: return None
        st, last = L.regions[i][0], (L.regions[i][1] - 1) & M32
        if last - st < n - 1: return None
        return st, (last + 1 - n) & M32, 2
    for rec, d in in_recs(t) if recs is None else recs:
        items, tags = rec[2], rec[3]
        for j, it in enumerate(items):
            if it[2] == INREG:
                f = fix(it[0], it[1], d)
                if f is None: return 51
                items[j] = f + (it[3],)
        for j, tg in enumerate(tags):
            if tg[0] == MEM_RULE and tg[5] == INREG:
                f = fix(tg[3], tg[4], d)
                if f is None: return 51
                tags[j] = tg[:3] + f
    return None


def in_recs(t):
    """A Table's records with their definition numbers, in order; program-wide last, counting every region."""
    return [(t.words[k], k) for k in sorted(t.words)] + [(r, 1 << 40) for r in t.pw]


def rules(L, t):
    """Each memory rule, in any record or program-wide, inside one live region: 42."""
    for rec in list(t.words.values()) + t.pw:
        for tag in rec[3]:
            if tag[0] not in (MEM_RULE, 21): continue          # memory rules and index rules
            st, last = tag[1], (tag[2] - 1) & M32
            if not any(r[2] and r[0] <= st and last <= (r[1] - 1) & M32 for r in L.regions): return 42
    return None


def held(L, lo, last):
    """The region an access adds to a footprint: the innermost holding lo..last (M5)."""
    i = inner(L, lo, last)
    return [] if i is None else [i]


def touching(L, lo, hi):
    """The live regions holding any byte lo..hi."""
    return [i for i, r in enumerate(L.regions) if r[2] and r[0] <= hi and lo <= (r[1] - 1) & M32]


def fp_check(L, writes, pure, fp):
    """A word's footprint (reads, writes, impure) against its tags: writes,
    the addresses its `writes` tags give (None for no tag), and pure.
    -> None, or 46, 44 or 45, in that order."""
    if writes is not None:
        allowed = set()
        for a in writes:
            h = held(L, a, a)
            if not h: return 46
            allowed.update(h)
        if not set(fp[1]) <= allowed: return 44
    if pure and (fp[0] or fp[1] or fp[2]): return 45
    return None


def index_count(L, a):
    """M4: the cells of the first live region holding address a, for an
    index rule; 0 when none holds it."""
    i = inner(L, a, a)
    if i is None: return 0
    r = L.regions[i]
    return ((r[1] or 1 << 32) - r[0]) // 4
