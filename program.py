"""One view of a translated program, built either from compiled code space or
from the translator's emission log. All the Python law checkers take this view,
so the same checks can be run on either source and the results compared.

A program is a list of words in definition order:
    {'key': ..., 'num': n, 'name': c or None, 'comment': text or None, 'ops': [...]}
ops are abstract-op tuples; references point at another word's key.
Its .decls holds the program-wide declarations (text), in order.
"""


class Program(list):
    """A list of words, plus the program-wide declarations."""
    decls = ()


def decls_of(prog):
    """Every declaration text that may hold program-wide facts: the words'
    own declarations and the program-wide ones."""
    return [w['comment'] for w in prog if w.get('comment')] + list(getattr(prog, 'decls', ()))
from hal_model import (hx, lit, SIMPLE, OPCODES, LOG_LO, SYSVARS, LOG_DEF, LOG_NOTE, LOG_OP, LOG_LIT,
                       LOG_CALL, LOG_TJ, LOG_TJZ, LOG_END, LOG_ADDR, CODEBASE)


def label(w):
    return w['name'] if w['name'] else 'D%d' % w['num']


def from_code(h):
    """Words read straight out of the model's code space (keys = entry addresses)."""
    defs = sorted(h.defs, key=lambda x: x['entry'])
    bounds = [x['entry'] for x in defs] + [h.here('main')]
    prog = Program()
    for n, d in enumerate(defs):
        ops = h.code[bounds[n] - CODEBASE:bounds[n + 1] - CODEBASE]
        prog.append({'key': d['entry'], 'num': n, 'name': d['name'],
                     'comment': d['comment'], 'ops': list(ops)})
    prog.decls = list(h.decls)
    return prog


def rd(h, a): return int.from_bytes(h.mem[a:a + 4], 'little')


def from_log(h):
    """Words read back from the emission log in data memory (keys = def numbers).
    The log has no names (2026-12-23); a word's name, if any, comes from the
    translator's dictionary, which the model keeps as h.defs."""
    names = [d['name'] for d in getattr(h, 'defs', ())]
    end = rd(h, SYSVARS + 8)
    prog, a, w = Program(), LOG_LO, None
    prog.decls = []
    while a < end:
        c = rd(h, a); a += 4
        kind, pay = c & 0xF0000000, c & 0x0FFFFFFF
        if kind == LOG_DEF:
            n = pay
            w = {'key': n, 'num': n, 'name': names[n] if n < len(names) else None, 'comment': None, 'ops': []}
            prog.append(w)
        elif kind == LOG_NOTE:
            b = b''.join(rd(h, a + 4 * i).to_bytes(4, 'little') for i in range((pay + 3) // 4))
            text = b[:pay].decode(); a += 4 * ((pay + 3) // 4)
            if w is None: prog.decls.append(text)      # outside any definition
            else: w['comment'] = text
        elif kind == LOG_OP: w['ops'].append((OPCODES[pay],))
        elif kind == LOG_LIT: w['ops'].append(('lit', rd(h, a))); a += 4
        elif kind == LOG_ADDR: w['ops'].append(('addr', pay))
        elif kind == LOG_CALL: w['ops'].append(('call', pay))
        elif kind == LOG_TJ: w['ops'].append(('tj', pay))
        elif kind == LOG_TJZ: w['ops'].append(('tjz', pay))
        elif kind == LOG_END: w['ops'].append(('ret',)); w = None
        else: raise ValueError('bad log cell %#x at %#x' % (c, a - 4))
    return prog


NAME2CHAR = {v: k for k, v in SIMPLE.items()}


def seeHAL(prog, num=None):
    """Render words back to HAL text. A reference whose target's name is later
    reused, or which has no name, is written as  <name>#n  so it stays unambiguous
    (that text is for reading, not for re-translating)."""
    last = {}
    for w in prog:
        if w['name']: last[w['name']] = w['num']
    by_key = {w['key']: w for w in prog}
    def ref(k):
        t = by_key[k]
        if t['name'] and last[t['name']] == t['num']: return t['name']
        return '%s#%d' % (t['name'] or 'D', t['num'])
    out = []
    for w in prog if num is None else [prog[num]]:
        s = [':' + w['name'] if w['name'] else 'D( unnamed #%d )' % w['num']]
        if w['comment'] is not None: s.append('([ %s ])' % w['comment'].strip())
        for op in w['ops']:
            k = op[0]
            if k == 'lit': s.append(lit(op[1]))
            elif k == 'addr': s.append("'" + ref(op[1]))
            elif k == 'call': s.append(ref(op[1]))
            elif k == 'tj': s.append('J' + ref(op[1]))
            elif k == 'tjz': s.append('U' + ref(op[1]))
            elif k == 'ret': s.append(';')
            else: s.append(NAME2CHAR[k])
        out.append(' '.join(s))
    return '\n'.join(out)
