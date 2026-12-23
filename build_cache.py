"""A disk cache for translated HAL systems, shared by every test process.

Compiling ForthRight, decl.fs, law2.fs and friends inside the Python model takes
minutes on one core, and every fuzzer shard and test used to do it again.
layered(part, part, ...) returns a model that has translated the parts in
order, loading each prefix from .cache/ when an identical build exists, so
only the parts from the first changed one onward are translated again. The
key of a layer covers every part up to it and the model's own source. When
several shards start at once, a lock per layer lets one of them build it
while the others wait, then they all load its result. A layered build is the
same model as translating the joined text (checked in test_build_cache.py).
"""
import os, pickle, hashlib, fcntl
_HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(_HERE, '.cache')
_MODEL = open(os.path.join(_HERE, 'hal_model.py'), 'rb').read()


def _load(path):
    try:
        with open(path, 'rb') as f: return pickle.load(f)
    except Exception:
        return None                               # missing or damaged: build again


def _save(h, path):
    tmp = path + '.%d.tmp' % os.getpid()
    with open(tmp, 'wb') as f: pickle.dump(h, f, protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, path)


def layered(*parts):
    """A model that has translated the parts in order, each after the last as
    if they were one text: after the first, HALforth's outer interpreter `aa`
    is started again on the next part. Every prefix is cached, so a change to
    the last file rebuilds only that file, and systems that share a prefix
    (ForthRight and decl.fs, say) share its build."""
    from hal_model import HAL
    os.makedirs(DIR, exist_ok=True)
    keys, k = [], hashlib.sha256(_MODEL).hexdigest()
    for t in parts:
        k = hashlib.sha256((k + '\0' + t).encode()).hexdigest()[:32]
        keys.append(k)
    paths = [os.path.join(DIR, 'layer-%s.pkl' % k) for k in keys]
    h, i = None, len(parts)
    while i > 0 and h is None:                    # the longest prefix already built
        i -= 1
        if os.path.exists(paths[i]): h = _load(paths[i])
    if h is None: i = -1
    for j in range(i + 1, len(parts)):
        with open(paths[j] + '.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)      # one process builds a layer, the rest wait
            g = _load(paths[j]) if os.path.exists(paths[j]) else None
            if g is None:
                if h is None: g = HAL(parts[j])
                else: g = h; g.st32(0x70014, 0); g.inp += ' halforth ' + parts[j]   # clear end-of-input, as forth_harness does
                g.translate_all()
                _save(g, paths[j])
            h = g
    return h


def translated(text):
    """The whole text as one layer; layered() is faster to rebuild."""
    return layered(text)
