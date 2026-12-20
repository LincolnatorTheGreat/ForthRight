"""rvemu.c, the fast RV32IM emulator, from Python: built on first use into
.cache/, then run on an ELF image. QEMU is the real target; this is for
workspaces without it.

    available()                      -> True if a C compiler is there
    run_elf(path, stdin=b'', limit=0) -> (output text, exit status)
"""
import os, shutil, subprocess, hashlib, fcntl
_HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(_HERE, 'rvemu.c')


def _binary():
    key = hashlib.sha256(open(SRC, 'rb').read()).hexdigest()[:16]
    d = os.path.join(_HERE, '.cache'); os.makedirs(d, exist_ok=True)
    exe = os.path.join(d, 'rvemu-' + key)
    with open(exe + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not os.path.exists(exe):
            cc = shutil.which('cc') or shutil.which('gcc') or shutil.which('clang')
            subprocess.run([cc, '-O2', '-o', exe + '.tmp', SRC], check=True)
            os.replace(exe + '.tmp', exe)
    return exe


def available():
    return any(shutil.which(c) for c in ('cc', 'gcc', 'clang'))


def run_elf(path, stdin=b'', limit=0, timeout=None):
    r = subprocess.run([_binary(), path] + ([str(limit)] if limit else []), input=stdin,
                       capture_output=True, timeout=timeout)
    text = r.stdout.decode('latin-1')
    if r.returncode in (100, 101):
        raise RuntimeError('rvemu: ' + r.stderr.decode() + text[-300:])
    return text, r.returncode
