"""Run the merged walker (walker.fs, the core: Value ranges) inside the HAL
model, or natively, on a program's emission log, given Law 1's results; and
read back its results."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import copy
from hal_model import LOG_LO, SYSVARS
from stack_check import DIVERGES
from forth_harness import HALFORTH, PRIMS

B = open(_HERE + '/forthright.fs').read()
D = open(_HERE + '/decl.fs').read()
A = open(_HERE + '/arcs.fs').read()
W = open(_HERE + '/walker.fs').read()
BUF, ST, IN, OUT = 0x58000, 0x50000, 0x51000, 0x52000
SUM = 0x20000
DRIVER = '''
: wk-native ([ n -- derr err ew ]) dup dt-n ! $58000 dt-log !  $60000 dt-index ! $62000 dt-recs !
   $6c000 dt-pw ! $6d000 dt-rng !  decl-table dt-err @ swap
   wk-n ! $58000 wk-log !  walker wk-err @ wk-errw @ ;
'''
ERRORS = {1: 'more than 64 inputs', 2: 'X', 3: 'unknown operation', 30: 'shift amount', 31: 'divisor',
          32: 'select flag', 33: 'misaligned', 34: 'call argument', 35: 'loop invariant', 36: 'A rule',
          37: 'output rule', 38: 'a:keep', 39: 'formula (Law 8)', 40: 'tables full', 41: 'arenas (not yet)',
          42: 'parts (not yet)', 43: 'more than 4 outputs', 44: 'table malformed', 45: 'no room',
          46: 'memory rules (not yet)', 4: 'dec N does not shrink', 5: 'no witness', 7: 'recursion witness',
          9: 'rec N below 33', 10: 'calls a word that may not finish', 12: 'forever, but returns',
          13: 'argument above a rec limit', 16: 'rec N below 1', 47: 'rec N bound not on the input rule',
          48: 'arithmetic may wrap (exact)'}
_sys = None
EXACT = _os.environ.get('FR_EXACT') == '1'      # stage D: + - * must fit their reading


def rd(h, a): return int.from_bytes(h.mem[a:a + 4], 'little')
def wr(h, a, v): h.mem[a:a + 4] = (v & 0xFFFFFFFF).to_bytes(4, 'little')


def system():
    global _sys
    if _sys is None:
        from build_cache import layered
        _sys = layered(HALFORTH + PRIMS, B, D, A, W + DRIVER)
        assert ''.join(_sys.out).strip() == '', 'loading walker.fs reported: ' + ''.join(_sys.out)
        assert _sys.ld32(0x7000c) < SUM, 'data space has grown into the walker tables'
    return copy.deepcopy(_sys)


def load(h, prog_model, effects):
    end = rd(prog_model, SYSVARS + 8)
    log = bytes(prog_model.mem[LOG_LO:end])
    h.mem[BUF:BUF + len(log)] = log
    for n, e in effects.items():
        if e == DIVERGES: wr(h, ST + 4 * n, 2); wr(h, IN + 4 * n, e.need); wr(h, OUT + 4 * n, 0)
        else: wr(h, ST + 4 * n, 1); wr(h, IN + 4 * n, e[0]); wr(h, OUT + 4 * n, e[1])
    return len(log) // 4


def summary(get, k, n_out):
    """Word k's outputs, top first, and A, as arcs (lo, hi, tz); whether A is kept;
    and Law 3: (class, measure, rule, c, rec, needs slot + 1, needs limit), as law3.fs."""
    base = SUM + 96 * k
    outs = [tuple(get(base + 12 * j + 4 * q) for q in range(3)) for j in range(n_out)]
    law3 = tuple(get(base + 64 + 4 * q) for q in range(7))
    return outs, tuple(get(base + 48 + 4 * q) for q in range(3)), get(base + 60), law3


def walk(prog_model, effects):
    """-> ((err, err_word or None), {def number: summary})."""
    h = system()
    n = load(h, prog_model, effects)
    h.inp += ' halforth %s%d wk-native ' % ('1 wk-exact ! ' if EXACT else '', n)
    h.translate_all()
    ew = h.pop(); err = h.pop(); derr = h.pop()
    assert derr == 0, ('the declaration table refused this program', derr)
    sums = {}
    for k, e in effects.items():
        if e == DIVERGES: sums[k] = summary(lambda a: rd(h, a), k, 0)
        elif e[1] <= 4: sums[k] = summary(lambda a: rd(h, a), k, e[1])
    return (err, ew if err else None), sums
