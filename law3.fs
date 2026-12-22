( law3.fs -- the Law 3 checker, termination and recursion depth, in Forthright.
  term_check.py is the reference; crosscheck_law3.py compares the two.

  Every word is read once, along its one path: HAL code has no merges, and
  each U's jump side ends where it jumps. Each stack slot holds a TERM built
  from the word's inputs. At every jump back to the word, a loop, and every
  call to itself, recursion, the measure -- the input named by  dec N  --
  must be provably smaller, using only the U tests passed on the way:
      m - c      c >= 1, needs  m >= c        rule 1, c
      m >> c     1 <= c <= 31, needs  m >= 1  rule 2
      m & m-1      needs  m >= 1                rule 3
  A word that loops with no witness must be  may-end  or  forever ; one that
  recurses always needs a witness, since each level holds a return address.

  TERMS live in one arena of 3-cell nodes, tag a b, in postfix order: a
  node's operands are earlier nodes. Tags: 0 a constant, a its value; 1 an
  input, a its slot, 0 = top at entry; 2 an unknown value, a a serial
  number, never shared; 16 + opcode an operation on nodes a and b, b being
  -1 for invert. Constants and operations are INTERNED: a node is looked up
  before it is added, so equal terms are the same node and comparing two
  terms is one compare. Nodes 0..63 are the inputs, written once; each word
  starts the arena again just above them.

  Inputs:   tm-log tm-n             the log copy and its length in cells
            $50000 $51000 $52000    Law 1 status, in, out per word
            the declaration table   decl.fs, with decl-table already run
  Outputs, per word:  $20000 class: 0 ends, 1 may-end, 2 forever
            $21000 measure: N of dec N, 0 none   $22000 rule: 0, 1 sub, 2 shift
            $23000 its c   $24000 rec N, 0 none   $25000 $26000 what a caller
            must respect: measure slot + 1 and the largest value allowed
            $27000 finishes, 1 or 0, for callers
            $28000 the count of obligations, then 4 cells each: caller,
            callee, argument with 1 = top, largest value allowed
            tm-err tm-errw   the first error and its word:
              1 more than 64 inputs   2 X   3 an unknown operation
              4 dec N, but input N doesn't get smaller on every pass
              5 a loop or recursion with no witness   7 recursion with no
              witness in a may-end or forever word   9 rec N below 33 for a
              shift rule   10 calls a word that may not finish   12 forever,
              but it can return   13 a constant argument above a rec limit
              14 the checker's own tables are full   15 the declaration table
              is malformed   16 rec N below 1   17 a measure that is a formula,
              dec [ ... ]: using a formula needs Law 8                        )

$20000 CONSTANT tm-cls    $21000 CONSTANT tm-meas   $22000 CONSTANT tm-rk
$23000 CONSTANT tm-rc     $24000 CONSTANT tm-recn   $25000 CONSTANT tm-np
$26000 CONSTANT tm-nl     $27000 CONSTANT tm-fin    $28000 CONSTANT tm-obl
$30000 CONSTANT tm-terms  $40000 CONSTANT tm-stk    $44000 CONSTANT tm-rs
$44800 CONSTANT tm-gd     $46800 CONSTANT tm-fr
$50000 CONSTANT tm-st     $51000 CONSTANT tm-in     $52000 CONSTANT tm-out
5400 CONSTANT tm-maxn   4096 CONSTANT tm-maxs   512 CONSTANT tm-maxr
1024 CONSTANT tm-maxg   256 CONSTANT tm-maxf   1000 CONSTANT tm-maxo

0 VARIABLE tm-log ([ cell ])   0 VARIABLE tm-n   0 VARIABLE tm-err   0 VARIABLE tm-errw
0 VARIABLE tm-this   0 VARIABLE tm-mode   0 VARIABLE tm-nrem   0 VARIABLE tm-dead
0 VARIABLE tm-tn   0 VARIABLE tm-fresh   0 VARIABLE tm-sp   0 VARIABLE tm-base   0 VARIABLE tm-nf
0 VARIABLE tm-rsp   0 VARIABLE tm-ng   0 VARIABLE tm-nob   0 VARIABLE tm-curop
0 VARIABLE tm-want   0 VARIABLE tm-fe   0 VARIABLE tm-me   0 VARIABLE tm-rec   0 VARIABLE tm-recf
0 VARIABLE tm-loops   0 VARIABLE tm-recs   0 VARIABLE tm-ok   0 VARIABLE tm-ms   0 VARIABLE tm-mnf
0 VARIABLE tm-finok   0 VARIABLE tm-open

( the first error only; the rest of the program is then skipped )
: tm-bad   ([ code -- ]) tm-err @ IF drop ELSE tm-err ! tm-this @ tm-errw ! THEN  1 tm-dead ! ;
: tm-live  ([ -- f ]) tm-dead @ tm-err @ or 0 = ;

( ---- the term arena ---- )
: tm-node  ([ t -- a ]) 3 * 4 * tm-terms + ;
: tm-tag   ([ t -- x ]) tm-node @ ;
: tm-a     ([ t -- x ]) tm-node 4 + @ ;
: tm-b     ([ t -- x ]) tm-node 8 + @ ;
: tm-k?    ([ t -- f ]) tm-tag 0 = ;
( is node t the constant v? )
: tm-c?    ([ t v -- f ]) over tm-k? IF swap tm-a = ELSE drop drop 0 THEN ;
0 VARIABLE tm-qt   0 VARIABLE tm-qa   0 VARIABLE tm-qb   0 VARIABLE tm-hit
: tm-put   ([ -- t ]) tm-tn @ tm-maxn u< IF
      tm-qt @ tm-tn @ tm-node !  tm-qa @ tm-tn @ tm-node 4 + !  tm-qb @ tm-tn @ tm-node 8 + !
      tm-tn @  1 tm-tn +!
   ELSE 14 tm-bad 0 THEN ;
: tm-same? ([ t -- f ]) dup tm-tag tm-qt @ =  over tm-a tm-qa @ = and  swap tm-b tm-qb @ = and ;
: tm-look  ([ -- ]) -1 tm-hit !  tm-tn @ 64 - FOR r@ 63 + dup tm-same? IF tm-hit ! ELSE drop THEN NEXT ;
: tm-intern ([ tag a b -- t ]) tm-qb ! tm-qa ! tm-qt !  tm-look  tm-hit @ -1 = IF tm-put ELSE tm-hit @ THEN ;
: tm-const ([ v -- t ]) 0 swap 0 tm-intern ;
: tm-opq   ([ -- t ]) 2 tm-qt !  tm-fresh @ tm-qa !  0 tm-qb !  1 tm-fresh +!  tm-put ;
( inputs are nodes 0..63, written once )
: tm-in!   ([ p -- ]) 1 over tm-node !  dup over tm-node 4 + !  0 swap tm-node 8 + ! ;
: tm-inputs ([ -- ]) 64 FOR r@ 1 - tm-in! NEXT ;

( ---- the symbolic stacks ----
  One array holds the data stack; while an arena is switched in, the stack
  starts again at tm-base, and its items below that are unknown values )
: tm-slot  ([ i -- a ]) 4 * tm-stk + ;
: tm-push  ([ t -- ]) tm-sp @ tm-maxs u< IF tm-sp @ tm-slot !  1 tm-sp +! ELSE drop 14 tm-bad THEN ;
: tm-pop   ([ -- t ]) tm-sp @ tm-base @ = IF tm-nf @ IF tm-opq ELSE 1 tm-bad 0 THEN
   ELSE -1 tm-sp +!  tm-sp @ tm-slot @ THEN ;
( item p from the top of the current stack, if there is one )
: tm-pick  ([ p -- t f ]) dup tm-sp @ tm-base @ - u< IF tm-sp @ swap - 1 - tm-slot @ 1 ELSE drop 0 0 THEN ;
( at entry: input 63 at the bottom, input 0 on top )
: tm-stk0  ([ -- ]) 64 FOR 64 r@ - r@ 1 - tm-slot ! NEXT ;
: tm-pops  ([ n -- ]) FOR tm-pop drop NEXT ;
: tm-opqs  ([ n -- ]) FOR tm-opq tm-push NEXT ;
: tm-rslot ([ i -- a ]) 4 * tm-rs + ;
: tm-tor   ([ -- ]) tm-pop  tm-rsp @ tm-maxr u< IF tm-rsp @ tm-rslot !  1 tm-rsp +! ELSE drop 14 tm-bad THEN ;
: tm-fromr ([ -- ]) tm-rsp @ IF -1 tm-rsp +!  tm-rsp @ tm-rslot @ tm-push THEN ;
: tm-rfetch ([ -- ]) tm-rsp @ IF tm-rsp @ 1 - tm-rslot @ tm-push THEN ;

( ---- operations on terms: constants fold, the rest become nodes ---- )
0 VARIABLE tm-fa   0 VARIABLE tm-fb   0 VARIABLE tm-fo
: tm-foldable ([ -- f ]) tm-fo @ CASE
     8 OF 1 ENDOF  9 OF 1 ENDOF  10 OF 1 ENDOF  14 OF 1 ENDOF  15 OF 1 ENDOF
     16 OF 1 ENDOF  21 OF 1 ENDOF  22 OF 1 ENDOF
     18 OF tm-fb @ tm-a 32 u< ENDOF  19 OF tm-fb @ tm-a 32 u< ENDOF
     0 swap
   ENDCASE ;
: tm-can   ([ -- f ]) tm-fa @ tm-k? tm-fb @ tm-k? and IF tm-foldable ELSE 0 THEN ;
: tm-calc  ([ x y -- v ]) tm-fo @ CASE
     8 OF + ENDOF  9 OF - ENDOF  10 OF * ENDOF  14 OF and ENDOF  15 OF or ENDOF
     16 OF xor ENDOF  21 OF = ENDOF  22 OF u< ENDOF
     18 OF 31 and lshift ENDOF  19 OF 31 and rshift ENDOF
     >r drop drop 0 r>
   ENDCASE ;
: tm-fold  ([ a b op -- t ]) tm-fo ! tm-fb ! tm-fa !
   tm-can IF tm-fa @ tm-a tm-fb @ tm-a tm-calc tm-const
   ELSE tm-fo @ 16 + tm-fa @ tm-fb @ tm-intern THEN ;
: tm-binop ([ -- ]) tm-pop tm-pop swap tm-curop @ tm-fold tm-push ;
: tm-inv   ([ -- ]) tm-pop 33 swap -1 tm-intern tm-push ;
( select: a if the flag is the constant 1, b if it is 0, else unknown )
: tm-sel   ([ -- ]) tm-pop tm-fo !  tm-pop tm-fb !  tm-pop tm-fa !
   tm-fo @ 1 tm-c? IF tm-fa @ ELSE tm-fo @ 0 tm-c? IF tm-fb @ ELSE tm-opq THEN THEN tm-push ;

( ---- arenas: Sx switches the data stack, as in term_check.py ----
  frames are 3 cells: whether D was a known constant, its value, the base )
0 VARIABLE tm-dk   0 VARIABLE tm-dv
: tm-fslot ([ i -- a ]) 12 * tm-fr + ;
: tm-d     ([ -- ]) tm-sp @ tm-base @ = 0 = IF tm-sp @ 1 - tm-slot @ tm-k? ELSE 0 THEN
   IF tm-pop tm-a tm-dv ! 1 tm-dk ! ELSE 0 tm-dv ! 0 tm-dk ! THEN ;
: tm-back? ([ -- f ]) tm-nf @ IF tm-nf @ 1 - tm-fslot dup @ tm-dk @ = swap 4 + @ tm-dv @ = and ELSE 0 THEN ;
: tm-leave ([ -- ]) -1 tm-nf +!  tm-base @ tm-sp !  tm-nf @ tm-fslot 8 + @ tm-base ! ;
: tm-enter ([ -- ]) tm-nf @ tm-maxf u< IF
      tm-dk @ tm-nf @ tm-fslot !  tm-dv @ tm-nf @ tm-fslot 4 + !  tm-base @ tm-nf @ tm-fslot 8 + !
      1 tm-nf +!  tm-sp @ tm-base !
   ELSE 14 tm-bad THEN ;
: tm-xchg  ([ -- ]) tm-d tm-back? IF tm-leave ELSE tm-enter THEN ;

( ---- guards: the U tests passed so far, 2 cells: the flag's term, and
  1 if the path fell through, flag nonzero, or 0 if it jumped, flag zero ---- )
: tm-gslot ([ i -- a ]) 8 * tm-gd + ;
: tm-guard ([ f kind -- ]) tm-ng @ tm-maxg u< IF tm-ng @ tm-gslot 4 + !  tm-ng @ tm-gslot !  1 tm-ng +!
   ELSE drop drop 14 tm-bad THEN ;
( the lower bound the guards give term tm-lt, as lower_bounds does )
0 VARIABLE tm-lt   0 VARIABLE tm-lo
: tm-least ([ v -- ]) tm-lo @ umax tm-lo ! ;
( c + 1, but the largest value stays itself )
: tm-c1    ([ c -- c' ]) dup -1 = 0 = + ;
: tm-nz-ult ([ f -- ]) dup tm-a tm-k? over tm-b tm-lt @ = and IF tm-a tm-a tm-c1 tm-least ELSE drop THEN ;
: tm-ult-c ([ g -- ]) dup tm-a tm-lt @ = over tm-b tm-k? and IF tm-b tm-a tm-least ELSE drop THEN ;
: tm-nz-eq ([ f -- ]) dup tm-b 0 tm-c? IF tm-a dup tm-tag 38 = IF tm-ult-c ELSE drop THEN ELSE drop THEN ;
: tm-g-nz  ([ f -- ]) dup tm-lt @ = IF 1 tm-least THEN
   dup tm-tag 38 = IF dup tm-nz-ult THEN  dup tm-tag 37 = IF dup tm-nz-eq THEN  drop ;
: tm-z-eq  ([ f -- ]) dup tm-b 0 tm-c? over tm-a tm-lt @ = and IF 1 tm-least THEN
   dup tm-a 0 tm-c? over tm-b tm-lt @ = and IF 1 tm-least THEN  drop ;
: tm-g-z   ([ f -- ]) dup tm-tag 37 = IF dup tm-z-eq THEN  dup tm-tag 38 = IF dup tm-ult-c THEN  drop ;
: tm-g     ([ i -- ]) tm-gslot dup @ swap 4 + @ IF tm-g-nz ELSE tm-g-z THEN ;
: tm-lb    ([ t -- lo ]) tm-lt !  0 tm-lo !  tm-ng @ FOR r@ 1 - tm-g NEXT  tm-lo @ ;

( ---- the measure: does term tm-new make input tm-old smaller? -> rule c,
  or 0 0. tm-new is an operation whose first operand is tm-old ---- )
0 VARIABLE tm-old   0 VARIABLE tm-new
: tm-at-least1 ([ -- f ]) tm-old @ tm-lb 0 = 0 = ;
: tm-dsub  ([ -- k c ]) tm-new @ tm-b dup tm-k? IF
      tm-a dup 1 u< 0 =  over tm-old @ tm-lb swap u< 0 =  and IF 1 swap ELSE drop 0 0 THEN
   ELSE drop 0 0 THEN ;
: tm-drsh  ([ -- k c ]) tm-new @ tm-b dup tm-k? IF
      tm-a dup 1 - 31 u< tm-at-least1 and IF 2 swap ELSE drop 0 0 THEN
   ELSE drop 0 0 THEN ;
: tm-dclr  ([ -- k c ]) tm-new @ tm-b dup tm-tag 25 = IF
      dup tm-a tm-old @ =  swap tm-b 1 tm-c? and  tm-at-least1 and IF 3 1 ELSE 0 0 THEN
   ELSE drop 0 0 THEN ;
: tm-rule  ([ -- k c ]) tm-new @ tm-tag CASE 25 OF tm-dsub ENDOF  35 OF tm-drsh ENDOF  30 OF tm-dclr ENDOF
     >r 0 0 r>
   ENDCASE ;
: tm-decr  ([ new -- k c ]) dup tm-new !  dup tm-tag 16 u< IF drop 0 0 ELSE
   tm-a tm-old @ = IF tm-rule ELSE 0 0 THEN THEN ;
( one pass: keep the smallest c of the sub rules, or note a failure )
: tm-keep  ([ k c -- ]) over 0 = IF drop drop 0 tm-ok ! ELSE
   swap 1 = IF tm-ms @ over u< IF drop ELSE tm-ms ! THEN ELSE drop THEN THEN ;
: tm-slotp ([ p -- ]) tm-pick IF tm-decr tm-keep ELSE drop 0 tm-ok ! THEN ;
: tm-pass  ([ -- ]) tm-want @ IF tm-want @ 1 - dup tm-old !
   dup 64 u< IF tm-slotp ELSE drop 0 tm-ok ! THEN THEN ;

( ---- calls, jumps and conditional jumps ---- )
: tm-div?  ([ t -- f ]) 4 * tm-st + @ 2 = ;
: tm-eff   ([ t -- ]) dup 4 * tm-in + @ tm-pops  4 * tm-out + @ tm-opqs ;
: tm-self-call ([ -- ]) 1 tm-recs !  tm-pass  tm-this @ tm-div? IF 1 tm-dead ! ELSE tm-this @ tm-eff THEN ;
: tm-self-tj   ([ -- ]) 1 tm-loops !  tm-pass  1 tm-dead ! ;
: tm-self-tjz  ([ f -- ]) dup 0 tm-guard  1 tm-loops !  tm-pass  -1 tm-ng +!  1 tm-guard ;
: tm-finchk ([ t -- ]) 4 * tm-fin + @ 0 = IF 1 tm-mnf ! THEN ;
( a call into a word with rec N: its measure argument must be small enough )
0 VARIABLE tm-ot
: tm-limit ([ -- l ]) tm-ot @ 4 * tm-nl + @ ;
: tm-onote ([ -- ]) tm-nob @ tm-maxo u< IF
      tm-this @  tm-nob @ 16 * tm-obl + 4 + !   tm-ot @  tm-nob @ 16 * tm-obl + 8 + !
      tm-ot @ 4 * tm-np + @  tm-nob @ 16 * tm-obl + 12 + !   tm-limit  tm-nob @ 16 * tm-obl + 16 + !
      1 tm-nob +!
   ELSE 14 tm-bad THEN ;
: tm-argc  ([ t -- ]) dup tm-k? IF tm-a tm-limit swap u< IF 13 tm-bad THEN ELSE drop tm-onote THEN ;
: tm-arg   ([ -- ]) tm-ot @ 4 * tm-np + @ 1 - tm-pick IF tm-argc ELSE drop tm-onote THEN ;
: tm-oblig ([ t -- ]) dup tm-ot !  4 * tm-np + @ IF tm-arg THEN ;
: tm-call  ([ t -- ]) dup tm-finchk  dup tm-oblig  dup tm-div? IF drop 1 tm-dead ! ELSE tm-eff THEN ;
: tm-tj    ([ t -- ]) dup tm-finchk  tm-oblig  1 tm-dead ! ;
: tm-tjz   ([ f t -- ]) dup tm-finchk  tm-oblig  1 tm-guard ;
( k: 0 call, 1 jump, 2 conditional jump )
: tm-ref2  ([ t -- ]) tm-pop swap dup tm-this @ = IF drop tm-self-tjz ELSE tm-tjz THEN ;
: tm-ref   ([ t k -- ]) dup 2 = IF drop tm-ref2 ELSE
   over tm-this @ = IF nip IF tm-self-tj ELSE tm-self-call THEN
   ELSE IF tm-tj ELSE tm-call THEN THEN THEN ;

( ---- simple operations, by a category per opcode ---- )
0 240 BUFFER: tm-cats
: tm-cat!  ([ c op -- ]) 4 * tm-cats + ! ;
: tm-over  ([ -- ]) tm-pop tm-pop  dup tm-push  swap tm-push tm-push ;
: tm-op    ([ op -- ]) dup 59 u< IF 4 * tm-cats + @ ELSE drop 19 THEN CASE
     1 OF tm-pop dup tm-push tm-push ENDOF
     2 OF tm-pop drop ENDOF
     3 OF tm-pop tm-pop swap tm-push tm-push ENDOF
     4 OF tm-over ENDOF
     5 OF tm-pop tm-pop drop tm-push ENDOF
     6 OF tm-tor ENDOF
     7 OF tm-fromr ENDOF
     8 OF tm-rfetch ENDOF
     9 OF tm-binop ENDOF
     10 OF tm-inv ENDOF
     11 OF tm-sel ENDOF
     12 OF 2 tm-pops 2 tm-opqs ENDOF
     13 OF 1 tm-pops 1 tm-opqs ENDOF
     14 OF 2 tm-pops ENDOF
     15 OF 1 tm-pops ENDOF
     16 OF 1 tm-opqs ENDOF
     17 OF 2 tm-bad ENDOF
     18 OF tm-xchg ENDOF
     3 tm-bad
   ENDCASE ;

( ---- the end of a word: its verdict ---- )
: tm-out!  ([ v tab:cell -- ]) tm-this @ 4 * + ! ;
: tm-depth ([ -- ]) tm-recf @ IF tm-rec @ 1 u< IF 16 tm-bad THEN THEN
   tm-ms @ -1 = IF 2 tm-rk tm-out!  tm-recf @ IF tm-rec @ 33 u< IF 9 tm-bad THEN THEN
   ELSE 1 tm-rk tm-out!  tm-ms @ tm-rc tm-out!
      tm-recf @ IF tm-want @ tm-np tm-out!  tm-rec @ 1 - tm-ms @ * tm-nl tm-out! THEN THEN
   tm-recf @ IF tm-rec @ tm-recn tm-out! THEN ;
: tm-found ([ -- ]) tm-want @ tm-meas tm-out!  tm-recs @ IF tm-depth THEN ;
: tm-nowit ([ -- ]) tm-open @ 0 = IF 5 tm-bad ELSE tm-recs @ IF 7 tm-bad ELSE 0 tm-finok ! THEN THEN ;
: tm-lr    ([ -- ]) tm-want @ IF tm-ok @ IF tm-found ELSE 4 tm-bad THEN ELSE tm-nowit THEN ;
: tm-class ([ -- c ]) tm-finok @ IF 0 ELSE tm-fe @ IF 2 ELSE 1 THEN THEN ;
: tm-final ([ -- ]) 1 tm-finok !  tm-fe @ tm-me @ or tm-open !
   0 tm-meas tm-out!  0 tm-rk tm-out!  0 tm-rc tm-out!  0 tm-recn tm-out!  0 tm-np tm-out!  0 tm-nl tm-out!
   tm-loops @ tm-recs @ or IF tm-lr THEN
   tm-mnf @ IF tm-open @ IF 0 tm-finok ! ELSE 10 tm-bad THEN THEN
   tm-fe @ IF tm-this @ tm-div? 0 = IF 12 tm-bad THEN THEN
   tm-finok @ tm-fin tm-out!  tm-class tm-cls tm-out! ;
: tm-finish ([ -- ]) tm-err @ 0 = IF tm-final THEN  0 tm-dead ! ;

( ---- a word starts: its tags from the declaration table ---- )
: tm-tags  ([ -- ]) tm-this @ record  dup 11 find-tag nip IF 17 tm-bad THEN
   dup 2 find-tag drop tm-want !  dup 3 find-tag nip tm-fe !
   dup 8 find-tag nip tm-me !  1 find-tag tm-recf ! tm-rec !  dt-bad @ IF 15 tm-bad THEN ;
: tm-new-def ([ pay -- ]) $fffff and tm-this !  64 tm-sp !  0 tm-base !  0 tm-nf !  0 tm-rsp !
   0 tm-ng !  64 tm-tn !  0 tm-loops !  0 tm-recs !  1 tm-ok !  -1 tm-ms !  0 tm-mnf !  0 tm-dead !
   tm-stk0 tm-tags ;

( ---- reading the log, as law2.fs does ---- )
: tm-note-start ([ len -- ]) 3 + 2 rshift dup tm-nrem !  IF 2 tm-mode ! THEN ;
: tm-note-cell  ([ w -- ]) drop -1 tm-nrem +!  tm-nrem @ 0 = IF 0 tm-mode ! THEN ;
: tm-opcell ([ op -- ]) tm-live IF dup tm-curop ! tm-op ELSE drop THEN ;
: tm-refcell ([ t k -- ]) tm-live IF tm-ref ELSE drop drop THEN ;
: tm-addr  ([ -- ]) tm-live IF tm-opq tm-push THEN ;
: tm-kind  ([ c -- ]) dup 28 rshift swap $fffffff and swap
   CASE
     1 OF tm-new-def ENDOF
     2 OF tm-note-start ENDOF
     3 OF tm-opcell ENDOF
     4 OF drop 1 tm-mode ! ENDOF
     5 OF 0 tm-refcell ENDOF
     6 OF 1 tm-refcell ENDOF
     7 OF 2 tm-refcell ENDOF
     8 OF drop tm-finish ENDOF
     9 OF drop tm-addr ENDOF
     swap drop
   ENDCASE ;
: tm-lit   ([ v -- ]) tm-live IF tm-const tm-push ELSE drop THEN  0 tm-mode ! ;
: tm-cell  ([ w -- ]) tm-mode @ dup 1 = IF drop tm-lit ELSE 2 = IF tm-note-cell ELSE tm-kind THEN THEN ;
: tm-cells ([ a:cell n -- ]) FOR ([ x1:cell -- y1 ]) dup @ tm-cell 4 + NEXT drop ;
: law3     ([ -- ]) 0 tm-err !  0 tm-errw !  0 tm-mode !  0 dt-bad !  0 tm-nob !  0 tm-fresh !
   tm-inputs  tm-log @ tm-n @ tm-cells  tm-nob @ tm-obl ! ;

( the category of every opcode: 1 dup 2 drop 3 swap 4 over 5 nip 6 >r 7 r>
  8 r@ 9 a binary operation 10 invert 11 select 12 two in, two unknown out
  13 one in, one unknown out 14 two in 15 one in 16 one unknown out 17 X
  18 Sx 19 unknown )
1 0 tm-cat!   2 1 tm-cat!   3 2 tm-cat!   4 3 tm-cat!   5 4 tm-cat!   6 5 tm-cat!
7 6 tm-cat!   8 7 tm-cat!   9 8 tm-cat!   9 9 tm-cat!   9 10 tm-cat!  19 11 tm-cat!
19 12 tm-cat!  12 13 tm-cat!  9 14 tm-cat!  9 15 tm-cat!  9 16 tm-cat!  10 17 tm-cat!
9 18 tm-cat!   9 19 tm-cat!   9 20 tm-cat!   9 21 tm-cat!   9 22 tm-cat!   9 23 tm-cat!
11 24 tm-cat!  13 25 tm-cat!  14 26 tm-cat!  13 27 tm-cat!  14 28 tm-cat!  15 29 tm-cat!
16 30 tm-cat!  16 31 tm-cat!  15 32 tm-cat!  16 33 tm-cat!  15 34 tm-cat!  17 35 tm-cat!
15 36 tm-cat!  16 37 tm-cat!  16 38 tm-cat!  15 39 tm-cat!  14 40 tm-cat!  15 41 tm-cat!
14 42 tm-cat!  19 43 tm-cat!  19 44 tm-cat!  9 45 tm-cat!   9 46 tm-cat!   19 47 tm-cat!
13 48 tm-cat!  14 49 tm-cat!  16 50 tm-cat!  15 51 tm-cat!  16 52 tm-cat!  15 53 tm-cat!
15 54 tm-cat!  18 55 tm-cat!
( 56 Sp unknown for now; 57 um* and 58 um+; 11 and 12 retired )
19 56 tm-cat!  12 57 tm-cat!  12 58 tm-cat!
