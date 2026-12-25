( term.fs -- Termination, Law 3: a law module of the run.

  The run calls te-begin at a word's start, te-item for each item of the
  word being checked, before running it, and te-end at the word's end
  [2026-12-24: one run for every law]. It reads the run's own nodes
  [nodes.fs]: the stack at each item is the one term_check.py builds,
  inputs numbered from 0 at the top, and two equal expressions are one
  node. A constant is a node Termination folds: a literal, or + - * and or
  xor = u< on constants, or a shift by less than 32. A value narrowed by a
  test is compared by its root.

  A loop, a jump back to the word itself, or a recursion, a call to it,
  must make the input named by dec N strictly smaller on every pass, using
  only what the U tests on the path have shown, as term_check's rules:
  m - c with c at least 1, when m is at least c; m >> c with c 1..31, and
  m & m-1, when m is not 0. The measure is named, so each pass is checked
  where it is met; nothing is searched. A word with may-end or forever may
  loop without a measure, never recurse without one. A call to a word that
  may not finish needs may-end or forever too. forever must never return.

  The table, te-tab: 3 cells per definition: 1 if it finishes; then for a
  recursion with rec N and a measure that shrinks by subtraction, the
  measure's input and the largest value a caller may pass, else -1 0. A
  call passing a constant above that is refused here.
  Errors, te-err, and the definition, te-at:
    1 dec given by a formula: Law 8   2 more than 64 inputs
    3 dec N, but input N does not get smaller on every pass
    4 a loop or recursion with no dec N, and no may-end or forever
    6 a recursion with no dec N        8 rec N below 33 for a shifting measure
    9 calls a word that may not finish, without may-end or forever
    10 may never finish                11 forever, but it can return
    12 X or Sx, not checked yet         13 passes a constant above a rec limit )

MODULE term
IMPORT logs
IMPORT effects
IMPORT nodes

0 VARIABLE te-tab export   0 VARIABLE te-err export   0 VARIABLE te-at export
0 VARIABLE sk   0 VARIABLE done
: fail     ([ code -- ]) te-err @ IF drop ELSE te-err ! sk @ te-at ! THEN ;
: tab@     ([ t k -- v ]) swap 12 * + te-tab @ + -4 and @ ;
: tab!     ([ v t k -- ]) swap 12 * + te-tab @ + -4 and ! ;
( a word's entry, for Value ranges: 0 finishes, 4 a recursion's measure or -1, 8 its limit )
: te@      ([ t k -- v ]) tab@ ; export
: umin     ([ a b -- m ]) over over u< IF drop ELSE nip THEN ;

( ---- terms are the run's nodes ---- )
: kind     ([ t -- k ]) 0 nf @ ;
: ta       ([ t -- t ]) 4 nf @ ;
: tb       ([ t -- t ]) 8 nf @ ;
: const?   ([ t -- f ]) tconst? ;
: tv       ([ t -- v ]) ulo ;
: c=       ([ t v -- f ]) over const? IF swap tv = ELSE drop drop 0 THEN ;
: same     ([ t u -- f ]) root swap root = ;

( ---- the U tests on the path: the flag, and 1 if the path fell through, f
  not 0, or 0 if it jumped, f = 0. At most 64 ---- )
0 512 BUFFER: guards   0 VARIABLE ng
: guard!   ([ t nz -- ]) ng @ 64 u< IF ng @ 8 * guards + -4 and >r r@ 4 + ! r> ! 1 ng +! ELSE drop drop THEN ;
( the lowest value the tests show for the term old, as term_check's lower_bounds )
0 VARIABLE old   0 VARIABLE lo
: umax     ([ a b -- m ]) over over u< IF nip ELSE drop THEN ;
: at-least ([ t v -- ]) swap old @ same IF lo @ umax lo ! ELSE drop THEN ;
( a term's operands exist only for an operation: test the kind before
  looking inside, since both sides of an and are always run )
: nz-ult   ([ f -- ]) dup kind 22 = IF dup ta const? IF dup tb swap ta tv 1 + at-least ELSE drop THEN
   ELSE drop THEN ;
: ult-c    ([ g -- ]) dup kind 22 = IF dup tb const? IF dup ta swap tb tv at-least ELSE drop THEN ELSE drop THEN ;
: nz-eq0   ([ f -- ]) dup kind 21 = IF dup tb 0 c= IF ta ult-c ELSE drop THEN ELSE drop THEN ;
: g-nz     ([ f -- ]) dup 1 at-least dup nz-ult nz-eq0 ;
: z-eq     ([ f -- ]) dup kind 21 = IF dup tb 0 c= IF dup ta 1 at-least THEN dup ta 0 c= IF dup tb 1 at-least THEN THEN
   drop ;
: g-z      ([ f -- ]) dup z-eq ult-c ;
: g1       ([ a:cell -- ]) dup @ swap 4 + @ IF g-nz ELSE g-z THEN ;
: lo-of    ([ t -- v ]) old ! 0 lo !  ng @ dup FOR dup r@ - 63 and 8 * guards + -4 and g1 NEXT drop lo @ ;

( ---- does new make the measure, input p, smaller: 0 no; 1 by m - c, c in
  rc; 2 by m >> c; 3 by m & m-1 ---- )
0 VARIABLE want   0 VARIABLE rc   0 VARIABLE meas
: d-sub    ([ t -- k ]) tb dup const? IF tv dup rc ! dup 1 u< IF drop 0 ELSE meas @ lo-of swap u< IF 0 ELSE 1 THEN THEN
   ELSE drop 0 THEN ;
: d-rsh    ([ t -- k ]) tb dup const? IF tv 1 - 31 u< IF meas @ lo-of 1 u< IF 0 ELSE 2 THEN ELSE 0 THEN ELSE drop 0 THEN ;
: m-1?     ([ t -- f ]) dup kind 9 = IF dup ta meas @ same swap tb 1 c= and ELSE drop 0 THEN ;
: d-and    ([ t -- k ]) tb m-1? IF meas @ lo-of 1 u< IF 0 ELSE 3 THEN ELSE 0 THEN ;
: decreases ([ new -- k ]) dup kind 64 u< 0 = IF drop 0 ELSE dup ta meas @ same 0 = IF drop 0 ELSE
   dup kind CASE 9 OF d-sub ENDOF 19 OF d-rsh ENDOF 14 OF d-and ENDOF >r drop 0 r> ENDCASE THEN THEN ;

( ---- each pass, a loop's, group 0, or a recursion's, group 1: how many,
  whether every one shrank the measure, the smallest c of an m - c, and
  whether any shrank it by shifting or clearing a bit ---- )
0 8 BUFFER: gn   0 8 BUFFER: gok   0 8 BUFFER: gmin   0 8 BUFFER: gns   0 VARIABLE cg
: gx       ([ buf -- a:cell ]) cg @ 1 and 4 * + -4 and ;
: g!       ([ v buf -- ]) gx ! ;
0 VARIABLE slot+
: rule-of  ([ -- k ]) want @ -1 = IF 0 ELSE want @ nd-input meas !  want @ slot+ @ + pick-n decreases THEN ;
: pass     ([ g -- ]) cg !  1 gn gx +!  rule-of dup 0 = IF drop 0 gok g! ELSE 1 = IF rc @ gmin gx @ umin gmin g!
   ELSE 1 gns g! THEN THEN ;

( ---- calls and jumps, seen before the run runs them: the stack holds the
  callee's arguments, and for a U the flag on top ---- )
0 VARIABLE ff   0 VARIABLE mnf
: finish?  ([ t -- ]) 0 tab@ 1 and 0 = IF 1 mnf ! THEN ;
: oblig    ([ t -- ]) dup 4 tab@ -1 = IF drop ELSE dup 4 tab@ slot+ @ + pick-n dup const? IF tv swap 8 tab@ swap u< IF 13 fail THEN
   ELSE drop drop THEN THEN ;
: to-other ([ t kind -- ]) over finish?  over oblig  CASE 5 OF dup 8 se@ 2 and IF 1 done ! THEN drop ENDOF
   6 OF drop 1 done ! ENDOF 7 OF drop ff @ 1 guard! ENDOF >r drop r> ENDCASE ;
: to-self  ([ t kind -- ]) CASE 5 OF drop 1 pass ENDOF 6 OF drop 0 pass 1 done ! ENDOF
   7 OF drop ng @ >r ff @ 0 guard! 0 pass r> ng !  ff @ 1 guard! ENDOF >r drop r> ENDCASE ;
: ref      ([ t kind -- ]) over sk @ = IF to-self ELSE to-other THEN ;
: op1      ([ op -- ]) 63 and dup 35 = swap 55 = or IF 12 fail 1 done ! THEN ;
( for a U the flag is on top, so the callee's arguments start one below )
: item     ([ pay kind -- ]) CASE 3 OF op1 ENDOF 8 OF drop 1 done ! ENDOF 5 OF 0 slot+ ! 5 ref ENDOF
   6 OF 0 slot+ ! 6 ref ENDOF 7 OF 0 pick-n ff ! 1 slot+ ! 7 ref ENDOF >r drop r> ENDCASE ;

( ---- the verdict ---- )
0 VARIABLE fin   0 VARIABLE nd-p   0 VARIABLE nd-l
: tag?     ([ key -- f ]) sk @ record swap find-tag nip ;
: open?    ([ -- f ]) 3 tag? 8 tag? or ;
: gat      ([ buf g -- v ]) 1 and 4 * + -4 and @ ;
: passes   ([ -- n ]) gn 0 gat gn 1 gat + ;
: all-ok?  ([ -- f ]) want @ -1 = 0 = gok 0 gat and gok 1 gat and ;
( a recursion whose measure shrinks by subtraction: with rec N, a caller may
  pass at most N-1 times c; by shifting only, rec N must allow 33 levels )
: rec-n    ([ -- n f ]) sk @ record 1 find-tag ;
: depth-of ([ -- ]) gmin 0 gat gmin 1 gat umin dup -1 = IF drop rec-n IF 33 u< IF 8 fail THEN ELSE drop THEN
   ELSE rec-n IF 1 - * nd-l ! want @ nd-p ! ELSE drop drop THEN THEN ;
: verdict  ([ -- ]) 1 fin ! -1 nd-p ! 0 nd-l !
   passes IF all-ok? 0 = IF want @ -1 = IF open? 0 = IF 4 fail THEN ELSE 3 fail THEN THEN
      gn 1 gat IF want @ -1 = IF 6 fail THEN THEN
      all-ok? IF gn 1 gat IF depth-of THEN ELSE 0 fin ! THEN THEN
   mnf @ IF open? 0 = IF 9 fail THEN 0 fin ! THEN
   fin @ 0 = open? 0 = and IF 10 fail THEN
   3 tag? sk @ 8 se@ 2 and 0 = and IF 11 fail THEN
   fin @ sk @ 0 tab!  nd-p @ sk @ 4 tab!  nd-l @ sk @ 8 tab! ;

( ---- one word ---- )
: groups   ([ -- ]) 2 FOR r@ 1 - cg !  0 gn g!  1 gok g!  -1 gmin g!  0 gns g! NEXT ;
: te-begin ([ k -- ]) sk !  groups  0 ng ! 0 mnf ! 0 done !
   11 tag? IF 1 fail THEN  sk @ record 2 find-tag IF 1 - ELSE drop -1 THEN want ! ; export
: te-item  ([ pay kind -- ]) done @ IF drop drop ELSE item THEN ; export
: te-end   ([ -- ]) verdict ; export
END-MODULE
