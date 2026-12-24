( walker.fs -- the merged walker, core: Value ranges on one pass over each
  word, with nodes that carry their ranges. See walker-design.md.

  Every word is read once, along its one path: HAL code has no merges, and
  each U's jump side ends where it jumps. Each stack slot holds a NODE: how
  its value was made, tag a b, and what is known of it on this path, an arc
  lo hi tz from arcs.fs. Equal terms are one node, found by a hash, so a
  test on a value narrows every slot that holds it. Narrowing is written
  through a TRAIL, so the jump side of a U can be undone.

  Nodes: 6 cells, tag a b lo hi tz. Tags: 0 a constant a, 1 input a, with 0
  the top at entry, 2 an unknown value, never shared, 3 the A register at
  entry, 16 + opcode an operation on nodes a and b, b being -1 for invert.
  Nodes 0..63 are the inputs and node 64 is A at entry, written per word.

  Not yet in this core: memory rules and values, arenas, inline
  parts. A word that needs them is refused with its own error.

  Inputs:   wk-log wk-n               the log copy and its length in cells
            $50000 $51000 $52000      Law 1 status, in, out per word
            the declaration table     decl.fs, with decl-table already run
  Outputs:  $20000, 24 cells a word: 4 outputs as lo hi tz, A's range at
            the exits, and 1 if A is left as found
            wk-err wk-errw   the first error and its word:
              1 more than 64 inputs   2 X   3 an unknown operation
              30 a shift amount may be above 31   31 a divisor may be 0
              32 a select flag may be other than 0 or 1
              33 an address may be misaligned
              34 a call's argument may break the callee's input rule
              35 at a jump back, an input may break the loop's invariant
              36 A may break a callee's or the loop's A rule
              37 an output may break the word's output rule
              38 a:keep, but A may be changed   39 a formula: needs Law 8
              40 the walker's own tables are full   41 Sx: arenas, not yet
              42 a part: inline parts, not yet   43 more than 4 outputs
              44 the declaration table is malformed
              45 the program needs more room than the walker has
              46 a fetch a memory rule may cover: memory rules, not yet
              48 + - or * on a tagged number may not give the true result: stage D
            Law 3, as law3.fs:  4 dec N, but input N doesn't get smaller on
              every pass   5 a loop or recursion with no witness   7 recursion
              with no witness in a may-end or forever word   9 rec N below 33
              for a shift rule   10 calls a word that may not finish
              12 forever, but it can return   13 an argument above a rec limit
              16 rec N below 1   47 rec N holds only for a bounded measure,
              but the input's rule doesn't bound it                           )

( the tables are laid out per program, from $20000 up to $50000: the
  summaries, then the nodes, sized by the largest word's node bound, then the
  hash, then the trail in all the room left; see wk-layout )
$20000 CONSTANT wk-sum    $50000 CONSTANT wk-top
$53000 CONSTANT wk-stk    $54000 CONSTANT wk-rs
$50000 CONSTANT wk-st     $51000 CONSTANT wk-in      $52000 CONSTANT wk-out
1024 CONSTANT wk-maxs   256 CONSTANT wk-maxr
0 VARIABLE wk-nodes ([ cell ])   0 VARIABLE wk-hash ([ cell ])   0 VARIABLE wk-tr ([ cell ])
0 VARIABLE wk-maxn   0 VARIABLE wk-maxt   0 VARIABLE wk-hmask   0 VARIABLE wk-hshift

0 VARIABLE wk-log ([ cell ])   0 VARIABLE wk-n   0 VARIABLE wk-err   0 VARIABLE wk-errw
0 VARIABLE wk-this   0 VARIABLE wk-mode   0 VARIABLE wk-nrem   0 VARIABLE wk-dead   0 VARIABLE wk-curop
0 VARIABLE wk-tn   0 VARIABLE wk-gen   0 VARIABLE wk-fresh   0 VARIABLE wk-sp   0 VARIABLE wk-rsp
0 VARIABLE wk-trn   0 VARIABLE wk-A   0 VARIABLE wk-keep   0 VARIABLE wk-rec ([ cell ])
( tags decide, stage D: + - * on a tagged number must give the true result
  in its reading; on untagged machine words they wrap. A node's reading:
  0 untagged, 1 a tagged unsigned, 2 an s32. z-sg is the next node's )
0 VARIABLE z-sg

: wk-bad   ([ code -- ]) wk-err @ IF drop ELSE wk-err ! wk-this @ wk-errw ! THEN  1 wk-dead ! ;
: wk-live  ([ -- f ]) wk-dead @ wk-err @ or 0 = ;

( ---- nodes: tag a b, the range lo hi tz, and the reading 0 1 or 2 ---- )
: nd       ([ i -- a ]) 32 * wk-nodes @ + ;
: nd-sg    ([ i -- r ]) nd 24 + @ ;
: nd-tag   ([ i -- t ]) nd @ ;
: nd-a     ([ i -- x ]) nd 4 + @ ;
: nd-b     ([ i -- x ]) nd 8 + @ ;
: nd-r@    ([ i -- lo hi tz ]) nd 12 + >r r@ @ r@ 4 + @ r> 8 + @ ;
: nd-tz    ([ i -- tz ]) nd 20 + @ ;
: nd>x     ([ i -- ]) nd-r@ x-set ;
: nd>y     ([ i -- ]) nd-r@ y-set ;
( a node is a known value when its range is one value: a literal, or any
  operation whose result the ranges fix. The node stays the operation, so
  its structure is still there for facts and for Law 3's measure )
: nd-k?    ([ i -- f ]) nd 12 + dup @ swap 4 + @ = ;
: nd-val   ([ i -- v ]) nd 12 + @ ;
: nd-c?    ([ i v -- f ]) over nd-k? IF swap nd-val = ELSE drop drop 0 THEN ;
: nd-init  ([ lo hi tz i -- ]) nd 12 + >r r@ 8 + ! r@ 4 + ! r> ! ;

( ---- the trail: an entry is an address and the value it held ---- )
: tr-push  ([ a:cell -- ]) wk-trn @ wk-maxt @ u< IF
      wk-trn @ 8 * wk-tr @ + >r  dup r@ !  @ r> 4 + !  1 wk-trn +!
   ELSE drop 40 wk-bad THEN ;
: tr!      ([ v a:cell -- ]) dup tr-push ! ;
( an entry's address was a cell when it was logged; clearing the low bits
  changes nothing, and lets Law 4 see it is aligned )
: tr-undo1 ([ -- ]) -1 wk-trn +!  wk-trn @ 8 * wk-tr @ + dup 4 + @ swap @ -4 and ! ;
: release  ([ m -- ]) wk-trn @ swap - FOR tr-undo1 NEXT ;
( a node's range, through the trail )
: nd-set   ([ lo hi tz i -- ]) nd 12 + >r r@ 8 + tr! r@ 4 + tr! r> tr! ;

( ---- interning: a hash of slots, each the generation and a node index;
  a slot of another generation, or an index at or above the arena top, is
  empty. That is safe at release: every node earlier in a probe chain is
  older, so still live. A hit always compares tag a b, so the hash costs
  only speed ---- )
0 VARIABLE q-t   0 VARIABLE q-a   0 VARIABLE q-b   0 VARIABLE wk-ps   0 VARIABLE wk-res
: h3       ([ t a b -- s ]) $c2b2ae3d * swap $85ebca77 * xor swap $9e3779b1 * xor wk-hshift @ 31 and rshift ;
: hslot     ([ s -- a ]) wk-hmask @ and 4 * wk-hash @ + ;
: live?    ([ v -- i f ]) dup 12 rshift wk-gen @ =  over $fff and wk-tn @ u< and  swap $fff and swap ;
: nd-same? ([ i -- f ]) nd dup @ q-t @ =  over 4 + @ q-a @ = and  swap 8 + @ q-b @ = and ;
: hk-step  ([ -- f ]) wk-ps @ hslot @ live? IF
      dup nd-same? IF wk-res ! 0 ELSE drop  wk-ps @ 1 + wk-ps !  1 THEN
   ELSE drop 0 THEN ;
: hk-find  ([ -- ]) -1 wk-res !  q-t @ q-a @ q-b @ h3 wk-ps !  wk-hmask @ 1 + FOR hk-step WHILE NEXT ;
( a new node from q-t q-a q-b, with Z as its range )
: nd-new   ([ -- i ]) wk-tn @ wk-maxn @ u< IF
      wk-tn @ nd >r  q-t @ r@ !  q-a @ r@ 4 + !  q-b @ r@ 8 + !  z-sg @ r> 24 + !  0 z-sg !  z-get wk-tn @ nd-init
      wk-gen @ 12 lshift wk-tn @ or  wk-ps @ hslot !  wk-tn @  1 wk-tn +!
   ELSE 40 wk-bad 64 THEN ;
( a hit: its range is met with Z, the range recomputed now, through the trail )
: nd-fresh ([ i -- i ]) dup nd>x  z-get y-set  ar-meet
   ar-empty @ IF 1 wk-dead ! ELSE
      az-lo @ ax-lo @ = az-hi @ ax-hi @ = and az-tz @ ax-tz @ = and 0 = IF dup >r z-get r> nd-set THEN THEN ;
: intern   ([ t a b -- i ]) q-b ! q-a ! q-t !  hk-find  wk-res @ -1 = IF nd-new ELSE wk-res @ nd-fresh THEN  0 z-sg ! ;
( a constant; and an unknown value with Z's range, never shared )
: nd-const ([ v -- i ]) dup ar-k  0 swap 0 intern ;
: nd-opq   ([ -- i ]) wk-tn @ wk-maxn @ u< IF
      2 wk-tn @ nd !  wk-fresh @ wk-tn @ nd 4 + !  1 wk-fresh +!  z-sg @ wk-tn @ nd 24 + !  0 z-sg !
      z-get wk-tn @ nd-init  wk-tn @  1 wk-tn +!
   ELSE 40 wk-bad 64 THEN ;
: nd-any   ([ -- i ]) 0 ar-any nd-opq ;

( ---- memory rules: not read by this core yet, so a fetch that a memory
  rule may cover is refused rather than given any value. Memory rules are
  tags 6, in any record: the program-wide ones listed at dt-pw, and words'
  own ---- )
0 VARIABLE mr-hit   0 VARIABLE mr-lo   0 VARIABLE mr-hi
( does tag t, a memory rule from a to b, overlap the bytes mr-lo..mr-hi? )
: mr-tag   ([ t:cell -- ]) dup @ 6 = IF dup 4 + @ mr-hi @ 1 + u< over 8 + @ 1 - mr-lo @ u< 0 = and
   IF 1 mr-hit ! THEN THEN drop ;
: mr-rec   ([ r:cell -- ]) tags FOR ([ x1:cell -- y1 ]) dup mr-tag 24 + NEXT drop ;
: mr-one   ([ p:cell -- ]) @ -4 and dup IF mr-rec ELSE drop THEN ;
: mem-ruled? ([ i -- f ]) nd-r@ drop ar-uv 3 + mr-hi ! mr-lo !  0 mr-hit !
   dt-pw @ dup @ FOR ([ x1:cell -- y1 ]) 4 + dup mr-one NEXT drop
   ndef @ FOR r@ 1 - record dup IF mr-rec ELSE drop THEN NEXT  mr-hit @ ;

( ---- the symbolic stacks ---- )
: sslot    ([ i -- a ]) 4 * wk-stk + ;
: push     ([ i -- ]) wk-sp @ wk-maxs u< IF wk-sp @ sslot !  1 wk-sp +! ELSE drop 40 wk-bad THEN ;
: pop      ([ -- i ]) wk-sp @ IF -1 wk-sp +!  wk-sp @ sslot @ ELSE 1 wk-bad 64 THEN ;
( the node j items below the top, or A's node if there is none )
: pick-n   ([ j -- i ]) dup wk-sp @ u< IF wk-sp @ swap - 1 - sslot @ ELSE drop 64 THEN ;
: wk-rslot    ([ i -- a ]) 4 * wk-rs + ;
: wk-tor   ([ -- ]) pop  wk-rsp @ wk-maxr u< IF wk-rsp @ wk-rslot !  1 wk-rsp +! ELSE drop 40 wk-bad THEN ;
: wk-fromr ([ -- ]) wk-rsp @ IF -1 wk-rsp +!  wk-rsp @ wk-rslot @ push THEN ;
: wk-rfetch ([ -- ]) wk-rsp @ IF wk-rsp @ 1 - wk-rslot @ push THEN ;

( ---- ranges and their tests ---- )
( the unsigned view's top of node i; and is 0 outside node i )
: nd-uhi   ([ i -- hi ]) nd-r@ drop ar-uv nip ;
: nd-nz?   ([ i -- f ]) 0 swap nd-r@ drop ar-in? 0 = ;
( does node i keep the rule lo hi tz? )
: keeps?   ([ i lo hi tz -- f ]) y-set nd>x ar-keeps? ;

( ---- operations: identities first, then the range from arcs.fs; a range
  that is one value makes a constant ---- )
0 VARIABLE o-a   0 VARIABLE o-b   0 VARIABLE o-op
: ident?   ([ -- i f ]) o-op @ CASE
     8 OF o-b @ 0 nd-c? IF o-a @ 1 ELSE o-a @ 0 nd-c? IF o-b @ 1 ELSE 0 0 THEN THEN ENDOF
     9 OF o-b @ 0 nd-c? IF o-a @ 1 ELSE 0 0 THEN ENDOF
     10 OF o-b @ 1 nd-c? IF o-a @ 1 ELSE o-a @ 1 nd-c? IF o-b @ 1 ELSE 0 0 THEN THEN ENDOF
     14 OF o-b @ -1 nd-c? IF o-a @ 1 ELSE o-a @ -1 nd-c? IF o-b @ 1 ELSE 0 0 THEN THEN ENDOF
     15 OF o-b @ 0 nd-c? IF o-a @ 1 ELSE o-a @ 0 nd-c? IF o-b @ 1 ELSE 0 0 THEN THEN ENDOF
     16 OF o-b @ 0 nd-c? IF o-a @ 1 ELSE o-a @ 0 nd-c? IF o-b @ 1 ELSE 0 0 THEN THEN ENDOF
     >r 0 0 r>
   ENDCASE ;
: arc-op   ([ -- ]) o-op @ CASE
     8 OF ar-add ENDOF  9 OF ar-sub ENDOF  10 OF ar-mul ENDOF  14 OF ar-and ENDOF
     15 OF ar-or ENDOF  16 OF ar-xor ENDOF  18 OF ar-lsh ENDOF  19 OF ar-rsh ENDOF
     20 OF ar-ash ENDOF  21 OF ar-eq ENDOF  22 OF ar-ult ENDOF  23 OF ar-slt ENDOF
     45 OF ar-rotl ENDOF  46 OF ar-rotr ENDOF
     0 ar-any
   ENDCASE ;
: arith?   ([ -- f ]) o-op @ dup 8 = over 9 = or swap 10 = or ;
( + - *: the result's reading is the stronger of the operands', s32 first; on
  a tagged number the true result must fit it )
( mixed readings, by value: a tagged unsigned in s32 arithmetic must lie in 0..2**31-1 )
: x-big?   ([ -- f ]) $7fffffff xu nip u< ;
: y-big?   ([ -- f ]) $7fffffff yu nip u< ;
: ex-mixed ([ r -- ]) 2 = IF o-a @ nd-sg 1 = x-big? and  o-b @ nd-sg 1 = y-big? and  or IF 48 wk-bad THEN THEN ;
: ex-arith ([ -- ]) o-a @ nd-sg o-b @ nd-sg umax  dup z-sg !  dup ex-mixed
   dup IF o-op @ swap 2 = ar-fits? 0 = IF 48 wk-bad THEN ELSE drop THEN ;
( the range: a signed product that fits comes from its corners; the rest from arcs.fs )
: s-mul?   ([ -- f ]) o-op @ 10 = z-sg @ 2 = and  10 1 ar-fits? and ;
: op-range ([ -- ]) s-mul? IF ar-smul ELSE arc-op THEN ;
: op2      ([ a b op -- i ]) o-op ! o-b ! o-a !  ident? IF ELSE drop
   o-a @ nd>x  o-b @ nd>y  arith? IF ex-arith op-range ELSE arc-op THEN  o-op @ 16 + o-a @ o-b @ intern THEN ;
: shift-ok ([ i -- ]) nd-uhi 32 u< 0 = IF 30 wk-bad THEN ;
: wk-bin   ([ -- ]) pop pop swap
   wk-curop @ dup 18 = over 19 = or swap 20 = or IF dup shift-ok THEN  wk-curop @ op2 push ;
: wk-inv   ([ -- ]) pop dup nd>x ar-inv  33 swap -1 intern push ;
( select: the flag must be 0 or 1; a known flag picks, else the join )
0 VARIABLE s-f   0 VARIABLE s-a   0 VARIABLE s-b
: wk-sel   ([ -- ]) pop s-f !  pop s-b !  pop s-a !  s-f @ nd-uhi 2 u< 0 = IF 32 wk-bad THEN
   s-f @ 1 nd-c? IF s-a @ ELSE s-f @ 0 nd-c? IF s-b @ ELSE
      s-a @ nd>x s-b @ nd>y ar-join nd-opq THEN THEN push ;
( um* um+ u/mod: two unknown values, ranges Z and W )
: two-out  ([ -- ]) nd-opq push  aw-lo @ aw-hi @ aw-tz @ z-set nd-opq push ;
( um* and um+: W, the high cell or carry, below; Z, the low cell or sum, on top )
: two-lo   ([ -- ]) z-get  aw-lo @ aw-hi @ aw-tz @ z-set nd-opq push  z-set nd-opq push ;
: wk-two   ([ -- ]) pop pop nd>x nd>y  wk-curop @ CASE
     57 OF ar-umm ENDOF  58 OF ar-ump ENDOF
     13 OF ay-lo @ ay-hi @ ar-uv drop 0 = IF 31 wk-bad THEN  0 ay-lo @ ay-hi @ ar-in? IF 31 wk-bad THEN ar-umod ENDOF
   ENDCASE wk-curop @ 13 = IF two-out ELSE two-lo THEN ;
: aligned  ([ i k -- ]) swap nd-tz swap u< IF 33 wk-bad THEN ;
: wk-push-r ([ lo hi -- ]) 0 z-set nd-opq push ;
( A moves on by k )
: a-step   ([ k -- ]) wk-A @ swap nd-const 8 op2 wk-A ! ;

( ---- facts: what a U's test gives each side. A worklist of node and side,
  1 nonzero, 0 zero, at most 16 items ---- )
$57400 CONSTANT fq   0 VARIABLE fq-n   0 VARIABLE fq-i
: fact+    ([ i side -- ]) fq-n @ 16 u< IF fq-n @ 8 * fq + >r r@ 4 + ! r> ! 1 fq-n +! ELSE drop drop THEN ;
( narrow node i into lo..hi, then back through x + c, x - c, c - x and invert )
0 VARIABLE nw-i   0 VARIABLE nw-lo   0 VARIABLE nw-hi
: nw-meet  ([ -- ]) nw-i @ nd>x  nw-lo @ nw-hi @ 0 y-set  ar-meet
   ar-empty @ IF 1 wk-dead ! ELSE
      az-lo @ ax-lo @ = az-hi @ ax-hi @ = and az-tz @ ax-tz @ = and 0 = IF z-get nw-i @ nd-set THEN
      az-lo @ nw-lo ! az-hi @ nw-hi ! THEN ;
: nw-to    ([ i d -- ]) nw-lo @ over + nw-lo !  nw-hi @ + nw-hi !  nw-i ! ;
: nw-back  ([ -- f ]) wk-dead @ IF 0 ELSE nw-i @ dup nd-tag CASE
     24 OF dup nd-b nd-k? IF dup nd-a swap nd-b nd-val 0 swap - nw-to 1
           ELSE dup nd-a nd-k? IF dup nd-b swap nd-a nd-val 0 swap - nw-to 1 ELSE drop 0 THEN THEN ENDOF
     25 OF dup nd-b nd-k? IF dup nd-a swap nd-b nd-val nw-to 1
           ELSE dup nd-a nd-k? IF dup nd-a nd-val  nw-lo @ nw-hi @  >r over swap - swap r> - nw-hi ! nw-lo !
              nd-b nw-i ! 1 ELSE drop 0 THEN THEN ENDOF
     33 OF nd-a nw-i !  nw-hi @ invert nw-lo @ invert nw-hi ! nw-lo ! 1 ENDOF
     >r drop 0 r>
   ENDCASE THEN ;
: narrow   ([ i lo hi -- ]) nw-hi ! nw-lo ! nw-i !  8 FOR nw-meet nw-back WHILE NEXT ;
( a compare a < b, in the unsigned view, or the signed one when c-s is 1:
  view gives a node's bounds in the view's own coordinates, unview turns
  them back into an arc )
0 VARIABLE c-a   0 VARIABLE c-b   0 VARIABLE c-s   0 VARIABLE c-v
: view     ([ i -- lo hi ]) nd-r@ drop c-s @ IF ar-sv ELSE ar-uv THEN ;
: unview   ([ lo hi -- lo2 hi2 ]) c-s @ IF swap $80000000 xor swap $80000000 xor THEN ;
: c-narrow ([ i lo hi -- ]) unview narrow ;
( a < b held: a is below b's top, b above a's bottom )
: lt-nz    ([ -- ]) c-b @ view nip c-v !  c-v @ 0 = IF 1 wk-dead ! ELSE c-a @ 0 c-v @ 1 - c-narrow THEN
   c-a @ view drop c-v !  c-v @ -1 = IF 1 wk-dead ! ELSE c-b @ c-v @ 1 + -1 c-narrow THEN ;
( a < b failed: a is at least b's bottom, b at most a's top )
: lt-z     ([ -- ]) c-b @ view drop c-v !  c-a @ c-v @ -1 c-narrow
   c-a @ view nip c-v !  c-b @ 0 c-v @ c-narrow ;
( x is not the constant c: an end equal to c moves in by one )
0 VARIABLE ne-x   0 VARIABLE ne-c   0 VARIABLE ne-lo   0 VARIABLE ne-hi
: ne-k     ([ x c -- ]) ne-c ! ne-x !  ne-x @ nd-r@ drop ne-hi ! ne-lo !
   ne-lo @ ne-c @ = ne-hi @ ne-c @ = and IF 1 wk-dead ! ELSE
   ne-lo @ ne-c @ = IF ne-x @ ne-c @ 1 + ne-hi @ narrow ELSE
   ne-hi @ ne-c @ = IF ne-x @ ne-lo @ ne-c @ 1 - narrow THEN THEN THEN ;
( a = b held: each is narrowed to the other; a test against 0 is a flag's negation )
: eq-nz    ([ -- ]) c-a @ c-b @ nd-r@ drop narrow  c-b @ c-a @ nd-r@ drop narrow
   c-b @ 0 nd-c? IF c-a @ 0 fact+ THEN  c-a @ 0 nd-c? IF c-b @ 0 fact+ THEN ;
: eq-z     ([ -- ]) c-b @ nd-k? IF c-a @ c-b @ nd-val ne-k THEN  c-a @ nd-k? IF c-b @ c-a @ nd-val ne-k THEN
   c-b @ 0 nd-c? IF c-a @ 1 fact+ THEN  c-a @ 0 nd-c? IF c-b @ 1 fact+ THEN ;
( one fact: the node itself is nonzero or zero, then what its shape gives:
  = < and the signed <; and nonzero gives both nonzero; or zero, both zero )
0 VARIABLE f-i   0 VARIABLE f-s
: f-shape  ([ t -- ]) CASE
     37 OF f-s @ IF eq-nz ELSE eq-z THEN ENDOF
     38 OF 0 c-s ! f-s @ IF lt-nz ELSE lt-z THEN ENDOF
     39 OF 1 c-s ! f-s @ IF lt-nz ELSE lt-z THEN ENDOF
     30 OF f-s @ IF c-a @ 1 fact+ c-b @ 1 fact+ THEN ENDOF
     31 OF f-s @ 0 = IF c-a @ 0 fact+ c-b @ 0 fact+ THEN ENDOF
   ENDCASE ;
: f-one    ([ i side -- ]) f-s ! f-i !  f-i @ f-s @ IF 1 -1 ELSE 0 0 THEN narrow
   f-i @ nd-a c-a !  f-i @ nd-b c-b !  f-i @ nd-tag dup 16 u< IF drop ELSE f-shape THEN ;
: f-run    ([ -- ]) 0 fq-i !  16 FOR fq-i @ fq-n @ u< WHILE
   fq-i @ 8 * fq + dup @ swap 4 + @ f-one  1 fq-i +! NEXT ;
: facts    ([ f side -- ]) 0 fq-n ! fact+ f-run ;

( ---- the declaration table: rules on items, the A rule, tags ---- )
0 VARIABLE r-r ([ cell ])   0 VARIABLE r-p
: rule@    ([ a:cell -- lo hi tz ]) >r r@ @ r@ 4 + @ r> 8 + @ ;
: item-a   ([ k -- a ]) 16 * r-r @ + 12 + ;
( an item's reading, from its tag cell: 2 for s32, 1 for another tag, 0 for none )
: item-sg  ([ a:cell -- r ]) 12 + @ dup 2 = IF ELSE 0 = 0 = THEN ;
( the rule on input p of word t, 0 the top; and on output j )
: in-rule  ([ t p -- a f ]) r-p ! record r-r !  r-r @ IF r-r @ @ -1 = IF 0 0 ELSE
   r-p @ r-r @ @ u< IF r-r @ @ 1 - r-p @ - item-a 1 ELSE 0 0 THEN THEN ELSE 0 0 THEN ;
: out-rule ([ t j -- a f ]) r-p ! record r-r !  r-r @ IF r-r @ @ -1 = IF 0 0 ELSE
   r-p @ r-r @ 4 + @ u< IF r-r @ @ r-r @ 4 + @ + 1 - r-p @ - item-a 1 ELSE 0 0 THEN THEN ELSE 0 0 THEN ;
0 VARIABLE wa-hit ([ cell ])
: a-tag9    ([ t:cell -- ]) dup @ 9 = IF dup 4 + wa-hit ! THEN drop ;
: a-rule   ([ t -- a f ]) record dup IF 0 wa-hit !  tags FOR ([ x1:cell -- y1 ]) dup a-tag9 24 + NEXT drop
   wa-hit @ dup 0 = 0 = ELSE drop 0 0 THEN ;
: has-tag  ([ t key -- f ]) swap record swap find-tag nip ;
( any item of word t that is a formula )
0 VARIABLE fm-seen
: f-item   ([ a:cell -- ]) 8 + @ -1 = IF 1 fm-seen ! THEN ;
: any-fm?  ([ t -- f ]) 0 fm-seen !  record dup IF dup @ -1 = IF drop ELSE
   dup @ over 4 + @ + FOR ([ x1:cell -- y1 ]) dup r@ 1 - 16 * + 12 + f-item NEXT drop THEN ELSE drop THEN fm-seen @ ;

( 24 cells a word: 4 outputs, A's range, A kept; then Law 3: class, measure,
  rule, its c, rec N, what callers must respect, finishes )
: sum      ([ t -- a ]) 96 * wk-sum + ;
: div?     ([ t -- f ]) 4 * wk-st + @ 2 = ;
: n-in     ([ t -- n ]) 4 * wk-in + @ ;
: n-out    ([ t -- n ]) 4 * wk-out + @ ;

( ---- Law 3: the measure. At a jump back or a call to itself, the input named
  by dec N must be smaller in its slot: m - c with c at least 1 and m's
  lowest value at least c; m >> c, 1..31, with m at least 1; or m & m-1, m
  at least 1. m's range is what this path knows here, every U narrowed in ---- )
0 VARIABLE wk-want   0 VARIABLE wk-fe   0 VARIABLE wk-me   0 VARIABLE wk-recn   0 VARIABLE wk-recf
0 VARIABLE wk-sloop   0 VARIABLE wk-srec   0 VARIABLE wk-loops   0 VARIABLE wk-recs   0 VARIABLE wk-ok   0 VARIABLE wk-ms   0 VARIABLE wk-mnf
0 VARIABLE wk-finok   0 VARIABLE wk-open   0 VARIABLE ms-new   0 VARIABLE ms-old
: ms-lo     ([ -- lo ]) ms-old @ nd-r@ drop ar-uv drop ;
: ms-sub    ([ -- k c ]) ms-new @ nd-b dup nd-k? IF
      nd-val dup 1 u< 0 =  over ms-lo swap u< 0 =  and IF 1 swap ELSE drop 0 0 THEN
   ELSE drop 0 0 THEN ;
: ms-rsh    ([ -- k c ]) ms-new @ nd-b dup nd-k? IF
      nd-val dup 1 - 31 u< ms-lo 0 = 0 = and IF 2 swap ELSE drop 0 0 THEN
   ELSE drop 0 0 THEN ;
: ms-clr    ([ -- k c ]) ms-new @ nd-b dup nd-tag 25 = IF
      dup nd-a ms-old @ =  swap nd-b 1 nd-c? and  ms-lo 0 = 0 = and IF 3 1 ELSE 0 0 THEN
   ELSE drop 0 0 THEN ;
: ms-rule   ([ -- k c ]) ms-new @ nd-tag CASE 25 OF ms-sub ENDOF  35 OF ms-rsh ENDOF  30 OF ms-clr ENDOF
     >r 0 0 r>
   ENDCASE ;
: ms-decr   ([ new -- k c ]) dup ms-new !  dup nd-tag 16 u< IF drop 0 0 ELSE
   nd-a ms-old @ = IF ms-rule ELSE 0 0 THEN THEN ;
( keep the smallest c of the sub rules, or note a pass that doesn't shrink )
: ms-keep   ([ k c -- ]) over 0 = IF drop drop 0 wk-ok ! ELSE
   swap 1 = IF wk-ms @ over u< IF drop ELSE wk-ms ! THEN ELSE drop THEN THEN ;
: ms-pass   ([ -- ]) wk-want @ IF wk-want @ 1 - dup ms-old !
   dup 64 u< over wk-sp @ u< and IF pick-n ms-decr ms-keep ELSE drop 0 wk-ok ! THEN THEN ;
( a callee that may not finish makes this word may not finish )
: fin?     ([ t -- f ]) sum 92 + @ ;
: mnf-chk  ([ t -- ]) dup wk-this @ = IF drop ELSE fin? 0 = IF 1 wk-mnf ! THEN THEN ;
( a callee with rec N: the measure argument's range must be within its limit )
: needs-chk ([ t -- ]) dup wk-this @ = IF drop ELSE dup sum 84 + @ dup IF
      1 - pick-n nd-uhi swap sum 88 + @ swap u< IF 13 wk-bad THEN
   ELSE drop drop THEN THEN ;

( ---- into: what is handed to word t meets its input rules and A rule;
  code 34 for a call, 35 for a jump back ---- )
0 VARIABLE in-t   0 VARIABLE in-e
: into1    ([ p -- ]) dup in-t @ swap in-rule IF >r pick-n r> rule@ keeps? 0 = IF in-e @ wk-bad THEN
   ELSE drop drop THEN ;
: into-a   ([ -- ]) in-t @ a-rule IF wk-A @ swap rule@ keeps? 0 = IF 36 wk-bad THEN ELSE drop THEN ;
: into     ([ t code -- ]) in-e ! in-t !  in-t @ n-in dup 64 u< 0 = IF drop 64 THEN
   dup FOR dup r@ - into1 NEXT drop  into-a  in-t @ needs-chk ;

( ---- after-t: word t's inputs are replaced by its summary's outputs, read
  as signed where t declares the output s32 ---- )
: out-sg   ([ t j -- ]) out-rule IF item-sg z-sg ! ELSE drop THEN ;
: out-j    ([ t j -- ]) over over out-sg  12 * swap sum + rule@ z-set nd-opq push ;
: after-o  ([ t -- ]) dup n-in FOR pop drop NEXT
   dup n-out FOR dup r@ 1 - out-j NEXT
   dup sum 60 + @ IF drop ELSE sum 48 + rule@ z-set nd-opq wk-A ! THEN ;
: after-t    ([ t -- ]) dup div? IF drop 1 wk-dead ! ELSE after-o THEN ;
( a call to itself: its contract's outputs, or anything; A is unknown after-t )
: self-j   ([ j -- ]) wk-this @ swap out-rule IF dup item-sg z-sg ! rule@ z-set ELSE drop 0 ar-any THEN nd-opq push ;
: after-self ([ -- ]) wk-this @ div? IF 1 wk-dead ! ELSE
   wk-this @ n-in FOR pop drop NEXT  wk-this @ n-out FOR r@ 1 - self-j NEXT
   0 ar-any nd-opq wk-A ! THEN ;

( ---- exits: the word returns here, its own ; or by a jump to word ex-t
  that returns for it; -1 for its own. Each output must meet its rule,
  and is joined into the running summary at $57500 ---- )
$57500 CONSTANT ex-acc   0 VARIABLE wk-nex   0 VARIABLE wk-kA   0 VARIABLE ex-t
0 VARIABLE ex-j   0 VARIABLE ex-a ([ cell ])
( output j at this exit; after-t a jump to word ex-t, its outputs, then what lay below its inputs )
: ex-range ([ j -- lo hi tz ]) ex-t @ -1 = IF pick-n nd-r@ ELSE
   dup ex-t @ n-out u< IF 12 * ex-t @ sum + rule@
   ELSE ex-t @ n-out - ex-t @ n-in + pick-n nd-r@ THEN THEN ;
: ex-chk   ([ -- ]) wk-this @ ex-j @ out-rule IF rule@ y-set ex-j @ ex-range x-set ar-keeps? 0 = IF 37 wk-bad THEN
   ELSE drop THEN ;
( lo hi tz joined into the 3 cells at ex-a )
: ex-join  ([ lo hi tz -- ]) wk-nex @ IF y-set ex-a @ rule@ x-set ar-join z-get THEN
   ex-a @ 8 + ! ex-a @ 4 + ! ex-a @ ! ;
: ex-out   ([ -- ]) ex-chk  ex-j @ 12 * ex-acc + ex-a !  ex-j @ ex-range ex-join ;
( A at this exit, and whether it is still A as the word found it )
: ex-areg  ([ -- lo hi tz kept ]) ex-t @ -1 = IF wk-A @ nd-r@ wk-A @ 64 = ELSE
   ex-t @ sum 60 + @ IF wk-A @ nd-r@ wk-A @ 64 = ELSE ex-t @ sum 48 + rule@ 0 THEN THEN ;
: ex-A     ([ -- ]) ex-areg 0 = IF 0 wk-kA ! THEN  48 ex-acc + ex-a !  ex-join ;
: exit-at  ([ t -- ]) ex-t !  wk-this @ n-out dup 5 u< IF
      dup FOR dup r@ - ex-j ! ex-out NEXT drop  ex-A  1 wk-nex +!
   ELSE drop 43 wk-bad THEN ;

( ---- calls, jumps, conditional jumps ---- )
: wk-call  ([ t -- ]) dup 34 into  dup mnf-chk
   dup wk-this @ = IF drop 1 wk-recs ! ms-pass after-self ELSE after-t THEN ;
: to-self  ([ t -- ]) 35 into  1 wk-loops ! ms-pass ;
: to-other ([ t -- ]) dup 34 into  dup mnf-chk  dup div? IF drop ELSE exit-at THEN ;
: wk-tj    ([ t -- ]) dup wk-this @ = IF to-self ELSE to-other THEN  1 wk-dead ! ;
( the jump side: the facts of a zero flag, checked, then undone )
: jump-side ([ t -- ]) dup wk-this @ = IF to-self ELSE to-other THEN ;
0 VARIABLE u-f   0 VARIABLE u-t   0 VARIABLE u-m
: wk-tjz   ([ t -- ]) u-t !  pop u-f !  wk-trn @ u-m !
   u-f @ 0 facts  wk-live IF u-t @ jump-side THEN
   u-m @ release  wk-err @ 0 = IF 0 wk-dead ! THEN
   u-f @ 1 facts ;
( k: 0 call, 1 jump, 2 conditional jump )
: wk-ref   ([ t k -- ]) CASE 0 OF wk-call ENDOF 1 OF wk-tj ENDOF 2 OF wk-tjz ENDOF swap drop ENDCASE ;

( ---- simple operations, by a category per opcode ---- )
0 240 BUFFER: wk-cats
: cat!     ([ c op -- ]) 4 * wk-cats + ! ;
: wk-over  ([ -- ]) pop pop  dup push  swap push push ;
: wk-op    ([ op -- ]) dup 59 u< IF 4 * wk-cats + @ ELSE drop 33 THEN CASE
     1 OF pop dup push push ENDOF
     2 OF pop drop ENDOF
     3 OF pop pop swap push push ENDOF
     4 OF wk-over ENDOF
     5 OF pop pop drop push ENDOF
     6 OF wk-tor ENDOF  7 OF wk-fromr ENDOF  8 OF wk-rfetch ENDOF
     9 OF wk-bin ENDOF  10 OF wk-inv ENDOF  11 OF wk-sel ENDOF  12 OF wk-two ENDOF
     13 OF pop dup 2 aligned mem-ruled? IF 46 wk-bad THEN nd-any push ENDOF
     14 OF pop 2 aligned pop drop ENDOF
     15 OF pop drop 0 255 wk-push-r ENDOF
     16 OF pop drop pop drop ENDOF
     17 OF pop 1 aligned 0 $ffff wk-push-r ENDOF
     18 OF pop 1 aligned pop drop ENDOF
     19 OF pop wk-A ! ENDOF
     20 OF wk-A @ push ENDOF
     21 OF wk-A @ 2 aligned nd-any push 4 a-step ENDOF
     22 OF wk-A @ 2 aligned pop drop 4 a-step ENDOF
     23 OF 0 255 wk-push-r 1 a-step ENDOF
     24 OF pop drop 1 a-step ENDOF
     25 OF wk-A @ 2 aligned nd-any push ENDOF
     26 OF wk-A @ 2 aligned pop drop ENDOF
     27 OF wk-A @ pop 8 op2 wk-A ! ENDOF
     28 OF nd-any push ENDOF
     29 OF pop drop ENDOF
     30 OF pop drop pop drop ENDOF
     31 OF 2 wk-bad ENDOF
     32 OF 41 wk-bad ENDOF
     3 wk-bad
   ENDCASE ;

( ---- a word starts, and ends ---- )
( its inputs: nodes 0..63, each with its input rule or any value; A, node 64 )
: in-sg    ([ p -- f ]) wk-this @ swap in-rule IF item-sg ELSE drop 0 THEN ;
: in-node  ([ p -- ]) dup >r  1 r@ nd !  r@ r@ nd 4 + !  0 r@ nd 8 + !  r@ in-sg r@ nd 24 + !
   wk-this @ r@ in-rule IF rule@ ELSE drop 0 -1 0 THEN r> nd-init drop ;
: a-node   ([ -- ]) 3 64 nd !  0 64 nd 4 + !  0 64 nd 8 + !  0 64 nd 24 + !
   wk-this @ a-rule IF rule@ ELSE drop 0 -1 0 THEN 64 nd-init ;
: wk-checks ([ -- ]) wk-this @ 5 has-tag IF 42 wk-bad THEN
   wk-this @ 10 has-tag wk-this @ 11 has-tag or wk-this @ any-fm? or IF 39 wk-bad THEN
   wk-this @ n-in 64 u< 0 = IF 1 wk-bad THEN  dt-bad @ IF 44 wk-bad THEN
   wk-want @ wk-this @ n-in swap u< IF 4 wk-bad THEN ;
: new-word ([ pay -- ]) $fffff and wk-this !
   wk-gen @ 1 + $fffff and dup 0 = IF drop 1 THEN wk-gen !
   65 wk-tn !  0 wk-trn !  0 wk-rsp !  0 wk-dead !  0 wk-nex !  1 wk-kA !  64 wk-A !
   wk-this @ 4 has-tag wk-keep !
   wk-this @ record  dup 2 find-tag drop wk-want !  dup 3 find-tag nip wk-fe !  dup 8 find-tag nip wk-me !
   1 find-tag wk-recf ! wk-recn !
   0 wk-sloop !  0 wk-srec !  0 wk-loops !  0 wk-recs !  1 wk-ok !  -1 wk-ms !  0 wk-mnf !
   64 FOR r@ 1 - dup in-node  63 over - swap sslot ! NEXT  64 wk-sp !  a-node  wk-checks ;
( the summary: the joined exits, or anything if none returns )
: s-any    ([ -- ]) 5 FOR 0 r@ 1 - 12 * ex-acc + !  -1 r@ 1 - 12 * ex-acc + 4 + !  0 r@ 1 - 12 * ex-acc + 8 + ! NEXT ;
( ---- Law 3's verdict for the word, as law3.fs gives it ---- )
: s3!      ([ v off:cell -- ]) wk-this @ sum + ! ;
: l3-depth ([ -- ]) wk-recf @ IF wk-recn @ 1 u< IF 16 wk-bad THEN THEN
   wk-ms @ -1 = IF 2 72 s3!  wk-recf @ IF wk-recn @ 33 u< IF 9 wk-bad THEN THEN
   ELSE 1 72 s3!  wk-ms @ 76 s3!
      wk-recf @ IF wk-want @ 84 s3!  wk-recn @ 1 - wk-ms @ * 88 s3! THEN THEN
   wk-recf @ IF wk-recn @ 80 s3! THEN ;
: l3-found ([ -- ]) wk-want @ 68 s3!  wk-recs @ IF l3-depth THEN ;
: l3-nowit ([ -- ]) wk-open @ 0 = IF 5 wk-bad ELSE wk-srec @ IF 7 wk-bad ELSE 0 wk-finok ! THEN THEN ;
: l3-lr    ([ -- ]) wk-want @ IF wk-ok @ IF l3-found ELSE 4 wk-bad THEN ELSE l3-nowit THEN ;
( rec N holds only for a small enough measure, so the word's own input rule
  must say so: every caller, the prompt too, is then checked against it )
: needs-rule ([ -- ]) wk-this @ sum 84 + @ dup IF 1 - wk-this @ swap in-rule IF
      rule@ drop ar-uv nip  wk-this @ sum 88 + @ swap u< IF 47 wk-bad THEN
   ELSE drop 47 wk-bad THEN ELSE drop THEN ;
: l3-final ([ -- ]) 1 wk-finok !  wk-fe @ wk-me @ or wk-open !
   0 68 s3!  0 72 s3!  0 76 s3!  0 80 s3!  0 84 s3!  0 88 s3!
   wk-sloop @ wk-srec @ or IF l3-lr THEN
   wk-mnf @ IF wk-open @ IF 0 wk-finok ! ELSE 10 wk-bad THEN THEN
   wk-fe @ IF wk-this @ div? 0 = IF 12 wk-bad THEN THEN
   wk-finok @ 92 s3!  wk-finok @ IF 0 ELSE wk-fe @ IF 2 ELSE 1 THEN THEN 64 s3!
   needs-rule ;
: finish   ([ -- ]) wk-err @ 0 = IF
      wk-nex @ 0 = IF s-any THEN
      ex-acc wk-this @ sum 60 cmove  wk-kA @ wk-this @ sum 60 + !
      wk-keep @ wk-kA @ 0 = and IF 38 wk-bad THEN
      l3-final
   THEN 0 wk-dead ! ;
: wk-end   ([ -- ]) wk-live IF -1 exit-at THEN finish ;

( ---- reading the log, as law2.fs and law3.fs do ---- )
: note-start ([ len -- ]) 3 + 2 rshift dup wk-nrem !  IF 2 wk-mode ! THEN ;
: note-cell  ([ w -- ]) drop -1 wk-nrem +!  wk-nrem @ 0 = IF 0 wk-mode ! THEN ;
: opcell   ([ op -- ]) wk-live IF dup wk-curop ! wk-op ELSE drop THEN ;
( a jump or call to itself is a loop or a recursion even where it's dead:
  Law 3 reports the word's measure as law3.fs does, from its shape )
: shape    ([ t k -- ]) swap wk-this @ = IF IF 1 wk-sloop ! ELSE 1 wk-srec ! THEN ELSE drop THEN ;
: refcell  ([ t k -- ]) over over shape  wk-live IF wk-ref ELSE drop drop THEN ;
: addrcell ([ -- ]) wk-live IF nd-any push THEN ;
: kind     ([ c -- ]) dup 28 rshift swap $fffffff and swap
   CASE
     1 OF new-word ENDOF
     2 OF note-start ENDOF
     3 OF opcell ENDOF
     4 OF drop 1 wk-mode ! ENDOF
     5 OF 0 refcell ENDOF
     6 OF 1 refcell ENDOF
     7 OF 2 refcell ENDOF
     8 OF drop wk-end ENDOF
     9 OF drop addrcell ENDOF
     swap drop
   ENDCASE ;
: lit      ([ v -- ]) wk-live IF nd-const push ELSE drop THEN  0 wk-mode ! ;
: cell     ([ w -- ]) wk-mode @ dup 1 = IF drop lit ELSE 2 = IF note-cell ELSE kind THEN THEN ;
: cells    ([ a:cell n -- ]) FOR ([ x1:cell -- y1 ]) dup @ cell 4 + NEXT drop ;
( ---- the layout, from the program: a first pass over the log finds every
  word's node bound, what its operations can make at most: one for most,
  two for two results, three for a fetch through A moving A, and one for
  each output of a call and one for A. The node table holds the largest
  bound plus the 65 fixed nodes; the hash is the smallest power of two at
  least twice that; the trail gets the rest ---- )
0 VARIABLE sz-n   0 VARIABLE sz-max   0 VARIABLE sz-mode   0 VARIABLE sz-rem
: cat-cost ([ cat -- n ]) CASE 12 OF 2 ENDOF 21 OF 3 ENDOF 22 OF 2 ENDOF 23 OF 3 ENDOF 24 OF 2 ENDOF
     9 OF 1 ENDOF 10 OF 1 ENDOF 11 OF 1 ENDOF 13 OF 1 ENDOF 15 OF 1 ENDOF 17 OF 1 ENDOF
     25 OF 1 ENDOF 27 OF 1 ENDOF 28 OF 1 ENDOF  0 swap ENDCASE ;
: sz-op    ([ op -- ]) dup 59 u< IF 4 * wk-cats + @ cat-cost ELSE drop 0 THEN sz-n +! ;
: sz-kind  ([ c -- ]) dup 28 rshift swap $fffffff and swap
   CASE
     1 OF drop 0 sz-n ! ENDOF
     2 OF 3 + 2 rshift dup sz-rem !  IF 2 sz-mode ! THEN ENDOF
     3 OF sz-op ENDOF
     4 OF drop 1 sz-n +!  1 sz-mode ! ENDOF
     5 OF n-out 1 + sz-n +! ENDOF
     8 OF drop sz-n @ sz-max @ ar-max sz-max ! ENDOF
     9 OF drop 1 sz-n +! ENDOF
     swap drop
   ENDCASE ;
: sz-cell  ([ w -- ]) sz-mode @ dup 1 = IF drop drop 0 sz-mode ! ELSE 2 = IF drop -1 sz-rem +!
   sz-rem @ 0 = IF 0 sz-mode ! THEN ELSE sz-kind THEN THEN ;
: sz-scan  ([ -- ]) 0 sz-max !  0 sz-mode !  wk-log @ wk-n @ FOR ([ x1:cell -- y1 ]) dup @ sz-cell 4 + NEXT drop ;
0 VARIABLE wk-hsize
: hash-size ([ -- ]) 256 wk-hsize !  24 wk-hshift !
   20 FOR wk-hsize @ wk-maxn @ 2 * u< WHILE wk-hsize @ 2 * wk-hsize !  -1 wk-hshift +! NEXT ;
: wk-layout ([ -- ]) sz-scan  sz-max @ 65 + 16 + wk-maxn !  hash-size  wk-hsize @ 1 - wk-hmask !
   wk-sum ndef @ 96 * +  dup wk-nodes !  wk-maxn @ 32 * +  dup wk-hash !  wk-hsize @ 4 * +  dup wk-tr !
   dup wk-top u< IF wk-top swap - 3 rshift wk-maxt ! ELSE drop 0 wk-maxt ! THEN
   wk-maxt @ 256 u< IF 45 wk-bad THEN
   wk-hash @ wk-hsize @ FOR ([ x1:cell -- y1 ]) 0 over ! 4 + NEXT drop ;
: walker     ([ -- ]) 0 wk-err !  0 wk-errw !  0 wk-mode !  0 dt-bad !  0 wk-fresh !  0 wk-gen !
   wk-layout  wk-err @ 0 = IF wk-log @ wk-n @ cells THEN ;

( the category of every opcode: 1 dup 2 drop 3 swap 4 over 5 nip 6 >r 7 r>
  8 r@ 9 a binary operation 10 invert 11 select 12 two results 13 @ 14 !
  15 c@ 16 c! 17 w@ 18 w! 19 >a 20 a> 21 @a+ 22 !a+ 23 c@a+ 24 c!a+
  25 @a 26 !a 27 a+ 28 an unknown value 29 one in 30 two in 31 X 32 Sx
  33 unknown )
1 0 cat!   2 1 cat!   3 2 cat!   4 3 cat!   5 4 cat!   6 5 cat!   7 6 cat!   8 7 cat!
9 8 cat!   9 9 cat!   9 10 cat!  33 11 cat!  33 12 cat!  12 13 cat!  9 14 cat!  9 15 cat!
9 16 cat!  10 17 cat!  9 18 cat!  9 19 cat!  9 20 cat!  9 21 cat!  9 22 cat!  9 23 cat!
11 24 cat!  13 25 cat!  14 26 cat!  15 27 cat!  16 28 cat!  19 29 cat!  20 30 cat!  21 31 cat!
22 32 cat!  28 33 cat!  29 34 cat!  31 35 cat!  29 36 cat!  28 37 cat!  28 38 cat!  29 39 cat!
30 40 cat!  29 41 cat!  30 42 cat!  33 43 cat!  33 44 cat!  9 45 cat!  9 46 cat!  33 47 cat!
17 48 cat!  18 49 cat!  23 50 cat!  24 51 cat!  25 52 cat!  26 53 cat!  27 54 cat!  32 55 cat!
( 56 Sp, refused for now; 57 um* and 58 um+, low cell on top; 11 and 12 retired )
33 56 cat!  12 57 cat!  12 58 cat!
