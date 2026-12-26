( run.fs -- the run, the one-run checker. See run-design.md.

  One pass over each word's operations, in log order, on the nodes of
  nodes.fs: a stack of values, each an operation and its operands with an
  interval from ivals.fs, interned so equal expressions are one node. Every
  law is served by this one run [decided 2026-12-24]: at each item of the
  word being checked the run calls the law modules' hooks, se-item for
  Stack effects [effects.fs], dp-item for Max stack depth [depth.fs] and
  te-item for Termination [term.fs], before it runs the item itself for
  Value ranges. A U test's jump side runs only its target, and its
  fall-through resumes at the next item, so the word's own items are met
  once each, in order, as the law modules need. A path Value ranges finds
  impossible goes on in the word's own frame with Value ranges' checks off
  [nd-vr 0], since Laws 1-3 don't drop paths; inside a part run inline it
  is dropped.

  rn-all runs every definition in log order. A part run inline, tagged
  part and never referring to itself, is run alone first, for Laws 1-3
  only, with Value ranges off; its parent's run takes it inline. The first
  refusal stops everything: rn-stage, rn-word, rn-code. Stages: 3 Stack
  effects, 4 Max stack depth, 5 Termination, 6 a rec N bound outside the
  measure's input rule, 7 Value ranges; within a word, in that order.
  Stages 1 and 2, the declarations and the program-wide checks, are run
  before: decl-table, fo-all, rn-regions, rn-prog, part-table.

  A word's inputs are 64 nodes pushed at its start, numbered from 0 at the
  top, the declared rules on the top ones, so Stack effects finds how many
  it uses; reaching below them is Termination's error 2. Its exits are kept
  and joined at its end, when Stack effects has its outputs.

  Value ranges' errors, rn-err and rn-at:
              1 an operation the run doesn't do yet
              3 a precondition may fail: a shift above 31, a divisor of 0,
                a select flag other than 0 or 1
              4 + - * or < on a tagged number may not give the true result
              10 a callee with no summary
              12 a call's argument breaks the callee's rule
              13 at a jump back, the invariant may not hold
              14 A breaks the callee's A rule    15 an output breaks its rule
              16 a rule given by a formula: Law 8
              18 a store breaks a memory rule
              19 memory rules with no value in common
              20 tagged a:keep, but it may leave A changed
              27 Sx on a descriptor cell with no memory rule
              28 a descriptor cell's rule is not one range of cell-aligned
                 addresses     29 an arena may overflow
              30 an arena may give items it never had
              31 reads the descriptor cell of an arena switched in
              32 a store to a descriptor cell: only Sx writes it
              50 an index rule whose R is in no region
              51 an in R/S rule naming an address in no region, or one smaller than S [mem.fs ms-ins]
              47 a starting value outside the image the checker was given
                 [rn-img-at, rn-img-n]: not checkable, so refused
  Memory safety, M2 [mem.fs], in the same pass and reported as stage 8:
              38 an access touching no region   39 one not inside one region
              40 a store to another module's region
              41 a load from a region the word's module may not read
              M3, at the word's end: 44 a write outside its writes tags
              45 pure, but its footprint isn't empty
              46 writes names an address in no region
              M4, arenas: 48 an access to an arena's cells while it is
              switched in   49 a load from them not known to be live
  and, with it, a store that might touch a ruled cell or a descriptor cell
  and break it is refused, 18 or 32: no obligation is left for Law 5
  The program-wide part, rn-prog:
              21 a where tag: Law 8     22 two starting values for one cell
              23 a memory rule with no starting value for some cell
              24 a starting value outside its memory rule
              26 a starting value the image doesn't hold
  Per word, stage 6: 25 rec N bounds a recursion only if its measure's
                input rule allows no more than the limit
  The run's own limits, nd-err: 2 more than 64 inputs [reported as
  Termination's 2], 5 the arena is full, 6 a stack is full, 7 more than
  2**20 steps, 8 frames, outputs or exits past their room, 9 the saved
  paths' room is full, 11 the summaries' room is full, 17 more than 64
  memory rules or starting values.                                       )

MODULE run
IMPORT ivals
IMPORT logs
IMPORT nodes
IMPORT effects
IMPORT depth
IMPORT term
IMPORT mem

: fail     ([ code -- ]) vfail ;

( ---- the special cases: the return stack, A, opaque values ---- )
: opq      ([ lo hi -- ]) op# opaque push ;
( A + n on the machine words, untagged: an address moves, it is not a number )
: plain    ([ n -- lo hi tz rd ]) >x 0 iv-retag iv-z@ ;
: a+       ([ n -- ]) dup plain iv-y! >r areg@ plain iv-x! 54 areg@ r> 0 key! iv-add z-node areg! ;
: special  ([ -- ]) op# CASE 5 OF pop1 rpush ENDOF 6 OF rpop push ENDOF 7 OF rtop push ENDOF
   29 OF pop1 areg! ENDOF 30 OF areg@ push ENDOF 54 OF pop1 a+ ENDOF
   33 OF 0 -1 opq ENDOF 37 OF 0 -1 opq ENDOF 38 OF 0 -1 opq ENDOF
   34 OF 1 pops ENDOF 36 OF 1 pops ENDOF 39 OF 1 pops ENDOF 41 OF 1 pops ENDOF
   40 OF 2 pops ENDOF 42 OF 2 pops ENDOF 1 fail ENDCASE ;

( ---- F3b: control. A U test splits a path in two, the jump side first,
  then the fall-through, each narrowed by what the test showed. A part run
  inline is a frame of its own, run in its caller's stack; its exits are
  joined where it returns, and its outputs are fresh values. A call to any
  other word takes the callee's summary. All as range_check.

  The stack effects come from effects.fs's table, se-eff: inputs, outputs,
  flags: 1 a part run inline, 2 it never returns. rn-sums, a cell per definition: its summary, written when the
  word is run, in rn-sarena, rn-ssize bytes. A summary: its outputs, 1 if
  it keeps A, A's interval, then each output's interval, deepest first ---- )
0 VARIABLE rn-sums export
0 VARIABLE rn-sarena export   0 VARIABLE rn-ssize export   0 VARIABLE s-top
: eff@     ([ t k -- v ]) swap 12 * + se-eff @ + -4 and @ ;
: n-in     ([ t -- n ]) 0 eff@ ;
: n-out    ([ t -- n ]) 4 eff@ ;
: inline?  ([ t -- f ]) 8 eff@ 1 and ;
: diverges? ([ t -- f ]) 8 eff@ 2 and ;
: sum@     ([ t -- a ]) 4 * rn-sums @ + -4 and @ ;
( a value with this interval and an identity of its own )
: acc!     ([ lo hi tz rd a:cell -- ]) >r r@ 12 + ! r@ 8 + ! r@ 4 + ! r> ! ;
: acc@     ([ a:cell -- lo hi tz rd ]) >r r@ @ r@ 4 + @ r@ 8 + @ r> 12 + @ ;

( ---- frames: 64, of 384 bytes. +0 the stack's base, below the inputs
  +4 inputs  +8 outputs, at most 8  +12 where the caller goes on  +16 how
  it was entered: 0 the word, 1 a call, 2 a jump  +20 the return stack's
  base  +24 exits so far  +28 the saved paths' height at entry  +32 A,
  joined over the exits  +48 A at the first exit  +52 1 while every exit
  keeps A  +56 A at entry  +60 the definition  +64 the outputs, joined
  +192 what went wrong at an exit, told when the frame is done, as
  range_check does after all its paths: 1 an output broke its rule, 2 a
  join failed  +208 the caller's descriptor values, 8 cells  +240 which
  descriptor cells every exit so far knows, a bit each  +244 their values,
  joined over the exits, 16 bytes each ---- )
0 24576 BUFFER: frames   0 VARIABLE fp   0 VARIABLE pc   0 VARIABLE state
: fr       ([ off -- a:cell ]) fp @ 1 - 63 and 384 * + frames + -4 and ;
( what this path knows of each descriptor cell, numbered by se-scan, at
  most 8: a node, or 0 for nothing yet )
0 32 BUFFER: dv
: dv@      ([ i -- n ]) 7 and 4 * dv + -4 and @ ;
: dv!      ([ n i -- ]) 7 and 4 * dv + -4 and ! ;
: ndv      ([ -- n ]) se-nd @ dup 8 u< 0 = IF drop 8 THEN ;
: acc      ([ j -- a:cell ]) 7 and 16 * 64 + fr ;

( ---- saved paths: each U test's fall-through, until the jump side is done.
  The stack, the return stack, then their depths, A, where to go on, and
  the flag ---- )
0 16384 BUFFER: saves   0 VARIABLE sv-top   0 VARIABLE sv-f
: sv!      ([ v -- ]) sv-top @ 16380 u< IF sv-top @ saves + -4 and ! 4 sv-top +! ELSE drop 9 sfail THEN ;
: sv@      ([ -- v ]) sv-top @ IF -4 sv-top +! sv-top @ saves + -4 and @ ELSE 9 sfail 0 THEN ;
: save     ([ f -- ]) sv-f !  rn-sp dup FOR dup r@ - stk@ sv! NEXT drop
   rsp@ dup FOR dup r@ - rstk@ sv! NEXT drop  ndv dup FOR dup r@ - dv@ sv! NEXT drop
   rsp@ sv! rn-sp sv! areg@ sv! pc @ sv! nd-vr @ sv! sv-f @ sv! ;
: restore  ([ -- f ]) sv@ sv-f ! sv@ nd-vr ! sv@ pc ! sv@ areg! sv@ sp! sv@ rsp!
   ndv FOR sv@ r@ 1 - dv! NEXT  rsp@ FOR sv@ r@ 1 - rstk! NEXT  rn-sp FOR sv@ r@ 1 - stk! NEXT  sv-f @ ;

( ---- narrowing at a U test: what f = 0, or f <> 0, shows, as range_check's
  facts: from = against a constant, and from an unsigned < . Each fact
  narrows every slot of the frame with the same identity ---- )
0 512 BUFFER: facts   0 VARIABLE nfacts   0 128 BUFFER: wl   0 VARIABLE nwl
0 256 BUFFER: news    0 VARIABLE nnew     0 VARIABLE dead
0 VARIABLE want   0 VARIABLE hitn   0 VARIABLE found
: fact!    ([ n lo hi -- ]) nfacts @ 32 u< IF nfacts @ 16 * facts + -4 and >r r@ 8 + ! r@ 4 + ! r> !
   1 nfacts +! ELSE drop drop drop THEN ;
: wl!      ([ n pol -- ]) nwl @ 16 u< IF nwl @ 8 * wl + -4 and >r r@ 4 + ! r> ! 1 nwl +! ELSE drop drop THEN ;
: uv       ([ n -- lo hi ]) >x iv-u@ ;
: ulo      ([ n -- v ]) uv drop ;
: uhi      ([ n -- v ]) uv nip ;
: const?   ([ n -- f ]) uv = ;
( how a flag was made: 1 by =, 2 by an unsigned <, or a < that reads so; 0 unknown )
: lt-ok?   ([ n -- f ]) dup 28 nf @ 2 = 0 = swap uhi $80000000 u< and ;
: why      ([ n -- k ]) dup const? IF drop 0 ELSE dup 0 nf @ CASE 21 OF drop 1 ENDOF 22 OF drop 2 ENDOF
   23 OF dup 4 nf @ lt-ok? swap 8 nf @ lt-ok? and IF 2 ELSE 0 THEN ENDOF >r drop 0 r> ENDCASE THEN ;
0 VARIABLE rf-n   0 VARIABLE rf-p   0 VARIABLE fa   0 VARIABLE fb   0 VARIABLE cc
: base-f   ([ -- ]) rf-n @ rf-p @ IF 1 -1 ELSE 0 0 THEN fact! ;
: eq-1     ([ -- ]) fa @ cc @ cc @ fact!  cc @ 0 = fa @ why 0 = 0 = and IF fa @ 0 wl! THEN ;
: eq-0     ([ -- ]) cc @ fa @ ulo = IF fa @ cc @ 1 + -1 fact! THEN  cc @ fa @ uhi = IF fa @ 0 cc @ 1 - fact! THEN
   cc @ 0 = fa @ why 0 = 0 = and IF fa @ 1 wl! THEN ;
: eq-facts ([ -- ]) fb @ const? IF fb @ ulo cc ! rf-p @ IF eq-1 ELSE eq-0 THEN THEN
   fa @ const? rf-p @ and IF fb @ fa @ ulo dup fact! THEN ;
: lt-facts ([ -- ]) rf-p @ IF fa @ 0 fb @ uhi 1 - fact!  fb @ fa @ ulo 1 + -1 fact!
   ELSE fa @ fb @ ulo -1 fact!  fb @ 0 fa @ uhi fact! THEN ;
: read-f   ([ n pol -- ]) rf-p ! dup rf-n ! base-f  dup 4 nf @ fa ! dup 8 nf @ fb !
   why CASE 1 OF eq-facts ENDOF 2 OF lt-facts ENDOF ENDCASE ;
( narrowing back, P5: a value made by x + c, x - c, c - x or invert,
  where the operation can't have wrapped, narrows x as well; as
  range_check's back )
0 VARIABLE bk-n   0 VARIABLE bk-c
: bk-add   ([ x c -- ]) bk-c !  dup uhi bk-c @ + bk-c @ u< bk-n @ ulo bk-c @ u< or IF drop
   ELSE bk-n @ uv bk-c @ - swap bk-c @ - swap fact! THEN ;
: bk-sub   ([ x c -- ]) bk-c !  dup ulo bk-c @ u< bk-n @ uhi bk-c @ + bk-c @ u< or IF drop
   ELSE bk-n @ uv bk-c @ + swap bk-c @ + swap fact! THEN ;
: bk-rsub  ([ x c -- ]) bk-c !  bk-c @ over uhi u< bk-c @ bk-n @ uhi u< or IF drop
   ELSE bk-c @ bk-n @ uhi - bk-c @ bk-n @ ulo - fact! THEN ;
: bk-inv   ([ x -- ]) bk-n @ uv invert swap invert fact! ;
: back-add ([ r -- ]) dup 8 nf @ const? IF dup 4 nf @ swap 8 nf @ ulo bk-add
   ELSE dup 4 nf @ const? IF dup 8 nf @ swap 4 nf @ ulo bk-add ELSE drop THEN THEN ;
: back-sub ([ r -- ]) dup 8 nf @ const? IF dup 4 nf @ swap 8 nf @ ulo bk-sub
   ELSE dup 4 nf @ const? IF dup 8 nf @ swap 4 nf @ ulo bk-rsub ELSE drop THEN THEN ;
: nback    ([ n r -- ]) swap bk-n !  dup 0 nf @ CASE 8 OF back-add ENDOF 9 OF back-sub ENDOF
   17 OF 4 nf @ bk-inv ENDOF >r drop r> ENDCASE ;
( the narrowed node for an identity, if this test made one )
: nw1      ([ a:cell -- ]) dup @ want @ = IF 4 + @ hitn ! ELSE drop THEN ;
: new-of   ([ r -- n ]) want ! 0 hitn ! nnew @ dup FOR dup r@ - 31 and 8 * news + -4 and nw1 NEXT drop hitn @ ;
: nw2      ([ a:cell -- ]) dup @ want @ = IF 4 + hitn @ swap ! 1 found ! ELSE drop THEN ;
: new!     ([ r n -- ]) hitn ! want ! 0 found ! nnew @ dup FOR dup r@ - 31 and 8 * news + -4 and nw2 NEXT drop
   found @ 0 = nnew @ 32 u< and IF nnew @ 8 * news + -4 and dup want @ swap ! 4 + hitn @ swap ! 1 nnew +! THEN ;
( a slot of the frame with that identity, as the path holds it now )
: sn1      ([ n -- ]) dup root want @ = IF hitn ! ELSE drop THEN ;
: d-span   ([ -- n ]) rn-sp 0 fr @ - 255 and ;
: r-span   ([ -- n ]) rsp@ 20 fr @ - 255 and ;
: d-slot   ([ j -- j2 ]) 0 fr @ + 255 and ;
: r-slot   ([ j -- j2 ]) 20 fr @ + 255 and ;
: seen-of  ([ r -- n ]) want ! 0 hitn !  d-span dup FOR dup r@ - d-slot stk@ sn1 NEXT drop
   r-span dup FOR dup r@ - r-slot rstk@ sn1 NEXT drop  ndv dup FOR dup r@ - dv@ dup IF sn1 ELSE drop THEN NEXT drop
   areg@ sn1 hitn @ ;
0 VARIABLE ap-a   0 VARIABLE ap-r   0 VARIABLE ap-c
: cur-of   ([ -- n ]) ap-r @ new-of dup IF ELSE drop ap-r @ seen-of dup IF ELSE drop ap-a @ -4 and @ THEN THEN ;
: fa@      ([ off -- v ]) ap-a @ + -4 and @ ;
: apply    ([ i -- ]) 31 and 16 * facts + ap-a !  0 fa@ root ap-r !  cur-of >x
   4 fa@ 8 fa@ iv-narrow  133 ap-r @ nd-count 0 key! z-node
   dup empty? IF 1 dead ! ELSE dup ap-r @ nback THEN  ap-r @ swap new! ;
: subst-d  ([ j -- ]) dup stk@ root new-of dup IF swap stk! ELSE drop drop THEN ;
: subst-r  ([ j -- ]) dup rstk@ root new-of dup IF swap rstk! ELSE drop drop THEN ;
: subst-v  ([ i -- ]) dup dv@ dup IF root new-of dup IF swap dv! ELSE drop drop THEN ELSE drop drop THEN ;
: substitute ([ -- ]) d-span dup FOR dup r@ - d-slot subst-d NEXT drop
   r-span dup FOR dup r@ - r-slot subst-r NEXT drop  ndv dup FOR dup r@ - subst-v NEXT drop
   areg@ root new-of dup IF areg! ELSE drop THEN ;
( narrow the path by f, as it is 0 or not: whether that path can't happen;
  facts made by narrowing back are applied in turn, 32 at most )
0 VARIABLE ai
: refine   ([ f pol -- dead ]) 0 nfacts ! 0 nwl ! 0 nnew ! 0 dead !  wl!
   16 FOR nwl @ WHILE -1 nwl +! nwl @ 15 and 8 * wl + -4 and dup @ swap 4 + @ read-f NEXT
   0 ai !  32 FOR ai @ nfacts @ u< WHILE ai @ apply 1 ai +! NEXT  substitute  dead @ ;

( ---- F3c: contracts, from the declaration table: decl.fs, with
  decl-table run on the same log. A record: +0 inputs, -1 with no --,
  +4 outputs, +8 tags, +12 the items, 4 cells each, lo hi tz tag, in
  written order: inputs deepest first, then outputs deepest first. An item
  that is a plain name, untagged, has no rule; one whose tz is -1 is a
  formula, which needs Law 8, error 16 ---- )
0 VARIABLE cr ([ cell ])
: cr-set   ([ t -- ]) record -4 and cr ! ;
: has?     ([ -- f ]) cr @ IF cr @ @ -1 = 0 = ELSE 0 THEN ;
: c-in     ([ -- n ]) cr @ @ ;
: c-item   ([ k -- lo hi tz tag ]) 16 * 12 + cr @ + -4 and acc@ ;
: no-rule? ([ lo hi tz tag -- f ]) 0 = >r 0 = >r -1 = swap 0 = and r> and r> and ;
: ruled?   ([ k -- f ]) c-item no-rule? 0 = ;
: formula? ([ k -- f ]) c-item drop nip nip -1 = ;
( does node n meet item k's rule )
: meets?   ([ n k -- f ]) dup formula? IF drop drop 16 fail 1 ELSE dup ruled? IF swap >x c-item iv-meets?
   ELSE drop drop 1 THEN THEN ;
( the A rule: the tag A:rule, key 9, its rule in the first three arguments )
0 VARIABLE ar-lo   0 VARIABLE ar-hi   0 VARIABLE ar-tz   0 VARIABLE ar-has
: a-tag1   ([ t:cell -- ]) dup @ 9 = IF 1 ar-has ! dup 4 + @ ar-lo ! dup 8 + @ ar-hi ! 12 + @ ar-tz !
   ELSE drop THEN ;
: a-rule?  ([ t -- f ]) 0 ar-has ! record -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup a-tag1 24 + NEXT drop
   ELSE drop THEN ar-has @ ;
( what a call or a jump hands t must meet t's rules: its inputs, and A. At a
  jump back to the word itself, that is the loop's invariant ---- )
0 VARIABLE i-back
: in-k     ([ k -- ]) dup c-in 1 - swap - pick-n swap meets? 0 = IF i-back @ IF 13 ELSE 12 THEN fail THEN ;
: a-into   ([ t -- ]) a-rule? IF areg@ >x ar-lo @ ar-hi @ ar-tz @ 0 iv-meets? 0 =
   IF i-back @ IF 13 ELSE 14 THEN fail THEN THEN ;
: into     ([ t back -- ]) i-back !  dup cr-set has? IF c-in dup FOR dup r@ - in-k NEXT drop THEN  a-into ;
( an output's reading, from its rule's tag: 0 none, 1 unsigned, 2 s32 )
: out-rd   ([ d -- rd ]) has? IF c-in + c-item nip nip nip dup IF 2 = IF 2 ELSE 1 THEN THEN ELSE drop 0 THEN ;
( a call to the word itself: its outputs as its contract gives them, A any value )
: self-out ([ d -- ]) has? IF c-in + dup ruled? IF c-item iv-entry ELSE drop 0 -1 0 0 iv-z! THEN
   ELSE drop 0 -1 0 0 iv-z! THEN iv-z@ fresh push ;
: by-self  ([ t -- ]) cr-set has? IF c-in pops  cr @ 4 + @ 15 and dup FOR dup r@ - self-out NEXT drop THEN
   0 -1 0 0 fresh areg! ;

( ---- F3d: memory rules, from every record's tags: key 6, a rule on the
  cells start..end-1, end 0 meaning 2**32. Each region is kept by its last
  byte, so none needs 33 bits: start, last, then the rule's lo hi tz. A
  fetch knows what every rule holding all the cells it could read allows;
  a store must keep every rule it could touch: one it certainly lands in
  and may break is error 18, one it only might reach is an obligation
  for Law 5, counted in rn-obl ---- )
0 1280 BUFFER: regs   0 VARIABLE nregs   0 VARIABLE rn-obl export
: umin     ([ a b -- m ]) over over u< IF drop ELSE nip THEN ;
: umax     ([ a b -- m ]) over over u< IF nip ELSE drop THEN ;
: reg      ([ i off -- a:cell ]) swap 63 and 20 * + regs + -4 and ;
: reg+     ([ t:cell -- ]) nregs @ 64 u< IF >r nregs @ 0 reg r@ 4 + @ swap !  nregs @ 4 reg r@ 8 + @ 1 - swap !
   nregs @ 8 reg r@ 12 + @ swap !  nregs @ 12 reg r@ 16 + @ swap !  nregs @ 16 reg r> 20 + @ swap !
   1 nregs +! ELSE drop 17 sfail THEN ;
( an index rule, M4: values 0 .. count-1, count the cells of the region
  holding its R; none holds R: 50 )
: reg-ix   ([ t:cell -- ]) dup 12 + @ ms-count dup 0 = IF drop drop 50 sfail ELSE nregs @ 64 u< IF >r
   nregs @ 0 reg over 4 + @ swap !  nregs @ 4 reg over 8 + @ 1 - swap !  drop
   0 nregs @ 8 reg !  r> 1 - nregs @ 12 reg !  0 nregs @ 16 reg !  1 nregs +! ELSE drop drop 17 sfail THEN THEN ;
: rg-tag   ([ t:cell -- ]) dup @ 6 = IF reg+ ELSE dup @ 21 = IF reg-ix ELSE drop THEN THEN ;
: rg-rec   ([ r -- ]) -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup rg-tag 24 + NEXT drop ELSE drop THEN ;
: rn-regions ([ -- ]) 0 nregs ! 0 rn-obl !  ndef @ dup FOR dup r@ - record rg-rec NEXT drop
   dt-pw @ -4 and dup @ FOR dup r@ 4 * + -4 and @ rg-rec NEXT drop ; export
( the rule of region i, as an untagged arc )
: rg-rule  ([ i -- lo hi tz tag ]) >r r@ 8 reg @ r@ 12 reg @ r> 16 reg @ 0 ;
( a fetch: the rules meet, piece by piece; one piece left is an interval,
  two or more is every value; no piece is error 19 )
0 64 BUFFER: pa   0 VARIABLE npa   0 64 BUFFER: pb   0 VARIABLE npb   0 VARIABLE ptz
0 VARIABLE fl   0 VARIABLE fh   0 VARIABLE ql   0 VARIABLE qh
: pb!      ([ lo hi -- ]) over over swap u< IF drop drop ELSE npb @ 8 u< IF npb @ 8 * pb + -4 and >r r@ 4 + ! r> !
   1 npb +! ELSE drop drop THEN THEN ;
: meet1    ([ j -- ]) 7 and 8 * pa + -4 and dup @ ql @ umax swap 4 + @ qh @ umin pb! ;
: meet-q   ([ lo hi -- ]) qh ! ql ! npa @ dup FOR dup r@ - meet1 NEXT drop ;
: meet-r   ([ i -- ]) 0 npb !  dup 16 reg @ ptz @ umax ptz !  dup 8 reg @ swap 12 reg @
   over over swap u< IF 0 swap meet-q -1 meet-q ELSE meet-q THEN
   npb @ dup npa !  FOR npb @ r@ - 7 and 8 * dup pb + @ swap pa + ! NEXT
   npb @ FOR npb @ r@ - 7 and 8 * 4 + dup pb + @ swap pa + ! NEXT ;
: covers?  ([ i -- f ]) dup 0 reg @ fl @ swap u< 0 = >r  4 reg @ fh @ 3 + u< 0 = r> and ;
: fetched  ([ a -- n ]) uv fh ! fl !  0 pa ! -1 pa 4 + ! 1 npa ! 0 ptz !
   nregs @ dup FOR dup r@ - dup covers? IF meet-r ELSE drop THEN NEXT drop
   npa @ 0 = IF 19 fail 0 -1 0 0 ELSE npa @ 1 = IF pa @ pa 4 + @ ptz @ 0 ELSE 1 0 ptz @ 0 THEN THEN
   iv-entry iv-z@ fresh ;
( a store of size bytes at a: every region it could touch )
0 VARIABLE s-n   0 VARIABLE s-size   0 VARIABLE s-last
: full?    ([ i -- f ]) dup 8 reg @ 0 = over 12 reg @ -1 = and swap 16 reg @ 0 = and ;
: s-ok?    ([ i -- f ]) s-size @ 4 = IF s-n @ >x rg-rule iv-meets? ELSE full? THEN ;
: lands?   ([ i -- f ]) dup 0 reg @ fl @ swap u< 0 = swap 4 reg @ s-last @ u< 0 = and ;
: touches? ([ i -- f ]) dup 0 reg @ s-last @ swap u< 0 = swap 4 reg @ fl @ u< 0 = and ;
: s-reg    ([ i -- ]) dup touches? IF s-ok? 0 = IF 18 fail THEN ELSE drop THEN ;
( ---- Memory safety: each access inside one region its word's module may
  use [mem.fs, ms-place]; the code, if not, as the pass's error ---- )
( ---- M4: an access to an arena's cells, the addresses its pointer's rule
  allows below its empty end. While the arena is switched in they are the
  live stack: no access, 48. While it is out, a load needs a live item, at
  or above the pointer: known from the ranges, the pointer's highest value
  at most the address, or because the address is P + c, c >= 0, P the very
  value the path holds as the pointer; else 49 ---- )
0 VARIABLE pl-a   0 VARIABLE pl-s   0 VARIABLE pl-w   0 VARIABLE ac-lo   0 VARIABLE ac-last   0 VARIABLE ac-i
0 VARIABLE rp-p
: rel1?    ([ x y -- f ]) dup const? IF ulo $80000000 u< IF root rp-p @ = ELSE drop 0 THEN ELSE drop drop 0 THEN ;
: rel?     ([ P a -- f ]) swap root rp-p !  dup root rp-p @ = IF drop 1 ELSE dup 0 nf @ 8 = IF
   dup 4 nf @ over 8 nf @ rel1? swap dup 8 nf @ swap 4 nf @ rel1? or ELSE drop 0 THEN THEN ;
( the footprint is recorded while Value ranges is on [mem.fs, M3] )
: rec!     ([ -- ]) nd-vr @ ms-rec ! ;
( ---- arenas, as range_check: lit D Sx switches the arena with descriptor
  cell D in, the next switches it out. Its pointer rule is the memory rule
  on D's cell, one range of cell-aligned addresses. While it is in, the
  stack is the arena: items pushed are known, items already on it are any
  value, 16 placeholders below its base; how deep it went, and how many
  items it took that were already there, are checked at the switch out
  against the rule, from what the path knows of the pointer. Reading D
  gives that value, so a test on it narrows the next switch ---- )
: any      ([ -- n ]) 0 -1 0 0 fresh ;
0 256 BUFFER: afs   0 VARIABLE naf
: af       ([ off -- a:cell ]) naf @ 1 - 7 and 32 * + afs + -4 and ;
( the pointer's value: as the path knows it, else what D's rule allows )
: desc-v   ([ i -- n ]) dup dv@ dup IF nip ELSE drop dup dsc@ lit-node fetched swap over swap dv! THEN ;
0 VARIABLE ad   0 VARIABLE af-f
: act1     ([ j -- ]) 7 and 32 * afs + -4 and @ ad @ = IF 1 af-f ! THEN ;
: active?  ([ i -- f ]) dsc@ ad ! 0 af-f ! naf @ dup FOR dup r@ - act1 NEXT drop af-f @ ;
( the rule on D's cell: every region holding it, met; one range, aligned )
0 VARIABLE dcnt   0 VARIABLE xlo   0 VARIABLE xhi   0 VARIABLE xd
: d-meet   ([ D -- ]) dup fl ! fh !  0 pa ! -1 pa 4 + ! 1 npa ! 0 ptz !  0 dcnt !
   nregs @ dup FOR dup r@ - dup covers? IF 1 dcnt +! meet-r ELSE drop THEN NEXT drop ;
: d-ok?    ([ -- f ]) dcnt @ 0 = 0 =  npa @ 1 = and  ptz @ 2 u< 0 = and ;
: d-rule   ([ D -- ]) 0 xlo ! -1 xhi !  d-meet
   dcnt @ 0 = IF 27 fail ELSE npa @ 1 = ptz @ 2 u< 0 = and IF pa @ xlo ! pa 4 + @ xhi ! ELSE 28 fail THEN THEN ;
: ac1      ([ i -- ]) ac-i @ -1 = IF dup dsc@ d-meet d-ok? IF pa @ ac-last @ swap u< 0 =  pa 4 + @ 1 - ac-lo @ u< 0 = and
   IF dup ac-i ! THEN THEN THEN drop ;
: ac-live? ([ i -- f ]) desc-v dup >r uhi pl-a @ ulo swap u< 0 =  r> pl-a @ rel? or ;
: ac-chk   ([ -- ]) pl-a @ uv swap ac-lo ! pl-s @ 1 - + ac-last !  -1 ac-i !  ndv dup FOR dup r@ - ac1 NEXT drop
   ac-i @ -1 = IF ELSE ac-i @ active? IF 48 fail ELSE pl-w @ 0 = IF ac-i @ ac-live? 0 = IF 49 fail THEN THEN THEN THEN ;
: place    ([ a size w -- ]) pl-w ! pl-s ! pl-a !  rec!  60 fr @ ms-for
   pl-a @ uv pl-s @ pl-w @ ms-place dup IF fail ELSE drop ac-chk THEN ;
: x-in-vr  ([ D i -- ]) naf @ 8 u< IF 1 naf +!  desc-v 4 af !  0 af !  rn-sp 8 af !  16 FOR any push NEXT
   rn-sp 12 af !  0 16 af !  0 20 af !  fp @ 24 af ! ELSE drop drop 8 sfail THEN ;
: adepth   ([ -- n ]) rn-sp 12 af @ - ;
( out: no deeper than the rule allows, nothing taken past its empty end )
: x-chk    ([ -- ]) 4 af @ uv qh ! ql !  20 af @ 4 * dup ql @ swap u< IF drop 29 fail ELSE ql @ swap - xlo @ u< IF 29 fail THEN THEN
   0 16 af @ - 4 * qh @ um+ swap IF drop 30 fail ELSE xhi @ swap u< IF 30 fail THEN THEN ;
: x-out-vr ([ -- ]) x-chk  adepth 4 *  dup ql @ swap - swap qh @ swap -  4 af @ 24 nf @ 0 iv-z! iv-z@ fresh
   0 af @ d-idx dv!  8 af @ sp!  -1 naf +! ;
: sx-vr    ([ -- ]) pop1 ulo dup xd ! d-rule  rec! xd @ xlo @ xhi @ ms-sx  naf @ IF 0 af @ xd @ = ELSE 0 THEN
   IF x-out-vr ELSE xd @ dup d-idx x-in-vr THEN ;
( a fetch: from a descriptor cell, the pointer as the path knows it; it
  holds the way back while its arena is in, error 31 )
: fetch-vr ([ -- ]) pop1 dup 4 0 place dup const? IF dup ulo d-idx dup 0 < IF drop fetched push ELSE nip dup active? IF 31 fail THEN
   desc-v push THEN ELSE fetched push THEN ;
( while an arena is in, in the frame that switched it: before each item,
  the deepest it reaches; after, how deep it is )
: amin     ([ n -- ]) 16 af @ over over < IF drop ELSE nip THEN 16 af ! ;
: amax     ([ n -- ]) 20 af @ over over < IF nip ELSE drop THEN 20 af ! ;
: mine?    ([ -- f ]) naf @ IF 24 af @ fp @ = ELSE 0 THEN ;
: a-pre    ([ pay kind -- ]) mine? IF CASE 3 OF 63 and op-row 4 + @ adepth swap - amin ENDOF
   5 OF dup n-in adepth swap - amin  8 * dp-peak @ + -4 and @ adepth + amax ENDOF >r drop r> ENDCASE ELSE drop drop THEN ;
: a-post   ([ -- ]) mine? IF adepth amax  adepth -16 < IF 8 sfail THEN THEN ;

( a descriptor store, M4: lit D ! at exactly D while its arena is switched
  out; the path then knows the pointer as the value stored. Switched in,
  or any other store that might reach D, is refused, 32 )
0 VARIABLE s-26
: d-lit?   ([ D -- f ]) nd-cur @ 8 - -4 and @ 28 rshift 4 = swap nd-cur @ 4 - -4 and @ = and ;
: d-exact? ([ D -- f ]) dup fl @ = over fh @ = and s-size @ 4 = and s-26 @ and swap d-lit? and ;
: d-st     ([ i -- ]) dup active? IF drop 32 fail ELSE s-n @ swap dv! THEN ;
: s-desc1  ([ i -- ]) dup dsc@ dup 3 + fl @ u< IF drop drop ELSE s-last @ over u< IF drop drop ELSE
   d-exact? IF d-st ELSE drop 32 fail THEN THEN THEN ;
( a store must keep every rule it could touch: one that might touch a
  ruled cell and break it is refused, 18 [Memory safety, M2] )
: store    ([ a n size -- ]) >r over r@ 1 place r>  s-size ! s-n ! uv fh ! fl !  fh @ s-size @ + 1 - s-last !
   se-nd @ dup FOR dup r@ - s-desc1 NEXT drop  nregs @ dup FOR dup r@ - s-reg NEXT drop ;

( A must be a multiple of 4 for a cell through A )
: a-cell   ([ -- ]) areg@ 24 nf @ 2 u< IF 3 fail THEN ;
: mem      ([ op -- ]) CASE 25 OF fetch-vr ENDOF 26 OF 1 s-26 ! pop1 pop1 4 store 0 s-26 ! ENDOF
   28 OF pop1 pop1 1 store ENDOF 49 OF pop1 pop1 2 store ENDOF
   31 OF a-cell areg@ dup 4 0 place fetched push 4 lit-node a+ ENDOF 52 OF a-cell areg@ dup 4 0 place fetched push ENDOF
   32 OF a-cell areg@ pop1 4 store 4 lit-node a+ ENDOF 53 OF a-cell areg@ pop1 4 store ENDOF
   51 OF areg@ pop1 1 store 1 lit-node a+ ENDOF
   27 OF pop1 1 0 place 0 255 opq ENDOF 48 OF pop1 2 0 place 0 $ffff opq ENDOF
   50 OF areg@ 1 0 place 0 255 opq 1 lit-node a+ ENDOF 1 fail ENDCASE ;
( a memory operation: @ ! c! w! and the cell and byte operations through A )
: mem-op?  ([ op -- f ]) dup 25 = over 26 = or over 28 = or over 49 = or over 31 = or over 52 = or
   over 32 = or over 53 = or over 51 = or over 27 = or over 48 = or swap 50 = or ;
( ---- one operation: by its row, or one of the run's special cases ---- )
: rn-op    ([ op -- ]) row!  pre-ok? 0 = IF 3 fail THEN
   op# 63 and op-row 20 + -4 and @ $1f0 and IF rec! ms-fx THEN
   rf 255 and IF step ELSE op# 55 = IF sx-vr ELSE op# mem-op? IF op# mem ELSE special THEN THEN THEN ; export

( ---- calls ---- )
( by summary: the callee's inputs replaced by fresh outputs; A as it was if
  the callee keeps A, else a fresh value )
0 VARIABLE sm ([ cell ])
: sm-out   ([ j -- ]) 7 and 16 * 24 + sm @ + -4 and acc@ fresh push ;
: sm-go    ([ t -- ]) n-in pops  sm @ @ 15 and dup FOR dup r@ - sm-out NEXT drop
   sm @ 4 + @ 0 = IF sm @ 8 + acc@ fresh areg! THEN ;
( the descriptor cells a callee's arenas may have moved: forgotten )
0 VARIABLE dm
: dvc1     ([ i -- ]) 1 over 31 and lshift dm @ and IF 0 swap dv! ELSE drop THEN ;
: dv-clear ([ t -- ]) 8 eff@ 8 rshift dm !  ndv dup FOR dup r@ - dvc1 NEXT drop ;
( by the table alone: the callee's inputs replaced by its outputs, any
  value, and A any value. For a callee with no summary, after error 10, and
  on a path where Value ranges is off )
: by-table ([ t -- ]) dup dv-clear  dup n-in pops  n-out 15 and FOR any push NEXT  any areg! ;
: sm-fp    ([ -- ]) rec!  sm @ dup @ 15 and 16 * 24 + + -4 and ms-add ;
: by-sum   ([ t -- ]) dup sum@ -4 and dup IF sm ! dup dv-clear sm-go sm-fp ELSE drop 10 fail by-table THEN ;
( a part, inline: a frame in the caller's stack )
: frame!   ([ t mode -- ]) 1 fp +!  16 fr !  dup 60 fr !  dup n-in rn-sp swap - 0 fr !  dup n-in 4 fr !
   n-out dup 9 u< 0 = IF drop 8 8 sfail THEN 8 fr !
   pc @ 12 fr !  rsp@ 20 fr !  0 24 fr !  0 192 fr !  sv-top @ 28 fr !  areg@ 56 fr !  1 52 fr !
   ndv dup FOR dup r@ - dup dv@ swap 4 * 208 + fr ! NEXT drop  0 240 fr !
   60 fr @ lg-def@ pc !  rn-sp 0 fr @ u< IF 2 sfail THEN ;
: enter    ([ t mode -- ]) fp @ 63 u< IF frame! ELSE drop drop 8 sfail THEN ;
: self?    ([ t -- f ]) 60 fr @ = ;
( a part runs inline only where Value ranges is on )
: inl?     ([ t -- f ]) inline? nd-vr @ and ;
: by-off   ([ t -- ]) dup inline? IF by-table ELSE by-sum THEN ;
: do-call  ([ t -- ]) dup 0 into dup self? IF by-self ELSE dup diverges? IF drop 2 state ! ELSE
   dup inl? IF 1 enter ELSE by-off THEN THEN THEN ;
( a jump back to the word itself ends the path: the invariant holds again )
: do-tj    ([ t -- ]) dup self? IF 1 into 2 state ! ELSE dup 0 into dup diverges? IF drop 2 state ! ELSE
   dup inl? IF 2 enter ELSE by-off 1 state ! THEN THEN THEN ;
: do-tjz   ([ t -- ]) pop1 dup save 0 refine IF drop 2 state ! ELSE do-tj THEN ;

( ---- an exit: its outputs and A joined into the frame's. In a part run
  inline, at once; in the word's own frame, kept until its end, when Stack
  effects has its outputs: A and the top 8 nodes, for each of up to 64
  exits, on paths where Value ranges is on ---- )
: put      ([ n a:cell -- ]) >r ival r> acc! ;
: later    ([ bit -- ]) 192 fr @ or 192 fr ! ;
: merge    ([ n a:cell -- ]) dup >r acc@ iv-x! >y 0 iv-bad ! iv-join iv-bad @ IF 2 later THEN iv-z@ r> acc! ;
: take     ([ n a:cell -- ]) 24 fr @ IF merge ELSE put THEN ;
0 2304 BUFFER: exits   0 VARIABLE nex   0 VARIABLE ex-c
( an exit's cells: A at 0, then the stack's top at 1, the one below at 2 ... )
: ex-a     ([ e j -- a:cell ]) swap 63 and 36 * swap 15 and 4 * + exits + -4 and ;
: ex@      ([ e j -- n ]) ex-a @ ;
: ex!      ([ n e j -- ]) ex-a ! ;
: keep1    ([ t -- ]) rn-sp 1 - over - dup 0 < IF drop scratch@ ELSE stk@ THEN swap 1 + nex @ swap ex! ;
: keep     ([ -- ]) nex @ 64 u< IF areg@ nex @ 0 ex!  8 FOR 8 r@ - keep1 NEXT 1 nex +! ELSE 8 sfail THEN ;
( output j, from the deepest of the 8 fr outputs: in a part, on the stack
  now; in the word's own frame, in the exit being joined )
: x-out    ([ j -- n ]) fp @ 1 = IF 8 fr @ swap - ex-c @ swap ex@ ELSE rn-sp 8 fr @ - + stk@ THEN ;
: out-ok   ([ d -- ]) dup c-in + dup ruled? IF swap x-out swap meets? 0 = IF 1 later THEN ELSE drop drop THEN ;
( one exit, with this A, joined into the frame's outputs and A )
: join     ([ a -- ]) 60 fr @ cr-set  has? IF 8 fr @ 15 and dup FOR dup r@ - out-ok NEXT drop THEN
   8 fr @ 15 and dup FOR dup r@ - dup x-out swap acc take NEXT drop
   dup 32 fr take  24 fr @ 0 = IF dup 48 fr ! THEN
   root 56 fr @ root = 52 fr @ and 52 fr !  1 24 fr +! ;
: dacc     ([ i -- a:cell ]) 7 and 16 * 244 + fr ;
: dvf1     ([ i -- ]) dup dv@ IF dup 31 and 1 swap lshift dm @ or dm !  dup >r dv@ ival r> dacc acc! ELSE drop THEN ;
0 VARIABLE di2
: dvl1     ([ i -- ]) di2 !  1 di2 @ 31 and lshift dm @ and IF di2 @ dv@ IF di2 @ dacc acc@ iv-x!  di2 @ dv@ >y  iv-join
   iv-z@ di2 @ dacc acc! ELSE dm @ 1 di2 @ 31 and lshift invert and dm ! THEN THEN ;
( which descriptor cells every exit of a part knows, and their values joined )
: dv-join  ([ -- ]) 240 fr @ dm !  24 fr @ 1 = IF 0 dm ! ndv dup FOR dup r@ - dvf1 NEXT drop ELSE
   ndv dup FOR dup r@ - dvl1 NEXT drop THEN  dm @ 240 fr ! ;
: exit!    ([ -- ]) fp @ 1 = IF nd-vr @ IF keep THEN ELSE rn-sp 8 fr @ u< IF 2 sfail ELSE areg@ join dv-join THEN THEN ;
: joins    ([ -- ]) 0 24 fr !  1 52 fr !  nex @ dup FOR dup r@ - dup ex-c ! 0 ex@ join NEXT drop ;
( the next path of this frame, or the frame is done. A path found
  impossible is dropped in a part; in the word's own frame it goes on with
  Value ranges off )
: next     ([ -- ]) 28 fr @ sv-top @ u< IF restore 1 refine IF fp @ 1 = IF 0 nd-vr ! 0 ELSE 2 THEN ELSE 0 THEN state !
   ELSE 3 state ! THEN ;
( a frame with no exits: every output, and A, may be any value )
: none     ([ -- ]) 8 fr @ 15 and dup FOR dup r@ - acc >r 0 -1 0 0 r> acc! NEXT drop  0 -1 0 0 32 fr acc! ;
: s,       ([ v -- ]) s-top @ rn-ssize @ u< IF rn-sarena @ s-top @ + -4 and ! 4 s-top +! ELSE drop 11 sfail THEN ;
: s4       ([ a:cell -- ]) dup @ s, dup 4 + @ s, dup 8 + @ s, 12 + @ s, ;
( output d as the word gives it: joined, and read as its rule's tag says )
: res@     ([ d -- lo hi tz rd ]) dup acc acc@ iv-x! dup out-rd dup IF nip iv-retag iv-z@ ELSE drop acc acc@ THEN ;
: s4v      ([ lo hi tz rd -- ]) >r >r >r s, r> s, r> s, r> s, ;
: summary  ([ -- ]) 24 fr @ 0 = IF none THEN  60 fr @ cr-set  rn-sarena @ s-top @ + 60 fr @ 4 * rn-sums @ + -4 and !
   8 fr @ s,  52 fr @ s,  32 fr s4  8 fr @ 15 and dup FOR dup r@ - res@ s4v NEXT drop
   17 FOR 17 r@ - ms-fp@ s, NEXT ;
: f-res    ([ j -- ]) res@ fresh push ;
( a part done: its inputs replaced by its outputs, A by its A, and on in the caller )
: dv-b1    ([ i -- ]) 1 over 31 and lshift dm @ and IF 1 over 31 and lshift 240 fr @ and IF dup dacc acc@ fresh swap dv!
   ELSE 0 swap dv! THEN ELSE drop THEN ;
( a part done: the caller's descriptor values, but those of the arenas the
  part enters as every exit left them, or nothing )
: dv-back  ([ -- ]) ndv dup FOR dup r@ - dup 4 * 208 + fr @ swap dv! NEXT drop
   60 fr @ 8 eff@ 8 rshift dm !  ndv dup FOR dup r@ - dv-b1 NEXT drop ;
: back     ([ -- ]) 24 fr @ 0 = IF none THEN  dv-back  60 fr @ cr-set  0 fr @ sp!  20 fr @ rsp!
   8 fr @ 15 and dup FOR dup r@ - f-res NEXT drop
   24 fr @ 1 = IF 48 fr @ ELSE 32 fr acc@ fresh THEN areg!
   12 fr @ pc !  16 fr @ -1 fp +!  2 = IF 1 ELSE 0 THEN state ! ;
: keeps?   ([ -- ]) 60 fr @ record 4 find-tag nip 52 fr @ 0 = and IF 20 fail THEN ;
: told     ([ -- ]) 192 fr @ 1 and IF 15 fail THEN  192 fr @ 2 and IF 4 fail THEN ;
( the footprint against the word's writes and pure tags [mem.fs, M3] )
: fp-told  ([ -- ]) 60 fr @ ms-check dup IF fail ELSE drop THEN ;
( the word's end: the laws' verdicts, then its exits joined and its summary
  written, unless it is a part run alone )
0 VARIABLE vr-word
: word-end ([ -- ]) se-end dp-end te-end  vr-word @ nd-vr !
   vr-word @ IF 60 fr @ n-out dup 9 u< IF 8 fr ! joins told keeps? fp-told summary ELSE drop 8 sfail THEN THEN  4 state ! ;
: finish   ([ -- ]) fp @ 1 = IF word-end ELSE told keeps? back THEN ;

( ---- one item of the log, at pc ---- )
: item     ([ pay kind -- ]) CASE 3 OF rn-op ENDOF 4 OF drop nd-cur @ 4 + -4 and @ rn-lit ENDOF
   5 OF do-call ENDOF 6 OF do-tj ENDOF 7 OF do-tjz ENDOF 8 OF drop 1 state ! ENDOF
   9 OF drop 0 -1 131 opaque push ENDOF 1 OF drop ENDOF 2 OF drop ENDOF >r drop 1 fail r> ENDCASE ;
( the laws see the word's own items, in order, before the run runs them )
: hooks    ([ pay kind -- pay kind ]) fp @ 1 = IF over over se-item over over dp-item over over te-item THEN ;
: run1     ([ -- ]) pc @ -4 and dup nd-cur ! lg-next >r >r pc ! r> r> hooks over over a-pre item a-post ;
: one      ([ -- ]) state @ CASE 0 OF run1 ENDOF 1 OF exit! 2 state ! ENDOF 2 OF next ENDOF 3 OF finish ENDOF
   ENDCASE ;
: going?   ([ -- f ]) state @ 4 = 0 = nd-err @ 0 = and ;
: rn-sum   ([ k -- a ]) sum@ ; export

( ---- a word's start: the arena released, sized from the word's group;
  its 64 inputs, the declared rules on the top ones; A from its A rule ---- )
: rn-a!    ([ lo hi tz rd -- ]) iv-z! 130 nd-count 0 0 key! z-node areg! ; export
: in-k1    ([ k -- ]) has? IF dup c-in u< IF c-in 1 - over - dup formula? IF 16 fail THEN
   dup ruled? IF c-item iv-entry ELSE drop 0 -1 0 0 iv-z! THEN ELSE 0 -1 0 0 iv-z! THEN ELSE 0 -1 0 0 iv-z! THEN
   129 swap 0 0 key! z-node push ;
: inputs   ([ -- ]) 64 FOR r@ 1 - in-k1 NEXT ;
: a-start  ([ k -- ]) a-rule? IF ar-lo @ ar-hi @ ar-tz @ 0 iv-entry iv-z@ ELSE 0 -1 0 0 THEN rn-a! ;
: dv0      ([ -- ]) 8 FOR 0 r@ 1 - dv! NEXT  0 naf ! ;
: top!     ([ k -- ]) dv0 ms-fp0  1 fp !  0 16 fr !  dup 60 fr !  cr-set  0 0 fr !  64 4 fr !  0 8 fr !  0 12 fr !  0 20 fr !
   0 24 fr !  0 192 fr !  0 28 fr !  0 nex !  60 fr @ lg-def@ pc ! ;
( does word k call or jump to itself )
0 VARIABLE wk   0 VARIABLE sr-p   0 VARIABLE sr-e   0 VARIABLE sr-f
: sr1      ([ pay kind -- ]) >r r@ 5 = r@ 6 = or r> 7 = or IF wk @ = IF 1 sr-f ! THEN ELSE drop THEN ;
: self-ref? ([ k -- f ]) wk !  0 sr-f !  wk @ lg-def@ sr-p !  wk @ 1 + lg-def@ sr-e !
   sr-e @ sr-p @ - 2 rshift FOR sr-p @ sr-e @ u< WHILE sr-p @ -4 and lg-next >r >r sr-p ! r> r> sr1 NEXT sr-f @ ;
( a part run inline: tagged part, and never referring to itself )
: inline-part? ([ k -- f ]) dup record 5 find-tag nip IF self-ref? 0 = ELSE drop 0 THEN ;
0 VARIABLE grp
: cells    ([ k -- n ]) 1 + lg-def@ grp @ lg-def@ - 2 rshift ;
( run word k, and every law on it. More than 2**20 steps is error 7 )
: run-word ([ k -- ]) dup cells nd-start  dup se-begin  dup dp-begin  dup te-begin
   dup inline-part? 0 = dup vr-word ! nd-vr !
   0 sv-top ! 0 state !  dup top!  inputs  a-start  areg@ 56 fr !  1 52 fr !
   $100000 FOR going? WHILE one NEXT  going? IF 7 sfail THEN ;

( ---- the program-wide part of Value ranges, before any word is run: a
  where tag in any word, a rule given by a formula in any word, starting
  values for the memory rules, and starting values against the image.
  Needs decl-table and rn-regions. Each bounded recursion's limit, which
  must be in its measure's own input rule, is checked at its word, after
  Termination ---- )
: has-tag? ([ k key -- f ]) swap record swap find-tag nip ;
: p-where  ([ -- ]) ndef @ dup FOR dup r@ - 10 has-tag? IF 21 fail THEN NEXT drop ;
: f-word   ([ k -- ]) cr-set has? IF c-in cr @ 4 + @ + dup FOR dup r@ - formula? IF 16 fail THEN NEXT drop THEN ;
: p-formula ([ -- ]) ndef @ dup FOR dup r@ - f-word NEXT drop ;
( starting values, tag key 7: first, end, value. Kept as first, last byte,
  value; a second one for a cell already given a different value is error 22 )
0 1024 BUFFER: sts   0 VARIABLE nsts   0 VARIABLE n-st   0 VARIABLE n-l   0 VARIABLE n-v
: st@      ([ i off -- a:cell ]) swap 63 and 16 * + sts + -4 and ;
: dup1     ([ i -- ]) dup 8 st@ @ n-v @ = IF drop ELSE dup 0 st@ @ n-st @ - 3 and IF drop ELSE
   dup 0 st@ @ n-st @ umax swap 4 st@ @ n-l @ umin swap u< 0 = IF 22 fail THEN THEN THEN ;
: st+      ([ t:cell -- ]) dup 4 + @ n-st !  dup 8 + @ 1 - n-l !  12 + @ n-v !
   nsts @ dup FOR dup r@ - dup1 NEXT drop
   nsts @ 64 u< IF n-st @ nsts @ 0 st@ !  n-l @ nsts @ 4 st@ !  n-v @ nsts @ 8 st@ !  1 nsts +! ELSE 17 fail THEN ;
: st-tag   ([ t:cell -- ]) dup @ 7 = IF st+ ELSE drop THEN ;
: st-rec   ([ r -- ]) -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup st-tag 24 + NEXT drop ELSE drop THEN ;
: starts   ([ -- ]) 0 nsts !  ndef @ dup FOR dup r@ - record st-rec NEXT drop
   dt-pw @ -4 and dup @ FOR dup r@ 4 * + -4 and @ st-rec NEXT drop ;
( every cell of region i must be given a starting value that keeps its rule:
  the starts on its cells, lowest first, must leave no gap )
0 VARIABLE ri   0 VARIABLE cv-c   0 VARIABLE cv-done   0 VARIABLE cv-stop   0 64 BUFFER: used   0 VARIABLE best
: u@       ([ j -- a ]) 63 and used + ;
: on-reg?  ([ j -- f ]) dup 0 st@ @ ri @ 0 reg @ - 3 and 0 =  over 0 st@ @ ri @ 4 reg @ swap u< 0 = and
   swap 4 st@ @ ri @ 0 reg @ u< 0 = and ;
: better?  ([ j -- f ]) best @ -1 = IF drop 1 ELSE 0 st@ @ best @ 0 st@ @ u< THEN ;
: pick1    ([ j -- ]) dup u@ c@ 0 = over on-reg? and IF dup better? IF best ! ELSE drop THEN ELSE drop THEN ;
: lowest   ([ -- j ]) -1 best !  nsts @ dup FOR dup r@ - pick1 NEXT drop best @ ;
( the cell after start j's last: 33 bits, so reaching 2**32 is done )
: s-end    ([ j -- ]) dup 4 st@ @ -1 = IF drop 1 cv-done ! ELSE dup 4 st@ @ 1 + over 0 st@ @ - 3 um+ swap
   IF drop drop 1 cv-done ! ELSE -4 and swap 0 st@ @ um+ swap IF drop 1 cv-done ! ELSE cv-c @ umax cv-c ! THEN THEN
   THEN ;
: s-ok     ([ j -- ]) 8 st@ @ iv-k iv-z@ iv-x!  ri @ rg-rule iv-meets? 0 = IF 24 fail THEN ;
: s-step   ([ -- ]) lowest dup -1 = IF drop 1 cv-stop ! ELSE dup 0 st@ @ cv-c @ swap u< IF drop 1 cv-stop ! ELSE
   1 over u@ c!  dup s-ok  s-end  cv-c @ ri @ 4 reg @ swap u< IF 1 cv-done ! THEN THEN THEN ;
: cover    ([ i -- ]) ri !  ri @ 0 reg @ cv-c !  0 cv-done !  0 cv-stop !  64 FOR 0 r@ 1 - u@ c! NEXT
   64 FOR cv-done @ cv-stop @ or 0 = WHILE s-step NEXT  cv-done @ 0 = IF 23 fail THEN ;
: p-memory ([ -- ]) starts  nregs @ dup FOR dup r@ - cover NEXT drop ;
( every starting value must be what the image holds, when the program
  begins: rn-img, where the image is; rn-img-at, the program address of its
  first byte; rn-img-n, its length. A cell outside it is a claim the image
  can't back. No image, no check )
0 VARIABLE rn-img export   0 VARIABLE rn-img-at export   0 VARIABLE rn-img-n export
0 VARIABLE ic   0 VARIABLE i-v   0 VARIABLE i-l   0 VARIABLE i-go
: in-img?  ([ c -- f ]) rn-img-at @ - rn-img-n @ 3 - u< ;
: img@     ([ c -- v ]) rn-img-at @ - rn-img @ + -4 and @ ;
: img-c    ([ -- ]) i-l @ ic @ u< IF 0 i-go ! ELSE ic @ in-img? IF ic @ img@ i-v @ = IF ic @ 4 + dup ic ! 0 = IF 0 i-go ! THEN
   ELSE 26 fail 0 i-go ! THEN ELSE 47 fail 0 i-go ! THEN THEN ;
: img1     ([ j -- ]) dup 0 st@ @ ic !  dup 4 st@ @ i-l !  8 st@ @ i-v !  1 i-go !
   rn-img-n @ 2 rshift 2 + FOR i-go @ WHILE img-c NEXT ;
: p-image  ([ -- ]) rn-img-n @ 4 u< 0 = IF nsts @ dup FOR dup r@ - img1 NEXT drop THEN ;
( the program-wide checks, stage 2 )
: rn-prog  ([ -- ]) 0 rn-err ! 0 rn-at ! 1 nd-vr !  p-where  rn-err @ 0 = IF p-formula THEN
   rn-err @ 0 = IF p-memory THEN  rn-err @ 0 = IF p-image THEN ; export
( a bounded recursion: its measure's input rule must allow at most the
  limit. Stage 6, at the word, after Termination )
0 VARIABLE nk   0 VARIABLE pn-err
: n-ok     ([ idx -- ]) dup ruled? IF c-item iv-entry iv-z@ iv-x! iv-u@ nip nk @ 8 te@ swap u< IF 25 pn-err ! THEN
   ELSE drop 25 pn-err ! THEN ;
: p-need   ([ k -- ]) dup nk !  4 te@ dup -1 = IF drop ELSE nk @ cr-set has? IF c-in 1 - swap - n-ok
   ELSE drop 25 pn-err ! THEN THEN ;

( ---- every word, in log order, until the first refusal. Within a word:
  Stack effects, Max stack depth, Termination, the rec N bound, Value
  ranges; more than 64 inputs counts as Termination's error 2 ---- )
0 VARIABLE rn-stage export   0 VARIABLE rn-word export   0 VARIABLE rn-code export
( the pass's codes 38-49 are Memory safety's, stage 8 )
: vr-st    ([ code -- st ]) 38 - 12 u< IF 8 ELSE 7 THEN ;
: stage    ([ -- code st ]) se-err @ IF se-err @ 3 ELSE dp-err @ IF dp-err @ 4 ELSE te-err @ IF te-err @ 5 ELSE
   nd-err @ 2 = IF 2 5 ELSE pn-err @ IF pn-err @ 6 ELSE rn-err @ IF rn-err @ dup vr-st ELSE nd-err @ IF nd-err @ 7 ELSE 0 0
   THEN THEN THEN THEN THEN THEN THEN ;
: w-verdict ([ k -- ]) rn-word ! stage rn-stage ! rn-code ! ;
: part1?   ([ k -- f ]) record 5 find-tag nip ;
: rn-all   ([ -- ]) 0 rn-stage ! 0 rn-word ! 0 rn-code ! 0 grp ! 0 s-top !
   0 rn-err ! 0 nd-err ! 0 pn-err ! 0 se-err ! 0 dp-err ! 0 te-err !  se-scan
   se-err @ IF se-err @ rn-code ! 3 rn-stage ! THEN
   0 ndef @ FOR rn-stage @ 0 = WHILE dup run-word  nd-err @ 0 = IF dup p-need THEN  dup w-verdict
   dup part1? 0 = IF dup 1 + grp ! THEN 1 + NEXT drop ; export
END-MODULE
