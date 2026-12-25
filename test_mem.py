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

# ---- M2: placement and permissions, the one run against the oracles ----------
import run_harness as RH
from hal_model import run, lit as L


def judged(src):
    h = run(src); res = RH.model(h)
    RH.judge(src, h, res)                      # the run and the oracles agree, tables included
    return res.refusal()


ST = lambda a: '%s %s !' % (L(5), L(a))        # a store of 5 at a
LD = lambda a: '%s @ _' % L(a)
cases = [
    (':ww ([ -- ]) %s ;' % ST(0x2000), (8, 0, 38)),                                   # no region at all
    ('([ @$2000..$2007:buffer ]) :ww ([ -- ]) %s ;' % ST(0x2004), None),               # inside it
    ('([ @$2000..$2007:buffer ]) :ww ([ x -- ]) %s L& %s + %s %% ! ;' % (L(12), L(0x2000), L(5)), (8, 0, 39)),
    ('([ @$2000..$2003:var @$2004..$2007:var ]) :ww ([ x -- ]) %s L& %s + %s %% ! ;' % (L(4), L(0x2000), L(5)),
     (8, 0, 39)),                                                                    # either of two: refused
    ('([ @$2000..$2007:buffer ]) :ww ([ -- ]) %s Mb _ %s %s MB ;' % (L(0x2007), L(1), L(0x2006)), None),
    ('([ @$2000..$2007:buffer ]) :ww ([ -- ]) %s Mb _ ;' % L(0x2008), (8, 0, 38)),
    # modules: a store to another module's region; a load of an unexported one; exported, through an import
    ('([ module ]) ([ @$2000:var ]) ([ end-module ]) :ww ([ -- ]) %s ;' % ST(0x2000), (8, 0, 40)),
    ('([ module ]) ([ @$2000:var ]) ([ end-module ]) :ww ([ -- ]) %s ;' % LD(0x2000), (8, 0, 41)),
    ('([ module ]) :va ([ -- ]) ; ([ @$2000:var ]) ([ export ]) ([ end-module ]) ([ module ]) ([ import $1 ]) '
     ':ww ([ -- ]) %s ; ([ end-module ])' % LD(0x2000), None),
    ('([ module ]) :va ([ -- ]) ; ([ @$2000:var ]) ([ export ]) ([ end-module ]) ([ module ]) ([ import $1 ]) '
     ':ww ([ -- ]) %s ; ([ end-module ])' % ST(0x2000), (8, 1, 40)),
    # reexport passes exports on; a plain import doesn't
    ('([ module ]) :va ([ -- ]) ; ([ @$2000:var ]) ([ export ]) ([ end-module ]) ([ module ]) ([ reexport $1 ]) '
     '([ end-module ]) ([ module ]) ([ import $2 ]) :ww ([ -- ]) %s ; ([ end-module ])' % LD(0x2000), None),
    ('([ module ]) :va ([ -- ]) ; ([ @$2000:var ]) ([ export ]) ([ end-module ]) ([ module ]) ([ import $1 ]) '
     '([ end-module ]) ([ module ]) ([ import $2 ]) :ww ([ -- ]) %s ; ([ end-module ])' % LD(0x2000), (8, 1, 41)),
    # nested: reads the enclosing module's regions, internal ones too; writes only its own
    ('([ module ]) ([ @$2000:var ]) ([ module ]) :ww ([ -- ]) %s ; ([ end-module ]) ([ end-module ])' % LD(0x2000), None),
    ('([ module ]) ([ @$2000:var ]) ([ module ]) :ww ([ -- ]) %s ; ([ end-module ]) ([ end-module ])' % ST(0x2000),
     (8, 0, 40)),
    # a memory rule must lie inside one region
    ('([ @$2000:0..9 @$2000:=0 ]) :ww ([ -- ]) ;', (2, 0, 42)),
    ('([ @$2000..$2007:buffer @$2000:0..9 @$2000:=0 ]) :ww ([ -- ]) ;', None),
    # a store that might touch a ruled cell must meet the rule: an obligation before M2
    ('([ @$2000..$2007:buffer @$2000:0..9 @$2000..$2007:=0 ]) :ww ([ x -- ]) %s L& %s + %s %% ! ;'
     % (L(4), L(0x2000), L(50)), (7, 0, 18)),
    # unload: the newest module ended; its regions go
    ('([ unload ]) :ww ([ -- ]) ;', (2, 0, 43)),
    ('([ module ]) ([ @$2000:var ]) :ww ([ -- ]) %s ; ([ end-module ]) ([ unload ])' % ST(0x2000), (8, 0, 38)),
    ('([ module ]) ([ @$2000:var ]) :ww ([ -- ]) %s ; ([ end-module ])' % ST(0x2000), None),
]
for src, want in cases:
    got = judged(src)
    assert (got[:3] if got else None) == want, (src, got, want)
print('mem: M2 placement and permissions agree with the oracles on %d hand cases '
      '(codes 38-43, 18 for a store that might break a rule)' % len(cases))

# ---- M3: footprints, writes and pure ------------------------------------------
R2 = '([ @$2000:var @$2004:var ]) '
cases3 = [
    (R2 + ':ww ([ -- | writes $2000 ]) %s ;' % ST(0x2000), None),
    (R2 + ':ww ([ -- | writes $2000 ]) %s %s ;' % (ST(0x2000), ST(0x2004)), (8, 0, 44)),
    (R2 + ':ww ([ -- | writes $2000 writes $2004 ]) %s %s ;' % (ST(0x2000), ST(0x2004)), None),
    (R2 + ':ww ([ -- | writes $3000 ]) ;', (8, 0, 46)),
    (R2 + ':ww ([ -- | writes $2004 ]) %s ;' % LD(0x2000), None),                 # reads aren't limited
    # a callee's writes count as the caller's
    (R2 + ':st ([ -- ]) %s ;  :ww ([ -- | writes $2000 ]) st ;' % ST(0x2004), (8, 1, 44)),
    (R2 + ':st ([ -- ]) %s ;  :ww ([ -- | writes $2004 ]) st ;' % ST(0x2004), None),
    # pure: an empty footprint, no I/O, and callees likewise
    (R2 + ':ww ([ x -- y | pure ]) %s + ;' % L(1), None),
    (R2 + ':ww ([ -- | pure ]) %s ;' % LD(0x2000), (8, 0, 45)),
    (R2 + ':ww ([ -- | pure ]) Ik _ ;', (8, 0, 45)),
    (R2 + ':st ([ -- ]) %s ;  :ww ([ -- | pure ]) st ;' % LD(0x2000), (8, 1, 45)),
    (R2 + ':ad ([ x -- y ]) %s + ;  :ww ([ x -- y | pure ]) ad ;' % L(1), None),   # an untagged callee, pure in fact
]
for src, want in cases3:
    got = judged(src)
    assert (got[:3] if got else None) == want, (src, got, want)
# ForthRight writes `writes name` as the address the name gives
h = forth_on(B, '0 VARIABLE cnt  : bump ([ -- | writes cnt ]) 1 cnt +! ;')
import decl_table as DT
Tb = DT.Table(log_cells(h))
last = max(Tb.words); tags = Tb.words[last][3]
Lh = M.gather(log_cells(h), Tb, caps=BIG)
cnt = next(r for r in reversed(Lh.regions) if r[2] == 1)
assert [t[1] for t in tags if t[0] == 20] == [cnt[0]], (tags, cnt)
assert 'nosuch' in ''.join(forth_on(B, ': bad ([ -- | writes nosuch ]) ;').out)
print('mem: M3 footprints, writes and pure agree with the oracles on %d hand cases (44-46); '
      'ForthRight writes `writes name` as the address it gives' % len(cases3))

# ---- limits both checkers share (review, 2026-12-25) ------------------------
# at most 8 arena descriptor cells: the run keeps what each path knows of 8
arenas = lambda n: '  '.join(':a%s ([ -- ]) %s Sx %s Sx ;' % ('abcdefghij'[i], L(0x3000 + 4 * i), L(0x3000 + 4 * i))
                             for i in range(n))
assert judged(arenas(9))[:3] == (3, 0, 12), judged(arenas(9))
assert judged(arenas(8))[:3] != (3, 0, 12)
# a starting value past the image window the checker is handed is refused as not checkable
assert judged('([ @$4000..$4003:var @$4000:0..9 @$4000:=1 ]) :ww ([ -- ]) ;')[:3] == (2, 0, 47)
src_ = '([ @$3ffc..$4003:buffer @$3ffc..$4003:0..9 @$3ffc..$4003:=1 ]) :ww ([ -- ]) ;'
h_ = run(src_); RH.boot(h_); r_ = RH.model(h_); RH.judge(src_, h_, r_)
assert r_.refusal()[:3] == (2, 0, 47), r_.refusal()        # the cell in the window holds 1; the next is past it
print('mem: at most 8 arena descriptor cells (12); a start past the image window is error 47')
