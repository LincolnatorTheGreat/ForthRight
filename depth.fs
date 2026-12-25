( depth.fs -- Max stack depth, Law 2: a law module of the run.

  The run calls dp-begin, dp-item for each item of the word being checked,
  before running it, and dp-end, after Stack effects' se-end, as
  depth_check.py reads the items once each, in order. Two peaks per word: P, how far
  the data stack rises above its height at entry, and Rp, the return stack,
  not counting the caller's return address, which the caller counts. d and
  r are the heights now, signed. An operation moves them by its row; P and
  Rp keep the highest. A call to t: P at least d + t's P, Rp at least
  r + 1 + t's Rp; a jump to t: P at least d + t's P, Rp at least t's Rp, since
  r is 0 at a jump. A jump back to the word itself starts the next pass at
  the same heights. A call to itself, true recursion, needs the tag rec N:
  then P gains N-1 times the highest d at a self-call, and Rp N-1 times the
  highest r there plus 1.

  The table, dp-peak: 2 cells per definition, P and Rp.
  Errors, dp-err, and the definition, dp-at:
    1 recursion with no rec N     2 rec N with N below 1
    3 X, not bounded yet
  Arenas, as depth_check.py: lit D Sx switches an arena in, and the
  literal's cell is the spill; while it is in, operations move the arena,
  whose depth Value ranges checks, and only the return stack and calls'
  return-stack peaks count here; the next lit D Sx switches it out.     )

MODULE depth
IMPORT logs
IMPORT effects
IMPORT nodes

0 VARIABLE dp-peak export   0 VARIABLE dp-err export   0 VARIABLE dp-at export
0 VARIABLE sk   0 VARIABLE dd   0 VARIABLE rr   0 VARIABLE pp   0 VARIABLE rp   0 VARIABLE done
0 VARIABLE ss   0 VARIABLE sr   0 VARIABLE selfc
: fail     ([ code -- ]) dp-err @ IF drop ELSE dp-err ! sk @ dp-at ! THEN ;
: max      ([ a b -- m ]) over over < IF nip ELSE drop THEN ;
: peak@    ([ t k -- v ]) swap 8 * + dp-peak @ + -4 and @ ;
: peak!    ([ v t k -- ]) swap 8 * + dp-peak @ + -4 and ! ;
: up       ([ -- ]) dd @ pp @ max pp !  rr @ rp @ max rp ! ;

( ---- an operation, by its row: data and return cells taken and given ---- )
: rmove    ([ row:cell -- ]) >r rr @ r@ 12 + @ - r> 16 + @ + rr ! ;
( ---- arenas switched in: each its descriptor cell, and d before its literal ---- )
0 VARIABLE nsw   0 64 BUFFER: sw   0 VARIABLE pv
: sw@      ([ i off -- a:cell ]) swap 7 and 8 * + sw + -4 and ;
: sx       ([ -- ]) nsw @ IF nsw @ 1 - 0 sw@ @ pv @ = ELSE 0 THEN
   IF -1 nsw +!  nsw @ 4 sw@ @ dd ! ELSE nsw @ 8 u< IF pv @ nsw @ 0 sw@ !  dd @ 1 - nsw @ 4 sw@ !  1 nsw +! THEN
   dd @ pp @ max pp ! THEN ;
: op1      ([ op -- ]) 63 and dup 35 = IF drop 3 fail 1 done ! ELSE dup 55 = IF drop sx ELSE
   nsw @ IF op-row rmove  rr @ rp @ max rp ! ELSE
   op-row >r dd @ r@ 4 + @ - r@ 8 + @ + dd !  r> rmove  up THEN THEN THEN ;
( ---- a call or a jump ---- )
: self-call ([ -- ]) 1 selfc !  dd @ ss @ max ss !  rr @ sr @ max sr !
   sk @ 8 se@ 2 and IF 1 done ! ELSE dd @ sk @ 0 se@ - sk @ 4 se@ + dd !  up THEN ;
: to-self  ([ kind -- ]) dup 5 = IF drop self-call ELSE 6 = IF 1 done ! THEN THEN ;
: to-other ([ t kind -- ]) over 0 peak@ dd @ + pp @ max pp !
   dup 5 = IF over 4 peak@ rr @ + 1 + ELSE over 4 peak@ THEN rp @ max rp !
   dup 5 = IF drop dup 8 se@ 2 and IF drop 1 done ! ELSE dd @ over 0 se@ - swap 4 se@ + dd ! THEN
   ELSE 6 = IF 1 done ! THEN drop THEN ;
: ref      ([ t kind -- ]) over sk @ = IF nip to-self ELSE to-other THEN ;
: in-call  ([ t -- ]) 4 peak@ rr @ + 1 + rp @ max rp ! ;
( while an arena is in: only the return stack and calls' return peaks )
: item-in  ([ pay kind -- ]) CASE 3 OF op1 ENDOF 5 OF in-call ENDOF >r drop r> ENDCASE ;
: item1    ([ pay kind -- ]) CASE 3 OF op1 ENDOF 4 OF drop 1 dd +! up ENDOF 9 OF drop 1 dd +! up ENDOF
   8 OF drop 1 done ! ENDOF 5 OF 5 ref ENDOF 6 OF 6 ref ENDOF 7 OF -1 dd +! 7 ref ENDOF
   >r drop r> ENDCASE ;
: item     ([ pay kind -- ]) nsw @ IF item-in ELSE item1 THEN ;
( ---- true recursion: the bound rec N, tag key 1 ---- )
: rec-n    ([ -- n f ]) sk @ record 1 find-tag ;
: bounded  ([ -- ]) rec-n IF dup 1 < IF drop 2 fail ELSE 1 - dup ss @ 0 max * pp +!  sr @ 1 + * rp +! THEN
   ELSE drop 1 fail THEN ;
: dp-begin ([ k -- ]) sk !  0 dd ! 0 rr ! 0 pp ! 0 rp ! 0 done ! 0 ss ! 0 sr ! 0 selfc ! 0 nsw ! ; export
: dp-item  ([ pay kind -- ]) done @ IF drop drop ELSE dup 4 = IF nd-cur @ 4 + -4 and @ pv ! THEN item THEN ; export
: dp-end   ([ -- ]) selfc @ IF bounded THEN  pp @ sk @ 0 peak!  rp @ sk @ 4 peak! ; export
END-MODULE
