"""Run the Forthright Law 2 checker (law2.fs) inside the HAL model on a
program's emission log, given Law 1's results, and read back its results."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import copy
from hal_model import HAL, run, LOG_LO, SYSVARS
from program import from_log
from stack_check import check as l1, DIVERGES
from forth_harness import HALFORTH, PRIMS

B = open(_HERE + '/forthright.fs').read()
D = open(_HERE + '/decl.fs').read()          # law2.fs reads rec N from its table
L2 = open(_HERE + '/law2.fs').read()
BUF, ST, IN, OUT, P, R = 0x58000, 0x50000, 0x51000, 0x52000, 0x53000, 0x54000
INDEX, RECS, PW, RNG = 0x60000, 0x62000, 0x6c000, 0x6d000     # the declaration table
_sys = None

def rd(h, a): return int.from_bytes(h.mem[a:a + 4], 'little')
def wr(h, a, v): h.mem[a:a + 4] = (v & 0xFFFFFFFF).to_bytes(4, 'little')

def system():
    """Forthright with decl.fs and law2.fs loaded (built once, copied for each run)."""
    global _sys
    if _sys is None:
        from build_cache import translated
        _sys = translated(HALFORTH + PRIMS + B + D + L2)
        assert _sys.ld32(0x7000c) < BUF, 'data space has grown into the log copy'
    return copy.deepcopy(_sys)

def forth_law2(prog_model, effects):
    """effects: Law 1 results by definition number."""
    end = rd(prog_model, SYSVARS + 8)
    log = bytes(prog_model.mem[LOG_LO:end])
    h = system()
    h.mem[BUF:BUF + len(log)] = log
    for n, e in effects.items():
        if e == DIVERGES: wr(h, ST + 4 * n, 2)
        else: wr(h, ST + 4 * n, 1); wr(h, IN + 4 * n, e[0]); wr(h, OUT + 4 * n, e[1])
    # back into HALforth's interpreter (HAL word aa), then run the checker
    # back into HALforth's interpreter (HAL word aa): build the declaration
    # table, then run the checker on the same log
    h.inp += (' aa $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! $%x dt-rng ! '
              'decl-table dt-err @ $%x log-addr ! %d log-n ! law2 err @ err-word @ '
              % (BUF, len(log) // 4, INDEX, RECS, PW, RNG, BUF, len(log) // 4))
    h.translate_all()
    err_word = h.pop(); err = h.pop(); derr = h.pop()
    assert derr == 0, ('the declaration table refused this program', derr)
    n = rd(prog_model, SYSVARS + 12)
    peaks = {k: (rd(h, P + 4 * k), rd(h, R + 4 * k)) for k in range(n)}
    return peaks, (err, err_word if err else None)
