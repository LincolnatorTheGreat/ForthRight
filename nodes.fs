( nodes.fs -- the run's values: nodes, interned, and the stacks that hold
  them. The run, run.fs, steps through a word with them; the law modules
  read them at the run's events. See run-design.md.

  A node, 40 bytes:  +0 its operation  +4 +8 +12 its operands  +16 +20 +24
  +28 its interval: lo hi tz rd, as ivals.fs keeps it  +32 the next node in
  its interning bucket  +36 1 if it is a constant as Termination folds
  them. Operations: an opcode 0..63; for the second result of a two-result
  opcode, the opcode + 64, held as W below Z; 128 a constant, its value the
  first operand; 129 an input, numbered from 0 at the top of the stack at
  the word's start; 130 A at the start; 131 an address taken; 132 a fresh
  value; 133 a value narrowed by a test, its root the first operand. A
  select keeps its flag as the third operand. Opaque values carry a serial
  number, so no two are equal.

  Interning, as decided 2026-12-21: the table has 2**b cells, b from the
  word's length; a bucket entry at or above the arena's counter, or below
  the arena, reads as empty, so a new word clears nothing. Buckets are
  chained, so the table never fills.

  Inputs:   nd-arena nd-size   the node arena and its size in bytes
            nd-hash nd-hmax    the interning table's area, room for
                               2**hmax cells, hmax 4..16
  Errors: two kinds. vfail, Value ranges: recorded in rn-err and rn-at
  only while nd-vr is 1, the first one kept. sfail, the run's own limits,
  always: nd-err and nd-at. nd-cur is the log cell being run.           )

MODULE nodes
IMPORT ivals

0 VARIABLE nd-arena export   0 VARIABLE nd-size export
0 VARIABLE nd-hash export    0 VARIABLE nd-hmax export
0 VARIABLE rn-err export     0 VARIABLE rn-at export
0 VARIABLE nd-err export     0 VARIABLE nd-at export
0 VARIABLE nd-cur export     1 VARIABLE nd-vr export
0 VARIABLE top   0 VARIABLE count   4 VARIABLE bits
: vfail    ([ code -- ]) nd-vr @ rn-err @ 0 = and IF rn-err ! nd-cur @ rn-at ! ELSE drop THEN ; export
: sfail    ([ code -- ]) nd-err @ IF drop ELSE nd-err ! nd-cur @ nd-at ! THEN ; export

( ---- nodes. A full arena gives the scratch node, after error 5, so every
  store stays inside memory the run owns ---- )
0 40 BUFFER: scratch
: scratch@ ([ -- n ]) scratch ; export
: nf       ([ n off -- a:cell ]) + -4 and ; export
: new      ([ -- n ]) top @ 40 + nd-size @ swap u< IF 5 sfail scratch
   ELSE nd-arena @ top @ + 40 top +! 1 count +! THEN ;
: ival     ([ n -- lo hi tz rd ]) >r r@ 16 nf @ r@ 20 nf @ r@ 24 nf @ r> 28 nf @ ; export
: >x       ([ n -- ]) ival iv-x! ; export
: >y       ([ n -- ]) ival iv-y! ; export
: nd-count ([ -- n ]) count @ ; export

( ---- interning: the key is the operation and three operands ---- )
0 VARIABLE k-op   0 VARIABLE k-a   0 VARIABLE k-b   0 VARIABLE k-c   0 VARIABLE hit   0 VARIABLE k-t
: key!     ([ op a b c -- ]) k-c ! k-b ! k-a ! k-op ! ; export
: k-op@    ([ -- op ]) k-op @ ; export
: k-op!    ([ op -- ]) k-op ! ; export
: hashed   ([ -- h ]) k-op @ 7 * k-a @ + 31 * k-b @ + 31 * k-c @ + $9e3779b1 * 32 bits @ - 31 and rshift ;
: slot     ([ -- a:cell ]) hashed 4 * nd-hash @ + -4 and ;
( a node made for this word: in the arena, below its counter )
: live?    ([ p -- f ]) dup nd-arena @ u< IF drop 0 ELSE nd-arena @ - top @ u< THEN ;
: head     ([ -- n ]) slot @ dup live? 0 = IF drop 0 THEN ;
: same?    ([ n -- f ]) dup 0 nf @ k-op @ =  over 4 nf @ k-a @ = and  over 8 nf @ k-b @ = and
   swap 12 nf @ k-c @ = and ;
: look1    ([ n -- n2 ]) dup same? IF dup hit ! THEN 32 nf @ dup live? 0 = IF drop 0 THEN ;
: lookup   ([ -- ]) 0 hit !  head count @ 1 + FOR ([ x1 -- y1 ]) dup WHILE look1 NEXT drop ;
0 VARIABLE t-lo   0 VARIABLE t-hi   0 VARIABLE t-tz   0 VARIABLE t-rd
: make     ([ -- n ]) head new >r  r@ 32 nf !  t-lo @ r@ 16 nf !  t-hi @ r@ 20 nf !  t-tz @ r@ 24 nf !
   t-rd @ r@ 28 nf !  k-op @ r@ 0 nf !  k-a @ r@ 4 nf !  k-b @ r@ 8 nf !  k-c @ r@ 12 nf !
   k-t @ r@ 36 nf !  r@ slot ! r> ;
( the node for the key, with this interval if it is new; k-t, whether it is
  a folded constant, is set by the caller before )
: intern   ([ lo hi tz rd -- n ]) t-rd ! t-tz ! t-hi ! t-lo ! lookup hit @ IF hit @ ELSE make THEN 0 k-t ! ; export
: z-node   ([ -- n ]) iv-z@ intern ; export
: w-node   ([ -- n ]) iv-w@ intern ; export

( ---- the stack of nodes, 256 cells; the return stack, 256; A ---- )
0 1024 BUFFER: stk   0 VARIABLE sp
0 1024 BUFFER: rstk   0 VARIABLE rsp   0 VARIABLE areg
: rn-sp    ([ -- n ]) sp @ ; export
: sp!      ([ n -- ]) 255 and sp ! ; export
: stk@     ([ j -- n ]) 255 and 4 * stk + @ ; export
: stk!     ([ n j -- ]) 255 and 4 * stk + ! ; export
: rsp@     ([ -- n ]) rsp @ ; export
: rsp!     ([ n -- ]) 255 and rsp ! ; export
: rstk@    ([ j -- n ]) 255 and 4 * rstk + @ ; export
: rstk!    ([ n j -- ]) 255 and 4 * rstk + ! ; export
: areg@    ([ -- n ]) areg @ ; export
: areg!    ([ n -- ]) areg ! ; export
: push     ([ n -- ]) sp @ 256 u< IF sp @ 4 * stk + ! 1 sp +! ELSE drop 6 sfail THEN ; export
: pick-n   ([ k -- n ]) sp @ 1 - swap - dup 256 u< IF 4 * stk + @ ELSE drop 2 sfail scratch THEN ; export
: pops     ([ k -- ]) sp @ over u< IF drop 2 sfail ELSE sp @ swap - sp ! THEN ; export
: pop1     ([ -- n ]) 0 pick-n 1 pops ; export
: rpush    ([ n -- ]) rsp @ 256 u< IF rsp @ 4 * rstk + ! 1 rsp +! ELSE drop 6 sfail THEN ; export
: rtop     ([ -- n ]) rsp @ 1 - dup 256 u< IF 4 * rstk + @ ELSE drop 2 sfail scratch THEN ; export
: rpop     ([ -- n ]) rtop rsp @ IF -1 rsp +! THEN ; export
( the k-th node from the top: its interval, or the node itself )
: rn-out   ([ k -- lo hi tz rd ]) pick-n ival ; export
: rn-node  ([ k -- n ]) pick-n ; export

( ---- what a node is ---- )
: root     ([ n -- r ]) dup 0 nf @ 133 = IF 4 nf @ THEN ; export
: empty?   ([ n -- f ]) dup 20 nf @ swap 16 nf @ u< ; export
: uv       ([ n -- lo hi ]) >x iv-u@ ; export
: ulo      ([ n -- v ]) uv drop ; export
: uhi      ([ n -- v ]) uv nip ; export
: const?   ([ n -- f ]) uv = ; export
( a constant as Termination folds it: a literal, or + - * and or xor = u<
  on such constants, or a shift of one by less than 32 )
: tconst?  ([ n -- f ]) 36 nf @ ; export

( ---- leaves ---- )
: lit-node ([ v -- n ]) dup iv-k 128 swap 0 0 key! 1 k-t ! z-node ; export
: rn-lit   ([ v -- ]) lit-node push ; export
: rn-input ([ lo hi tz rd k -- ]) >r iv-z! 129 r> 0 0 key! z-node push ; export
( input k's node, made at the word's start )
: nd-input ([ k -- n ]) 129 swap 0 0 key! lookup hit @ ; export
( a value with this interval and an identity of its own )
: fresh    ([ lo hi tz rd -- n ]) iv-z! 132 count @ 0 0 key! z-node ; export
: opaque   ([ lo hi op -- n ]) >r 0 0 iv-z! r> count @ 0 0 key! z-node ; export

( ---- a new word: the arena released; the table sized from the word's
  length in log cells. Nothing is cleared. A starts as any value ---- )
: want     ([ cells -- n ]) 4 * 512 + ;
: nd-start ([ cells -- ]) want 4 bits !  12 FOR 1 bits @ 31 and lshift over u< bits @ nd-hmax @ u< and IF 1 bits +! THEN NEXT
   drop  0 top ! 0 count ! 0 sp ! 0 rsp ! 0 k-t !  0 -1 0 0 iv-z! 130 0 0 0 key! z-node areg ! ; export

( ---- the row of the operation being stepped ---- )
0 VARIABLE rw ([ cell ])
: row!     ([ op -- ]) 63 and op-row rw ! ; export
: di       ([ -- n ]) rw @ 4 + @ ; export
: do       ([ -- n ]) rw @ 8 + @ ; export
: rf       ([ -- n ]) rw @ 24 + @ ; export
: pre      ([ -- n ]) rw @ 28 + @ ; export
: op#      ([ -- op ]) rw @ op-rows - 5 rshift ; export

( the precondition, on the top input: a rule in the unsigned reading )
: rule     ([ kind -- ]) CASE 1 OF 0 31 0 ENDOF 2 OF 1 -1 0 ENDOF 3 OF 0 1 0 ENDOF 4 OF 0 -1 2 ENDOF
   5 OF 0 -1 1 ENDOF >r 0 -1 0 r> ENDCASE 0 iv-y! ;
: pre-ok?  ([ -- f ]) pre dup IF 0 pick-n >x rule iv-keeps? ELSE drop 1 THEN ; export

( a shuffle: output j, from the deepest, is input k from the top, k in
  bits 8+4j of the range function. At most 3 outputs )
0 12 BUFFER: outs
: out!     ([ j -- ]) dup 4 * 8 + 31 and rf swap rshift 15 and pick-n swap 3 and 4 * outs + ! ;
: out@     ([ j -- n ]) 3 and 4 * outs + @ ;
: shuffle  ([ -- ]) do 3 and dup FOR dup r@ - out! NEXT drop  di pops
   do 3 and dup FOR dup r@ - out@ push NEXT drop ;

( the range functions, each by its ivals word: Z, and W for a second result )
: range    ([ rf -- ]) CASE 1 OF iv-add ENDOF 2 OF iv-sub ENDOF 3 OF iv-mul ENDOF 4 OF iv-and ENDOF
   5 OF iv-or ENDOF 6 OF iv-xor ENDOF 7 OF iv-inv ENDOF 8 OF iv-eq ENDOF 9 OF iv-ult ENDOF
   10 OF iv-slt ENDOF 11 OF iv-lsh ENDOF 12 OF iv-rsh ENDOF 13 OF iv-ash ENDOF 14 OF iv-rotl ENDOF
   15 OF iv-rotr ENDOF 16 OF iv-umul ENDOF 17 OF iv-uadd ENDOF 18 OF iv-umod ENDOF ENDCASE ;
( Termination folds these on constants: + - * and or xor = u<, and a shift
  by less than 32 )
: folds?   ([ x y -- f ]) over tconst? over tconst? and IF rf dup 1 - 9 u< swap 7 = 0 = and IF drop drop 1
   ELSE rf dup 11 = swap 12 = or IF nip ulo 32 u< ELSE drop drop 0 THEN THEN ELSE drop drop 0 THEN ;
( one or two operands: X and Y, deepest first; the result's key names them )
: unary    ([ -- ]) 0 pick-n dup >x op# swap 0 0 key! ;
( folds? reads values through X, so it goes first )
: binary   ([ -- ]) 1 pick-n 0 pick-n over over folds? k-t !  over >x  dup >y  >r >r op# r> r> 0 key! ;
: compute  ([ -- ]) rf 7 = IF unary ELSE binary THEN  0 iv-bad !  rf range  iv-bad @ IF 4 vfail THEN
   di pops  do 2 = IF k-t @ >r k-op @ 64 + k-op ! 0 k-t ! w-node push  k-op @ 64 - k-op ! r> k-t ! THEN  z-node push ;
( select: a b f; f is 0 or 1 by its precondition. Decided, it is a or b
  itself; else their join, keyed by all three )
: flag?    ([ v -- f ]) dup 0 0 iv-y! 0 pick-n >x iv-keeps? ;
: sel-key  ([ -- ]) 2 pick-n dup >x 1 pick-n dup >y 0 pick-n >r >r >r op# r> r> r> key! ;
: joined   ([ -- n ]) sel-key 0 iv-bad ! iv-join iv-bad @ IF 4 vfail THEN z-node ;
: sel      ([ -- ]) 1 flag? IF 2 pick-n ELSE 0 flag? IF 1 pick-n ELSE joined THEN THEN  3 pops push ;
( ---- the step: one operation, by its row ---- )
: step     ([ -- ]) sp @ di u< IF 2 sfail ELSE
   rf 255 and CASE 20 OF shuffle ENDOF 19 OF sel ENDOF compute ENDCASE THEN ; export
END-MODULE
