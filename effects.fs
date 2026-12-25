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
    6 X or Sx, not checked yet        7 a callee not yet checked
    8 the word runs past its log span                                    )

MODULE effects
IMPORT logs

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
: op1      ([ op -- ]) 63 and dup 35 = over 55 = or IF drop 6 fail 1 done !
   ELSE op-row dup 4 + @ swap 8 + @ apply THEN ;
: item     ([ pay kind -- ]) CASE 3 OF op1 ENDOF 4 OF drop 0 1 apply ENDOF 9 OF drop 0 1 apply ENDOF
   8 OF drop x-exit 1 done ! ENDOF 5 OF 5 ref ENDOF 6 OF 6 ref ENDOF 7 OF 1 0 apply 7 ref ENDOF
   >r drop r> ENDCASE ;
( ---- the word's effect, into the table ---- )
: part?    ([ -- f ]) sk @ record 5 find-tag nip ;
: flags    ([ -- f ]) part? selfs @ 0 = and ;
: eff-set  ([ i o f -- ]) sk @ 8 eff!  sk @ 4 eff!  sk @ 0 eff! ;
: diverges ([ -- ]) stops @ jmin @ max 0 max  decl? IF d-in over < IF 5 fail THEN drop d-in THEN
   0 flags 2 or eff-set ;
: returns  ([ -- ]) ex-i @ stops @ max jmin @ max  decl? IF d-out d-in - ex-net @ = 0 = IF 4 fail THEN
   d-in over < IF 5 fail THEN drop d-in d-out ELSE dup ex-net @ + THEN flags eff-set ;
: se-begin ([ k -- ]) sk !  0 dd ! 0 mm ! 0 done ! 0 selfs ! 0 nex ! 0 ex-i ! 0 ex-net ! 0 stops ! 0 jmin ! ; export
: se-item  ([ pay kind -- ]) done @ IF drop drop ELSE item THEN ; export
( the word's end: its effect into the table. A word that never reached an
  END, a jump or a call that never returns ran past its log span )
: se-end   ([ -- ]) done @ 0 = IF 8 fail THEN  nex @ IF returns ELSE diverges THEN ; export
END-MODULE
