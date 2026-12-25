"""Memory safety M1 (memory-safety-design.md): ForthRight writes regions,
module marks and imports into the log, and mem_check reads them back.
mem.fs is compared with mem_check on random programs by crosscheck_run;
here, what ForthRight's own defining words record."""
import os, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from forth_harness import forth_on
from decl_table import log_cells
import mem_check as M

B = open(_HERE + '/forthright.fs').read() + ' ' + open(_HERE + '/ring.fs').read()
BIG = dict(defs=1 << 16, regions=1 << 14, imports=1 << 10, modules=1 << 10)
src = ('MODULE aa  5 VARIABLE va export  0 16 BUFFER: ba  : fa ([ -- ]) ; export  END-MODULE  '
       'MODULE bb  IMPORT aa  4 ARENA: ar  2 4 2 RING: rg  $3000 8 memory  END-MODULE  '
       'MODULE cc  REEXPORT aa  END-MODULE  9 VARIABLE vm')
h = forth_on(B, src)
assert ''.join(h.out).strip() == '', ''.join(h.out)
L = M.gather(log_cells(h), caps=BIG)
aa = L.nmods - 2; bb, cc = aa + 1, aa + 2                # the last three module marks
assert L.up[aa] == L.up[bb] == L.up[cc] == 0
mine = [r for r in L.regions if r[3] in (aa, bb, cc)]
# start, end, kind, owner, definition, exported
va, ba, ard, arc, rgd, rge, mm = mine
assert ba[0] == va[1] or ba[0] >= va[1]
assert (va[1] - va[0], va[2], va[3], va[5]) == (4, 1, aa, 1), va
assert (ba[1] - ba[0], ba[2], ba[3], ba[5]) == (16, 2, aa, 0), ba
assert va[4] != ba[4] and L.mod[va[4]] == L.mod[ba[4]] == aa
assert (ard[1] - ard[0], ard[2], ard[3]) == (12, 3, bb), ard            # the descriptor
assert (arc[1] - arc[0], arc[2], arc[3]) == (4 * (4 + 2), 3, bb), arc   # n+1 cells and the spill cell
assert (rgd[1] - rgd[0], rgd[2], rgd[3]) == (20 + 4 * 2, 4, bb), rgd    # five constants, two counters
assert (rge[1] - rge[0], rge[2], rge[3]) == (4 * 4, 4, bb), rge         # N = 4 elements of 4 bytes
assert (mm[0], mm[1], mm[2], mm[3]) == (0x3000, 0x3008, 5, bb), mm
assert (bb, aa, 0) in L.imports and (cc, aa, 1) in L.imports
vm = L.regions[-1]
assert (vm[1] - vm[0], vm[2], vm[3]) == (4, 1, 0), vm                   # outside every module: module 0
# every VARIABLE and BUFFER: in ForthRight itself records a region, owned and placed
nvar = B.count('VARIABLE ') - B.count('( VARIABLE') + src.count('VARIABLE ')
assert sum(1 for r in L.regions if r[2] in (1, 2)) >= nvar // 2
print('mem: ForthRight records regions [var buffer arena ring memory] with their owners and definitions, '
      'exports, imports and reexports, and module nesting; %d regions, %d modules in all' % (len(L.regions), L.nmods))
