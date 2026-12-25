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

A CERTIFICATE is (content hash, checker hash, Laws 1-4 results, what it cites).
Results for one word need only that word's body, its callees' certificates and,
if Law 4 used memory, the program-wide memory declarations; so checking is
incremental: a word whose hash, checker and cited memory declarations are
unchanged is not re-checked. The store is saved as a text file (Store.save).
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


CHECKER_FILES = ('stack_check.py', 'depth_check.py', 'term_check.py', 'range_check.py', 'mem_check.py',
                 'decl_table.py', 'program.py', 'hal_model.py', 'merkle.py', 'parts.py',
                 # the trusted checker itself: a change to it voids every certificate too
                 'forthright.fs', 'decl.fs', 'parts.fs', 'ivals.fs', 'nodes.fs', 'effects.fs', 'depth.fs',
                 'term.fs', 'mem.fs', 'run.fs', 'formula.fs')


def checker_hash():
    """Stand-in for the checker's own content hash: here, the source of the
    Python checkers, the declaration parser and the model they read. In the
    real system it is the checker words' Merkle hash."""
    h = hashlib.sha256()
    for f in CHECKER_FILES:
        h.update(f.encode() + b'\0' + open(_HERE + '/' + f, 'rb').read())
    return h.digest()


# ---- what a certificate cites ----------------------------------------------
# A certificate is about one content hash, and its results rest on four things:
#   1. the word's own declaration: inside the content hash already;
#   2. its callees' results: their content hashes are inside its own;
#   3. the program-wide memory rules and starting values, if Law 4 used memory
#      while checking it, an inline part it uses did, or any callee rests on
#      them: cited by hash, since they belong to no word's content, and a
#      callee's result can change with them while its hash stays the same;
#   4. the checker that produced it.
# It also lists its witnesses -- the claims in its declaration that the laws
# checked and built on -- so a reader can trace every result to what it relied on.

WITNESS_LAW = {'dec': 'Law 3: measure', 'rec': 'Law 2 and Law 3: recursion bound',
               'forever': 'Law 3: never returns', 'may-end': 'Law 3: may not return',
               'a:keep': 'Law 4: leaves A unchanged', 'part': 'ForthRight: part of a word'}


def witnesses(comment):
    """[(law, text)] for every claim in a declaration, in order."""
    if comment is None: return []
    from decl_table import tokens
    toks = tokens(comment)
    items, tags = (toks[:toks.index('|')], toks[toks.index('|') + 1:]) if '|' in toks else (toks, [])
    out = []
    for i, t in enumerate(items):
        if ':' in t and t != '--':
            side = 'output' if '--' in items and i > items.index('--') else 'input'
            out.append(('Law 4: %s rule' % side, t))
    i = 0
    while i < len(tags):
        t = tags[i]
        if t in ('dec', 'rec') and i + 1 < len(tags):
            out.append((WITNESS_LAW[t], t + ' ' + tags[i + 1])); i += 2; continue
        if t.startswith('A:'): out.append(('Law 4: rule on A', t))
        else: out.append((WITNESS_LAW.get(t, 'tag'), t))
        i += 1
    return out


def memory_hash(tab):
    """The hash of every program-wide memory rule and starting value."""
    from decl_table import MEM_RULE, MEM_START
    recs = sorted(tuple(x) for _, r in tab.records() for x in r[3] if x[0] in (MEM_RULE, MEM_START))
    h = hashlib.sha256(b'MEMD1')
    for r in recs:
        h.update(b''.join((int(v or 0) & 0xFFFFFFFFFFFFFFFF).to_bytes(8, 'little') for v in r))
    return h.digest()


def refs(w):
    return {op[1] for op in w['ops'] if op[0] in REF_TAG and op[1] != w['key']}


def callees(w, hashes):
    return sorted({hashes[op[1]] for op in w['ops'] if op[0] in REF_TAG and op[1] != w['key']})


# ---- the store ---------------------------------------------------------------
CERT_FORMAT = 'CERT1'


class Store(dict):
    """Content-addressed certificate store: (content hash, checker hash) ->
    certificate. Saved as a text file, one certificate per line, sorted, so two
    builds of the same program give byte-identical files.

    The store is a cache that speeds builds up; nothing in it is trusted on the
    target, which re-checks every word on load (merkle.md). On the host, a
    release build starts from an empty store."""

    def certificate(self, hsh, chash):
        return self.get((hsh, chash))

    def put(self, cert):
        self[(cert['hash'], cert['checker'])] = cert

    def save(self, path):
        import json
        lines = sorted(json.dumps(to_json(c), sort_keys=True, separators=(',', ':')) for c in self.values())
        with open(path, 'w') as f:
            f.write('FRSTORE1\n')
            for l in lines: f.write(l + '\n')

    @classmethod
    def load(cls, path):
        import json
        st = cls()
        with open(path) as f:
            if f.readline().strip() != 'FRSTORE1':
                raise ValueError('%s is not a Forthright certificate store' % path)
            for line in f:
                if line.strip(): st.put(from_json(json.loads(line)))
        return st


def to_json(c):
    from stack_check import Diverges
    def eff(e): return {'diverges': e.need} if isinstance(e, Diverges) else list(e)
    out = dict(c, hash=c['hash'].hex(), checker=c['checker'].hex(),
               effect=eff(c['effect']), peaks=list(c['peaks']))
    cit = dict(c['cites'], callees=[x.hex() for x in c['cites']['callees']],
               memory=c['cites']['memory'] and c['cites']['memory'].hex())
    out['cites'] = cit
    return out


def from_json(j):
    from stack_check import Diverges
    e = j['effect']
    c = dict(j, hash=bytes.fromhex(j['hash']), checker=bytes.fromhex(j['checker']),
             effect=Diverges(e['diverges']) if isinstance(e, dict) else tuple(e), peaks=tuple(j['peaks']))
    c['arenas'] = dict(j['arenas'], enters=list(j['arenas']['enters']))
    t = dict(j['term'])
    for k in ('rule', 'needs'):
        if t.get(k) is not None: t[k] = tuple(t[k])
    c['term'] = t
    r = dict(j['range']) if j['range'] is not None else None      # None: checked to Law 3 only
    if r is not None and 'outs' in r: r['outs'] = [tuple(v) for v in r['outs']]
    if r is not None and 'A' in r: r['A'] = tuple(r['A'])
    c['range'] = r
    c['cites'] = dict(j['cites'], callees=[bytes.fromhex(x) for x in j['cites']['callees']],
                      memory=j['cites']['memory'] and bytes.fromhex(j['cites']['memory']),
                      witnesses=[tuple(x) for x in j['cites']['witnesses']])
    return c


# ---- incremental checking ------------------------------------------------------
def _t(v):
    """A summary value as stored: lo hi tz; then 1 for a tagged unsigned, or 2
    and the signed interval for an s32."""
    return (v.lo, v.hi, v.tz) + ((2,) + tuple(v.s) if v.t == 's' else (1,) if v.t else ())


def _record(tab, key):
    """A word's declaration as the table reads it, RANGE names resolved: what
    a certificate rests on besides the text. JSON-shaped, to compare after a reload."""
    import json
    r = tab.words.get(key)
    return None if r is None else json.loads(json.dumps(r))


def _v(t):
    """A summary value: lo hi tz; then 1 for a tagged unsigned, or 2 and the
    signed interval for an s32."""
    from range_check import V, SV
    if len(t) > 4: return SV(t[4], t[5], t[2])
    v = V(t[0], t[1], t[2])
    if len(t) > 3: v.t = 'u'
    return v


def check_incremental(prog, store, chash=None, decls=None, machine=None, upto=4):
    """Check every word of prog in definition order against Laws 1-4, reusing
    certificates. Returns (hashes by key, certificates by key, number of words
    re-checked, obligations). Raises the first law violation, like the full
    checkers.

    A certificate is reused when its content hash and checker match and, if it
    cites the memory declarations, they are unchanged. The program-wide parts of
    Law 4 (memory rules covered by starting values, starting values true in
    memory, rec N bounds on inputs) are cheap and run on every build.

    upto=3 checks Laws 1-3 only, for programs written before Law 4; their
    certificates carry no Law 4 result, and a later full check adds it."""
    from range_check import prepare, check_one, RangeLawError
    chash = chash or checker_hash()
    tab = decls_for(decls if decls is not None else prog, StackLawError)   # read once for all laws
    mem = memory_hash(tab)
    from stack_check import ArenaUse
    hashes, certs = {}, {}
    effects, peaks, info, obligations = {}, {}, {}, []
    arenas = {}                                      # each word's ArenaUse, for re-entry checks
    rechecked = set()
    for w in prog:                                   # Laws 1-3
        key = w['key']
        hsh = content_hash(w, hashes)
        hashes[key] = hsh
        cert = store.certificate(hsh, chash)
        rec = _record(tab, key)
        if cert is not None and cert['cites'].get('record') != rec:
            cert = None                              # its declaration reads differently now: a RANGE changed
        if cert is None:
            rechecked.add(key)
            name = label(w)
            mine = []
            e = l1_word(w['ops'], name, key, tab.effect(key), effects, arenas)
            effects[key] = e
            p = l2_word(w['ops'], name, key, tab.tags(key), effects, peaks)
            peaks[key] = p
            t = l3_word(w['ops'], name, key, tab.tags(key), effects, info, mine)
            cert = {'format': CERT_FORMAT, 'hash': hsh, 'checker': chash, 'effect': e, 'peaks': p,
                    'arenas': {'enters': sorted(arenas[key].enters)},
                    'term': {k: v for k, v in t.items() if k != 'name'}, 'obligations': mine,
                    'range': None,
                    'cites': {'declaration': w['comment'], 'record': rec, 'witnesses': witnesses(w['comment']),
                              'callees': callees(w, hashes), 'memory': None}}
        effects[key] = cert['effect']; peaks[key] = cert['peaks']
        arenas[key] = ArenaUse(cert['arenas']['enters'])
        info[key] = dict(cert['term'], name=label(w))
        certs[key] = cert

    if upto < 4:
        for w in prog: store.put(certs[w['key']])
        return hashes, certs, len(rechecked), [o for w in prog for o in certs[w['key']]['obligations']]
    c = prepare(prog, tab, effects, info, machine, peaks, arenas)   # Law 4, program-wide part
    for w in prog:                                   # Law 4, word by word
        key, cert = w['key'], certs[w['key']]
        r = cert['range']
        if r is not None and (cert['cites']['memory'] is None or cert['cites']['memory'] == mem):
            if 'A' in r:                             # reuse: its summary stands in for a check
                c.sums[key] = {'outs': [_v(t) for t in r['outs']], 'A': _v(r['A']),
                               'back': [], 'keepsA': r['keepsA']}
        else:
            rechecked.add(key)
            one = check_one(c, key)
            r = {'checked': one['checked']}
            if key in c.sums:
                s_ = c.sums[key]
                r.update(outs=[_t(v) for v in s_['outs']],
                         A=_t(s_['A']),
                         keepsA=s_['keepsA'])
            r['obligations'] = sorted(c.obl_by.get(key, ()))
            # A word rests on the memory declarations if Law 4 used them in its own
            # check, or if any callee does: a callee's result can change with them
            # while its content hash stays the same.
            uses = key in c.mem_used or any(certs[k2]['cites']['memory'] is not None
                                            for k2 in refs(w))
            cert = dict(cert, range=r, cites=dict(cert['cites'], memory=mem if uses else None))
            certs[key] = cert
        store.put(cert)
        # Law 3's obligations (bounds on arguments) are discharged by Law 4 above;
        # what is left is Law 4's, for Law 5. Display names are as first checked.
        obligations += cert['range']['obligations'] if 'obligations' in cert['range'] else []
    return hashes, certs, len(rechecked), obligations

def check_model(h, store, chash=None):
    """Convenience: check a translated model through its emission log; the
    model is also the machine its starting values are read from."""
    return check_incremental(from_log(h), store, chash, machine=h)
