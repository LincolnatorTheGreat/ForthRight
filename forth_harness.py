"""Run Forthright source through HALforth (inside the HAL model) and hand the
compiled Forth words -- only those, not HALforth's own HAL -- to the law checkers."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from hal_model import HAL, stack, SYSVARS
from program import from_log

HALFORTH = open(_HERE + '/halforth.hal').read()
PRIMS = open(_HERE + '/prims.fs').read()

def _stage_a_size():
    """How many definitions HALforth itself makes (its main loop simply returns
    when there is no Forth source after it)."""
    h = HAL(HALFORTH); h.translate_all()
    return len(h.defs)

STAGE_A_DEFS = _stage_a_size()

def forth(src, prims=True):
    """HALforth followed by Forth source: one input stream, as on a real system."""
    h = HAL(HALFORTH + (PRIMS if prims else '') + src)
    h.translate_all()
    h.forth_first = STAGE_A_DEFS
    return h

_snap = {}


def forth_on(base, src):
    """Same as forth(base + ' ' + src), but HALforth, the primitives and `base`
    are compiled once and the result is copied for every call. HALforth's main
    loop returned at the end of `base`; clearing its end-of-input flag and
    calling it again (`aa`, the last word of HALforth) reads `src` as Forth,
    exactly as if it had followed in the same stream."""
    import copy
    if base not in _snap:
        from build_cache import translated               # shared on disk by every process
        h0 = translated(HALFORTH + PRIMS + base)
        h0.forth_first = STAGE_A_DEFS
        _snap[base] = h0
    if len(src) > 2000:                                   # a whole source file: cached on disk too
        import pickle, hashlib, os, fcntl
        from build_cache import DIR, _MODEL
        key = hashlib.sha256(_MODEL + b'\0' + (HALFORTH + PRIMS + base + '\0' + src).encode()).hexdigest()[:32]
        os.makedirs(DIR, exist_ok=True)
        path = os.path.join(DIR, 'forth-%s.pkl' % key)
        with open(path + '.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if os.path.exists(path):
                with open(path, 'rb') as f: return pickle.load(f)
            h = _compile_on(base, src)
            tmp = path + '.%d.tmp' % os.getpid()
            with open(tmp, 'wb') as f: pickle.dump(h, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, path)
            return h
    return _compile_on(base, src)


def _compile_on(base, src):
    import copy
    h = copy.deepcopy(_snap[base])
    h.st32(0x70014, 0)
    h.inp += ' aa ' + src
    h.translate_all()
    return h


def forth_words(h):
    """Program view of the words compiled from Forth source (prims and user),
    named by their Forth names when known."""
    prog = [w for w in from_log(h) if w['num'] >= h.forth_first]
    names = dictionary_names(h)
    for w in prog:
        w['fname'] = names.get(w['num'])
        w['name'] = w['fname']                # law messages use the Forth name
    return prog

def dictionary_names(h):
    """def number -> Forth name, read from HALforth's dictionary in memory."""
    rd = lambda a: int.from_bytes(h.mem[a:a + 4], 'little')
    addr2num = {a: n for a, n in h.addr2def.items()}
    out, en = {}, rd(0x70004)
    while en:
        xt, ln = rd(en + 4), rd(en + 0x14)
        if xt in addr2num:
            out.setdefault(addr2num[xt], bytes(h.mem[en + 0x18:en + 0x18 + ln]).decode())
        en = rd(en)
    return out

def signed(h):
    return [x - (1 << 32) if x >> 31 else x for x in stack(h)]
