"""A disk cache for translated HAL systems, shared by every test process.

Compiling ForthRight, decl.fs, law2.fs and friends inside the Python model takes
minutes on one core, and every fuzzer shard and test used to do it again.
translated(text) returns a model that has translated `text`, loading it from
.cache/ when an identical build exists. The key covers the text and the
model's own source, so a change to either builds afresh. When several shards
start at once, a lock lets one of them build while the others wait, then
they all load its result.
"""
import os, pickle, hashlib, fcntl
_HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(_HERE, '.cache')
_MODEL = open(os.path.join(_HERE, 'hal_model.py'), 'rb').read()


def translated(text):
    from hal_model import HAL
    key = hashlib.sha256(_MODEL + b'\0' + text.encode()).hexdigest()[:32]
    os.makedirs(DIR, exist_ok=True)
    path = os.path.join(DIR, 'hal-%s.pkl' % key)
    with open(path + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.exists(path):
            try:
                with open(path, 'rb') as f: return pickle.load(f)
            except Exception:
                pass                              # a damaged file: build again
        h = HAL(text); h.translate_all()
        tmp = path + '.%d.tmp' % os.getpid()
        with open(tmp, 'wb') as f: pickle.dump(h, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, path)
        return h
