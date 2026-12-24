( depth.fs -- Max stack depth, Law 2: a law module of the run, stage F4.

  One pass over each word's operations, in order, as depth_check.py does,
  after Stack effects has filled its table. Two peaks per word: P, how far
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
    3 X or Sx, not bounded yet                                           )

MODULE depth
IMPORT logs
IMPORT effects

0 VARIABLE dp-peak export   0 VARIABLE dp-err export   0 VARIABLE dp-at export
0 VARIABLE sk   0 VARIABLE dd   0 VARIABLE rr   0 VARIABLE pp   0 VARIABLE rp   0 VARIABLE done
0 VARIABLE ss   0 VARIABLE sr   0 VARIABLE selfc
: fail     ([ code -- ]) dp-err @ IF drop ELSE dp-err ! sk @ dp-at ! THEN ;
: max      ([ a b -- m ]) over over < IF nip ELSE drop THEN ;
: peak@    ([ t k -- v ]) swap 8 * + dp-peak @ + -4 and @ ;
: peak!    ([ v t k -- ]) swap 8 * + dp-peak @ + -4 and ! ;
: up       ([ -- ]) dd @ pp @ max pp !  rr @ rp @ max rp ! ;

( ---- an operation, by its row: data and return cells taken and given ---- )
: op1      ([ op -- ]) 63 and dup 35 = over 55 = or IF drop 3 fail 1 done ! ELSE
   op-row >r dd @ r@ 4 + @ - r@ 8 + @ + dd !  rr @ r@ 12 + @ - r> 16 + @ + rr !  up THEN ;
( ---- a call or a jump ---- )
: self-call ([ -- ]) 1 selfc !  dd @ ss @ max ss !  rr @ sr @ max sr !
   sk @ 8 se@ 2 and IF 1 done ! ELSE dd @ sk @ 0 se@ - sk @ 4 se@ + dd !  up THEN ;
: to-self  ([ kind -- ]) dup 5 = IF drop self-call ELSE 6 = IF 1 done ! THEN THEN ;
: to-other ([ t kind -- ]) over 0 peak@ dd @ + pp @ max pp !
   dup 5 = IF over 4 peak@ rr @ + 1 + ELSE over 4 peak@ THEN rp @ max rp !
   dup 5 = IF drop dup 8 se@ 2 and IF drop 1 done ! ELSE dd @ over 0 se@ - swap 4 se@ + dd ! THEN
   ELSE 6 = IF 1 done ! THEN drop THEN ;
: ref      ([ t kind -- ]) over sk @ = IF nip to-self ELSE to-other THEN ;
: item     ([ pay kind -- ]) CASE 3 OF op1 ENDOF 4 OF drop 1 dd +! up ENDOF 9 OF drop 1 dd +! up ENDOF
   8 OF drop 1 done ! ENDOF 5 OF 5 ref ENDOF 6 OF 6 ref ENDOF 7 OF -1 dd +! 7 ref ENDOF
   >r drop r> ENDCASE ;
0 VARIABLE p   0 VARIABLE pend
: walk     ([ -- ]) sk @ lg-def@ p !  sk @ 1 + lg-def@ pend !
   pend @ p @ - 2 rshift FOR done @ 0 = p @ pend @ u< and WHILE p @ -4 and lg-next >r >r p ! r> r> item NEXT ;

( ---- true recursion: the bound rec N, tag key 1 ---- )
: rec-n    ([ -- n f ]) sk @ record 1 find-tag ;
: bounded  ([ -- ]) rec-n IF dup 1 < IF drop 2 fail ELSE 1 - dup ss @ 0 max * pp +!  sr @ 1 + * rp +! THEN
   ELSE drop 1 fail THEN ;
: dp-word  ([ k -- ]) sk !  0 dd ! 0 rr ! 0 pp ! 0 rp ! 0 done ! 0 ss ! 0 sr ! 0 selfc !
   walk  selfc @ IF bounded THEN  pp @ sk @ 0 peak!  rp @ sk @ 4 peak! ; export
( every definition, 0 to n-1, in order, until one is refused )
: dp-all   ([ n -- ]) 0 dp-err ! 0 dp-at !  0 swap FOR dp-err @ 0 = WHILE dup dp-word 1 + NEXT drop ; export
END-MODULE
