"""Checkers written on the system, run natively in batches (rv_batch.py).

A native system is a Forthright program translated once in the model, plus
an entry word that runs one case from inputs and memory. The model's code
and memory become the image; every case starts from that same state.

    build_native(parts, entry_name)    -> Built, a system translated on the target
    entry_of(model, name)              -> a word's code address in a model-built system
    run_batch(model, entry, cases)     -> raw results, by QEMU if installed, else rv_emu
The one-run checker's system, cases and results are in run_harness.py.
"""
import copy, os, tempfile
import rv_batch
from rv_batch import Case
from hal_model import LOG_LO, SYSVARS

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
