"""The one-run checker as a whole (stage F6): every law module on one log,
in the model or natively, judged against the Python oracles.

The system is ForthRight with decl.fs, parts.fs, ivals.fs, effects.fs,
depth.fs, term.fs, run.fs and formula.fs. A driver word, one-run ( n -- d s p t q k e ),
reads the log copy at LOG (n cells) and runs, in order:
  d  the declaration table, then every formula read (decl-table, fo-all)
  s  Stack effects (se-all)
  p  Max stack depth (dp-all); its refusal does not stop the others
  t  Termination (te-all)
  q  the program-wide part of Value ranges (rn-prog), then the groups of
     parts (part-table: 1 no parent, 2 used from outside, 3 address taken)
  k e  each word that is not a part run inline, in definition order, by
       rn-check, up to the first refusal: its number and error, or 0 0
A refusal at d, s, t or q stops what follows (each later stage gives 0).
The tables are left in place: effects at EFF, peaks at PEAK, termination at
TTAB, summaries at SUMS in SARENA.

    model(h)            -> Result, run in the model
    native_case(h)      -> rv_batch.Case;  native_result(raw) -> Result
    judge(src, h, res)  -> a tally key; asserts agreement with stack_check,
                           depth_check, term_check and range_check
"""
import copy, os, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from forth_harness import HALFORTH, PRIMS
from hal_model import LOG_LO, SYSVARS

B, D, G, I, E, P, T, R, F = (open(_HERE + '/' + f).read() for f in
                             ('forthright.fs', 'decl.fs', 'parts.fs', 'ivals.fs', 'effects.fs', 'depth.fs', 'term.fs',
                              'run.fs', 'formula.fs'))
SOURCES = [HALFORTH + PRIMS, B, D, G, I, E, P, T, R, F]
# the copy area; from $70000, HALforth's and ForthRight's own variables
LOG, TAB, INDEX, RECS, ARENA, HASH = 0x30000, 0x38000, 0x3a000, 0x3c000, 0x40000, 0x50000
PW, RNG, PEAK, TTAB, EFF, SUMS = 0x52000, 0x53000, 0x54000, 0x56000, 0x58000, 0x5c000
SARENA, TARENA, THASH, PARENT = 0x60000, 0x68000, 0x6d000, 0x6e000
SCELLS = 0x800                     # summary cells read back from a native run
DRIVER = '''
IMPORT run IMPORT logs IMPORT effects IMPORT depth IMPORT term IMPORT formula
0 VARIABLE or-n   0 VARIABLE or-k   0 VARIABLE or-e   0 VARIABLE or-stop
: or-setup ([ n -- ]) or-n !  $%(LOG)x or-n @ $%(TAB)x lg-index drop  rn-program
   $%(ARENA)x rn-arena !  $10000 rn-size !  $%(HASH)x rn-hash !  10 rn-hbits !
   $%(EFF)x se-eff !  $%(SUMS)x rn-sums !  $%(SARENA)x rn-sarena !  $8000 rn-ssize !  $%(PEAK)x dp-peak !
   $%(PARENT)x pt-parent !  $%(TTAB)x te-tab !  $%(TARENA)x te-arena !  $5000 te-size !  $%(THASH)x te-hash !
   $%(LOG)x dt-log !  or-n @ dt-n !  $%(INDEX)x dt-index !  $%(RECS)x dt-recs !  $%(PW)x dt-pw !  $%(RNG)x dt-rng ! ;
: or-st    ([ e -- e ]) dup IF 1 or-stop ! THEN ;
: or-dt    ([ -- e ]) decl-table dt-err @ dup 0 = IF drop fo-all fo-err @ THEN ;
: or-skip? ([ k -- f ]) 12 * $%(EFF)x + 8 + -4 and @ 1 and ;
: or-word  ([ k -- ]) dup or-skip? IF drop ELSE dup or-k ! rn-check rn-err @ or-e ! THEN ;
: or-words ([ -- k e ]) 0 or-k ! 0 or-e !  0 ndef @ FOR or-e @ 0 = WHILE dup or-word 1 + NEXT drop
   or-e @ IF or-k @ ELSE 0 THEN or-e @ ;
: one-run  ([ n -- d s p t q k e ]) or-setup  0 or-stop !  or-dt or-st
   or-stop @ 0 = IF rn-regions THEN
   or-stop @ IF 0 ELSE ndef @ se-all se-err @ or-st THEN
   or-stop @ IF 0 ELSE ndef @ dp-all dp-err @ THEN
   or-stop @ IF 0 ELSE ndef @ te-all te-err @ or-st THEN
   or-stop @ IF 0 ELSE rn-prog rn-err @ dup 0 = IF drop part-table pt-err @ THEN or-st THEN
   or-stop @ IF 0 0 ELSE or-words THEN ;
''' % dict(LOG=LOG, TAB=TAB, ARENA=ARENA, HASH=HASH, EFF=EFF, SUMS=SUMS, SARENA=SARENA, PEAK=PEAK,
           TTAB=TTAB, PARENT=PARENT, TARENA=TARENA, THASH=THASH, INDEX=INDEX, RECS=RECS, PW=PW, RNG=RNG)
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
    """What one-run gave: the stage errors, and get(address) over its tables."""
    def __init__(self, stack, get, n):
        self.d, self.s, self.p, self.t, self.q, self.k, self.e = stack
        self.get, self.n = get, n

    def effect(self, num): return tuple(self.get(EFF + 12 * num + 4 * j) for j in range(3))
    def peaks(self, num):
        return tuple(v - (1 << 32) if v >> 31 else v for v in (self.get(PEAK + 8 * num + 4 * j) for j in range(2)))
    def term(self, num): return tuple(self.get(TTAB + 12 * num + 4 * j) for j in range(3))
    def summary(self, num):
        """-> (outs top first, A), each an interval (lo, hi, tz, reading)."""
        a = self.get(SUMS + 4 * num); o = self.get(a)
        A = tuple(self.get(a + 8 + 4 * j) for j in range(4))
        return [tuple(self.get(a + 24 + 16 * k + 4 * j) for j in range(4)) for k in range(o)][::-1], A


def fits(log):
    assert len(log) <= TAB - LOG, 'the log is longer than the copy area (%d KB)' % ((TAB - LOG) // 1024)


def model(h, s=None):
    log = log_of(h); n = len(log) // 4; fits(log)
    s = s or system(); s.mem[LOG:LOG + len(log)] = log
    s.inp += ' halforth %d one-run ' % n; s.translate_all()
    stack = [s.pop() for _ in range(7)][::-1]
    return Result(stack, s.ld32, n)


def native_case(h):
    import native
    from rv_batch import Case
    log = log_of(h); n = len(log) // 4; fits(log)
    nd = h.ld32(SYSVARS + 12)
    outs = [(EFF, 3 * nd), (PEAK, 2 * nd), (TTAB, 3 * nd), (SUMS, nd), (SARENA, SCELLS)]
    return Case([n], [(LOG, log)], outs)


def native_result(raw, h):
    stack, cols = raw
    nd = h.ld32(SYSVARS + 12)
    cells = {}
    for (base, cnt), col in zip([(EFF, 3 * nd), (PEAK, 2 * nd), (TTAB, 3 * nd), (SUMS, nd), (SARENA, SCELLS)], cols):
        for j, v in enumerate(col): cells[base + 4 * j] = v
    def get(a):
        assert a in cells, ('a summary outside what a native run reads back: raise SCELLS', hex(a))
        return cells[a]
    return Result(stack[::-1], get, nd)


# ---- the oracles ----------------------------------------------------------------------
L1ERR = {'paths leave different': 1, 'loop changes': 2, 'self-call needs': 3, 'but body does': 4,
         'but body needs': 5, "'X'": 6, 'unchecked': 7}
TERR = [('excuse loops', 6), ('formula', 1), ('more than 64', 2),
        ('does not get provably smaller', 3), ('needs a witness', 4), ('is too small', 8),
        ('to a word that may never finish', 9), ('may never finish', 10), ('declared `forever`', 11),
        ("'X'", 12), ('allows at most', 13)]
PREP = {'a part with no parent after it': 1, 'which is a part of': 2, 'takes the address of': 3, 'where [': 21, 'declared by a formula': 16, 'two starting values': 22, 'but no starting value': 23,
        'outside its rule': 24, 'holds only if': 25}
ERR = {'is tagged a:keep': 20, 'at the jump back': 13, 'with argument': 12, 'but it needs A:': 14, 'the contract says': 15,
       'formula': 16, 'into memory at': 18, 'no value in common': 19, 'multiple of 4': 3, 'shift amount': 3, 'divisor': 3,
       'select flag': 3, 'must be even': 3, 'exact': 4, 'wrap': 4, 'reading': 4, 'read as': 4, 'where paths meet': 4}


def code_of(table, msg, what):
    items = table.items() if isinstance(table, dict) else table
    c = next((v for k, v in items if k in msg), None)
    assert c is not None, ('unclassified %s' % what, msg)
    return c


def judge(src, h, res):
    """Every law of the run against its oracle. -> a short tally key."""
    from stack_check import program, check as check_effects, StackLawError, DIVERGES
    from decl_table import Decls, DeclError
    from depth_check import word_peaks, DepthLawError
    from term_check import check as check_term, TermLawError
    from range_check import prepare, RangeLawError
    from program import label
    from test_ivals import cells
    prog = program(h)
    try: tab = Decls(prog)
    except DeclError as e:
        assert res.d == e.code, (src, 'declarations', res.d, 'decl_table', e.code, str(e))
        return 'declarations both refuse %d' % e.code
    assert res.d == 0, (src, 'the run refuses declarations decl_table reads', res.d)
    try: eff = check_effects(prog, tab, {})
    except StackLawError as e:
        want = code_of(L1ERR, str(e), 'Law 1 refusal')
        assert res.s == want, (src, 'Stack effects', res.s, str(e))
        return 'Stack effects both refuse %d' % want
    assert res.s == 0, (src, 'Stack effects refuses what stack_check accepts', res.s)
    loops = lambda w: any(op[0] in ('call', 'tj', 'tjz') and op[1] == w['key'] for op in w['ops'])
    inline = set()
    for w in prog:
        e = eff[w['key']]
        il = int(5 in tab.tags(w['key']) and not loops(w))
        if il: inline.add(w['key'])
        want = (e.need, 0, 2) if e == DIVERGES else (e[0], e[1], 0)
        got = res.effect(w['num'])
        assert got == want[:2] + (want[2] | il,), (src, w['num'], 'effects', got, want, il)
    known, derr = {}, None
    try:
        for w in prog: known[w['key']] = word_peaks(w['ops'], label(w), w['key'], tab.tags(w['key']), eff, known)
    except DepthLawError as e: derr = str(e)
    if derr is not None:
        want = 2 if 'at least 1' in derr else 1 if 'unbounded' in derr else 3
        assert res.p == want, (src, 'Max stack depth', res.p, derr)
    else:
        assert res.p == 0, (src, 'Max stack depth refuses what depth_check accepts', res.p)
        for w in prog: assert res.peaks(w['num']) == known[w['key']], (src, w['num'], 'peaks', res.peaks(w['num']), known[w['key']])
    dk = 'depth refuses %d, ' % res.p if res.p else ''
    try: info, _ = check_term(prog, tab)
    except TermLawError as e:
        want = code_of(TERR, str(e), 'Termination refusal')
        assert res.t == want, (src, 'Termination', res.t, str(e))
        return dk + 'Termination both refuse %d' % want
    assert res.t == 0, (src, 'Termination refuses what term_check accepts', res.t)
    for w in prog:
        i = info[w['key']]; nd = i.get('needs')
        want = (int(i['finishes']), nd[0] if nd else 0xFFFFFFFF, nd[1] if nd else 0)
        assert res.term(w['num']) == want, (src, w['num'], 'termination', res.term(w['num']), want)
    try: c = prepare(prog, tab, eff, info)
    except RangeLawError as e:
        want = code_of(PREP, str(e), 'program-wide refusal')
        assert res.q == want, (src, 'program-wide', res.q, str(e))
        return dk + 'program both refuse %d' % want
    assert res.q == 0, (src, 'the program-wide check refuses what range_check accepts', res.q)
    assert c.inline == inline, (src, 'inline parts', c.inline, inline)
    for w in prog:
        if w['key'] in c.inline: continue
        try: r = c.summary(w['key'], [c.label[w['key']]])
        except RangeLawError as e:
            want = code_of(ERR, str(e), 'Value ranges refusal')
            assert (res.k, res.e) == (w['num'], want), (src, 'refusal', (res.k, res.e), (w['num'], want), str(e))
            return dk + 'both refuse %d' % want
        assert res.e == 0 or res.k != w['num'], (src, w['num'], 'the run refuses', res.e)
        outs, A = res.summary(w['num'])
        assert outs == [cells(v) for v in r['outs']], (src, w['num'], 'outputs', outs, [cells(v) for v in r['outs']])
        assert A == cells(r['A']), (src, w['num'], 'A', A, cells(r['A']))
    assert res.e == 0, (src, 'the run refuses', res.k, res.e)
    return dk + 'agree'
