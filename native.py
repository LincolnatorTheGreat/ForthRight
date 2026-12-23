"""Checkers written on the system, run natively in batches (rv_batch.py).

A native system is a Forthright program translated once in the model, plus
an entry word that runs one case from inputs and memory. The model's code
and memory become the image; every case starts from that same state.

    law2_system()                      -> (model, entry)
    law2_case(prog_model, effects)     -> Case
    law2_result(raw)                   -> (peaks, (err, err_word or None)), as forth_law2
    law3_system(), law3_case(...), law3_result(raw)   the same for law3.fs
    run_batch(model, entry, cases)     -> raw results, by QEMU if installed, else rv_emu
"""
import copy, os, tempfile
import rv_batch
from rv_batch import Case
from hal_model import LOG_LO, SYSVARS
from stack_check import DIVERGES

_HERE = os.path.dirname(os.path.abspath(__file__))


def entry_of(h, name):
    """The code address of a Forthright word, asked of HALforth's own `'`."""
    g = copy.deepcopy(h)
    g.inp += " halforth ' %s " % name
    g.translate_all()
    return g.pop()


def word32(v): return (v & 0xFFFFFFFF).to_bytes(4, 'little')


# ---- systems built natively, from source, by the native translator (tr.hal) ------
class Built:
    """A system the native translator built: code (machine $80000000 up to the
    scratch region) and HAL memory, as the translator left them, and the
    machine address of the entry word."""
    def __init__(self, code, mem, entry):
        self.code, self.mem, self.entry = code, mem, entry


def forth_entry(mem, name):
    """A Forth word's code address, from HALforth's dictionary in memory."""
    rd = lambda a: int.from_bytes(mem[a:a + 4], 'little')
    en, want = rd(0x70004), name.encode()
    while en:
        if bytes(mem[en + 0x18:en + 0x18 + rd(en + 0x14)]) == want: return rd(en + 4)
        en = rd(en)
    raise KeyError(name)


def build_native(parts, entry_name):
    """HALforth and Forth source, translated on the target. -> Built."""
    import tr_native
    n = tr_native.translate(''.join(parts))
    assert n.err == 0 and n.out.strip() == '', ('the native build reported', n.out[-300:])
    return Built(n.code[:0xF0000], n.mem, forth_entry(n.mem, entry_name))


def use_native_build():
    """Build systems on the target (fast, no Python model) unless NATIVE_FROM_MODEL=1
    or there is neither QEMU nor a C compiler for rvemu."""
    import rvc
    return os.environ.get('NATIVE_FROM_MODEL') != '1' and rvc.available()


# ---- Law 2: law2.fs with decl.fs, as law2_forth_harness runs it -------------------
L2_DRIVER = '''
: l2-native ([ n -- derr err ew ]) dup dt-n ! $58000 dt-log !  $60000 dt-index ! $62000 dt-recs !
   $6c000 dt-pw ! $6d000 dt-rng !  decl-table dt-err @ swap
   log-n ! $58000 log-addr !  law2 err @ err-word @ ;
'''
_l2 = None


def law2_system():
    global _l2
    if _l2 is None:
        import law2_forth_harness as L
        from build_cache import layered
        from forth_harness import HALFORTH, PRIMS
        h = layered(HALFORTH + PRIMS, L.B, L.D, L.L2 + L2_DRIVER)
        assert ''.join(h.out).strip() == '', 'the Law 2 system reported: ' + ''.join(h.out)
        assert h.ld32(0x7000c) < L.BUF, 'data space has grown into the log copy'
        _l2 = (h, entry_of(h, 'l2-native'))
    return _l2


def law2_built():
    """law2.fs with decl.fs, built on the target. -> (Built, its entry)."""
    import law2_forth_harness as L
    from forth_harness import HALFORTH, PRIMS
    b = build_native([HALFORTH + PRIMS, L.B, L.D, L.L2 + L2_DRIVER], 'l2-native')
    assert int.from_bytes(b.mem[0x7000c:0x70010], 'little') < L.BUF, 'data space has grown into the log copy'
    return b, b.entry


def law2_case(prog_model, effects):
    import law2_forth_harness as L
    end = L.rd(prog_model, SYSVARS + 8)
    log = bytes(prog_model.mem[LOG_LO:end])
    n = L.rd(prog_model, SYSVARS + 12)
    loads = [(L.BUF, log)]
    for k, e in effects.items():
        if e == DIVERGES: loads.append((L.ST + 4 * k, word32(2)))
        else: loads += [(L.ST + 4 * k, word32(1)), (L.IN + 4 * k, word32(e[0])), (L.OUT + 4 * k, word32(e[1]))]
    return Case([len(log) // 4], loads, [(L.P, n), (L.R, n)])


def law2_result(raw):
    (stack, (ps, rs)) = raw
    err_word, err, derr = stack
    assert derr == 0, ('the declaration table refused this program', derr)
    return {k: (ps[k], rs[k]) for k in range(len(ps))}, (err, err_word if err else None)


# ---- running a batch ---------------------------------------------------------------
def have_qemu():
    return rv_batch.qemu() is not None


def have_native():
    """QEMU, or rvemu.c built here: fast enough for full native runs."""
    import rvc
    return have_qemu() or rvc.available()


def run_batch(h, entry, cases, timeout=None):
    """Raw results per case: (stack top first, [cells of each output])."""
    if not cases: return []
    import rvc
    if not hasattr(h, 'translate_all') and not (have_qemu() or rvc.available()):
        raise RuntimeError('a natively built system needs QEMU or rvemu')
    if have_qemu() or rvc.available():
        fd, path = tempfile.mkstemp(suffix='.elf')
        try:
            with os.fdopen(fd, 'wb') as f: f.write(rv_batch.batch_image(h, entry, cases))
            if have_qemu(): text = rv_batch.run_qemu(path, timeout)
            else:
                text, st = rvc.run_elf(path, timeout=timeout)
                assert st == 0, ('rvemu exit status', st, text[-300:])
        finally:
            os.unlink(path)
    else:
        text = rv_batch.run_emu(h, entry, cases)
    return rv_batch.parse(text, len(cases))


# ---- Law 3: law3.fs with decl.fs, as law3_forth_harness runs it -------------------
_l3 = None
OBL_MAX = 64          # obligations read back per case


def law3_system():
    global _l3
    if _l3 is None:
        import law3_forth_harness as T
        T.system()                                   # builds and checks the cached system
        _l3 = (T._sys, entry_of(T._sys, 'l3-native'))
    return _l3


def law3_built():
    import law3_forth_harness as T
    from forth_harness import HALFORTH, PRIMS
    b = build_native([HALFORTH + PRIMS, T.B, T.D, T.L3 + T.DRIVER], 'l3-native')
    return b, b.entry


def law3_case(prog_model, effects):
    import law3_forth_harness as T
    loads = []
    end = T.rd(prog_model, SYSVARS + 8)
    log = bytes(prog_model.mem[LOG_LO:end])
    loads.append((T.BUF, log))
    for k, e in effects.items():
        if e == DIVERGES: loads.append((T.ST + 4 * k, word32(2)))
        else: loads += [(T.ST + 4 * k, word32(1)), (T.IN + 4 * k, word32(e[0])), (T.OUT + 4 * k, word32(e[1]))]
    n = T.rd(prog_model, SYSVARS + 12)
    outs = [(t, n) for t in (T.CLS, T.MEAS, T.RK, T.RC, T.RECN, T.NP, T.NL)] + [(T.OBL, 1 + 4 * OBL_MAX)]
    return Case([len(log) // 4], loads, outs)


def law3_result(raw):
    """-> (words, obligations, (err, err_word or None)), as forth_law3."""
    stack, cols = raw
    err_word, err, derr = stack
    assert derr == 0, ('the declaration table refused this program', derr)
    n = len(cols[0])
    words = {k: tuple(cols[c][k] for c in range(7)) for k in range(n)}
    ob = cols[7]
    assert ob[0] <= OBL_MAX, 'more obligations than a case reads back'
    obl = [tuple(ob[1 + 4 * i: 5 + 4 * i]) for i in range(ob[0])]
    return words, obl, (err, err_word if err else None)


# ---- the walker core: walker.fs with decl.fs and arcs.fs ----------------------------
_wk = None


def walker_system():
    global _wk
    if _wk is None:
        import walker_harness as WH
        WH.system()
        _wk = (WH._sys, entry_of(WH._sys, 'wk-native'))
    return _wk


def walker_built():
    import walker_harness as WH
    from forth_harness import HALFORTH, PRIMS
    b = build_native([HALFORTH + PRIMS, WH.B, WH.D, WH.A, WH.W + WH.DRIVER], 'wk-native')
    assert int.from_bytes(b.mem[0x7000c:0x70010], 'little') < WH.SUM, 'data space has grown into the walker tables'
    return b, b.entry


def walker_case(prog_model, effects):
    import walker_harness as WH
    end = WH.rd(prog_model, SYSVARS + 8)
    log = bytes(prog_model.mem[LOG_LO:end])
    loads = [(WH.BUF, log)]
    for k, e in effects.items():
        if e == DIVERGES: loads += [(WH.ST + 4 * k, word32(2)), (WH.IN + 4 * k, word32(e.need)), (WH.OUT + 4 * k, word32(0))]
        else: loads += [(WH.ST + 4 * k, word32(1)), (WH.IN + 4 * k, word32(e[0])), (WH.OUT + 4 * k, word32(e[1]))]
    n = WH.rd(prog_model, SYSVARS + 12)
    return Case([len(log) // 4], loads, [(WH.SUM, 24 * n)])


def walker_result(raw, effects):
    """-> ((err, err_word or None), {def number: summary}), as walker_harness.walk."""
    import walker_harness as WH
    stack, (cells,) = raw
    ew, err, derr = stack
    assert derr == 0, ('the declaration table refused this program', derr)
    get = lambda a: cells[(a - WH.SUM) // 4]
    sums = {k: WH.summary(get, k, 0 if e == DIVERGES else e[1]) for k, e in effects.items() if e == DIVERGES or e[1] <= 4}
    return (err, ew if err else None), sums
