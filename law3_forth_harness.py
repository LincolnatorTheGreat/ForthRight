"""Run the Forthright Law 3 checker (law3.fs) inside the HAL model on a
program's emission log, given Law 1's results, and read back its results;
and the same results from the Python prototype (term_check.py), in the same
form, for the cross-checks."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import copy, re
from hal_model import LOG_LO, SYSVARS
from stack_check import DIVERGES
from forth_harness import HALFORTH, PRIMS

B = open(_HERE + '/forthright.fs').read()
D = open(_HERE + '/decl.fs').read()
L3 = open(_HERE + '/law3.fs').read()
BUF, ST, IN, OUT = 0x58000, 0x50000, 0x51000, 0x52000
INDEX, RECS, PW, RNG = 0x60000, 0x62000, 0x6c000, 0x6d000
CLS, MEAS, RK, RC, RECN, NP, NL, FIN, OBL = (0x20000, 0x21000, 0x22000, 0x23000, 0x24000,
                                            0x25000, 0x26000, 0x27000, 0x28000)
DRIVER = '''
: l3-native ([ n -- derr err ew ]) dup dt-n ! $58000 dt-log !  $60000 dt-index ! $62000 dt-recs !
   $6c000 dt-pw ! $6d000 dt-rng !  decl-table dt-err @ swap
   tm-n ! $58000 tm-log !  law3 tm-err @ tm-errw @ ;
'''
_sys = None

def rd(h, a): return int.from_bytes(h.mem[a:a + 4], 'little')
def wr(h, a, v): h.mem[a:a + 4] = (v & 0xFFFFFFFF).to_bytes(4, 'little')


def system():
    """Forthright with decl.fs and law3.fs loaded (built once, copied for each run)."""
    global _sys
    if _sys is None:
        from build_cache import translated
        _sys = translated(HALFORTH + PRIMS + B + D + L3 + DRIVER)
        assert ''.join(_sys.out).strip() == '', 'loading law3.fs reported: ' + ''.join(_sys.out)
        assert _sys.ld32(0x7000c) < CLS, 'data space has grown into the Law 3 tables'
    return copy.deepcopy(_sys)


def load(h, prog_model, effects):
    end = rd(prog_model, SYSVARS + 8)
    log = bytes(prog_model.mem[LOG_LO:end])
    h.mem[BUF:BUF + len(log)] = log
    for n, e in effects.items():
        if e == DIVERGES: wr(h, ST + 4 * n, 2)
        else: wr(h, ST + 4 * n, 1); wr(h, IN + 4 * n, e[0]); wr(h, OUT + 4 * n, e[1])
    return len(log) // 4


def read(get, ndefs):
    """Results from memory (get(address) -> cell): per word, and obligations."""
    words = {k: tuple(get(t + 4 * k) for t in (CLS, MEAS, RK, RC, RECN, NP, NL)) for k in range(ndefs)}
    obl = [tuple(get(OBL + 4 + 16 * i + 4 * j) for j in range(4)) for i in range(get(OBL))]
    return words, obl


def forth_law3(prog_model, effects):
    """-> (words, obligations, (err, err_word or None)); words by definition
    number: (class, measure, rule, c, rec, needs slot + 1, needs limit)."""
    h = system()
    n = load(h, prog_model, effects)
    h.inp += (' aa %d l3-native ' % n)
    h.translate_all()
    err_word = h.pop(); err = h.pop(); derr = h.pop()
    assert derr == 0, ('the declaration table refused this program', derr)
    words, obl = read(lambda a: rd(h, a), rd(prog_model, SYSVARS + 12))
    return words, obl, (err, err_word if err else None)


# ---- the prototype's answer, in the same form ------------------------------------
ERRORS = [('stack inputs', 1), ("'X'", 2), ('unknown op', 3), ('is given, but input', 4),
          ('excuse loops', 7), ('needs a witness', 5), ('cannot show its loop ends', 6), ('its recursion needs a witness', 7),
          ('cannot show its recursion ends', 8), ('is too small: proven bound is 33', 9),
          ('calls or jumps to a word that may never finish', 10), ('may never finish', 11),
          ("is declared `forever`, but it can return", 12), ('but rec', 13),
          ('rec bound must be at least 1', 16), ('its measure is a formula', 17)]
CLASSES = {'ends': 0, 'may-end': 1, 'forever': 2}


def python_law3(h, prog):
    """-> (words, obligations, (err, err_word or None)), as forth_law3. The
    word of a 'rec below 1' error isn't named by the prototype: None."""
    from term_check import check, TermLawError
    from depth_check import DepthLawError
    from program import label
    from stack_check import program
    by_label = {label(w): w['num'] for w in prog}
    key2num = {w['key']: w['num'] for w in program(h)}
    try:
        info, obligations = check(h)
    except (TermLawError, DepthLawError) as e:
        msg = str(e)
        code = next((c for k, c in ERRORS if k in msg), None)
        assert code is not None, msg
        if code == 16: return None, None, (16, None)
        name = msg.split(': ', 1)[0]
        return None, None, (code, by_label[name])
    words = {}
    for key, r in info.items():
        rule = r['rule']
        rk, rc = (0, 0) if rule is None else (1, rule[1]) if rule[0] == 'sub' else (2, 0)
        needs = r.get('needs')
        words[key2num[key]] = (CLASSES[r['class']], r['measure'] or 0, rk, rc, r['rec'] or 0,
                               needs[0] + 1 if needs else 0, needs[1] if needs else 0)
    obl = []
    for s in obligations:
        m = re.match(r'(.*) -> (.*): argument (\d+) must be <= (\d+)', s)
        obl.append((by_label[m.group(1)], by_label[m.group(2)], int(m.group(3)), int(m.group(4))))
    return words, obl, (0, None)


def agree(py, fo):
    """The prototype and law3.fs agree: the same first error (and word, where
    the prototype names it), or, with no error, every word's results and the
    same obligations."""
    pw, po, perr = py
    fw, fob, ferr = fo
    if perr[0] or ferr[0]:
        return perr[0] == ferr[0] and (perr[1] is None or perr[1] == ferr[1])
    return pw == {k: fw[k] for k in pw} and po == fob
