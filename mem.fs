( mem.fs -- Memory safety, Law 5: a law module of the run. See
  memory-safety-design.md.

  M1, 2026-12-24: the regions, their owners and each module's imports,
  gathered from the log once per program. Nothing is refused yet but a
  table that is full or a log whose module marks don't nest.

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
    37 end-module with no module open, or more than 32 open             )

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
: t-end    ([ -- ]) nopen @ IF -1 nopen +! ELSE 37 fail THEN ;

( ---- regions ---- )
0 VARIABLE last   0 VARIABLE ri   0 VARIABLE xi
: reg@     ([ i off -- a:cell ]) swap 24 * + ms-regs @ + -4 and ;
: reg+     ([ t:cell -- ]) ms-nregs @ ri !  dup 4 + @ ri @ 0 reg@ !  dup 8 + @ ri @ 4 reg@ !  12 + @ ri @ 8 reg@ !
   top ri @ 12 reg@ !  last @ ri @ 16 reg@ !  0 ri @ 20 reg@ !  1 ms-nregs +! ;
: t-region ([ t:cell -- ]) ms-nregs @ ms-maxr @ u< IF reg+ ELSE drop 33 fail THEN ;
( an export mark: the newest definition's regions, from the newest down )
: x-more?  ([ -- f ]) xi @ IF xi @ 1 - 16 reg@ @ last @ = ELSE 0 THEN ;
: t-export ([ -- ]) ms-nregs @ xi !  ms-nregs @ FOR x-more? WHILE -1 xi +! 1 xi @ 20 reg@ ! NEXT ;

( ---- imports: import or reexport, and the module's number ---- )
: imp@     ([ i off -- a:cell ]) swap 12 * + ms-imps @ + -4 and ;
: imp+     ([ t:cell f -- ]) ms-nimps @ ri !  ri @ 8 imp@ !  4 + @ ri @ 4 imp@ !  top ri @ 0 imp@ !  1 ms-nimps +! ;
: t-import ([ t:cell f -- ]) ms-nimps @ ms-maxi @ u< IF imp+ ELSE drop drop 35 fail THEN ;

( ---- one program-wide declaration's tags ---- )
: tag1     ([ t:cell -- ]) dup @ CASE 12 OF drop t-module ENDOF 13 OF drop t-end ENDOF 14 OF drop t-export ENDOF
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
: ms-gather ([ -- ]) 0 ms-err ! 0 ms-at ! 0 ms-nregs ! 0 ms-nimps ! 0 ms-nmods ! 0 nopen ! 0 pwk !
   -1 cur ! -1 last !  0 0 up@ !  lg-start
   dt-log @ dt-n @ FOR ([ x1:cell -- y1 ]) dup dt-log @ - 2 rshift at !  dup dup lg-item item 4 + NEXT drop ; export
END-MODULE
