"""Helpers for writing the native bootstrap's sources: the templates for each
HAL operation (from rv_emit.py's EMIT), used by gen_seed.py and test_seed.py,
and canon(), which turns $hex shorthand into HAL's literal form.

A development tool only. Nothing in the build chain runs it.
"""
import re
from hal_model import SIMPLE, OPCODES, RETIRED, TRANSLATION, op_prefixes
from rv_emit import EMIT
from rv32 import assemble


def hx(v): return '$%x' % (v & 0xFFFFFFFF)


# Operations the translator does itself: the template is a call, its target set by ti
CALLED = ['key', 'emitc', 'comma', 'sysvars', 'defn', 'complit', 'compref', 'compchar', 'note']
EXTRA = [(56, 'lit'), (58, 'call'), (59, 'tj'), (60, 'tjz'), (61, 'ret'), (62, 'entry')]


def lines_for(op):
    if op in CALLED or op == 'call': return ['jal x1, 0']
    return [l.format(n=0, t=0) for l in EMIT[op]]


def words(lines):
    code, _ = assemble('\n'.join(lines), 0)
    return [int.from_bytes(code[i:i + 4], 'little') for i in range(0, len(code), 4)]


def canon(text):
    """$hex shorthand -> the HAL literal form: $ and 8 digits, J..O for 10..15."""
    def one(m):
        v = int(m.group(1), 16)
        return '$' + ''.join('0123456789JKLMNO'[(v >> s) & 15] for s in range(28, -4, -4))
    return re.sub(r'\$([0-9a-f]{1,8})(?![0-9A-Za-z])', one, text)
