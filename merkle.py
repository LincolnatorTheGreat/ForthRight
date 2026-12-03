"""Merkle prototype: content hashes, certificates, incremental checking.

A word's CONTENT HASH is the full SHA-256 of its canonical record (32 bytes):
  - its HAL ops, in order, as fixed opcode numbers (never characters, so
    HAL characters can be reassigned without changing any hash);
  - each reference (call, J, U, tick) replaced, at its position, by the callee's
    content hash -- or by a fixed SELF marker when it refers to the word itself;
  - its stack-comment text, because declarations change what gets checked.
Left out: the display name and the definition number. So renaming or moving a
word keeps its identity; changing anything it depends on changes it.

The call structure is a DAG plus self-loops, so every hash is well-defined.

A CERTIFICATE is (content hash, law results, checker hash). Results for one
word need only that word's body plus its callees' certificates, so checking is
incremental: a word whose hash and checker are unchanged is not re-checked.
"""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import hashlib
from hal_model import OPCODE
from program import from_log, from_code, label
from stack_check import check_word as l1_word, StackLawError
from decl_table import decls_for
from depth_check import word_peaks as l2_word, DepthLawError
from term_check import check_word as l3_word, TermLawError

REF_TAG = {'call': b'C', 'tj': b'J', 'tjz': b'U', 'addr': b'A'}
NAME2CHAR = None


def canonical(w, hashes):
    """The exact bytes that are hashed for word w. hashes: callee key -> hash."""
    global NAME2CHAR
    if NAME2CHAR is None:
        from program import NAME2CHAR as N; NAME2CHAR = N
    out = [b'HALW1']
    if w['comment'] is None: out.append(b'n')
    else:
        t = w['comment'].encode(); out.append(b'N' + len(t).to_bytes(4, 'little') + t)
    for op in w['ops']:
        k = op[0]
        if k == 'lit': out.append(b'L' + (op[1] & 0xFFFFFFFF).to_bytes(4, 'little'))
        elif k in REF_TAG:
            tgt = op[1]
            out.append(REF_TAG[k] + (b'S' if tgt == w['key'] else b'H' + hashes[tgt]))
        elif k == 'ret': out.append(b'E')
        else: out.append(b'O' + bytes([OPCODE[k]]))   # opcode, not character
    return b''.join(out)


HASH_BYTES = 32       # the full SHA-256 (decided 2026-12-01). Truncation to 64 bits was dropped:
                      # a reused certificate trusts the hash, and 64 bits can be collided with
                      # about 2**32 work. Hashes live in the certificate store, not the image.


def content_hash(w, hashes):
    return hashlib.sha256(canonical(w, hashes)).digest()[:HASH_BYTES]


def checker_hash():
    """Stand-in for the checker's own content hash: here, the source of the
    Python checkers. In the real system it is the checker words' Merkle hash."""
    h = hashlib.sha256()
    for f in ('stack_check.py', 'depth_check.py', 'term_check.py', 'merkle.py'):
        h.update(open(_HERE + '/' + f, 'rb').read())
    return h.digest()


class Store(dict):
    """Content-addressed certificate store: content hash -> certificate."""


def check_incremental(prog, store, chash=None):
    """Check every word of prog in definition order, reusing certificates.
    Returns (hashes by key, certificates by key, number of words re-checked,
    obligations). Raises the first law violation, like the full checkers."""
    chash = chash or checker_hash()
    tab = decls_for(prog, StackLawError)            # declarations, read once for all laws
    hashes, certs = {}, {}
    effects, peaks, info, obligations = {}, {}, {}, []
    rechecked = 0
    for w in prog:
        key = w['key']
        hsh = content_hash(w, hashes)
        hashes[key] = hsh
        cert = store.get(hsh)
        if cert is None or cert['checker'] != chash:
            rechecked += 1
            name = label(w)
            mine = []
            e = l1_word(w['ops'], name, key, tab.effect(key), effects)
            effects[key] = e
            p = l2_word(w['ops'], name, key, tab.tags(key), effects, peaks)
            peaks[key] = p
            t = l3_word(w['ops'], name, key, tab.tags(key), effects, info, mine)
            cert = {'hash': hsh, 'checker': chash, 'effect': e, 'peaks': p,
                    'term': {k: v for k, v in t.items() if k != 'name'},
                    'obligations': mine}
            store[hsh] = cert
        # results come from the certificate either way
        effects[key] = cert['effect']; peaks[key] = cert['peaks']
        info[key] = dict(cert['term'], name=label(w))
        obligations += cert['obligations']     # display names are as first checked
        certs[key] = cert
    return hashes, certs, rechecked, obligations


def check_model(h, store, chash=None):
    """Convenience: check a translated model through its emission log."""
    return check_incremental(from_log(h), store, chash)
