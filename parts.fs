( parts.fs -- grouping helper words with their parent, in Forthright.

  Needs decl.fs, and decl-table run first: a part is a definition whose
  record has the tag  part , key 5. A part's parent is the next definition
  in the log that is not a part. parts.py is the reference;
  crosscheck_parts.py compares the two cell for cell.

  Input:   pt-parent   where to write one cell per definition: its parent's
                       number, or its own when it is not a part
  Output:  pt-err pt-at  the first error and the definition it is in, or 0:
             1 a part with no parent after it
             2 a part used from outside its group
             3 a part's address taken
             4 the declaration table is malformed: a record address that
               isn't a multiple of 4. decl.fs never writes one             )

0 VARIABLE pt-parent ([ cell ])   0 VARIABLE pt-err   0 VARIABLE pt-at
: pfail     ([ code def -- ]) pt-err @ IF drop drop ELSE pt-at ! pt-err ! THEN ;

( ---- is definition k a part: decl.fs's readers. A malformed table is error 4 ---- )
: part?     ([ k -- f ]) dup record dt-bad @ IF drop 4 swap pfail 0 ELSE nip 5 find-tag nip THEN ;

( ---- each definition's parent ---- )
0 VARIABLE waiting   ( the first definition still waiting for its parent )
: set-par   ([ p k -- ]) 4 * pt-parent @ + ! ;
: par@      ([ k -- p ]) 4 * pt-parent @ + @ ;
: fill      ([ p -- ]) waiting @ over waiting @ - FOR over over set-par 1 + NEXT
   drop drop ;
: group-def ([ k -- ]) dup part? IF drop ELSE dup fill dup dup set-par 1 + waiting ! THEN ;
: group-all ([ -- ]) 0 waiting ! 0 ndef @ FOR dup group-def 1 + NEXT drop
   waiting @ ndef @ u< IF 1 waiting @ pfail THEN ;

( ---- every reference to a part: from its own group, and never by address ---- )
0 VARIABLE pcur   0 VARIABLE pskip
: in-part?  ([ t -- f ]) dup par@ = 0 = ;
: ref-part  ([ t kind -- ]) 9 = IF drop 3 pcur @ pfail ELSE par@ pcur @ par@ = 0 = IF 2 pcur @ pfail THEN THEN ;
: ref       ([ t kind -- ]) over in-part? IF ref-part ELSE drop drop THEN ;
: p-cell    ([ c -- ]) dup 28 rshift CASE 1 OF $fffff and pcur ! ENDOF 4 OF drop 1 pskip ! ENDOF
   2 OF $fffffff and 3 + 2 rshift pskip ! ENDOF  5 OF $fffffff and 5 ref ENDOF
   6 OF $fffffff and 6 ref ENDOF  7 OF $fffffff and 7 ref ENDOF  9 OF $fffffff and 9 ref ENDOF
   >r drop r> ENDCASE ;
: p-step    ([ a:cell -- ]) pskip @ IF drop -1 pskip +! ELSE @ p-cell THEN ;
: check-refs ([ -- ]) 0 pskip ! dt-log @ dt-n @ FOR ([ x1:cell -- y1 ]) dup p-step 4 + NEXT drop ;


: part-table ([ -- ]) 0 pt-err ! 0 pt-at ! 0 dt-bad ! group-all pt-err @ 0 = IF check-refs THEN ;
