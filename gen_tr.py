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
CALLED = ['key', 'emitc', 'comma', 'sysvars', 'defn', 'complit', 'compref', 'compchar', 'note', 'rewind']
# The structural entries' opcode cells: numbers at the top, apart from the operations'
# (they once overlapped opcodes 56-59; the cell isn't read for them)
EXTRA = [(240, 'lit'), (241, 'call'), (242, 'tj'), (243, 'tjz'), (244, 'ret'), (245, 'entry')]


# Subroutine threading (2026-12-22, D9): every simple operation is a routine in the
# seed, and its entry is a call to it. Not exec: X calls through x1 itself, so as a
# routine it would lose its own return address; it stays inline.
from hal_model import SIMPLE as _SIMPLE
ROUTINED = sorted(set(_SIMPLE.values()) - set(CALLED) - {'exec'})
# A literal is a call to the seed's r_lit and the value after it: r_lit pushes the
# cell at its return address and returns past it.


def lines_for(op):
    if op in CALLED or op == 'call' or op in ROUTINED: return ['jal x1, 0']
    if op == 'lit': return ['jal x1, 0', '.word 0']   # a call to r_lit, then the value
    if op == 'ret': return ['jal x0, 0']             # a jump to r_ret, shared by every word
    return [l.format(n=0, t=0) for l in EMIT[op]]


def inline_lines(op):
    """An operation's inline form, where it differs from its entry's words: [] if none."""
    if op in ROUTINED or op in ('lit', 'ret'): return [l.format(n=0, t=0) for l in EMIT[op]]
    return []


def routine_lines(op):
    """An operation's routine: its template, then a return through x1."""
    return [l.format(n=0, t=0) for l in EMIT[op]] + ['jalr x0, 0(x1)']


def words(lines):
    code, _ = assemble('\n'.join(lines), 0)
    return [int.from_bytes(code[i:i + 4], 'little') for i in range(0, len(code), 4)]


def canon(text):
    """$hex shorthand -> the HAL literal form: $ and 8 digits, J..O for 10..15."""
    def one(m):
        v = int(m.group(1), 16)
        return '$' + ''.join('0123456789JKLMNO'[(v >> s) & 15] for s in range(28, -4, -4))
    return re.sub(r'\$([0-9a-f]{1,8})(?![0-9A-Za-z])', one, text)
