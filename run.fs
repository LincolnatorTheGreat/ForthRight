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
              7 more than 2**20 steps    8 frames or outputs past their room
              9 the saved paths' room is full   10 a callee with no summary
              11 the summaries' room is full
              12 a call's argument breaks the callee's rule
              13 at a jump back, the invariant may not hold
              14 A breaks the callee's A rule    15 an output breaks its rule
              16 a rule given by a formula: Law 8
              17 more than 64 memory rules    18 a store breaks a memory rule
              19 memory rules with no value in common
              20 tagged a:keep, but it may leave A changed
  F4d, the program-wide part, rn-prog:
              21 a where tag: Law 8     22 two starting values for one cell
              23 a memory rule with no starting value for some cell
              24 a starting value outside its memory rule
              25 rec N bounds a recursion only if its measure's input rule
                 allows no more than the limit

  F3a, 2026-12-24: the return stack, A, and the operations whose results
  are opaque: a key, a byte or 16-bit fetch, the system variables, a new
  definition, an address taken. Each opaque result is a node of its own,
  its operation's opcode and a serial number, so no two are the same
  value. A is a node too: 130 at a word's start, as rn-a! sets it.        )

MODULE run
IMPORT ivals
IMPORT logs
IMPORT effects
IMPORT term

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

( ---- F3b: control. A U test splits a path in two, the jump side first,
  then the fall-through, each narrowed by what the test showed. A part run
  inline is a frame of its own, run in its caller's stack; its exits are
  joined where it returns, and its outputs are fresh values. A call to any
  other word takes the callee's summary. All as range_check.

  The stack effects come from effects.fs's table, se-eff: inputs, outputs,
  flags: 1 a part run inline, 2 it never returns. rn-sums, a cell per definition: its summary, written when the
  word is run, in rn-sarena, rn-ssize bytes. A summary: its outputs, 1 if
  it keeps A, A's interval, then each output's interval, deepest first ---- )
0 VARIABLE rn-sums export
0 VARIABLE rn-sarena export   0 VARIABLE rn-ssize export   0 VARIABLE s-top
: eff@     ([ t k -- v ]) swap 12 * + se-eff @ + -4 and @ ;
: n-in     ([ t -- n ]) 0 eff@ ;
: n-out    ([ t -- n ]) 4 eff@ ;
: inline?  ([ t -- f ]) 8 eff@ 1 and ;
: diverges? ([ t -- f ]) 8 eff@ 2 and ;
: sum@     ([ t -- a ]) 4 * rn-sums @ + -4 and @ ;
( a value with this interval and an identity of its own )
: fresh    ([ lo hi tz rd -- n ]) iv-z! 132 count @ 0 0 key! z-node ;
: root     ([ n -- r ]) dup 0 nf @ 133 = IF 4 nf @ THEN ;
: empty?   ([ n -- f ]) dup 20 nf @ swap 16 nf @ u< ;
: acc!     ([ lo hi tz rd a:cell -- ]) >r r@ 12 + ! r@ 8 + ! r@ 4 + ! r> ! ;
: acc@     ([ a:cell -- lo hi tz rd ]) >r r@ @ r@ 4 + @ r@ 8 + @ r> 12 + @ ;

( ---- frames: 64, of 208 bytes. +0 the stack's base, below the inputs
  +4 inputs  +8 outputs, at most 8  +12 where the caller goes on  +16 how
  it was entered: 0 the word, 1 a call, 2 a jump  +20 the return stack's
  base  +24 exits so far  +28 the saved paths' height at entry  +32 A,
  joined over the exits  +48 A at the first exit  +52 1 while every exit
  keeps A  +56 A at entry  +60 the definition  +64 the outputs, joined
  +192 what went wrong at an exit, told when the frame is done, as
  range_check does after all its paths: 1 an output broke its rule, 2 a
  join failed ---- )
0 13312 BUFFER: frames   0 VARIABLE fp   0 VARIABLE pc   0 VARIABLE state
: fr       ([ off -- a:cell ]) fp @ 1 - 63 and 208 * + frames + -4 and ;
: acc      ([ j -- a:cell ]) 7 and 16 * 64 + fr ;

( ---- saved paths: each U test's fall-through, until the jump side is done.
  The stack, the return stack, then their depths, A, where to go on, and
  the flag ---- )
0 16384 BUFFER: saves   0 VARIABLE sv-top   0 VARIABLE sv-f
: sv!      ([ v -- ]) sv-top @ 16380 u< IF sv-top @ saves + -4 and ! 4 sv-top +! ELSE drop 9 fail THEN ;
: sv@      ([ -- v ]) sv-top @ IF -4 sv-top +! sv-top @ saves + -4 and @ ELSE 9 fail 0 THEN ;
: save     ([ f -- ]) sv-f !  sp @ dup FOR dup r@ - 255 and 4 * stk + @ sv! NEXT drop
   rsp @ dup FOR dup r@ - 255 and 4 * rstk + @ sv! NEXT drop
   rsp @ sv! sp @ sv! areg @ sv! pc @ sv! sv-f @ sv! ;
: restore  ([ -- f ]) sv@ sv-f ! sv@ pc ! sv@ areg ! sv@ 255 and sp ! sv@ 255 and rsp !
   rsp @ FOR sv@ r@ 1 - 255 and 4 * rstk + ! NEXT  sp @ FOR sv@ r@ 1 - 255 and 4 * stk + ! NEXT  sv-f @ ;

( ---- narrowing at a U test: what f = 0, or f <> 0, shows, as range_check's
  facts: from = against a constant, and from an unsigned < . Each fact
  narrows every slot of the frame with the same identity ---- )
0 512 BUFFER: facts   0 VARIABLE nfacts   0 128 BUFFER: wl   0 VARIABLE nwl
0 256 BUFFER: news    0 VARIABLE nnew     0 VARIABLE dead
0 VARIABLE want   0 VARIABLE hitn   0 VARIABLE found
: fact!    ([ n lo hi -- ]) nfacts @ 32 u< IF nfacts @ 16 * facts + -4 and >r r@ 8 + ! r@ 4 + ! r> !
   1 nfacts +! ELSE drop drop drop THEN ;
: wl!      ([ n pol -- ]) nwl @ 16 u< IF nwl @ 8 * wl + -4 and >r r@ 4 + ! r> ! 1 nwl +! ELSE drop drop THEN ;
: uv       ([ n -- lo hi ]) >x iv-u@ ;
: ulo      ([ n -- v ]) uv drop ;
: uhi      ([ n -- v ]) uv nip ;
: const?   ([ n -- f ]) uv = ;
( how a flag was made: 1 by =, 2 by an unsigned <, or a < that reads so; 0 unknown )
: lt-ok?   ([ n -- f ]) dup 28 nf @ 2 = 0 = swap uhi $80000000 u< and ;
: why      ([ n -- k ]) dup const? IF drop 0 ELSE dup 0 nf @ CASE 21 OF drop 1 ENDOF 22 OF drop 2 ENDOF
   23 OF dup 4 nf @ lt-ok? swap 8 nf @ lt-ok? and IF 2 ELSE 0 THEN ENDOF >r drop 0 r> ENDCASE THEN ;
0 VARIABLE rf-n   0 VARIABLE rf-p   0 VARIABLE fa   0 VARIABLE fb   0 VARIABLE cc
: base-f   ([ -- ]) rf-n @ rf-p @ IF 1 -1 ELSE 0 0 THEN fact! ;
: eq-1     ([ -- ]) fa @ cc @ cc @ fact!  cc @ 0 = fa @ why 0 = 0 = and IF fa @ 0 wl! THEN ;
: eq-0     ([ -- ]) cc @ fa @ ulo = IF fa @ cc @ 1 + -1 fact! THEN  cc @ fa @ uhi = IF fa @ 0 cc @ 1 - fact! THEN
   cc @ 0 = fa @ why 0 = 0 = and IF fa @ 1 wl! THEN ;
: eq-facts ([ -- ]) fb @ const? IF fb @ ulo cc ! rf-p @ IF eq-1 ELSE eq-0 THEN THEN
   fa @ const? rf-p @ and IF fb @ fa @ ulo dup fact! THEN ;
: lt-facts ([ -- ]) rf-p @ IF fa @ 0 fb @ uhi 1 - fact!  fb @ fa @ ulo 1 + -1 fact!
   ELSE fa @ fb @ ulo -1 fact!  fb @ 0 fa @ uhi fact! THEN ;
: read-f   ([ n pol -- ]) rf-p ! dup rf-n ! base-f  dup 4 nf @ fa ! dup 8 nf @ fb !
   why CASE 1 OF eq-facts ENDOF 2 OF lt-facts ENDOF ENDCASE ;
( the narrowed node for an identity, if this test made one )
: nw1      ([ a:cell -- ]) dup @ want @ = IF 4 + @ hitn ! ELSE drop THEN ;
: new-of   ([ r -- n ]) want ! 0 hitn ! nnew @ dup FOR dup r@ - 31 and 8 * news + -4 and nw1 NEXT drop hitn @ ;
: nw2      ([ a:cell -- ]) dup @ want @ = IF 4 + hitn @ swap ! 1 found ! ELSE drop THEN ;
: new!     ([ r n -- ]) hitn ! want ! 0 found ! nnew @ dup FOR dup r@ - 31 and 8 * news + -4 and nw2 NEXT drop
   found @ 0 = nnew @ 32 u< and IF nnew @ 8 * news + -4 and dup want @ swap ! 4 + hitn @ swap ! 1 nnew +! THEN ;
( a slot of the frame with that identity, as the path holds it now )
: sn1      ([ n -- ]) dup root want @ = IF hitn ! ELSE drop THEN ;
: d-span   ([ -- n ]) sp @ 0 fr @ - 255 and ;
: r-span   ([ -- n ]) rsp @ 20 fr @ - 255 and ;
: d-slot   ([ j -- a:cell ]) 0 fr @ + 255 and 4 * stk + -4 and ;
: r-slot   ([ j -- a:cell ]) 20 fr @ + 255 and 4 * rstk + -4 and ;
: seen-of  ([ r -- n ]) want ! 0 hitn !  d-span dup FOR dup r@ - d-slot @ sn1 NEXT drop
   r-span dup FOR dup r@ - r-slot @ sn1 NEXT drop  areg @ sn1 hitn @ ;
0 VARIABLE ap-a   0 VARIABLE ap-r   0 VARIABLE ap-c
: cur-of   ([ -- n ]) ap-r @ new-of dup IF ELSE drop ap-r @ seen-of dup IF ELSE drop ap-a @ -4 and @ THEN THEN ;
: fa@      ([ off -- v ]) ap-a @ + -4 and @ ;
: apply    ([ i -- ]) 31 and 16 * facts + ap-a !  0 fa@ root ap-r !  cur-of >x
   4 fa@ 8 fa@ iv-narrow  133 ap-r @ count @ 0 key! z-node
   dup empty? IF 1 dead ! THEN  ap-r @ swap new! ;
: subst1   ([ a:cell -- ]) dup @ root new-of dup IF swap ! ELSE drop drop THEN ;
: substitute ([ -- ]) d-span dup FOR dup r@ - d-slot subst1 NEXT drop
   r-span dup FOR dup r@ - r-slot subst1 NEXT drop  areg @ root new-of dup IF areg ! ELSE drop THEN ;
( narrow the path by f, as it is 0 or not: whether that path can't happen )
: refine   ([ f pol -- dead ]) 0 nfacts ! 0 nwl ! 0 nnew ! 0 dead !  wl!
   16 FOR nwl @ WHILE -1 nwl +! nwl @ 15 and 8 * wl + -4 and dup @ swap 4 + @ read-f NEXT
   nfacts @ dup FOR dup r@ - apply NEXT drop  substitute  dead @ ;

( ---- F3c: contracts, from the declaration table: decl.fs, with
  decl-table run on the same log. A record: +0 inputs, -1 with no --,
  +4 outputs, +8 tags, +12 the items, 4 cells each, lo hi tz tag, in
  written order: inputs deepest first, then outputs deepest first. An item
  that is a plain name, untagged, has no rule; one whose tz is -1 is a
  formula, which needs Law 8, error 16 ---- )
0 VARIABLE cr ([ cell ])
: cr-set   ([ t -- ]) record -4 and cr ! ;
: has?     ([ -- f ]) cr @ IF cr @ @ -1 = 0 = ELSE 0 THEN ;
: c-in     ([ -- n ]) cr @ @ ;
: c-item   ([ k -- lo hi tz tag ]) 16 * 12 + cr @ + -4 and acc@ ;
: no-rule? ([ lo hi tz tag -- f ]) 0 = >r 0 = >r -1 = swap 0 = and r> and r> and ;
: ruled?   ([ k -- f ]) c-item no-rule? 0 = ;
: formula? ([ k -- f ]) c-item drop nip nip -1 = ;
( does node n meet item k's rule )
: meets?   ([ n k -- f ]) dup formula? IF drop drop 16 fail 1 ELSE dup ruled? IF swap >x c-item iv-meets?
   ELSE drop drop 1 THEN THEN ;
( the A rule: the tag A:rule, key 9, its rule in the first three arguments )
0 VARIABLE ar-lo   0 VARIABLE ar-hi   0 VARIABLE ar-tz   0 VARIABLE ar-has
: a-tag1   ([ t:cell -- ]) dup @ 9 = IF 1 ar-has ! dup 4 + @ ar-lo ! dup 8 + @ ar-hi ! 12 + @ ar-tz !
   ELSE drop THEN ;
: a-rule?  ([ t -- f ]) 0 ar-has ! record -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup a-tag1 24 + NEXT drop
   ELSE drop THEN ar-has @ ;
( what a call or a jump hands t must meet t's rules: its inputs, and A. At a
  jump back to the word itself, that is the loop's invariant ---- )
0 VARIABLE i-back
: in-k     ([ k -- ]) dup c-in 1 - swap - pick-n swap meets? 0 = IF i-back @ IF 13 ELSE 12 THEN fail THEN ;
: a-into   ([ t -- ]) a-rule? IF areg @ >x ar-lo @ ar-hi @ ar-tz @ 0 iv-meets? 0 =
   IF i-back @ IF 13 ELSE 14 THEN fail THEN THEN ;
: into     ([ t back -- ]) i-back !  dup cr-set has? IF c-in dup FOR dup r@ - in-k NEXT drop THEN  a-into ;
( an output's reading, from its rule's tag: 0 none, 1 unsigned, 2 s32 )
: out-rd   ([ d -- rd ]) has? IF c-in + c-item nip nip nip dup IF 2 = IF 2 ELSE 1 THEN THEN ELSE drop 0 THEN ;
( a call to the word itself: its outputs as its contract gives them, A any value )
: self-out ([ d -- ]) has? IF c-in + dup ruled? IF c-item iv-entry ELSE drop 0 -1 0 0 iv-z! THEN
   ELSE drop 0 -1 0 0 iv-z! THEN iv-z@ fresh push ;
: by-self  ([ t -- ]) dup cr-set dup n-in pops  n-out 15 and dup FOR dup r@ - self-out NEXT drop
   0 -1 0 0 fresh areg ! ;

( ---- F3d: memory rules, from every record's tags: key 6, a rule on the
  cells start..end-1, end 0 meaning 2**32. Each region is kept by its last
  byte, so none needs 33 bits: start, last, then the rule's lo hi tz. A
  fetch knows what every rule holding all the cells it could read allows;
  a store must keep every rule it could touch: one it certainly lands in
  and may break is error 18, one it only might reach is an obligation
  for Law 5, counted in rn-obl ---- )
0 1280 BUFFER: regs   0 VARIABLE nregs   0 VARIABLE rn-obl export
: umin     ([ a b -- m ]) over over u< IF drop ELSE nip THEN ;
: umax     ([ a b -- m ]) over over u< IF nip ELSE drop THEN ;
: reg      ([ i off -- a:cell ]) swap 63 and 20 * + regs + -4 and ;
: reg+     ([ t:cell -- ]) nregs @ 64 u< IF >r nregs @ 0 reg r@ 4 + @ swap !  nregs @ 4 reg r@ 8 + @ 1 - swap !
   nregs @ 8 reg r@ 12 + @ swap !  nregs @ 12 reg r@ 16 + @ swap !  nregs @ 16 reg r> 20 + @ swap !
   1 nregs +! ELSE drop 17 fail THEN ;
: rg-tag   ([ t:cell -- ]) dup @ 6 = IF reg+ ELSE drop THEN ;
: rg-rec   ([ r -- ]) -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup rg-tag 24 + NEXT drop ELSE drop THEN ;
: rn-regions ([ -- ]) 0 nregs ! 0 rn-obl !  ndef @ dup FOR dup r@ - record rg-rec NEXT drop
   dt-pw @ -4 and dup @ FOR dup r@ 4 * + -4 and @ rg-rec NEXT drop ; export
( the rule of region i, as an untagged arc )
: rg-rule  ([ i -- lo hi tz tag ]) >r r@ 8 reg @ r@ 12 reg @ r> 16 reg @ 0 ;
( a fetch: the rules meet, piece by piece; one piece left is an interval,
  two or more is every value; no piece is error 19 )
0 64 BUFFER: pa   0 VARIABLE npa   0 64 BUFFER: pb   0 VARIABLE npb   0 VARIABLE ptz
0 VARIABLE fl   0 VARIABLE fh   0 VARIABLE ql   0 VARIABLE qh
: pb!      ([ lo hi -- ]) over over swap u< IF drop drop ELSE npb @ 8 u< IF npb @ 8 * pb + -4 and >r r@ 4 + ! r> !
   1 npb +! ELSE drop drop THEN THEN ;
: meet1    ([ j -- ]) 7 and 8 * pa + -4 and dup @ ql @ umax swap 4 + @ qh @ umin pb! ;
: meet-q   ([ lo hi -- ]) qh ! ql ! npa @ dup FOR dup r@ - meet1 NEXT drop ;
: meet-r   ([ i -- ]) 0 npb !  dup 16 reg @ ptz @ umax ptz !  dup 8 reg @ swap 12 reg @
   over over swap u< IF 0 swap meet-q -1 meet-q ELSE meet-q THEN
   npb @ dup npa !  FOR npb @ r@ - 7 and 8 * dup pb + @ swap pa + ! NEXT
   npb @ FOR npb @ r@ - 7 and 8 * 4 + dup pb + @ swap pa + ! NEXT ;
: covers?  ([ i -- f ]) dup 0 reg @ fl @ swap u< 0 = >r  4 reg @ fh @ 3 + u< 0 = r> and ;
: fetched  ([ a -- n ]) uv fh ! fl !  0 pa ! -1 pa 4 + ! 1 npa ! 0 ptz !
   nregs @ dup FOR dup r@ - dup covers? IF meet-r ELSE drop THEN NEXT drop
   npa @ 0 = IF 19 fail 0 -1 0 0 ELSE npa @ 1 = IF pa @ pa 4 + @ ptz @ 0 ELSE 1 0 ptz @ 0 THEN THEN
   iv-entry iv-z@ fresh ;
( a store of size bytes at a: every region it could touch )
0 VARIABLE s-n   0 VARIABLE s-size   0 VARIABLE s-last
: full?    ([ i -- f ]) dup 8 reg @ 0 = over 12 reg @ -1 = and swap 16 reg @ 0 = and ;
: s-ok?    ([ i -- f ]) s-size @ 4 = IF s-n @ >x rg-rule iv-meets? ELSE full? THEN ;
: lands?   ([ i -- f ]) dup 0 reg @ fl @ swap u< 0 = swap 4 reg @ s-last @ u< 0 = and ;
: touches? ([ i -- f ]) dup 0 reg @ s-last @ swap u< 0 = swap 4 reg @ fl @ u< 0 = and ;
: s-reg    ([ i -- ]) dup touches? IF dup s-ok? IF drop ELSE lands? IF 18 fail ELSE 1 rn-obl +! THEN THEN
   ELSE drop THEN ;
: store    ([ a n size -- ]) s-size ! s-n ! uv fh ! fl !  fh @ s-size @ + 1 - s-last !
   nregs @ dup FOR dup r@ - s-reg NEXT drop ;
( A must be a multiple of 4 for a cell through A )
: a-cell   ([ -- ]) areg @ 24 nf @ 2 u< IF 3 fail THEN ;
: mem      ([ op -- ]) CASE 25 OF pop1 fetched push ENDOF 26 OF pop1 pop1 4 store ENDOF
   28 OF pop1 pop1 1 store ENDOF 49 OF pop1 pop1 2 store ENDOF
   31 OF a-cell areg @ fetched push 4 lit-node a+ ENDOF 52 OF a-cell areg @ fetched push ENDOF
   32 OF a-cell areg @ pop1 4 store 4 lit-node a+ ENDOF 53 OF a-cell areg @ pop1 4 store ENDOF
   51 OF areg @ pop1 1 store 1 lit-node a+ ENDOF 1 fail ENDCASE ;
( a memory operation: @ ! c! w! and the cell and byte operations through A )
: mem-op?  ([ op -- f ]) dup 25 = over 26 = or over 28 = or over 49 = or over 31 = or over 52 = or
   over 32 = or over 53 = or swap 51 = or ;
( ---- one operation: by its row, or one of the run's special cases ---- )
: rn-op    ([ op -- ]) 63 and op-row rw !  pre-ok? 0 = IF 3 fail THEN
   rf 255 and IF step ELSE op# mem-op? IF op# mem ELSE special THEN THEN ; export

( ---- calls ---- )
( by summary: the callee's inputs replaced by fresh outputs; A as it was if
  the callee keeps A, else a fresh value )
0 VARIABLE sm ([ cell ])
: sm-out   ([ j -- ]) 7 and 16 * 24 + sm @ + -4 and acc@ fresh push ;
: sm-go    ([ t -- ]) n-in pops  sm @ @ 15 and dup FOR dup r@ - sm-out NEXT drop
   sm @ 4 + @ 0 = IF sm @ 8 + acc@ fresh areg ! THEN ;
: by-sum   ([ t -- ]) dup sum@ -4 and dup IF sm ! sm-go ELSE drop drop 10 fail THEN ;
( a part, inline: a frame in the caller's stack )
: frame!   ([ t mode -- ]) 1 fp +!  16 fr !  dup 60 fr !  dup n-in sp @ swap - 0 fr !  dup n-in 4 fr !
   n-out dup 9 u< 0 = IF drop 8 8 fail THEN 8 fr !
   pc @ 12 fr !  rsp @ 20 fr !  0 24 fr !  0 192 fr !  sv-top @ 28 fr !  areg @ 56 fr !  1 52 fr !
   60 fr @ lg-def@ pc !  sp @ 0 fr @ u< IF 2 fail THEN ;
: enter    ([ t mode -- ]) fp @ 63 u< IF frame! ELSE drop drop 8 fail THEN ;
: self?    ([ t -- f ]) 60 fr @ = ;
: do-call  ([ t -- ]) dup 0 into dup self? IF by-self ELSE dup diverges? IF drop 2 state ! ELSE
   dup inline? IF 1 enter ELSE by-sum THEN THEN THEN ;
( a jump back to the word itself ends the path: the invariant holds again )
: do-tj    ([ t -- ]) dup self? IF 1 into 2 state ! ELSE dup 0 into dup diverges? IF drop 2 state ! ELSE
   dup inline? IF 2 enter ELSE by-sum 1 state ! THEN THEN THEN ;
: do-tjz   ([ t -- ]) pop1 dup save 0 refine IF drop 2 state ! ELSE do-tj THEN ;

( ---- an exit: its outputs and A joined into the frame's ---- )
: put      ([ n a:cell -- ]) >r ival r> acc! ;
: later    ([ bit -- ]) 192 fr @ or 192 fr ! ;
: merge    ([ n a:cell -- ]) dup >r acc@ iv-x! >y 0 iv-bad ! iv-join iv-bad @ IF 2 later THEN iv-z@ r> acc! ;
: take     ([ n a:cell -- ]) 24 fr @ IF merge ELSE put THEN ;
: x-out    ([ j -- n ]) sp @ 8 fr @ - + 255 and 4 * stk + @ ;
: out-ok   ([ d -- ]) dup c-in + dup ruled? IF swap x-out swap meets? 0 = IF 1 later THEN ELSE drop drop THEN ;
: exit!    ([ -- ]) sp @ 8 fr @ u< IF 2 fail ELSE
   60 fr @ cr-set  has? IF 8 fr @ 15 and dup FOR dup r@ - out-ok NEXT drop THEN
   8 fr @ 15 and dup FOR dup r@ - dup x-out swap acc take NEXT drop
   areg @ 32 fr take  24 fr @ 0 = IF areg @ 48 fr ! THEN
   areg @ root 56 fr @ root = 52 fr @ and 52 fr !  1 24 fr +! THEN ;
( the next path of this frame, or the frame is done )
: next     ([ -- ]) 28 fr @ sv-top @ u< IF restore 1 refine IF 2 ELSE 0 THEN state ! ELSE 3 state ! THEN ;
( a frame with no exits: every output, and A, may be any value )
: none     ([ -- ]) 8 fr @ 15 and dup FOR dup r@ - acc >r 0 -1 0 0 r> acc! NEXT drop  0 -1 0 0 32 fr acc! ;
: s,       ([ v -- ]) s-top @ rn-ssize @ u< IF rn-sarena @ s-top @ + -4 and ! 4 s-top +! ELSE drop 11 fail THEN ;
: s4       ([ a:cell -- ]) dup @ s, dup 4 + @ s, dup 8 + @ s, 12 + @ s, ;
( output d as the word gives it: joined, and read as its rule's tag says )
: res@     ([ d -- lo hi tz rd ]) dup acc acc@ iv-x! dup out-rd dup IF nip iv-retag iv-z@ ELSE drop acc acc@ THEN ;
: s4v      ([ lo hi tz rd -- ]) >r >r >r s, r> s, r> s, r> s, ;
: summary  ([ -- ]) 24 fr @ 0 = IF none THEN  60 fr @ cr-set  rn-sarena @ s-top @ + 60 fr @ 4 * rn-sums @ + -4 and !
   8 fr @ s,  52 fr @ s,  32 fr s4  8 fr @ 15 and dup FOR dup r@ - res@ s4v NEXT drop ;
: f-res    ([ j -- ]) res@ fresh push ;
( a part done: its inputs replaced by its outputs, A by its A, and on in the caller )
: back     ([ -- ]) 24 fr @ 0 = IF none THEN  60 fr @ cr-set  0 fr @ sp !  20 fr @ rsp !
   8 fr @ 15 and dup FOR dup r@ - f-res NEXT drop
   24 fr @ 1 = IF 48 fr @ ELSE 32 fr acc@ fresh THEN areg !
   12 fr @ pc !  16 fr @ -1 fp +!  2 = IF 1 ELSE 0 THEN state ! ;
: keeps?   ([ -- ]) 60 fr @ record 4 find-tag nip 52 fr @ 0 = and IF 20 fail THEN ;
: told     ([ -- ]) 192 fr @ 1 and IF 15 fail THEN  192 fr @ 2 and IF 4 fail THEN ;
: finish   ([ -- ]) told keeps?  fp @ 1 = IF summary 4 state ! ELSE back THEN ;

( ---- one item of the log, at pc ---- )
: item     ([ pay kind -- ]) CASE 3 OF rn-op ENDOF 4 OF drop cur-at @ 4 + -4 and @ rn-lit ENDOF
   5 OF do-call ENDOF 6 OF do-tj ENDOF 7 OF do-tjz ENDOF 8 OF drop 1 state ! ENDOF
   9 OF drop 0 -1 131 opaque push ENDOF 1 OF drop ENDOF 2 OF drop ENDOF >r drop 1 fail r> ENDCASE ;
: run1     ([ -- ]) pc @ -4 and dup cur-at ! lg-next >r >r pc ! r> r> item ;
: one      ([ -- ]) state @ CASE 0 OF run1 ENDOF 1 OF exit! 2 state ! ENDOF 2 OF next ENDOF 3 OF finish ENDOF
   ENDCASE ;
: going?   ([ -- f ]) state @ 4 = 0 = rn-err @ 0 = and ;
( run word k, its inputs pushed and A set; its summary is written. A run
  that needs more than 2**20 steps is error 7 )
: rn-run   ([ k -- ]) 0 fp ! 0 sv-top ! 0 state ! 0 frame!
   $100000 FOR going? WHILE one NEXT  going? IF 7 fail THEN ; export
: rn-sum   ([ k -- a ]) sum@ ; export
( a new program: no summaries yet )
: rn-program ([ -- ]) 0 s-top ! ; export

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
( check word k from its declaration: each input as its rule gives it, A as
  its A rule does, then the run )
: e-one    ([ j -- ]) has? IF dup formula? IF 16 fail THEN dup ruled? IF dup c-item iv-entry ELSE 0 -1 0 0 iv-z! THEN
   ELSE 0 -1 0 0 iv-z! THEN 129 swap 0 0 key! z-node push ;
( for the formula reader [formula.fs]: A's node, and the step alone -- an
  operation by its row, with no precondition: a formula is read, not run )
: rn-areg  ([ -- ]) areg @ push ; export
: rn-step  ([ op -- ]) 63 and op-row rw !  step ; export
: rn-check ([ k -- ]) rn-start dup cr-set  dup n-in dup FOR dup r@ - e-one NEXT drop
   dup a-rule? IF ar-lo @ ar-hi @ ar-tz @ 0 iv-entry iv-z@ rn-a! THEN rn-run ; export

( ---- F4d: the program-wide part of Value ranges, in range_check's order:
  a where tag in any word, a rule given by a formula in any word, starting
  values for the memory rules, and each bounded recursion's limit, which
  must be in its measure's own input rule. Needs decl-table, rn-regions, and
  Termination's table ---- )
: has-tag? ([ k key -- f ]) swap record swap find-tag nip ;
: p-where  ([ -- ]) ndef @ dup FOR dup r@ - 10 has-tag? IF 21 fail THEN NEXT drop ;
: f-word   ([ k -- ]) cr-set has? IF c-in cr @ 4 + @ + dup FOR dup r@ - formula? IF 16 fail THEN NEXT drop THEN ;
: p-formula ([ -- ]) ndef @ dup FOR dup r@ - f-word NEXT drop ;
( starting values, tag key 7: first, end, value. Kept as first, last byte,
  value; a second one for a cell already given a different value is error 22 )
0 1024 BUFFER: sts   0 VARIABLE nsts   0 VARIABLE n-st   0 VARIABLE n-l   0 VARIABLE n-v
: st@      ([ i off -- a:cell ]) swap 63 and 16 * + sts + -4 and ;
: dup1     ([ i -- ]) dup 8 st@ @ n-v @ = IF drop ELSE dup 0 st@ @ n-st @ - 3 and IF drop ELSE
   dup 0 st@ @ n-st @ umax swap 4 st@ @ n-l @ umin swap u< 0 = IF 22 fail THEN THEN THEN ;
: st+      ([ t:cell -- ]) dup 4 + @ n-st !  dup 8 + @ 1 - n-l !  12 + @ n-v !
   nsts @ dup FOR dup r@ - dup1 NEXT drop
   nsts @ 64 u< IF n-st @ nsts @ 0 st@ !  n-l @ nsts @ 4 st@ !  n-v @ nsts @ 8 st@ !  1 nsts +! ELSE 17 fail THEN ;
: st-tag   ([ t:cell -- ]) dup @ 7 = IF st+ ELSE drop THEN ;
: st-rec   ([ r -- ]) -4 and dup IF tags FOR ([ x1:cell -- y1 ]) dup st-tag 24 + NEXT drop ELSE drop THEN ;
: starts   ([ -- ]) 0 nsts !  ndef @ dup FOR dup r@ - record st-rec NEXT drop
   dt-pw @ -4 and dup @ FOR dup r@ 4 * + -4 and @ st-rec NEXT drop ;
( every cell of region i must be given a starting value that keeps its rule:
  the starts on its cells, lowest first, must leave no gap )
0 VARIABLE ri   0 VARIABLE cv-c   0 VARIABLE cv-done   0 VARIABLE cv-stop   0 64 BUFFER: used   0 VARIABLE best
: u@       ([ j -- a ]) 63 and used + ;
: on-reg?  ([ j -- f ]) dup 0 st@ @ ri @ 0 reg @ - 3 and 0 =  over 0 st@ @ ri @ 4 reg @ swap u< 0 = and
   swap 4 st@ @ ri @ 0 reg @ u< 0 = and ;
: better?  ([ j -- f ]) best @ -1 = IF drop 1 ELSE 0 st@ @ best @ 0 st@ @ u< THEN ;
: pick1    ([ j -- ]) dup u@ c@ 0 = over on-reg? and IF dup better? IF best ! ELSE drop THEN ELSE drop THEN ;
: lowest   ([ -- j ]) -1 best !  nsts @ dup FOR dup r@ - pick1 NEXT drop best @ ;
( the cell after start j's last: 33 bits, so reaching 2**32 is done )
: s-end    ([ j -- ]) dup 4 st@ @ -1 = IF drop 1 cv-done ! ELSE dup 4 st@ @ 1 + over 0 st@ @ - 3 um+ swap
   IF drop drop 1 cv-done ! ELSE -4 and swap 0 st@ @ um+ swap IF drop 1 cv-done ! ELSE cv-c @ umax cv-c ! THEN THEN
   THEN ;
: s-ok     ([ j -- ]) 8 st@ @ iv-k iv-z@ iv-x!  ri @ rg-rule iv-meets? 0 = IF 24 fail THEN ;
: s-step   ([ -- ]) lowest dup -1 = IF drop 1 cv-stop ! ELSE dup 0 st@ @ cv-c @ swap u< IF drop 1 cv-stop ! ELSE
   1 over u@ c!  dup s-ok  s-end  cv-c @ ri @ 4 reg @ swap u< IF 1 cv-done ! THEN THEN THEN ;
: cover    ([ i -- ]) ri !  ri @ 0 reg @ cv-c !  0 cv-done !  0 cv-stop !  64 FOR 0 r@ 1 - u@ c! NEXT
   64 FOR cv-done @ cv-stop @ or 0 = WHILE s-step NEXT  cv-done @ 0 = IF 23 fail THEN ;
: p-memory ([ -- ]) starts  nregs @ dup FOR dup r@ - cover NEXT drop ;
( a bounded recursion: its measure's input rule must allow at most the limit )
0 VARIABLE nk
: n-ok     ([ idx -- ]) dup ruled? IF c-item iv-entry iv-z@ iv-x! iv-u@ nip nk @ 8 te@ swap u< IF 25 fail THEN
   ELSE drop 25 fail THEN ;
: p-need   ([ k -- ]) dup nk !  4 te@ dup -1 = IF drop ELSE nk @ cr-set has? IF c-in 1 - swap - n-ok
   ELSE drop 25 fail THEN THEN ;
: p-needs  ([ -- ]) ndef @ dup FOR dup r@ - p-need NEXT drop ;
: rn-prog  ([ -- ]) 0 rn-err ! 0 rn-at !  p-where  rn-err @ 0 = IF p-formula THEN  rn-err @ 0 = IF p-memory THEN
   rn-err @ 0 = IF p-needs THEN ; export
END-MODULE
