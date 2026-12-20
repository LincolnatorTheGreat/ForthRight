"""Grouping parts with their parent: reference implementation.

ForthRight tags each helper word it makes with  part . A part belongs to its
parent, the next definition in the log that isn't a part. This writes one
cell per definition: its parent's definition number, or its own number if
it isn't a part. It also checks the three rules that make it safe to analyse
a part only inside its parent:
    1  every part has a parent after it
    2  a part is used (called or jumped to) only from its own group: its
       parent, or another part of the same parent
    3  nothing takes a part's address, so X can never run it from elsewhere
parts.fs does the same in Forthright; crosscheck_parts.py compares them.
"""
import decl_table as d

PART = 5                                   # the tag key of  part  in the table
LOG_DEF, LOG_NOTE, LOG_LIT = 1, 2, 4
LOG_CALL, LOG_TJ, LOG_TJZ, LOG_ADDR = 5, 6, 7, 9
ERRORS = {1: 'a part with no parent after it',
          2: 'a part used from outside its group',
          3: "a part's address taken"}


class PartsError(Exception):
    """`at`: the definition the error is in; for codes 2 and 3 also `target`,
    the part it refers to, and `parent`, that part's parent."""
    def __init__(self, code, at, target=None, parent=None):
        self.code, self.at, self.target, self.parent = code, at, target, parent
        Exception.__init__(self, 'definition %s: %s' % (at, ERRORS[code]))


def is_part(table, k):
    r = table.words.get(k)
    return r is not None and any(t[0] == PART for t in r[3])


def group(table):
    """-> parent definition number for each definition, in order."""
    parent, pending = list(range(table.n)), []
    for k in range(table.n):
        if is_part(table, k): pending.append(k)
        else:
            for j in pending: parent[j] = k
            pending = []
    if pending: raise PartsError(1, pending[0])
    return parent


def references(cells):
    """Every reference in the log -> (the definition it's in, target, kind)."""
    i, cur = 0, None
    while i < len(cells):
        c = cells[i]; kind, pay = c >> 28, c & 0x0FFFFFFF
        if kind == LOG_DEF: cur = pay & 0xFFFFF
        elif kind == LOG_LIT: i += 1
        elif kind == LOG_NOTE: i += (pay + 3) // 4
        elif kind in (LOG_CALL, LOG_TJ, LOG_TJZ, LOG_ADDR): yield cur, pay, kind
        i += 1


def parents(table, cells):
    parent = group(table)
    for cur, t, kind in references(cells):
        if parent[t] == t: continue                   # not a part
        if kind == LOG_ADDR: raise PartsError(3, cur, t, parent[t])
        if parent[t] != parent[cur]: raise PartsError(2, cur, t, parent[t])
    return parent


def of_program(prog, tab):
    """The same, for a program view (words with ops) and its decl_table.Decls,
    as the Python checkers hold them -> {key: parent key}. Only references to
    words in the view are checked."""
    words = sorted(prog, key=lambda w: w['num'])
    parent, pending = {w['key']: w['key'] for w in words}, []
    for w in words:
        r = tab.words.get(w['key'])
        if r is not None and any(t[0] == PART for t in r[3]): pending.append(w['key'])
        else:
            for k in pending: parent[k] = w['key']
            pending = []
    if pending: raise PartsError(1, pending[0])
    for w in words:
        for op in w['ops']:
            t = op[1] if op[0] in ('call', 'tj', 'tjz', 'addr') else None
            if t is None or t not in parent or parent[t] == t: continue
            if op[0] == 'addr': raise PartsError(3, w['key'], t, parent[t])
            if parent[t] != parent[w['key']]: raise PartsError(2, w['key'], t, parent[t])
    return parent


def of(h):
    cells = d.log_cells(h)
    return parents(d.Table(cells), cells)
