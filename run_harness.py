"""The one-run checker as a whole: every law on one log, in the model or
natively, judged against the Python oracles.

The system is ForthRight with decl.fs, parts.fs, ivals.fs, nodes.fs, the
law modules effects.fs, depth.fs and term.fs, run.fs and formula.fs. A
driver word, one-run ( n -- stage word code ), reads the log copy at LOG
(n cells) and the image window at IMAGE (program addresses IMG_AT up, IMG_N
bytes), and stops at the first refusal in log order (decided 2026-12-24):
  1  the declaration table, then every formula read (decl-table, fo-all)
  2  the program-wide checks: memory rules, starting values against the
     image (rn-regions, rn-prog), then the groups of parts (part-table)
  3..7 each definition in turn, one run for every law (rn-all): 3 Stack
     effects, 4 Max stack depth, 5 Termination, 6 a rec N bound, 7 Value
     ranges; within one word, in that order
word is the definition refused, code its error; 0 0 0 if all pass. The
tables are left in place: effects at EFF, peaks at PEAK, termination at
TTAB, summaries at SUMS in SARENA.

    model(h)            -> Result, run in the model
    native_case(h)      -> rv_batch.Case;  native_result(raw, h) -> Result
    judge(src, h, res)  -> a tally key; asserts agreement with stack_check,
                           depth_check, term_check and range_check, run
                           word by word in the same order
"""
import copy, os, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from forth_harness import HALFORTH, PRIMS
from hal_model import LOG_LO, SYSVARS

B, D, G, I, N, E, P, T, R, F, M = (open(_HERE + '/' + f).read() for f in
                                ('forthright.fs', 'decl.fs', 'parts.fs', 'ivals.fs', 'nodes.fs', 'effects.fs',
                                 'depth.fs', 'term.fs', 'run.fs', 'formula.fs', 'mem.fs'))
SOURCES = [HALFORTH + PRIMS, B, D, G, I, N, E, P, T, M, R, F]
# the copy area; from $70000, HALforth's and ForthRight's own variables
LOG, TAB, INDEX, RECS, ARENA, HASH = 0x34000, 0x3c000, 0x3e000, 0x40000, 0x44000, 0x50000
PW, RNG, PEAK, TTAB, EFF, SUMS = 0x52000, 0x53000, 0x54000, 0x56000, 0x58000, 0x5c000
SARENA, IMAGE, PARENT = 0x60000, 0x68000, 0x6e000
# Memory safety's tables (mem.fs): module per definition, regions, imports, enclosing module
MSMOD, MSREG, MSIMP, MSUP = 0x64000, 0x65000, 0x66800, 0x67000
IMG_AT, IMG_N = 0, 0x4000                 # the image window: program addresses 0..$3fff
SCELLS = 0x800                     # summary cells read back from a native run
DRIVER = '''
IMPORT run IMPORT nodes IMPORT logs IMPORT effects IMPORT depth IMPORT term IMPORT formula IMPORT mem
0 VARIABLE or-n
: or-setup ([ n -- ]) or-n !  $%(LOG)x or-n @ $%(TAB)x lg-index drop
   $%(ARENA)x nd-arena !  $c000 nd-size !  $%(HASH)x nd-hash !  11 nd-hmax !
   $%(EFF)x se-eff !  $%(SUMS)x rn-sums !  $%(SARENA)x rn-sarena !  $4000 rn-ssize !  $%(PEAK)x dp-peak !
   $%(PARENT)x pt-parent !  $%(TTAB)x te-tab !
   $%(MSMOD)x ms-mod !  $%(MSREG)x ms-regs !  $%(MSIMP)x ms-imps !  $%(MSUP)x ms-up !
   1024 ms-maxd !  256 ms-maxr !  128 ms-maxi !  255 ms-maxm !
   $%(IMAGE)x rn-img !  $%(IMG_AT)x rn-img-at !  $%(IMG_N)x rn-img-n !
   $%(LOG)x dt-log !  or-n @ dt-n !  $%(INDEX)x dt-index !  $%(RECS)x dt-recs !  $%(PW)x dt-pw !  $%(RNG)x dt-rng ! ;
: or-dt    ([ -- e ]) decl-table dt-err @ dup 0 = IF drop fo-all fo-err @ THEN ;
0 VARIABLE or-st   0 VARIABLE or-w   0 VARIABLE or-c
: or!       ([ c st -- ]) over IF or-st @ IF drop drop ELSE or-st ! or-c ! THEN ELSE drop drop THEN ;
: one-run  ([ n -- st w c ]) or-setup  0 or-st ! 0 or-w ! 0 or-c !  or-dt 1 or!
   or-st @ 0 = IF ms-gather ms-err @ 2 or! THEN
   or-st @ 0 = IF rn-regions rn-prog rn-err @ dup 0 = IF drop nd-err @ THEN 2 or! THEN
   or-st @ 0 = IF part-table pt-err @ 2 or! THEN
   or-st @ 0 = IF rn-all rn-code @ rn-stage @ or!  rn-word @ or-w ! THEN
   or-st @ or-w @ or-c @ ;
''' % dict(LOG=LOG, TAB=TAB, ARENA=ARENA, HASH=HASH, EFF=EFF, SUMS=SUMS, SARENA=SARENA, PEAK=PEAK,
           TTAB=TTAB, PARENT=PARENT, MSMOD=MSMOD, MSREG=MSREG, MSIMP=MSIMP, MSUP=MSUP, IMAGE=IMAGE, IMG_AT=IMG_AT, IMG_N=IMG_N, INDEX=INDEX, RECS=RECS, PW=PW, RNG=RNG)
_sys = None


def system():
    """The one-run system with the driver, built once and copied for each run."""
    global _sys
    if _sys is None:
        from build_cache import layered
        _sys = layered(*SOURCES, DRIVER)
        assert _sys.ld32(0x7000c) < LOG, 'data space has grown into the copy area'
        assert ''.join(_sys.out).strip() == '', ''.join(_sys.out)
    return copy.deepcopy(_sys)


def built():
    """The same system, built on the target by the native translator."""
    import native
    b = native.build_native(SOURCES + [DRIVER], 'one-run')
    assert int.from_bytes(b.mem[0x7000c:0x70010], 'little') < LOG, 'data space has grown into the copy area'
    return b, b.entry


def log_of(h):
    return bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])


class Result:
    """What one-run gave: the first refusal (stage, word, code), and
    get(address) over its tables."""
    def __init__(self, stack, get, n):
        self.stage, self.word, self.code = stack
        self.get, self.n = get, n

    def refusal(self): return (self.stage, self.word, self.code) if self.stage else None

    def effect(self, num): return tuple(self.get(EFF + 12 * num + 4 * j) for j in range(3))
    def peaks(self, num):
        return tuple(v - (1 << 32) if v >> 31 else v for v in (self.get(PEAK + 8 * num + 4 * j) for j in range(2)))
    def term(self, num): return tuple(self.get(TTAB + 12 * num + 4 * j) for j in range(3))
    def footprint(self, num):
        """Memory safety M3: (reads, writes, impure) from word num's summary,
        as sets of region numbers, or None with no summary."""
        a = self.get(SUMS + 4 * num)
        if not a: return None
        n = self.get(a) & 15; f = a + 24 + 16 * n
        bits = lambda b: frozenset(i for i in range(256) if self.get(b + 4 * (i // 32)) >> (i % 32) & 1)
        return bits(f), bits(f + 32), self.get(f + 64)

    def mem(self, ndefs, nregs, nimps, nmods):
        """Memory safety's tables, in mem_check.Layout's shape (lists for comparing)."""
        g = self.get
        return ([g(MSMOD + 4 * k) for k in range(ndefs)],
                [[g(MSREG + 24 * i + 4 * j) for j in range(6)] for i in range(nregs)],
                [tuple(g(MSIMP + 12 * i + 4 * j) for j in range(3)) for i in range(nimps)],
                [g(MSUP + 4 * m) for m in range(nmods + 1)])
    def summary(self, num):
        """-> (outs top first, A), each an interval (lo, hi, tz, reading)."""
        a = self.get(SUMS + 4 * num); o = self.get(a)
        A = tuple(self.get(a + 8 + 4 * j) for j in range(4))
        return [tuple(self.get(a + 24 + 16 * k + 4 * j) for j in range(4)) for k in range(o)][::-1], A


def fits(log):
    assert len(log) <= TAB - LOG, 'the log is longer than the copy area (%d KB)' % ((TAB - LOG) // 1024)


def image_of(h):
    return bytes(h.mem[IMG_AT:IMG_AT + IMG_N])


class Window:
    """The image window as range_check reads a machine: program addresses
    IMG_AT.. only, so it sees exactly what the checker is handed."""
    def __init__(self, h): self.mem = image_of(h)
    def ld32(self, a): return int.from_bytes(self.mem[a:a + 4], 'little')


def boot(h):
    """Write every declared starting value into the program's memory, as a
    port's boot does (decided 2026-11: data space is zero except for the
    declared starts), so a test program's image holds what it claims."""
    from stack_check import program
    from decl_table import Decls, DeclError
    import range_check as rc
    try: c = rc.Checker(program(h), {}, {}, Decls(program(h)), {}, {})
    except (DeclError, rc.RangeLawError): return
    for st, en, v, _ in c.starts:
        for cell in range(max(st, 0), min(en, IMG_AT + IMG_N - 3), 4): h.st32(cell, v)


def model(h, s=None):
    log = log_of(h); n = len(log) // 4; fits(log)
    s = s or system(); s.mem[LOG:LOG + len(log)] = log
    s.mem[IMAGE:IMAGE + IMG_N] = image_of(h)
    s.inp += ' halforth %d one-run ' % n; s.translate_all()
    stack = [s.pop() for _ in range(3)][::-1]
    return Result(stack, s.ld32, n)


def native_case(h):
    import native
    from rv_batch import Case
    log = log_of(h); n = len(log) // 4; fits(log)
    nd = h.ld32(SYSVARS + 12)
    return Case([n], [(LOG, log), (IMAGE, image_of(h))], read_back(nd))


def read_back(nd):
    """The tables a native run reads back: (address, cells). Memory safety's
    are read for up to 64 regions, 32 imports and 63 modules."""
    return [(EFF, 3 * nd), (PEAK, 2 * nd), (TTAB, 3 * nd), (SUMS, nd), (SARENA, SCELLS),
            (MSMOD, nd), (MSREG, 6 * 64), (MSIMP, 3 * 32), (MSUP, 64)]


def native_result(raw, h):
    stack, cols = raw
    nd = h.ld32(SYSVARS + 12)
    cells = {}
    for (base, cnt), col in zip(read_back(nd), cols):
        for j, v in enumerate(col): cells[base + 4 * j] = v
    def get(a):
        assert a in cells, ('a table cell outside what a native run reads back: see read_back', hex(a))
        return cells[a]
    return Result(stack[::-1], get, nd)


# ---- the oracles ----------------------------------------------------------------------
L1ERR = {'switch it out first': 9, 'calls itself while the arena': 9, "descriptor cell as a literal": 10,
         'already switched in': 11, 'arena descriptor cells': 12, 'paths leave different': 1, 'loop changes': 2, 'self-call needs': 3, 'but body does': 4,
         'but body needs': 5, "'X'": 6, 'unchecked': 7}
TERR = [('excuse loops', 6), ('formula', 1), ('more than 64', 2),
        ('does not get provably smaller', 3), ('needs a witness', 4), ('is too small', 8),
        ('to a word that may never finish', 9), ('may never finish', 10), ('declared `forever`', 11),
        ("'X'", 12), ('allows at most', 13)]
PREP = {'outside the image window': 47, 'index names an address in no region': 50, 'but the image does not hold it': 26, 'a part with no parent after it': 1, 'which is a part of': 2, 'takes the address of': 3, 'where [': 21, 'declared by a formula': 16, 'two starting values': 22, 'but no starting value': 23,
        'outside its rule': 24, 'holds only if': 25}
ERR = {'touches no region': 38, 'is not inside one region': 39, 'a region another module owns': 40,
       'its module may not read': 41, "declaration's writes doesn't name": 44, 'is tagged pure, but': 45,
       'writes names an address in no region': 46, 'its cells are the live stack': 48,
       'may read a stale item': 49,
       'needs a memory rule giving the range': 27, 'must be one range of cell-aligned': 28,
       'may overflow the arena': 29, 'may underflow the arena': 30, 'that is switched in': 31, 'only Sx may': 32,
       'is tagged a:keep': 20, 'at the jump back': 13, 'with argument': 12, 'but it needs A:': 14, 'the contract says': 15,
       'formula': 16, 'into memory at': 18, 'no value in common': 19, 'multiple of 4': 3, 'shift amount': 3, 'divisor': 3,
       'select flag': 3, 'must be even': 3, 'exact': 4, 'wrap': 4, 'reading': 4, 'read as': 4, 'where paths meet': 4}


def code_of(table, msg, what):
    items = table.items() if isinstance(table, dict) else table
    c = next((v for k, v in items if k in msg), None)
    assert c is not None, ('unclassified %s' % what, msg)
    return c


def expected(h):
    """The oracles, in the checker's order: (refusal or None, Python tables).
    A refusal is (stage, word number, code, message)."""
    from stack_check import program, check_word as l1_word, StackLawError
    from decl_table import Decls, DeclError
    from depth_check import word_peaks, DepthLawError
    from term_check import check_word as l3_word, TermLawError
    import range_check as rc, mem_check
    from decl_table import log_cells, Table
    from program import label
    prog = program(h)
    t = {'prog': prog, 'eff': {}, 'peaks': {}, 'info': {}, 'sums': {}, 'inline': set()}
    try: tab = Decls(prog)
    except DeclError as e: return (1, 0, e.code, str(e)), t
    eff, arenas, known, info, obls = t['eff'], {}, t['peaks'], t['info'], []
    try:                                   # Memory safety's tables first: index rules need them (M4)
        cells = log_cells(h); T = Table(cells)
        t['mem'] = layout = mem_check.gather(cells, T, caps=mem_check.CAPS)
        code = mem_check.resolve_ins(layout, T) or mem_check.rules(layout, T)
        if code: return (2, 0, code, mem_check.ERRORS[code]), t
    except mem_check.MemError as e: return (2, 0, e.code, str(e)), t
    try:
        c = rc.Checker(prog, eff, info, tab, known, arenas, mem=layout)
        c.mem = layout
        c.arenas = arenas                  # filled word by word below
        from stack_check import descriptor_cells
        c.desc_order = descriptor_cells(prog, check=False); c.descs = set(c.desc_order)
        machine = Window(h)
        bad = None
        for st, en, v, _ in c.starts:
            for cell in range(st, min(en, len(machine.mem) - 3 if st >= 0 else st), 4):
                if machine.ld32(cell) != v: bad = cell; break
            else:
                end_cells = st + -(-(en - st) // 4) * 4
                first_out = max(st, st + -(-(len(machine.mem) - 3 - st) // 4) * 4)
                if first_out < end_cells:              # past the window: not checkable (47)
                    raise rc.RangeLawError('memory at %#x is declared to start at %d, outside the image window '
                                           'the checker was given' % (first_out, v))
            if bad is not None:
                raise rc.RangeLawError('memory at %#x is declared to start at %d, but the image does not hold it'
                                       % (bad, v))
        c.parts = parts = rc.group_parts(prog, tab, c)
    except rc.RangeLawError as e:
        return (2, 0, code_of(PREP, str(e), 'program-wide refusal'), str(e)), t
    loops = lambda w: any(op[0] in ('call', 'tj', 'tjz') and op[1] == w['key'] for op in w['ops'])
    c.inline = t['inline'] = {w['key'] for w in prog if w['key'] in parts and not loops(w)}
    from stack_check import descriptor_cells, MAX_DESCS
    if len(c.descs) > MAX_DESCS:                       # se-scan, before any word: effects.fs's 12
        return (3, 0, 12, 'more than %d arena descriptor cells' % MAX_DESCS), t
    for w in prog:
        k, L = w['key'], label(w)
        try: eff[k] = l1_word(w['ops'], L, k, tab.effect(k), eff, arenas, c.descs)
        except StackLawError as e: return (3, w['num'], code_of(L1ERR, str(e), 'Law 1 refusal'), str(e)), t
        try: known[k] = word_peaks(w['ops'], L, k, tab.tags(k), eff, known)
        except DepthLawError as e:
            m = str(e)
            return (4, w['num'], 2 if 'at least 1' in m else 1 if 'unbounded' in m else 3, m), t
        try: info[k] = l3_word(w['ops'], L, k, tab.tags(k), eff, info, obls)
        except TermLawError as e: return (5, w['num'], code_of(TERR, str(e), 'Termination refusal'), str(e)), t
        nd = info[k].get('needs')
        if nd:
            rule = c.con[k].get(('in', nd[0]))
            if rule is None or rule.entry().hi > nd[1]:
                return (6, w['num'], 25, '%s: rec N bound not in the input rule' % L), t
        if k in c.inline: continue
        try: t['sums'][k] = c.summary(k, [c.label[k]])
        except rc.RangeLawError as e:
            code = code_of(ERR, str(e), 'Value ranges refusal')
            return (8 if 38 <= code <= 49 else 7, w['num'], code, str(e)), t
    return None, t


def judge(src, h, res):
    """Every law of the run against its oracle. -> a short tally key."""
    from stack_check import DIVERGES
    from test_ivals import cells
    want, t = expected(h)
    got = res.refusal()
    assert (got is None) == (want is None) and (got is None or got == want[:3]), \
        (src, 'the run', got, 'the oracles', want)
    stop = want[1] if want else None
    if 'mem' in t:                                   # Memory safety's tables (M1)
        L = t['mem']
        got_m = res.mem(len(t['prog']), len(L.regions), len(L.imports), L.nmods)
        want_m = ([L.mod.get(k, 0) for k in range(len(t['prog']))],
                  [[x & 0xFFFFFFFF for x in r] for r in L.regions], L.imports,
                  [L.up[m] for m in range(L.nmods + 1)])
        assert got_m == want_m, (src, 'memory safety tables', got_m, want_m)
    for w in t['prog']:
        k, num = w['key'], w['num']
        if stop is not None and num >= stop: break
        e = t['eff'][k]
        il = int(k in t['inline'])
        want_e = (e.need, 0, 2 | il) if e == DIVERGES else (e[0], e[1], il)
        got_e = res.effect(num)
        assert got_e[:2] + (got_e[2] & 0xFF,) == want_e, (src, num, 'effects', got_e, want_e)
        assert res.peaks(num) == t['peaks'][k], (src, num, 'peaks', res.peaks(num), t['peaks'][k])
        i = t['info'][k]; nd = i.get('needs')
        want_t = (int(i['finishes']), nd[0] if nd else 0xFFFFFFFF, nd[1] if nd else 0)
        assert res.term(num) == want_t, (src, num, 'termination', res.term(num), want_t)
        if k in t['sums']:
            r = t['sums'][k]
            outs, A = res.summary(num)
            assert outs == [cells(v) for v in r['outs']], (src, num, 'outputs', outs, [cells(v) for v in r['outs']])
            assert A == cells(r['A']), (src, num, 'A', A, cells(r['A']))
            fp = res.footprint(num)                     # Memory safety M3
            assert fp == r['fp'], (src, num, 'footprint', fp, r['fp'])
    if want is None: return 'agree'
    return '%s both refuse %d' % (STAGES[want[0]], want[2])


STAGES = {1: 'declarations', 2: 'program', 3: 'Stack effects', 4: 'Max stack depth', 5: 'Termination',
          6: 'rec bound', 7: 'Value ranges', 8: 'Memory safety'}
