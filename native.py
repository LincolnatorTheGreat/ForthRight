"""Checkers written on the system, run natively in batches (rv_batch.py).

A native system is a Forthright program translated once in the model, plus
an entry word that runs one case from inputs and memory. The model's code
and memory become the image; every case starts from that same state.

    law2_system()                      -> (model, entry)
    law2_case(prog_model, effects)     -> Case
    law2_result(raw, n)                -> (peaks, (err, err_word or None)), as forth_law2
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
    g.inp += " aa ' %s " % name
    g.translate_all()
    return g.pop()


def word32(v): return (v & 0xFFFFFFFF).to_bytes(4, 'little')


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
        from build_cache import translated
        from forth_harness import HALFORTH, PRIMS
        h = translated(HALFORTH + PRIMS + L.B + L.D + L.L2 + L2_DRIVER)
        assert ''.join(h.out).strip() == '', 'the Law 2 system reported: ' + ''.join(h.out)
        assert h.ld32(0x7000c) < L.BUF, 'data space has grown into the log copy'
        _l2 = (h, entry_of(h, 'l2-native'))
    return _l2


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


def run_batch(h, entry, cases, timeout=None):
    """Raw results per case: (stack top first, [cells of each output])."""
    if not cases: return []
    if have_qemu():
        fd, path = tempfile.mkstemp(suffix='.elf')
        try:
            with os.fdopen(fd, 'wb') as f: f.write(rv_batch.batch_image(h, entry, cases))
            text = rv_batch.run_qemu(path, timeout)
        finally:
            os.unlink(path)
    else:
        text = rv_batch.run_emu(h, entry, cases)
    return rv_batch.parse(text, len(cases))
