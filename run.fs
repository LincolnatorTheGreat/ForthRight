( run.fs -- the run, stage F of the one-run checker. See run-design.md.

  One pass over a word's operations, in order, keeping a stack of value
  nodes. A node is an operation and its operands, with an interval from
  ivals.fs. Nodes are interned: an operation on the same operands is the
  same node, so equal expressions are one node. They live in an arena,
  released when the next word starts.

  F2, built 2026-12-24: the nodes, the generic step for pure operations,
  and straight-line words. An operation's row says how many cells it takes
  and gives, its precondition on the top input, and its range function:
  one step serves every pure operation, with no case per opcode. The other
  operations are the run's special cases, from F3; until then they are
  error 1.

  A node, 40 bytes:  +0 its operation  +4 +8 +12 its operands  +16 +20 +24
  +28 its interval: lo hi tz rd, as ivals.fs keeps it  +32 the next node in
  its interning bucket. Operations: an opcode 0..63; for the second result
  of a two-result opcode, the opcode + 64, held as W below Z; 128 a
  constant, its value the first operand; 129 an input, its number the
  first operand. A select keeps its flag as the third operand.

  Inputs:   rn-arena rn-size   the node arena and its size in bytes
            rn-hash rn-hbits   the interning table, 2**hbits cells, 1..16
  Outputs:  rn-err rn-at       the first error and the log cell it is at:
              1 an operation the run doesn't do yet
              2 the stack underflows
              3 a precondition may fail: a shift above 31, a divisor of 0,
                a select flag other than 0 or 1
              4 + - * or < on a tagged number may not give the true result
              5 the arena is full     6 the stack is full                

  F3a, 2026-12-24: the return stack, A, and the operations whose results
  are opaque: a key, a byte or 16-bit fetch, the system variables, a new
  definition, an address taken. Each opaque result is a node of its own,
  its operation's opcode and a serial number, so no two are the same
  value. A is a node too: 130 at a word's start, as rn-a! sets it.        )

MODULE run
IMPORT ivals
IMPORT logs

0 VARIABLE rn-arena export   0 VARIABLE rn-size export
0 VARIABLE rn-hash export    0 VARIABLE rn-hbits export
0 VARIABLE rn-err export     0 VARIABLE rn-at export
0 VARIABLE cur-at   0 VARIABLE top   0 VARIABLE count
: fail     ([ code -- ]) rn-err @ IF drop ELSE rn-err ! cur-at @ rn-at ! THEN ;

( ---- nodes. A full arena gives the scratch node, after error 5, so every
  store stays inside memory the run owns ---- )
0 40 BUFFER: scratch
: nf       ([ n off -- a:cell ]) + -4 and ;
: new      ([ -- n ]) top @ 40 + rn-size @ swap u< IF 5 fail scratch
   ELSE rn-arena @ top @ + 40 top +! 1 count +! THEN ;
: ival     ([ n -- lo hi tz rd ]) >r r@ 16 nf @ r@ 20 nf @ r@ 24 nf @ r> 28 nf @ ;
: >x       ([ n -- ]) ival iv-x! ;
: >y       ([ n -- ]) ival iv-y! ;

( ---- interning: the key is the operation and three operands ---- )
0 VARIABLE k-op   0 VARIABLE k-a   0 VARIABLE k-b   0 VARIABLE k-c   0 VARIABLE hit
: key!     ([ op a b c -- ]) k-c ! k-b ! k-a ! k-op ! ;
: hashed   ([ -- h ]) k-op @ 7 * k-a @ + 31 * k-b @ + 31 * k-c @ + $9e3779b1 *
   32 rn-hbits @ - 31 and rshift ;
: slot     ([ -- a:cell ]) hashed 4 * rn-hash @ + -4 and ;
: same?    ([ n -- f ]) dup 0 nf @ k-op @ =  over 4 nf @ k-a @ = and  over 8 nf @ k-b @ = and
   swap 12 nf @ k-c @ = and ;
: look1    ([ n -- n2 ]) dup same? IF dup hit ! THEN 32 nf @ ;
: lookup   ([ -- ]) 0 hit !  slot @ count @ 1 + FOR ([ x1 -- y1 ]) dup WHILE look1 NEXT drop ;
0 VARIABLE t-lo   0 VARIABLE t-hi   0 VARIABLE t-tz   0 VARIABLE t-rd
: make     ([ -- n ]) new >r  t-lo @ r@ 16 nf !  t-hi @ r@ 20 nf !  t-tz @ r@ 24 nf !  t-rd @ r@ 28 nf !
   k-op @ r@ 0 nf !  k-a @ r@ 4 nf !  k-b @ r@ 8 nf !  k-c @ r@ 12 nf !
   slot @ r@ 32 nf !  r@ slot ! r> ;
( the node for the key, with this interval if it is new )
: intern   ([ lo hi tz rd -- n ]) t-rd ! t-tz ! t-hi ! t-lo ! lookup hit @ IF hit @ ELSE make THEN ;
: z-node   ([ -- n ]) iv-z@ intern ;
: w-node   ([ -- n ]) iv-w@ intern ;

( ---- the stack of nodes, 256 cells ---- )
0 1024 BUFFER: stk   0 VARIABLE sp
: rn-sp    ([ -- n ]) sp @ ; export
: push     ([ n -- ]) sp @ 256 u< IF sp @ 4 * stk + ! 1 sp +! ELSE drop 6 fail THEN ;
: pick-n   ([ k -- n ]) sp @ 1 - swap - dup 256 u< IF 4 * stk + @ ELSE drop 2 fail scratch THEN ;
: pops     ([ k -- ]) sp @ over u< IF drop 2 fail ELSE sp @ swap - sp ! THEN ;

( ---- leaves ---- )
: lit-node ([ v -- n ]) dup iv-k 128 swap 0 0 key! z-node ;
: rn-lit   ([ v -- ]) lit-node push ; export
( an input, numbered from 0 at the top )
: rn-input ([ lo hi tz rd k -- ]) >r iv-z! 129 r> 0 0 key! z-node push ; export

( ---- the row of the operation being stepped ---- )
0 VARIABLE rw ([ cell ])
: di       ([ -- n ]) rw @ 4 + @ ;
: do       ([ -- n ]) rw @ 8 + @ ;
: rf       ([ -- n ]) rw @ 24 + @ ;
: pre      ([ -- n ]) rw @ 28 + @ ;
: op#      ([ -- op ]) rw @ op-rows - 5 rshift ;

( the precondition, on the top input: a rule in the unsigned reading )
: rule     ([ kind -- ]) CASE 1 OF 0 31 0 ENDOF 2 OF 1 -1 0 ENDOF 3 OF 0 1 0 ENDOF 4 OF 0 -1 2 ENDOF
   5 OF 0 -1 1 ENDOF >r 0 -1 0 r> ENDCASE 0 iv-y! ;
: pre-ok?  ([ -- f ]) pre dup IF 0 pick-n >x rule iv-keeps? ELSE drop 1 THEN ;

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
( one or two operands: X and Y, deepest first; the result's key names them )
: unary    ([ -- ]) 0 pick-n dup >x op# swap 0 0 key! ;
: binary   ([ -- ]) 1 pick-n dup >x 0 pick-n dup >y >r >r op# r> r> 0 key! ;
: compute  ([ -- ]) rf 7 = IF unary ELSE binary THEN  0 iv-bad !  rf range  iv-bad @ IF 4 fail THEN
   di pops  do 2 = IF k-op @ 64 + k-op ! w-node push  k-op @ 64 - k-op ! THEN  z-node push ;
( select: a b f; f is 0 or 1 by its precondition. Decided, it is a or b
  itself; else their join, keyed by all three )
: flag?    ([ v -- f ]) dup 0 0 iv-y! 0 pick-n >x iv-keeps? ;
: sel-key  ([ -- ]) 2 pick-n dup >x 1 pick-n dup >y 0 pick-n >r >r >r op# r> r> r> key! ;
: joined   ([ -- n ]) sel-key 0 iv-bad ! iv-join iv-bad @ IF 4 fail THEN z-node ;
: sel      ([ -- ]) 1 flag? IF 2 pick-n ELSE 0 flag? IF 1 pick-n ELSE joined THEN THEN  3 pops push ;

( ---- the step: one operation, by its row ---- )
: step     ([ -- ]) sp @ di u< IF 2 fail ELSE
   rf 255 and CASE 20 OF shuffle ENDOF 19 OF sel ENDOF compute ENDCASE THEN ;
: pop1     ([ -- n ]) 0 pick-n 1 pops ;

( ---- the special cases: the return stack, A, opaque values ---- )
0 1024 BUFFER: rstk   0 VARIABLE rsp   0 VARIABLE areg
: rpush    ([ n -- ]) rsp @ 256 u< IF rsp @ 4 * rstk + ! 1 rsp +! ELSE drop 6 fail THEN ;
: rtop     ([ -- n ]) rsp @ 1 - dup 256 u< IF 4 * rstk + @ ELSE drop 2 fail scratch THEN ;
: rpop     ([ -- n ]) rtop rsp @ IF -1 rsp +! THEN ;
( an opaque value: lo..hi, a node no other is equal to )
: opaque   ([ lo hi op -- n ]) >r 0 0 iv-z! r> count @ 0 0 key! z-node ;
: opq      ([ lo hi -- ]) op# opaque push ;
( A + n on the machine words, untagged: an address moves, it is not a number )
: plain    ([ n -- lo hi tz rd ]) >x 0 iv-retag iv-z@ ;
: a+       ([ n -- ]) dup plain iv-y! >r areg @ plain iv-x! 54 areg @ r> 0 key! iv-add z-node areg ! ;
: special  ([ -- ]) op# CASE 5 OF pop1 rpush ENDOF 6 OF rpop push ENDOF 7 OF rtop push ENDOF
   29 OF pop1 areg ! ENDOF 30 OF areg @ push ENDOF 54 OF pop1 a+ ENDOF
   33 OF 0 -1 opq ENDOF 37 OF 0 -1 opq ENDOF 38 OF 0 -1 opq ENDOF
   27 OF 1 pops 0 255 opq ENDOF 48 OF 1 pops 0 $ffff opq ENDOF  50 OF 0 255 opq 1 lit-node a+ ENDOF
   34 OF 1 pops ENDOF 36 OF 1 pops ENDOF 39 OF 1 pops ENDOF 41 OF 1 pops ENDOF
   40 OF 2 pops ENDOF 42 OF 2 pops ENDOF 1 fail ENDCASE ;
: rn-op    ([ op -- ]) 63 and op-row rw !  pre-ok? 0 = IF 3 fail THEN
   rf 255 and IF step ELSE special THEN ; export

( ---- a straight-line word: its log span, from its DEF head to its end ---- )
: item     ([ a pay kind -- ]) CASE 3 OF nip rn-op ENDOF 4 OF drop 4 + -4 and @ rn-lit ENDOF
   1 OF drop drop ENDOF 2 OF drop drop ENDOF 8 OF drop drop ENDOF 0 OF drop drop ENDOF
   9 OF drop drop 0 -1 131 opaque push ENDOF
   >r drop drop 1 fail r> ENDCASE ;
: rn-word  ([ a0:cell a1 -- ]) over - 2 rshift lg-start
   FOR ([ x1:cell -- y1 ]) dup cur-at ! dup dup lg-item item 4 + NEXT drop ; export

( ---- a new word: the arena released, the table and stack emptied ---- )
( A at the word's start: a node of its own, with this interval )
: rn-a!    ([ lo hi tz rd -- ]) iv-z! 130 count @ 0 0 key! z-node areg ! ; export
: rn-a     ([ -- lo hi tz rd ]) areg @ ival ; export
: rn-start ([ -- ]) 0 top ! 0 count ! 0 sp ! 0 rsp ! 0 rn-err ! 0 rn-at ! 0 cur-at !
   rn-hash @ -4 and 1 rn-hbits @ 31 and lshift FOR ([ x1:cell -- y1 ]) 0 over ! 4 + NEXT drop
   0 -1 0 0 rn-a! ; export
( output k from the top: its interval )
: rn-out   ([ k -- lo hi tz rd ]) pick-n ival ; export
( output k from the top: its node, so equal expressions can be seen to be one )
: rn-node  ([ k -- n ]) pick-n ; export
END-MODULE
