( effects.fs -- Stack effects, Law 1: a law module of the run.

  The run calls se-begin at a word's start, se-item for each item of the
  word being checked, in log order, before it runs the item, and se-end at
  the word's end [2026-12-24: one run for every law]. The items are read
  once each, in order, as stack_check.py does:
  the state is d, the depth now, and m, the lowest it has been, both from
  the word's start and signed. An operation taking i cells and giving o, by
  its row, makes d - i + o, and m the lower of m and d - i. An exit has
  the effect -m -- d-m. Every exit must change the depth by the same
  amount, and every jump back to the word's own start must leave it as it
  was. A call takes its callee's effect from the table, so words are done
  in definition order. A word with no exit never returns: it diverges, and
  needs only its inputs. A declared effect, from the declaration table,
  must agree.

  The table, se-eff: 3 cells per definition: inputs, outputs, flags: 1 a
  part run inline, a part that doesn't call or jump to itself; 2 it
  diverges. The run reads the same table.
  Errors, se-err, and the definition, se-at:
    1 paths leave different depths     2 a loop changes the depth
    3 a call to itself with no declared effect
    4 the declared effect changes the depth differently
    5 the declared effect has too few inputs
    6 X, not checked yet               7 a callee not yet checked
    8 the word runs past its log span
  Arenas, as stack_check.py: lit D Sx switches the arena with descriptor
  cell D in, the next lit D Sx switches it out; in between every operation
  works on the arena, and the word's own depth waits. A word's flags keep,
  from bit 8 up, the arenas it enters, itself or through its callees: one
  bit per descriptor cell, numbered by se-scan from the whole log.
    9 leaves the word, or calls itself, while an arena is switched in
    10 Sx without its descriptor cell as a literal just before it
    11 enters an arena already switched in, here or through a callee
    12 more than 8 descriptor cells in the program: the run keeps what
       each path knows of 8 [2026-12-25, was 24]                         )

MODULE effects
IMPORT logs
IMPORT nodes

0 VARIABLE se-eff export   0 VARIABLE se-err export   0 VARIABLE se-at export
0 VARIABLE sk   0 VARIABLE dd   0 VARIABLE mm   0 VARIABLE done   0 VARIABLE selfs
0 VARIABLE nex  0 VARIABLE ex-i   0 VARIABLE ex-net   0 VARIABLE stops   0 VARIABLE jmin
: fail     ([ code -- ]) se-err @ IF drop ELSE se-err ! sk @ se-at ! THEN ;
: min      ([ a b -- m ]) over over < IF drop ELSE nip THEN ;
: max      ([ a b -- m ]) over over < IF nip ELSE drop THEN ;
: eff@     ([ t k -- v ]) swap 12 * + se-eff @ + -4 and @ ;
( a word's entry in the table, for the other law modules: 0 inputs 4 outputs 8 flags )
: se@      ([ t k -- v ]) eff@ ; export
: eff!     ([ v t k -- ]) swap 12 * + se-eff @ + -4 and ! ;

( ---- the descriptor cells: every lit D just before an Sx, in the whole
  log, numbered in order ---- )
0 96 BUFFER: se-desc   0 VARIABLE se-nd export
: dsc@     ([ i -- D ]) 31 and 4 * se-desc + -4 and @ ; export
0 VARIABLE fd   0 VARIABLE fi
: d1       ([ i -- ]) dup dsc@ fd @ = IF fi ! ELSE drop THEN ;
: d-idx    ([ D -- i ]) fd ! -1 fi ! se-nd @ dup FOR dup r@ - d1 NEXT drop fi @ ; export
: mask-of  ([ D -- m ]) d-idx dup 0 < IF drop 0 ELSE 8 + 31 and 1 swap lshift THEN ;
: d-add    ([ D -- ]) dup d-idx 0 < IF se-nd @ 8 u< IF se-nd @ 4 * se-desc + -4 and ! 1 se-nd +! ELSE drop 12 se-err ! THEN
   ELSE drop THEN ;
0 VARIABLE sp-p   0 VARIABLE sp-e   0 VARIABLE sp-k   0 VARIABLE sp-v   0 VARIABLE sp-v2
: scan1    ([ pay kind -- ]) dup 3 = IF over 63 and 55 = sp-k @ 4 = and IF sp-v @ d-add THEN THEN
   dup sp-k ! 4 = IF drop sp-v2 @ sp-v ! ELSE drop THEN ;
: se-scan  ([ -- ]) 0 se-nd ! 0 sp-k !  0 lg-def@ sp-p !  ndef @ lg-def@ sp-e !
   sp-e @ sp-p @ - 2 rshift FOR sp-p @ sp-e @ u< WHILE sp-p @ -4 and dup 4 + -4 and @ sp-v2 !
   lg-next >r >r sp-p ! r> r> scan1 NEXT ; export

( ---- the state ---- )
: apply    ([ i o -- ]) >r dd @ swap - dup mm @ min mm !  r> + dd ! ;
( an exit: -m -- d-m, so its net change is d. Every exit's must be the same )
: x-exit   ([ -- ]) nex @ IF dd @ ex-net @ = 0 = IF 1 fail THEN ELSE dd @ ex-net ! THEN
   0 mm @ - ex-i @ max ex-i !  1 nex +! ;

( ---- the word's declared effect: inputs, outputs, and whether there is one ---- )
0 VARIABLE dr ([ cell ])
: decl?    ([ -- f ]) sk @ record -4 and dup dr ! IF dr @ @ -1 = 0 = ELSE 0 THEN ;
: d-in     ([ -- n ]) dr @ @ ;
: d-out    ([ -- n ]) dr @ 4 + @ ;

( ---- a call or jump: to the word itself, or to an earlier word ---- )
: to-self  ([ kind -- ]) 1 selfs !  dup 5 = IF drop decl? IF d-in d-out apply ELSE 3 fail THEN
   ELSE 6 = IF 1 done ! THEN  dd @ IF 2 fail THEN  0 mm @ - jmin @ max jmin ! THEN ;
( a callee that never returns takes its inputs from this stack; only the
  fall-through of a U goes on )
: to-div   ([ t kind -- ]) >r dd @ swap 0 eff@ - mm @ min 0 swap - stops @ max stops !
   r> 7 = 0 = IF 1 done ! THEN ;
( a call goes on after the callee; a jump's way out is an exit )
0 VARIABLE sd   0 VARIABLE sm
: to-word  ([ t kind -- ]) 5 = IF dup 0 eff@ swap 4 eff@ apply ELSE
   dd @ sd ! mm @ sm !  dup 0 eff@ swap 4 eff@ apply x-exit  sd @ dd ! sm @ mm ! THEN ;
: to-other ([ t kind -- ]) over sk @ u< 0 = IF drop drop 7 fail 1 done ! ELSE
   over 8 eff@ 2 and IF to-div ELSE dup >r to-word r> 6 = IF 1 done ! THEN THEN THEN ;
: ref      ([ t kind -- ]) over sk @ = IF nip to-self ELSE to-other THEN ;

( ---- one item, before the run runs it ---- )
( ---- arenas switched in: up to 8, each its descriptor cell and the depth
  state of the stack it was entered from ---- )
0 VARIABLE nsw   0 96 BUFFER: sw   0 VARIABLE ent   0 VARIABLE pk   0 VARIABLE pv
: sw@      ([ i off -- a:cell ]) swap 7 and 12 * + sw + -4 and ;
0 VARIABLE swd   0 VARIABLE swf   0 VARIABLE swm
: sw1      ([ i -- ]) 0 sw@ @ dup swd @ = IF 1 swf ! THEN mask-of swm @ or swm ! ;
( whether D is switched in now, and the mask of every arena switched in )
: sw-has   ([ D -- f ]) swd ! 0 swf ! 0 swm ! nsw @ dup FOR dup r@ - sw1 NEXT drop swf @ ;
: sw-mask  ([ -- m ]) 0 sw-has drop swm @ ;
: x-back   ([ -- ]) -1 nsw +!  nsw @ 4 sw@ @ dd !  nsw @ 8 sw@ @ mm ! ;
: x-in     ([ D -- ]) nsw @ 8 u< IF nsw @ 0 sw@ !  dd @ nsw @ 4 sw@ !  mm @ nsw @ 8 sw@ !  1 nsw +!  0 dd ! 0 mm !
   ELSE drop 11 fail 1 done ! THEN ;
: x-top?   ([ D -- f ]) nsw @ IF nsw @ 1 - 0 sw@ @ = ELSE drop 0 THEN ;
: sx       ([ -- ]) pk @ 4 = 0 = IF 10 fail 1 done ! ELSE 1 0 apply  pv @ dup mask-of ent @ or ent !
   dup x-top? IF drop x-back ELSE dup sw-has IF drop 11 fail 1 done ! ELSE x-in THEN THEN THEN ;
( lit D ! stores an arena's descriptor cell: it counts as entering that
  arena [Memory safety M4, 2026-12-25] )
: st-desc  ([ -- ]) pk @ 4 = IF pv @ mask-of ent @ or ent ! THEN ;
: op1      ([ op -- ]) 63 and dup 35 = IF drop 6 fail 1 done ! ELSE dup 55 = IF drop sx
   ELSE dup 26 = IF st-desc THEN op-row dup 4 + @ swap 8 + @ apply THEN THEN ;
: item     ([ pay kind -- ]) CASE 3 OF op1 ENDOF 4 OF drop 0 1 apply ENDOF 9 OF drop 0 1 apply ENDOF
   8 OF drop x-exit 1 done ! ENDOF 5 OF 5 ref ENDOF 6 OF 6 ref ENDOF 7 OF 1 0 apply 7 ref ENDOF
   >r drop r> ENDCASE ;
( ---- the word's effect, into the table ---- )
: part?    ([ -- f ]) sk @ record 5 find-tag nip ;
: flags    ([ -- f ]) part? selfs @ 0 = and ent @ or ;
: eff-set  ([ i o f -- ]) sk @ 8 eff!  sk @ 4 eff!  sk @ 0 eff! ;
: diverges ([ -- ]) stops @ jmin @ max 0 max  decl? IF d-in over < IF 5 fail THEN drop d-in THEN
   0 flags 2 or eff-set ;
: returns  ([ -- ]) ex-i @ stops @ max jmin @ max  decl? IF d-out d-in - ex-net @ = 0 = IF 4 fail THEN
   d-in over < IF 5 fail THEN drop d-in d-out ELSE dup ex-net @ + THEN flags eff-set ;
: se-begin ([ k -- ]) sk !  0 dd ! 0 mm ! 0 done ! 0 selfs ! 0 nex ! 0 ex-i ! 0 ex-net ! 0 stops ! 0 jmin !
   0 nsw ! 0 ent ! 0 pk ! ; export
( leaving the word, or calling itself, with an arena switched in )
: leaving? ([ pay kind -- f ]) nsw @ IF dup 8 = over 6 = or over 7 = or IF drop drop 1 ELSE 5 = IF sk @ = ELSE drop 0 THEN THEN
   ELSE drop drop 0 THEN ;
( a callee's arenas join this word's, and may not be switched in already )
: callee   ([ pay kind -- ]) dup 5 = over 6 = or swap 7 = or IF dup sk @ = IF drop ELSE 8 eff@ $ffffff00 and
   dup ent @ or ent !  sw-mask and IF 11 fail 1 done ! THEN THEN ELSE drop THEN ;
( the item just seen, for the next Sx: a literal and its value )
: track    ([ pay kind -- ]) dup pk ! 4 = IF drop nd-cur @ 4 + -4 and @ pv ! ELSE drop THEN ;
: se-item  ([ pay kind -- ]) done @ IF drop drop ELSE over over leaving? IF drop drop 9 fail 1 done ! ELSE
   over over callee  done @ IF drop drop ELSE over over item track THEN THEN THEN ; export
( the word's end: its effect into the table. A word that never reached an
  END, a jump or a call that never returns ran past its log span )
: se-end   ([ -- ]) done @ 0 = IF 8 fail THEN  nex @ IF returns ELSE diverges THEN ; export
END-MODULE
