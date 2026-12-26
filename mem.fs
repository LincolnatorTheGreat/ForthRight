( mem.fs -- Memory safety, Law 5: a law module of the run. See
  memory-safety-design.md.

  M1, 2026-12-24: the regions, their owners and each module's imports,
  gathered from the log once per program. An unload mark releases the
  newest loaded module's regions, and those of the modules inside it: their
  kind becomes 0.
  M2, 2026-12-25: each access must lie inside one region its word's module
  may use, ms-place [since M5, the innermost region holding it decides]; each memory rule inside one region, ms-rules. A module
  writes only its own regions, and reads its own, those of the modules
  around it, and the exported regions of what any of those imports, and of
  what an imported module reexports, in turn.

  Modules are numbered by their module marks in the log, from 1; 0 is
  everything outside every module. A definition's module is the innermost
  one whose marks surround it. A region, @first..last:kind, is owned by the
  innermost module open where the log has it, belongs to the definition
  just before it, and is exported when that definition is: an export mark
  marks the newest definition, and every region after it, up to the mark.

  Inputs, the tables and their sizes:
    ms-mod    a cell per definition, ms-maxd of them: its module
    ms-regs   ms-maxr regions, 6 cells each: start, end [exclusive; 0 is
              2**32], kind [1 var 2 buffer 3 arena 4 ring 5 memory], owner,
              definition [-1 none], 1 if exported
    ms-imps   ms-maxi imports, 3 cells each: the module importing, the
              module imported, 1 if passed on [reexport]
    ms-up     a cell per module, 0 to ms-maxm: the module it is inside
  Outputs: ms-nregs ms-nimps ms-nmods, and the first error, ms-err, at the
  log cell ms-at:
    33 more regions than ms-maxr     34 more modules than ms-maxm
    35 more imports than ms-maxi     36 more definitions than ms-maxd
    37 end-module with no module open, or more than 32 open
    42 a memory rule not inside one region   43 unload with nothing to unload
  ms-place's codes: 38 an access touching no region   39 one not inside one
    region   40 a store to another module's region   41 a load from a
    region the module may not read
  M3, 2026-12-25: the word's footprint, the regions it reads and writes, a
  bit each by their place in the table, and fpx, 1 if it does anything else
  a pure word may not: I/O, the translator, X, Sx. ms-rec says whether to
  record: on while Value ranges is. Loads, stores, Sx [ms-sx] and calls
  [ms-add, from the callee's summary] add to it; ms-check holds it against
  the word's tags: 46 writes names an address in no region, 44 a write
  outside them, 45 pure but the footprint isn't empty.                  )

MODULE mem
IMPORT logs

0 VARIABLE ms-mod export    0 VARIABLE ms-regs export   0 VARIABLE ms-imps export   0 VARIABLE ms-up export
0 VARIABLE ms-maxd export   0 VARIABLE ms-maxr export   0 VARIABLE ms-maxi export   0 VARIABLE ms-maxm export
0 VARIABLE ms-nregs export  0 VARIABLE ms-nimps export  0 VARIABLE ms-nmods export
0 VARIABLE ms-err export    0 VARIABLE ms-at export
0 VARIABLE at
: fail     ([ code -- ]) ms-err @ IF drop ELSE ms-err ! at @ ms-at ! THEN ;

( ---- the modules open where the log is, innermost on top: 32 at most ---- )
0 128 BUFFER: opens   0 VARIABLE nopen
: open@    ([ k -- a:cell ]) 31 and 4 * opens + -4 and ;
: top      ([ -- m ]) nopen @ IF nopen @ 1 - open@ @ ELSE 0 THEN ;
: up@      ([ m -- a:cell ]) 4 * ms-up @ + -4 and ;
: mod+     ([ -- ]) 1 ms-nmods +!  top ms-nmods @ up@ !  ms-nmods @ nopen @ open@ !  1 nopen +! ;
: t-module ([ -- ]) nopen @ 32 u< IF ms-nmods @ ms-maxm @ u< IF mod+ ELSE 34 fail THEN ELSE 37 fail THEN ;
( modules ended, in order: the newest of them unloads first )
0 1024 BUFFER: ends   0 VARIABLE nends   0 256 BUFFER: gone
: t-end    ([ -- ]) nopen @ IF -1 nopen +!  nopen @ open@ @ nends @ 255 and 4 * ends + -4 and !  1 nends +!
   ELSE 37 fail THEN ;

( ---- regions ---- )
0 VARIABLE last   0 VARIABLE ri   0 VARIABLE xi
: reg@     ([ i off -- a:cell ]) swap 24 * + ms-regs @ + -4 and ;
: reg+     ([ t:cell -- ]) ms-nregs @ ri !  dup 4 + @ ri @ 0 reg@ !  dup 8 + @ ri @ 4 reg@ !  12 + @ ri @ 8 reg@ !
   top ri @ 12 reg@ !  last @ ri @ 16 reg@ !  0 ri @ 20 reg@ !  1 ms-nregs +! ;
: t-region ([ t:cell -- ]) ms-nregs @ ms-maxr @ u< IF reg+ ELSE drop 33 fail THEN ;
( an export mark: the newest definition's regions, from the newest down )
: x-more?  ([ -- f ]) xi @ IF xi @ 1 - 16 reg@ @ last @ = ELSE 0 THEN ;
: t-export ([ -- ]) ms-nregs @ xi !  ms-nregs @ FOR x-more? WHILE -1 xi +! 1 xi @ 20 reg@ ! NEXT ;

( ---- unloading: the newest module ended, inside the one open now ---- )
0 VARIABLE iu   0 VARIABLE im   0 VARIABLE ifl   0 VARIABLE ui
( whether module m is u or inside it )
: in-step  ([ -- ]) im @ iu @ = IF 1 ifl ! ELSE im @ IF im @ 255 and up@ @ ELSE -1 THEN im ! THEN ;
: inside?  ([ m u -- f ]) iu ! im !  0 ifl !  33 FOR ifl @ 0 = im @ -1 = 0 = and WHILE in-step NEXT  ifl @ ;
: e@       ([ i -- m ]) 255 and 4 * ends + -4 and @ ;
: cand?    ([ m -- f ]) dup 255 and up@ @ top = swap 255 and gone + c@ 0 = and ;
: gone1    ([ i -- ]) dup 12 reg@ @ ui @ inside? IF 0 swap 8 reg@ ! ELSE drop THEN ;
: release  ([ -- ]) 1 ui @ 255 and gone + c!  ms-nregs @ dup FOR dup r@ - gone1 NEXT drop ;
: t-unload ([ -- ]) -1 ui !  nends @ FOR ui @ -1 = WHILE r@ 1 - e@ dup cand? IF ui ! ELSE drop THEN NEXT
   ui @ -1 = IF 43 fail ELSE release THEN ;

( ---- imports: import or reexport, and the module's number ---- )
: imp@     ([ i off -- a:cell ]) swap 12 * + ms-imps @ + -4 and ;
: imp+     ([ t:cell f -- ]) ms-nimps @ ri !  ri @ 8 imp@ !  4 + @ ri @ 4 imp@ !  top ri @ 0 imp@ !  1 ms-nimps +! ;
: t-import ([ t:cell f -- ]) ms-nimps @ ms-maxi @ u< IF imp+ ELSE drop drop 35 fail THEN ;

( ---- one program-wide declaration's tags ---- )
: tag1     ([ t:cell -- ]) dup @ CASE 12 OF drop t-module ENDOF 13 OF drop t-end ENDOF 14 OF drop t-export ENDOF 15 OF drop t-unload ENDOF
   16 OF t-region ENDOF 17 OF 0 t-import ENDOF 18 OF 1 t-import ENDOF >r drop r> ENDCASE ;
0 VARIABLE pwk
: pw-rec   ([ -- r:cell ]) pwk @ 1 + 4 * dt-pw @ + -4 and @ -4 and  1 pwk +! ;
: pw-tags  ([ -- ]) pwk @ dt-pw @ @ u< IF pw-rec tags FOR ([ x1:cell -- y1 ]) dup tag1 24 + NEXT drop THEN ;
( a note outside every definition is a program-wide declaration, in the
  order decl-table listed them, RANGE names apart )
0 VARIABLE cur
: note     ([ a n -- ]) cur @ -1 = IF text! is-range? IF ELSE pw-tags THEN ELSE drop drop THEN ;
: def!     ([ pay -- ]) $fffff and dup cur ! dup last !
   dup ms-maxd @ u< IF top swap 4 * ms-mod @ + -4 and ! ELSE drop 36 fail THEN ;
: item     ([ a pay kind -- ]) CASE 1 OF nip def! ENDOF 8 OF drop drop -1 cur ! ENDOF 2 OF note ENDOF
   >r drop drop r> ENDCASE ;
( ---- M2: what a module may read, as two sets of module numbers, a bit each ---- )
0 32 BUFFER: anc   0 32 BUFFER: exps   0 VARIABLE pm-m
: bit      ([ m set -- a mask ]) over 3 rshift 31 and + swap 7 and 1 swap lshift ;
: has?     ([ m set -- f ]) bit swap c@ and 0 = 0 = ;
: set!     ([ m set -- ]) bit over c@ or swap c! ;
: clear32  ([ a -- ]) 8 FOR 0 over r@ 1 - 4 * + -4 and ! NEXT drop ;
( m and the modules around it, out to 0 )
: anc-of   ([ m -- ]) anc clear32  33 FOR dup anc set! dup WHILE 255 and up@ @ NEXT drop ;
( what those import, and what an imported module reexports, in turn;
  numbers above 255 name no module )
0 VARIABLE more   0 VARIABLE ea   0 VARIABLE eb
: ex-add   ([ re -- ]) ea @ anc has? swap ea @ exps has? and or IF eb @ exps set! 1 more ! THEN ;
: ex1      ([ i -- ]) dup 0 imp@ @ ea !  dup 4 imp@ @ eb !  8 imp@ @
   eb @ 256 u< IF eb @ exps has? 0 = IF ex-add ELSE drop THEN ELSE drop THEN ;
: ex-pass  ([ -- ]) 0 more !  ms-nimps @ dup FOR dup r@ - ex1 NEXT drop ;
: ms-perms ([ m -- ]) dup pm-m ! anc-of  exps clear32  ms-nimps @ 1 + FOR ex-pass more @ WHILE NEXT ;
( for word k: its module's sets, unless they are the ones held )
: mod-of   ([ k -- m ]) dup ms-maxd @ u< IF 4 * ms-mod @ + -4 and @ ELSE drop 0 THEN ;
: ms-for   ([ k -- ]) mod-of dup pm-m @ = IF drop ELSE ms-perms THEN ; export

( ---- M2: placing an access: the bytes lo..last, a load or a store ---- )
0 VARIABLE p-lo   0 VARIABLE p-last   0 VARIABLE p-w   0 VARIABLE nheld   0 VARIABLE ntouch   0 VARIABLE pcode
: r-last   ([ i -- v ]) 4 reg@ @ 1 - ;
: held?    ([ i -- f ]) dup 0 reg@ @ p-lo @ swap u< 0 = swap r-last p-last @ u< 0 = and ;
: touch?   ([ i -- f ]) dup 0 reg@ @ p-last @ swap u< 0 = swap r-last p-lo @ u< 0 = and ;
: allow?   ([ i -- f ]) p-w @ IF 12 reg@ @ pm-m @ = ELSE dup 12 reg@ @ anc has? swap
   dup 20 reg@ @ swap 12 reg@ @ exps has? and or THEN ;
( the innermost live region holding p-lo..p-last [M5, 2026-12-25]: the
  smallest, the first of equal ones, if every region holding the bytes
  holds it too; -1 if none holds them, or regions overlap without nesting )
0 VARIABLE in-i   0 VARIABLE in-sz   0 VARIABLE nest-bad
( which regions count: the live ones; or, with in-d set [not -1], those of
  definitions up to in-d, live or not: an in R/S rule's, resolved
  program-wide [ms-ins]. Definition numbers compare signed: a region
  before any definition has -1 )
-1 VARIABLE in-d
: rcand?    ([ i -- f ]) in-d @ -1 = IF dup 8 reg@ @ 0 = 0 = ELSE dup 16 reg@ @ in-d @ 1 + < THEN swap held? and ;
: r-span   ([ i -- n ]) dup r-last swap 0 reg@ @ - ;
: in-cand  ([ i -- ]) dup rcand? IF in-i @ -1 = over r-span in-sz @ u< or IF dup in-i ! dup r-span in-sz ! THEN THEN drop ;
: nest1    ([ i -- ]) dup rcand? IF dup 0 reg@ @ in-i @ 0 reg@ @ swap u< over r-last in-i @ r-last u< or
   IF 1 nest-bad ! THEN THEN drop ;
: inner    ([ -- i ]) -1 in-i ! 0 in-sz !  ms-nregs @ dup FOR dup r@ - in-cand NEXT drop
   in-i @ -1 = IF -1 ELSE 0 nest-bad !  ms-nregs @ dup FOR dup r@ - nest1 NEXT drop  nest-bad @ IF -1 ELSE in-i @ THEN THEN ;
: tch1     ([ i -- ]) dup 8 reg@ @ IF dup touch? IF 1 ntouch +! THEN THEN drop ;
( ---- M3: the footprint ---- )
0 32 BUFFER: fpr   0 32 BUFFER: fpw   0 VARIABLE fpx   0 VARIABLE ms-rec export
: ms-fp0   ([ -- ]) fpr clear32  fpw clear32  0 fpx ! ; export
: fp-add   ([ i -- ]) p-w @ IF fpw ELSE fpr THEN set! ;
: ms-fx    ([ -- ]) ms-rec @ IF 1 fpx ! THEN ; export
( an access of size bytes at an address in lo..hi, w 1 for a store, by a
  word of module pm-m [ms-for]: 0, or the code that refuses it )
: pl-in    ([ i -- code ]) ms-rec @ IF dup fp-add THEN  allow? IF 0 ELSE p-w @ IF 40 ELSE 41 THEN THEN ;
: pl-none  ([ -- code ]) 0 ntouch !  ms-nregs @ dup FOR dup r@ - tch1 NEXT drop  ntouch @ IF 39 ELSE 38 THEN ;
: ms-place ([ lo hi size w -- code ]) p-w !  1 - over + dup p-last !  swap u< IF drop 38 ELSE p-lo !
   inner dup -1 = IF drop pl-none ELSE pl-in THEN THEN ; export

( ---- M4: the cells of the first live region holding address a, for an
  index rule; 0 when none holds it ---- )
: ms-count ([ a -- n ]) dup p-lo ! p-last !  inner dup -1 = IF drop 0 ELSE dup 4 reg@ @ swap 0 reg@ @ - 2 rshift THEN ; export
( ---- M2: every memory rule, in a record or program-wide, inside one region ---- )
: rl-one   ([ i -- ]) dup 8 reg@ @ IF held? IF 1 nheld +! THEN ELSE drop THEN ;
: rl-held? ([ st last -- f ]) p-last ! p-lo ! 0 nheld !  ms-nregs @ dup FOR dup r@ - rl-one NEXT drop nheld @ ;
: rl-tag   ([ t:cell -- ]) dup @ dup 6 = swap 21 = or IF dup 4 + @ swap 8 + @ 1 - rl-held? 0 = IF 42 fail THEN ELSE drop THEN ;
: rl-rec   ([ r -- ]) -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup rl-tag 24 + NEXT drop ELSE drop THEN ;
: ms-rules ([ -- ]) ndef @ dup FOR dup r@ - record rl-rec NEXT drop
   dt-pw @ -4 and dup @ FOR dup r@ 4 * + -4 and @ rl-rec NEXT drop ;

( Sx with descriptor cell D, its pointer's rule lo..hi: it writes the
  regions holding D and those the pointer's range touches )
0 VARIABLE t-lo   0 VARIABLE t-hi
: tch2?    ([ i -- f ]) dup 0 reg@ @ t-hi @ swap u< 0 = swap r-last t-lo @ u< 0 = and ;
: sx1      ([ i -- ]) dup 8 reg@ @ IF dup tch2? IF dup fpw set! THEN THEN drop ;
: ms-sx    ([ D lo hi -- ]) ms-rec @ IF t-hi ! t-lo ! dup p-lo ! 3 + p-last !  1 fpx !
   inner dup -1 = IF drop ELSE fpw set! THEN  ms-nregs @ dup FOR dup r@ - sx1 NEXT drop ELSE drop drop drop THEN ; export
( a callee's footprint, from its summary: 17 cells, reads, writes, fpx )
0 VARIABLE os   0 VARIABLE od
: or1      ([ j -- ]) 4 * >r r@ os @ + -4 and @ r@ od @ + -4 and @ or r> od @ + -4 and ! ;
: or8      ([ src dst -- ]) od ! os !  8 FOR r@ 1 - or1 NEXT ;
: ms-add   ([ a -- ]) ms-rec @ IF dup fpr or8 dup 32 + fpw or8 64 + -4 and @ fpx @ or fpx ! ELSE drop THEN ; export
( cell i of the footprint, for a summary: 0-7 reads, 8-15 writes, 16 fpx )
: ms-fp@   ([ i -- v ]) dup 16 = IF drop fpx @ ELSE dup 8 u< IF 4 * fpr ELSE 8 - 4 * fpw THEN + -4 and @ THEN ; export
( the footprint against word k's tags: 0, or 46, 44 or 45 in that order )
0 32 BUFFER: alw   0 VARIABLE wr-has   0 VARIABLE ck
: ck!      ([ c -- ]) ck @ IF drop ELSE ck ! THEN ;
: wr-tag   ([ t:cell -- ]) dup @ 20 = IF 1 wr-has !  4 + @ dup p-lo ! p-last !
   inner dup -1 = IF drop 46 ck! ELSE alw set! THEN ELSE drop THEN ;
: outside? ([ -- f ]) 0 8 FOR fpw r@ 1 - 4 * + -4 and @ alw r@ 1 - 4 * + -4 and @ invert and or NEXT 0 = 0 = ;
: any?     ([ -- f ]) fpx @ 8 FOR fpr r@ 1 - 4 * + -4 and @ or fpw r@ 1 - 4 * + -4 and @ or NEXT 0 = 0 = ;
: ms-check ([ k -- code ]) 0 ck ! 0 wr-has !  alw clear32
   dup record -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup wr-tag 24 + NEXT drop ELSE drop THEN
   wr-has @ IF outside? IF 44 ck! THEN THEN  record 19 find-tag nip IF any? IF 45 ck! THEN THEN  ck @ ; export

( ---- M5: in R/S rules, resolved once the regions are known. The
  innermost region holding R's cell, among those of definitions up to the
  rule's own [all, program-wide]: start .. end-S, tz 2. 51 when none holds
  it, or the region is smaller than S. Rewritten in the table in place: a S
  -2 becomes start end-S 2 ---- )
0 VARIABLE if-a ([ cell ])   0 VARIABLE if-i
: in-bad?  ([ -- f ]) if-a @ 4 + @ 1 - if-i @ r-last if-i @ 0 reg@ @ - swap u< ;
: in-set   ([ -- ]) if-i @ 0 reg@ @ if-a @ !  if-i @ r-last 1 + if-a @ 4 + @ - if-a @ 4 + !  2 if-a @ 8 + ! ;
: in-fix   ([ lo:cell -- ]) dup if-a ! @ dup p-lo ! 3 + p-last !  inner dup if-i ! -1 = IF 51 fail ELSE
   in-bad? IF 51 fail ELSE in-set THEN THEN ;
: in-item  ([ it:cell -- ]) dup 8 + @ -2 = IF in-fix ELSE drop THEN ;
: in-tag   ([ t:cell -- ]) dup @ 6 = over 20 + @ -2 = and IF 12 + in-fix ELSE drop THEN ;
: in-its   ([ r:cell -- ]) dup @ -1 = IF drop ELSE dup @ over 4 + @ + swap 12 + swap
   FOR ([ x1:cell -- y1 ]) dup in-item 16 + NEXT drop THEN ;
: in-rec   ([ r d -- ]) in-d ! -4 and dup IF dup in-its tags FOR ([ x1:cell -- y1 ]) dup in-tag 24 + NEXT drop
   ELSE drop THEN ;
: ms-ins   ([ -- ]) ndef @ dup FOR dup r@ - dup record swap in-rec NEXT drop
   dt-pw @ -4 and dup @ FOR dup r@ 4 * + -4 and @ $7ffffff0 in-rec NEXT drop  -1 in-d ! ;

: ms-gather ([ -- ]) 0 ms-err ! 0 ms-at ! 0 ms-nregs ! 0 ms-nimps ! 0 ms-nmods ! 0 nopen ! 0 pwk ! 0 nends !
   -1 cur ! -1 last ! -1 pm-m !  0 0 up@ !  64 FOR 0 r@ 1 - 4 * gone + -4 and ! NEXT  lg-start
   dt-log @ dt-n @ FOR ([ x1:cell -- y1 ]) dup dt-log @ - 2 rshift at !  dup dup lg-item item 4 + NEXT drop
   ms-err @ 0 = IF ms-ins THEN  ms-err @ 0 = IF ms-rules THEN ; export
END-MODULE
