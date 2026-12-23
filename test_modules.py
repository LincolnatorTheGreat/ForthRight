"""Modules (forthright.fs, last section; decided 2026-12-22 and 2026-12-23).

MODULE name ... END-MODULE: a module's own tree, explicit exports, explicit
imports that aren't passed on, the enclosing module's words visible inside,
and UNLOAD of the newest module only, giving back its name, code and data."""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from forth_harness import forth_on, signed

B = open(_HERE + '/forthright.fs').read()


def run(src):
    h = forth_on(B, src)
    return signed(h), ''.join(h.out)


def ok(src, want):
    got, out = run(src)
    assert (got, out) == (want, ''), (src, got, out)


def refused(src, name, want=None):
    got, out = run(src)
    assert out == '? %s\n' % name, (src, out)
    if want is not None: assert got == want, (src, got)


M1 = 'MODULE m1 : in1 ([ -- n ]) 1 ; : ex1 ([ -- n ]) in1 2 + ; export END-MODULE '
ok(M1 + 'IMPORT m1 ex1', [3])                                     # an export, through an import
refused(M1 + 'IMPORT m1 in1', 'in1')                              # an internal is released at the end
refused(M1 + 'ex1', 'ex1')                                        # not imported: not visible
# an import is not passed on: m2 imports m1, but importing m2 gives only m2's exports
M2 = 'MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE MODULE m2 IMPORT m1 : uu ([ -- n ]) ex1 10 + ; export END-MODULE '
ok(M2 + 'IMPORT m2 uu', [13])
refused(M2 + 'IMPORT m2 ex1', 'ex1')
# the enclosing module's words are visible inside, and modules nest
ok(': sq ([ a -- b ]) dup * ; MODULE m1 : ex1 ([ -- n ]) 7 sq ; export END-MODULE IMPORT m1 ex1', [49])
ok('MODULE m1 : ex1 ([ -- n ]) 3 ; export MODULE m3 : ww ([ -- n ]) ex1 1 + ; export END-MODULE '
   'IMPORT m3 ww END-MODULE IMPORT m1 ex1', [4, 3])
# control structures inside a module: their helper parts are unlinked from the module's tree
ok('MODULE m1 : ab ([ x -- y ]) dup 0 < IF 0 swap - THEN ; export '
   ': sum ([ n -- s ]) 0 swap FOR ([ s -- s ]) 1 + NEXT ; export END-MODULE IMPORT m1 -5 ab 4 sum', [5, 4])
# UNLOAD: the newest module goes, with its name, and its space is used again
ok('MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE UNLOAD m1 : zz ([ -- n ]) 9 ; zz', [9])
refused('MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE UNLOAD m1 ex1', 'ex1')
ok('MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE UNLOAD m1 '
   'MODULE m1 : ex1 ([ -- n ]) 4 ; export END-MODULE IMPORT m1 ex1', [4])
h = forth_on(B, 'MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE')
code, data = h.ld32(0x104), h.ld32(0x7000c)
h2 = forth_on(B, 'MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE UNLOAD m1 MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE')
assert (h2.ld32(0x7000c), len(h2.code)) == (data, len(h.code)), 'the same module again takes exactly the same space'
# UNLOAD refuses anything but the newest: something made after it, or a module still open
refused('MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE : yy ([ -- ]) ; UNLOAD m1', 'm1')
refused('MODULE m1 UNLOAD m1', 'm1')
# REEXPORT: m2 passes m1's exports on, so importing m2 gives both, and passing on chains
R2 = 'MODULE m1 : ex1 ([ -- n ]) 3 ; export END-MODULE MODULE m2 REEXPORT m1 : uu ([ -- n ]) ex1 10 + ; export END-MODULE '
ok(R2 + 'IMPORT m2 uu ex1', [13, 3])
ok(R2 + 'MODULE m3 REEXPORT m2 END-MODULE IMPORT m3 ex1 uu', [3, 13])
refused(R2 + 'MODULE m3 IMPORT m2 END-MODULE IMPORT m3 ex1', 'ex1')      # m3 imports m2 without passing it on
# a module may shadow a name it doesn't own; never one it already has
ok('MODULE m1 : dup ([ a -- a a ]) 99 ; export END-MODULE 5 dup '
   'MODULE m2 IMPORT m1 : t ([ a -- a b ]) dup ; export END-MODULE IMPORT m2 6 t', [5, 5, 6, 99])   # imports before the enclosing module
ok('MODULE m1 : dup ([ a -- a a ]) 99 ; export END-MODULE IMPORT m1 6 dup', [6, 6])        # a module's own words before its imports
refused('MODULE m1 : zz ([ -- ]) ; : zz ([ -- ]) ; END-MODULE', 'zz')
# module 0: HAL's spellings, only where imported; its < is unsigned, ForthRight's signed
refused('5 6 L&', 'L&')
ok('MODULE m1 IMPORT HAL : an ([ a b -- c ]) L& ; export : lt ([ a b -- f ]) < ; export END-MODULE '
   'IMPORT m1 12 10 an -1 1 lt -1 1 <', [8, 0, 1])
ok('MODULE m1 IMPORT HAL : sv ([ -- a ]) T$ ; export END-MODULE IMPORT m1 sv', [0x100])     # T$ in a raw body
# the log records modules as program-wide declarations, which the reference declaration table reads
import decl_table as _dt
h = forth_on(B, 'MODULE m1 : ex1 ([ -- n ]) 3 ; export : in1 ([ -- ]) ; END-MODULE UNLOAD m1')
pw = [text.split() for at, owner, off, text in _dt.notes(_dt.log_cells(h)) if owner is None]
assert pw[-4:] == [['module'], ['export'], ['end-module'], ['unload']], pw[-4:]
_dt.Table(_dt.log_cells(h))
print('modules: exports through imports only, internals released, imports not passed on, nesting, '
      'helpers inside modules, REEXPORT, shadowing, module 0 (HAL), UNLOAD of the newest only, its space used again; the log records them')
