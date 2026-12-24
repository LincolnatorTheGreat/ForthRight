"""Run decl.fs (the Forthright declaration table) inside the HAL model on a
program's emission log, and read back its error and the cells it wrote."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import copy
from hal_model import HAL, LOG_LO, SYSVARS
from forth_harness import HALFORTH, PRIMS

B = open(_HERE + '/forthright.fs').read()
D = open(_HERE + '/decl.fs').read()
P = open(_HERE + '/parts.fs').read()
# the copy area: a 128 KB log copy (ForthRight + decl.fs + law2.fs is about 72 KB), an
# index of 2048 definitions, 80 KB of records (that program's fill 48 KB), then the
# tables. decl.fs's term store is at $6e000
LOG, INDEX, RECS, PW, RNG, PARENT = 0x20000, 0x40000, 0x42000, 0x56000, 0x57000, 0x58000
_sys = None


def system():
    """Forthright with decl.fs and parts.fs loaded, built once and copied for each run."""
    global _sys
    if _sys is None:
        from build_cache import layered
        _sys = layered(HALFORTH + PRIMS, B, D, P)
        assert _sys.ld32(0x7000c) < LOG, 'data space has grown into the log copy'
    return copy.deepcopy(_sys)


def log_bytes(h):
    return bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])


def forth_table(prog_h):
    """-> (error code, log cell of the error), the system after the run."""
    log = log_bytes(prog_h)
    assert len(log) <= INDEX - LOG, 'log too long for the copy area'
    h = system()
    h.mem[LOG:LOG + len(log)] = log
    h.inp += (' halforth $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! $%x dt-rng ! '
              'decl-table dt-here @ dt-err @ dt-at @ ' % (LOG, len(log) // 4, INDEX, RECS, PW, RNG))
    h.translate_all()
    at = h.pop(); err = h.pop()
    assert h.pop() <= PW, 'the records have grown past their area'
    return (err, at if err else None), h


def forth_parts(prog_h):
    """decl-table, then part-table -> ((decl error, at), (parts error, at)), the system."""
    log = log_bytes(prog_h)
    assert len(log) <= INDEX - LOG, 'log too long for the copy area'
    h = system()
    h.mem[LOG:LOG + len(log)] = log
    h.inp += (' halforth $%x dt-log ! %d dt-n ! $%x dt-index ! $%x dt-recs ! $%x dt-pw ! $%x dt-rng ! '
              '$%x pt-parent ! decl-table dt-here @ dt-err @ dt-at @ dt-err @ 0 = IF part-table THEN '
              'pt-err @ pt-at @ ' % (LOG, len(log) // 4, INDEX, RECS, PW, RNG, PARENT))
    h.translate_all()
    pat = h.pop(); perr = h.pop(); at = h.pop(); err = h.pop()
    assert h.pop() <= PW, 'the records have grown past their area'
    return (err, at if err else None), (perr, pat if perr else None), h
