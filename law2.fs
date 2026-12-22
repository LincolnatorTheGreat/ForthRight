( law2.fs -- the Law 2 checker, maximum stack depth, written in Forthright.

  Reads a program's emission log, one cell per pass, and works out for every
  word how far each stack can rise above its height at entry -- P for the
  parameter stack, R for the return stack -- with every callee counted, as
  depth_check.py does. It builds on Law 1: the effect and status of every
  word, by definition number, come from Law 1's results tables.

  Inputs:   log-addr, log-n            the log copy and its length in cells
            $50000 $51000 $52000       Law 1 status, in, out per word
            the declaration table      decl.fs, loaded first, with decl-table
                                       already run on the same log: rec N
                                       comes from each word's record
  Outputs:  $53000 $54000              P and R per word
            err, err-word              first error: 1 recursion with no rec N,
                                       2 X, 3 rec N below 1, 4 the
                                       declaration table is malformed
  Values are kept on the stacks inside each word; VARIABLEs hold the checker's
  state for the word being read. Heights are stored plus a bias of $10000 so
  that unsigned compares work when a word dips below its entry height.      )

$50000 CONSTANT st-tab    $51000 CONSTANT in-tab    $52000 CONSTANT out-tab
$53000 CONSTANT p-tab     $54000 CONSTANT r-tab     $10000 CONSTANT bias
0 VARIABLE log-addr ([ cell ])   0 VARIABLE log-n   0 VARIABLE err   0 VARIABLE err-word
0 VARIABLE this   0 VARIABLE d   0 VARIABLE rr   0 VARIABLE pk   0 VARIABLE rpk
0 VARIABLE sd    0 VARIABLE self-rp  0 VARIABLE self?  0 VARIABLE dead
0 VARIABLE mode  0 VARIABLE nrem  0 VARIABLE recn  0 VARIABLE recf
0 256 BUFFER: optab

( +! and umax come from decl.fs )
: op!    ([ e op -- ]) 4 * optab + ! ;
: op-eff ([ op -- i o ]) 4 * optab + @ dup 4 rshift 15 and swap 15 and ;
: st@    ([ t -- s ]) 4 * st-tab + @ ;
: io@    ([ t -- i o ]) dup 4 * in-tab + @ swap 4 * out-tab + @ ;
: p@     ([ t -- p ]) 4 * p-tab + @ ;
: rt@    ([ t -- r ]) 4 * r-tab + @ ;

( an error: only the first, and never in dead code )
: bad    ([ code -- ]) dead @ IF drop ELSE err @ IF drop ELSE err ! this @ err-word ! THEN THEN ;

( apply an effect i -- o to the height, and raise the peak )
: eff    ([ i o -- ]) dead @ IF drop drop ELSE swap - d +!  d @ pk @ umax pk ! THEN ;

( one simple operation )
: live-op ([ op -- ]) dup 35 = IF drop 2 bad ELSE dup op-eff eff
   dup 5 = IF 1 rr +! THEN  6 = IF -1 rr +! THEN  rr @ rpk @ umax rpk ! THEN ;
: op-cell ([ op -- ]) dead @ IF drop ELSE live-op THEN ;

( a call or jump to this word itself )
: self-call ([ -- ]) 1 self? !  d @ sd @ umax sd !  rr @ self-rp @ umax self-rp !
   this @ st@ 2 = IF 1 dead ! ELSE this @ io@ eff THEN ;
: self-ref  ([ k -- ]) dup 0 = IF drop self-call ELSE 1 = IF 1 dead ! THEN THEN ;

( a call or jump to another word: its peaks count from the height here )
: other-ref ([ t k -- ]) over p@ d @ + pk @ umax pk !
   over rt@ over 0 = IF rr @ 1 + + THEN rpk @ umax rpk !
   dup 0 = IF drop dup st@ 2 = IF drop 1 dead ! ELSE io@ eff THEN ELSE nip 1 = IF 1 dead ! THEN THEN ;
: live-ref  ([ t k -- ]) over this @ = IF nip self-ref ELSE other-ref THEN ;
: ref-cell  ([ t k -- ]) dead @ IF drop drop ELSE live-ref THEN ;

( a word starts, and a word ends )
: new-def ([ pay -- ]) $fffff and this !  bias d !  bias pk !  0 rr !  0 rpk !  0 sd !  0 self-rp !
   0 self? !  0 dead ! ;
: rec-add   ([ -- ]) recn @ 1 - dup sd @ bias umax bias - * pk +!  self-rp @ 1 + * rpk +! ;
( rec N, from the word's record in the declaration table: the tag key 1 )
: rec-read  ([ -- ]) this @ record 1 find-tag recf ! recn !  dt-bad @ IF 4 bad THEN ;
: rec-apply ([ -- ]) rec-read recf @ IF recn @ 1 u< IF 3 bad ELSE rec-add THEN ELSE 1 bad THEN ;
: finish  ([ -- ]) 0 dead !  self? @ IF rec-apply THEN
   pk @ bias - this @ 4 * p-tab + !  rpk @ this @ 4 * r-tab + ! ;

( a NOTE's text is in the table already: skip its cells )
: note-start ([ len -- ]) 3 + 2 rshift dup nrem !  IF 2 mode ! THEN ;
: note-cell  ([ w -- ]) drop -1 nrem +!  nrem @ 0 = IF 0 mode ! THEN ;

( one log cell, by the mode and then by its kind in the top 4 bits;
  the CASE leaves the payload below the kind until an arm takes it )
: kind-cell ([ c -- ]) dup 28 rshift swap $fffffff and swap
   CASE
     1 OF new-def ENDOF
     2 OF note-start ENDOF
     3 OF op-cell ENDOF
     4 OF drop 0 1 eff  1 mode ! ENDOF
     5 OF 0 ref-cell ENDOF
     6 OF 1 ref-cell ENDOF
     7 OF 1 0 eff  2 ref-cell ENDOF
     8 OF drop finish ENDOF
     9 OF drop 0 1 eff ENDOF
     swap drop
   ENDCASE ;
: cell  ([ w -- ]) mode @ dup 1 = IF drop drop 0 mode ! ELSE 2 = IF note-cell ELSE kind-cell THEN THEN ;
: cells ([ a:cell n -- ]) FOR ([ x1:cell -- y1 ]) dup @ cell 4 + NEXT drop ;
: law2  ([ -- ]) 0 err !  0 err-word !  0 mode !  0 dt-bad !  log-addr @ log-n @ cells ;

( the effect of every simple operation, as in*16 + out, by opcode )
18 0 op!   16 1 op!   34 2 op!   35 3 op!   33 4 op!   16 5 op!
1 6 op!   1 7 op!   33 8 op!   33 9 op!   33 10 op!   34 11 op!
34 12 op!   34 13 op!   33 14 op!   33 15 op!   33 16 op!   17 17 op!
33 18 op!   33 19 op!   33 20 op!   33 21 op!   33 22 op!   33 23 op!
49 24 op!   17 25 op!   32 26 op!   17 27 op!   32 28 op!   16 29 op!
1 30 op!   1 31 op!   16 32 op!   1 33 op!   16 34 op!   16 36 op!
1 37 op!   1 38 op!   16 39 op!   32 40 op!   16 41 op!   32 42 op!
1 43 op!   50 44 op!   33 45 op!   33 46 op!   17 47 op!   17 48 op!
32 49 op!   1 50 op!   16 51 op!
1 52 op!   16 53 op!   16 54 op!   17 56 op!   34 57 op!   34 58 op!
