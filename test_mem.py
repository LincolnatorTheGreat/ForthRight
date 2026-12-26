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

# ---- M4: arenas -------------------------------------------------------------
AH = ('([ @$3000..$3007:var @$2000..$203f:arena ]) $00002040 $00003000 ! ([ range xp $2000..$2040 cell ]) '
      '([ @$3000:xp @$3000:=$2040 ])  $00002140 $00003004 ! ([ @$3004:0..$ffffffff @$3004:=$2140 ])  '
      ':gp ([ x -- | part ]) { $00003000 Sx } $00003000 Sx ;  :gd ([ x -- | part ]) _ ;  '
      ':pg ([ x -- ]) $00003000 @ $00002008 < Ugp Jgd ;  ')
cases4 = [
    # descriptor stores: lit D ! while the arena is out, meeting its rule; the path then knows the pointer
    (':rl ([ -- ]) $00002040 $00003000 ! ;', None),
    (':rl ([ -- ]) $00002044 $00003000 ! ;', (7, 3, 18)),
    (':rl ([ -- ]) $00003000 Sx $00002040 $00003000 ! $00003000 Sx ;', (7, 3, 32)),
    (':rl ([ -- ]) $00002040 $00003000 $00000000 + ! ;', (7, 3, 32)),          # not the literal form
    (':rl ([ x -- ]) $00002008 $00003000 ! { $00003000 Sx } $00003000 Sx ;', None),
    # a callee's descriptor store: the caller forgets the pointer
    (':st ([ -- ]) $00002004 $00003000 ! ;  :rl ([ x y -- ]) $00002040 $00003000 ! st { { $00003000 Sx } } $00003000 Sx ;',
     (7, 4, 29)),
    # an arena's cells: no access while it is in; a load while out needs a live item
    (':rd ([ -- ]) $00003000 Sx $00002000 @ _ $00003000 Sx ;', (8, 3, 48)),
    (':rd ([ -- x ]) $00002000 @ ;', (8, 3, 49)),
    (':rd ([ -- x ]) $00002038 $00003000 ! $00002038 @ ;', None),
    (':rd ([ -- x ]) $00002038 $00003000 ! $00002034 @ ;', (8, 3, 49)),
    (':rd ([ -- ]) $00000005 $00002000 ! ;', None),                              # a free cell, stored
    # P + c: live by the pointer's identity
    (':ok ([ p -- x | part ]) _ $00000000 ;  :rd ([ -- x ]) $00003000 @ " $00002038 < Uok $00000004 + @ ;', None),
    (':ld ([ a -- x | part ]) @ ;  :rd ([ -- x ]) $00003000 @ $00000004 - " $00002000 < Uld _ $00000000 ;', (8, 4, 49)),
    # index-typed cells
    ('([ @$2100..$210f:buffer @$2110:var @$2110:index $2100 @$2110:=0 ]) :ix ([ -- ]) $00000003 $00002110 ! ;', None),
    ('([ @$2100..$210f:buffer @$2110:var @$2110:index $2100 @$2110:=0 ]) :ix ([ -- ]) $00000004 $00002110 ! ;', (7, 3, 18)),
    ('([ @$2100..$210f:buffer @$2110:var @$2110:index $2100 @$2110:=0 ]) :ix ([ -- x ]) $00002110 @ ;', None),
    ('([ @$2110:var @$2110:index $5000 @$2110:=0 ]) :ix ([ -- ]) ;', (2, 0, 50)),
]
for c, want in cases4:
    got = judged(AH + c)
    assert (got[:3] if got else None) == want, (c, got, want)
# the loaded index is 0..3: its summary says so
h4 = run(AH + '([ @$2100..$210f:buffer @$2110:var @$2110:index $2100 @$2110:=0 ]) :ix ([ -- x ]) $00002110 @ ;')
r4 = RH.model(h4); RH.boot(h4)
assert r4.summary(3)[0][0][:2] == (0, 3), r4.summary(3)
# ForthRight writes index name as the address the constant gives
h = forth_on(B, '0 32 BUFFER: nodes ([ index nodes ])')
Tb = DT.Table(log_cells(h))
ix = [tg for r in Tb.pw for tg in r[3] if tg[0] == 21]
assert ix and ix[-1][3] == ix[-1][1], ix
print('mem: M4 descriptor stores, arena cells (48, 49), P + c, and index cells (50) agree with the oracles '
      'on %d hand cases' % len(cases4))

# ---- M5: the innermost region decides ---------------------------------------
cases5 = [
    # a module's variable inside data space declared as one memory region of module 0
    ('([ @$2000..$20ff:memory ]) ([ module ]) ([ @$2010:var ]) :ww ([ -- ]) %s ; ([ end-module ])' % ST(0x2010), None),
    ('([ @$2000..$20ff:memory ]) ([ module ]) ([ @$2010:var ]) :ww ([ -- ]) %s ; ([ end-module ])' % ST(0x2014), (8, 0, 40)),
    ('([ @$2000..$20ff:memory ]) ([ module ]) ([ @$2010:var ]) ([ end-module ]) :ww ([ -- ]) %s ;' % LD(0x2010), (8, 0, 41)),
    ('([ @$2000..$20ff:memory ]) ([ module ]) ([ @$2010:var ]) ([ end-module ]) :ww ([ -- ]) %s ;' % LD(0x2014), None),
    # overlap without nesting: refused
    ('([ @$2000..$2007:buffer @$2004..$200b:buffer ]) :ww ([ -- ]) %s ;' % LD(0x2004), (8, 0, 39)),
    ('([ @$2000..$2007:buffer @$2004..$200b:buffer ]) :ww ([ -- ]) %s ;' % LD(0x2000), None),
    # writes names the innermost region
    ('([ @$2000..$20ff:memory @$2010:var ]) :ww ([ -- | writes $2010 ]) %s ;' % ST(0x2010), None),
    ('([ @$2000..$20ff:memory @$2010:var ]) :ww ([ -- | writes $2010 ]) %s ;' % ST(0x2020), (8, 0, 44)),
]
for c, want in cases5:
    got = judged(c)
    assert (got[:3] if got else None) == want, (c, got, want)
print('mem: M5 nested regions, the innermost deciding, agree with the oracles on %d hand cases' % len(cases5))

# ---- M5: in R/S, an address-in-region rule ------------------------------------
BUF = '([ @$2000..$203f:buffer ]) '
cases6 = [
    (BUF + ':ww ([ p:in $2000/16 -- ]) @ _ ;', None),                                 # p .. p+3 inside
    (BUF + ':ww ([ p:in $2000/16 -- ]) %s + @ _ ;' % L(12), None),                    # the item's last cell
    (BUF + ':ww ([ p:in $2000/16 -- ]) %s + @ _ ;' % L(16), (8, 0, 39)),              # past the last item
    (BUF + ':ww ([ p:in $2004 -- ]) @ _ ;', None),                                    # any address in it names it
    ('([ @$3000:var ]) :ww ([ p:in $2000 -- ]) _ ;', (2, 0, 51)),                     # in no region
    ('([ @$2000..$2007:buffer ]) :ww ([ p:in $2000/16 -- ]) _ ;', (2, 0, 51)),        # smaller than S
    (':ww ([ p:in $2000 -- ]) _ ; :vv ([ -- ]) ; ([ @$2000..$203f:buffer ])', (2, 0, 51)),   # declared later
    (BUF + ':ww ([ p:in $2000/16 -- ]) @ _ ; :cc ([ -- ]) %s ww ;' % L(0x2030), None),  # a caller keeps it
    (BUF + ':ww ([ p:in $2000/16 -- ]) @ _ ; :cc ([ -- ]) %s ww ;' % L(0x2034), (7, 1, 12)),
    (BUF + ':ww ([ -- q:in $2000 ]) %s ;' % L(0x2010), None),                         # an output
    (BUF + ':ww ([ -- q:in $2000 ]) %s ;' % L(0x2040), (7, 0, 15)),
    ('([ @$0..$3f:buffer @$3000:var @$3000:in $0/16 @$3000:=0 ]) :ww ([ -- ]) %s @ %s + @ _ ;' % (L(0x3000), L(12)),
     None),                                                                          # a pointer variable
    ('([ @$0..$3f:buffer @$3000:var @$3000:in $0/16 @$3000:=0 ]) :ww ([ -- ]) %s @ %s + @ _ ;' % (L(0x3000), L(16)),
     (8, 0, 39)),
]
for c, want in cases6:
    got = judged(c)
    assert (got[:3] if got else None) == want, (c, got, want)
print('mem: M5 in R/S rules on items and variables agree with the oracles on %d hand cases' % len(cases6))

# ForthRight writes in name/S as the address the constant gives, on items and variables
h = forth_on(B, '0 32 BUFFER: nodes  nodes VARIABLE p ([ in nodes/16 ])  : f ([ q:in nodes/16 r:in nodes -- ]) drop drop ;')
assert ''.join(h.out).strip() == '', ''.join(h.out)
Tb = DT.Table(log_cells(h))
f = Tb.words[max(Tb.words)]
vr = [tg for r in list(Tb.words.values()) + Tb.pw for tg in r[3] if tg[0] == 6 and tg[5] == DT.INREG]
a = vr[-1][3]
assert vr[-1][4] == 16 and f[2] == [(a, 16, DT.INREG, 0), (a, 4, DT.INREG, 0)], (vr, f)
assert 'nosuch' in ''.join(forth_on(B, ': bad ([ q:in nosuch -- ]) drop ;').out)
print('mem: ForthRight writes in name/S as the address the name gives, on stack items and variables')
