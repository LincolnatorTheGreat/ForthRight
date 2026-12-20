"""Run the HAL-written Law 1 checker (law1.hal, draft 1) inside the HAL model,
on the emission log of a program, and read back its results."""
from hal_model import hx
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from hal_model import HAL, run, LOG_LO, SYSVARS
from stack_check import Diverges

CHECKER = open(_HERE + '/law1.hal').read()
BUF, ST, IN, OUT = 0x40000, 0x20000, 0x21000, 0x22000
CODES = {1: 'paths leave different stack depths', 2: 'loop changes the stack depth',
         3: 'non-tail self-call', 4: "'X'", 5: 'unknown word',
         6: 'but body does', 7: 'but body needs'}

def rd(h, a): return int.from_bytes(h.mem[a:a + 4], 'little')

_loaded = None
def checker():
    """A fresh model with the checker loaded (translation cached for speed)."""
    global _loaded
    if _loaded is None:
        _loaded = HAL(CHECKER); _loaded.translate_all()
    import copy
    return copy.deepcopy(_loaded)

def hal_check_log(prog_model):
    """Check the emission log of an already-translated program."""
    end = rd(prog_model, SYSVARS + 8)
    log = bytes(prog_model.mem[LOG_LO:end])
    h = checker()
    h.mem[BUF:BUF + len(log)] = log
    h.inp += ' %s %s rr' % hx(BUF, len(log) // 4); h.translate_all()
    ndefs = rd(prog_model, SYSVARS + 12)
    words = {}
    for n in range(ndefs):
        st = rd(h, ST + 4 * n)
        words[n] = (rd(h, IN + 4 * n), rd(h, OUT + 4 * n)) if st == 1 else \
                   Diverges(rd(h, IN + 4 * n)) if st == 2 else None
    err = rd(h, 0x9024)
    return words, (err, rd(h, 0x9028) if err else None)

def hal_check(program_text):
    return hal_check_log(run(program_text))
