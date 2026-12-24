( term.fs -- Termination, Law 3: a law module of the run, stage F4.

  One pass over each word's operations, in order, as term_check.py does,
  after Stack effects. Every stack slot holds a term built from the word's
  inputs: the stack starts with 64 inputs, input 0 on top. Terms are
  interned, so two equal terms are one: an operation on the same terms is
  the same term. A constant operation on constants folds.

  A loop, a jump back to the word itself, or a recursion, a call to it,
  must make the input named by dec N strictly smaller on every pass, using
  only what the U tests on the path have shown, as term_check's rules:
  m - c with c at least 1, when m is at least c; m >> c with c 1..31, and
  m & m-1, when m is not 0. The measure is named, so each pass is checked
  where it is met; nothing is searched. A word with may-end or forever may
  loop without a measure, never recurse without one. A call to a word that
  may not finish needs may-end or forever too. forever must never return.

  The table, te-tab: 3 cells per definition: 1 if it finishes; then for a
  recursion with rec N and a measure that shrinks by subtraction, the
  measure's input and the largest value a caller may pass, else -1 0. A
  call passing a constant above that is refused here.
  Inputs: te-arena te-size, the terms' arena; te-hash, its table of 1024
  cells. Errors, te-err, and the definition, te-at:
    1 dec given by a formula: Law 8   2 more than 64 inputs
    3 dec N, but input N does not get smaller on every pass
    4 a loop or recursion with no dec N, and no may-end or forever
    6 a recursion with no dec N        8 rec N below 33 for a shifting measure
    9 calls a word that may not finish, without may-end or forever
    10 may never finish                11 forever, but it can return
    12 X or Sx, not checked yet         13 passes a constant above a rec limit
    14 the terms' arena is full                                         )

MODULE term
IMPORT logs
IMPORT effects

0 VARIABLE te-tab export   0 VARIABLE te-err export   0 VARIABLE te-at export
0 VARIABLE te-arena export   0 VARIABLE te-size export   0 VARIABLE te-hash export
0 VARIABLE sk   0 VARIABLE done
: fail     ([ code -- ]) te-err @ IF drop ELSE te-err ! sk @ te-at ! THEN ;
: tab@     ([ t k -- v ]) swap 12 * + te-tab @ + -4 and @ ;
: tab!     ([ v t k -- ]) swap 12 * + te-tab @ + -4 and ! ;
( a word's entry, for Value ranges: 0 finishes, 4 a recursion's measure or -1, 8 its limit )
: te@      ([ t k -- v ]) tab@ ; export
: umin     ([ a b -- m ]) over over u< IF drop ELSE nip THEN ;

( ---- terms, 16 bytes: kind, a, b, the next in its bucket. Kinds: an opcode
  0..63 for an operation on terms a and b, 0 when none; 128 a constant, its
  value in a; 129 input a; 130 an opaque value, its serial in a ---- )
0 VARIABLE top   0 VARIABLE serial   0 VARIABLE k-k   0 VARIABLE k-a   0 VARIABLE k-b   0 VARIABLE hit
: tf       ([ t off -- a:cell ]) + -4 and ;
: slot     ([ -- a:cell ]) k-k @ 7 * k-a @ + 31 * k-b @ + $9e3779b1 * 22 rshift 4 * te-hash @ + -4 and ;
: look1    ([ t -- t2 ]) dup 0 tf @ k-k @ = over 4 tf @ k-a @ = and over 8 tf @ k-b @ = and IF dup hit ! THEN 12 tf @ ;
: make     ([ -- t ]) top @ 16 + te-size @ swap u< IF 14 fail 1 done ! te-arena @ ELSE te-arena @ top @ + 16 top +!
   k-k @ over 0 tf !  k-a @ over 4 tf !  k-b @ over 8 tf !  slot @ over 12 tf !  dup slot ! THEN ;
: term     ([ k a b -- t ]) k-b ! k-a ! k-k !  0 hit !  slot @ 256 FOR ([ x1 -- y1 ]) dup WHILE look1 NEXT drop
   hit @ dup IF ELSE drop make THEN ;
: const    ([ v -- t ]) 128 swap 0 term ;
: opq      ([ -- t ]) 1 serial +! 130 serial @ 0 term ;
: kind     ([ t -- k ]) 0 tf @ ;
: tv       ([ t -- v ]) 4 tf @ ;
: ta       ([ t -- t ]) 4 tf @ ;
: tb       ([ t -- t ]) 8 tf @ ;
: const?   ([ t -- f ]) kind 128 = ;
: c=       ([ t v -- f ]) over const? IF swap tv = ELSE drop drop 0 THEN ;

( ---- the stacks of terms: 256 cells; the return stack 64 ---- )
0 1024 BUFFER: stk   0 VARIABLE sp   0 256 BUFFER: rstk   0 VARIABLE rsp
: push     ([ t -- ]) sp @ 256 u< IF sp @ 4 * stk + ! 1 sp +! ELSE drop 2 fail THEN ;
: pop      ([ -- t ]) sp @ IF -1 sp +! sp @ 255 and 4 * stk + @ ELSE 2 fail 1 done ! 0 const THEN ;
: pick-n   ([ k -- t ]) sp @ 1 - swap - dup 256 u< IF 4 * stk + @ ELSE drop 0 const THEN ;
: rpush    ([ t -- ]) rsp @ 64 u< IF rsp @ 4 * rstk + ! 1 rsp +! ELSE drop THEN ;
: rtop     ([ -- t ]) rsp @ 1 - 63 and 4 * rstk + @ ;
: rpop     ([ -- t ]) rtop rsp @ IF -1 rsp +! THEN ;

( ---- operations, by the row's range function: these fold on constants ---- )
0 VARIABLE x   0 VARIABLE y
: folds?   ([ rf -- f ]) dup 1 - 9 u< swap 7 = 0 = and  x @ const? and  y @ const? and ;
: fold     ([ rf -- v ]) >r x @ tv y @ tv r> CASE 1 OF + ENDOF 2 OF - ENDOF 3 OF * ENDOF 4 OF and ENDOF
   5 OF or ENDOF 6 OF xor ENDOF 8 OF = ENDOF 9 OF u< ENDOF >r drop drop 0 r> ENDCASE ;
: small?   ([ rf -- f ]) dup 11 = swap 12 = or  x @ const? and  y @ const? and  y @ tv 32 u< and ;
: shiftc   ([ rf -- v ]) 11 = IF x @ tv y @ tv 31 and lshift ELSE x @ tv y @ tv 31 and rshift THEN ;
: binop    ([ op rf -- ]) pop y ! pop x !  dup folds? IF nip fold const ELSE dup small? IF nip shiftc const
   ELSE drop x @ y @ term THEN THEN push ;
( a shuffle: output j from the deepest is input k from the top, k in bits 8+4j )
0 12 BUFFER: outs   0 VARIABLE rw ([ cell ])
: out!     ([ j -- ]) dup 4 * 8 + 31 and rw @ 24 + @ swap rshift 15 and pick-n swap 3 and 4 * outs + ! ;
: shuffle  ([ -- ]) rw @ 8 + @ 3 and dup FOR dup r@ - out! NEXT drop
   rw @ 4 + @ FOR pop drop NEXT  rw @ 8 + @ 3 and dup FOR dup r@ - 3 and 4 * outs + @ push NEXT drop ;
0 VARIABLE sf   0 VARIABLE sb   0 VARIABLE sa
: sel      ([ -- ]) pop sf ! pop sb ! pop sa !  sf @ 1 c= IF sa @ ELSE sf @ 0 c= IF sb @ ELSE opq THEN THEN push ;
: opaques  ([ -- ]) rw @ 4 + @ FOR pop drop NEXT  rw @ 8 + @ FOR opq push NEXT ;
: op1      ([ op -- ]) 63 and dup op-row rw !  rw @ 24 + @ 255 and CASE
   20 OF drop shuffle ENDOF 19 OF drop sel ENDOF 7 OF pop 0 term push ENDOF
   0 OF dup 5 = IF drop pop rpush ELSE dup 6 = IF drop rpop push ELSE dup 7 = IF drop rtop push
      ELSE dup 35 = over 55 = or IF drop 12 fail 1 done ! ELSE drop opaques THEN THEN THEN THEN ENDOF
   dup 16 u< IF dup >r binop r> ELSE >r drop opaques r> THEN ENDCASE ;

( ---- the U tests on the path: the flag, and 1 if the path fell through, f
  not 0, or 0 if it jumped, f = 0. At most 64 ---- )
0 512 BUFFER: guards   0 VARIABLE ng
: guard!   ([ t nz -- ]) ng @ 64 u< IF ng @ 8 * guards + -4 and >r r@ 4 + ! r> ! 1 ng +! ELSE drop drop THEN ;
( the lowest value the tests show for the term old, as term_check's lower_bounds )
0 VARIABLE old   0 VARIABLE lo
: umax     ([ a b -- m ]) over over u< IF nip ELSE drop THEN ;
: at-least ([ t v -- ]) swap old @ = IF lo @ umax lo ! ELSE drop THEN ;
( a term's operands exist only for an operation: test the kind before
  looking inside, since both sides of an and are always run )
: nz-ult   ([ f -- ]) dup kind 22 = IF dup ta const? IF dup tb swap ta tv 1 + at-least ELSE drop THEN
   ELSE drop THEN ;
: ult-c    ([ g -- ]) dup kind 22 = IF dup tb const? IF dup ta swap tb tv at-least ELSE drop THEN ELSE drop THEN ;
: nz-eq0   ([ f -- ]) dup kind 21 = IF dup tb 0 c= IF ta ult-c ELSE drop THEN ELSE drop THEN ;
: g-nz     ([ f -- ]) dup 1 at-least dup nz-ult nz-eq0 ;
: z-eq     ([ f -- ]) dup kind 21 = IF dup tb 0 c= IF dup ta 1 at-least THEN dup ta 0 c= IF dup tb 1 at-least THEN THEN
   drop ;
: g-z      ([ f -- ]) dup z-eq ult-c ;
: g1       ([ a:cell -- ]) dup @ swap 4 + @ IF g-nz ELSE g-z THEN ;
: lo-of    ([ t -- v ]) old ! 0 lo !  ng @ dup FOR dup r@ - 63 and 8 * guards + -4 and g1 NEXT drop lo @ ;

( ---- does new make the measure, input p, smaller: 0 no; 1 by m - c, c in
  rc; 2 by m >> c; 3 by m & m-1 ---- )
0 VARIABLE want   0 VARIABLE rc   0 VARIABLE meas
: d-sub    ([ t -- k ]) tb dup const? IF tv dup rc ! dup 1 u< IF drop 0 ELSE meas @ lo-of swap u< IF 0 ELSE 1 THEN THEN
   ELSE drop 0 THEN ;
: d-rsh    ([ t -- k ]) tb dup const? IF tv 1 - 31 u< IF meas @ lo-of 1 u< IF 0 ELSE 2 THEN ELSE 0 THEN ELSE drop 0 THEN ;
: d-and    ([ t -- k ]) tb 9 meas @ 1 const term = IF meas @ lo-of 1 u< IF 0 ELSE 3 THEN ELSE 0 THEN ;
: decreases ([ new -- k ]) dup kind 64 u< 0 = IF drop 0 ELSE dup ta meas @ = 0 = IF drop 0 ELSE
   dup kind CASE 9 OF d-sub ENDOF 19 OF d-rsh ENDOF 14 OF d-and ENDOF >r drop 0 r> ENDCASE THEN THEN ;

( ---- each pass, a loop's, group 0, or a recursion's, group 1: how many,
  whether every one shrank the measure, the smallest c of an m - c, and
  whether any shrank it by shifting or clearing a bit ---- )
0 8 BUFFER: gn   0 8 BUFFER: gok   0 8 BUFFER: gmin   0 8 BUFFER: gns   0 VARIABLE cg
: gx       ([ buf -- a:cell ]) cg @ 1 and 4 * + -4 and ;
: g!       ([ v buf -- ]) gx ! ;
: rule-of  ([ -- k ]) want @ -1 = IF 0 ELSE 129 want @ 0 term meas !  want @ pick-n decreases THEN ;
: pass     ([ g -- ]) cg !  1 gn gx +!  rule-of dup 0 = IF drop 0 gok g! ELSE 1 = IF rc @ gmin gx @ umin gmin g!
   ELSE 1 gns g! THEN THEN ;

( ---- calls and jumps ---- )
0 VARIABLE ff   0 VARIABLE mnf
: finish?  ([ t -- ]) 0 tab@ 1 and 0 = IF 1 mnf ! THEN ;
: oblig    ([ t -- ]) dup 4 tab@ -1 = IF drop ELSE dup 4 tab@ pick-n dup const? IF tv swap 8 tab@ swap u< IF 13 fail THEN
   ELSE drop drop THEN THEN ;
: results  ([ t -- ]) dup 8 se@ 2 and IF drop 1 done ! ELSE dup 0 se@ FOR pop drop NEXT 4 se@ FOR opq push NEXT THEN ;
: to-other ([ t kind -- ]) over finish?  over oblig  CASE 5 OF results ENDOF 6 OF drop 1 done ! ENDOF
   7 OF drop ff @ 1 guard! ENDOF >r drop r> ENDCASE ;
: to-self  ([ t kind -- ]) CASE 5 OF 1 pass results ENDOF 6 OF drop 0 pass 1 done ! ENDOF
   7 OF drop ng @ >r ff @ 0 guard! 0 pass r> ng !  ff @ 1 guard! ENDOF >r drop r> ENDCASE ;
: ref      ([ t kind -- ]) over sk @ = IF to-self ELSE to-other THEN ;
0 VARIABLE cur-a
: item     ([ pay kind -- ]) CASE 3 OF op1 ENDOF 4 OF drop cur-a @ 4 + -4 and @ const push ENDOF 9 OF drop opq push ENDOF
   8 OF drop 1 done ! ENDOF 5 OF 5 ref ENDOF 6 OF 6 ref ENDOF 7 OF pop ff ! 7 ref ENDOF >r drop r> ENDCASE ;
0 VARIABLE p   0 VARIABLE pend
: walk     ([ -- ]) sk @ lg-def@ p !  sk @ 1 + lg-def@ pend !
   pend @ p @ - 2 rshift FOR done @ 0 = p @ pend @ u< and WHILE p @ -4 and dup cur-a ! lg-next >r >r p ! r> r> item
   NEXT ;

( ---- the verdict ---- )
0 VARIABLE fin   0 VARIABLE nd-p   0 VARIABLE nd-l
: tag?     ([ key -- f ]) sk @ record swap find-tag nip ;
: open?    ([ -- f ]) 3 tag? 8 tag? or ;
: gat      ([ buf g -- v ]) 1 and 4 * + -4 and @ ;
: passes   ([ -- n ]) gn 0 gat gn 1 gat + ;
: all-ok?  ([ -- f ]) want @ -1 = 0 = gok 0 gat and gok 1 gat and ;
( a recursion whose measure shrinks by subtraction: with rec N, a caller may
  pass at most N-1 times c; by shifting only, rec N must allow 33 levels )
: rec-n    ([ -- n f ]) sk @ record 1 find-tag ;
: depth-of ([ -- ]) gmin 0 gat gmin 1 gat umin dup -1 = IF drop rec-n IF 33 u< IF 8 fail THEN ELSE drop THEN
   ELSE rec-n IF 1 - * nd-l ! want @ nd-p ! ELSE drop drop THEN THEN ;
: verdict  ([ -- ]) 1 fin ! -1 nd-p ! 0 nd-l !
   passes IF all-ok? 0 = IF want @ -1 = IF open? 0 = IF 4 fail THEN ELSE 3 fail THEN THEN
      gn 1 gat IF want @ -1 = IF 6 fail THEN THEN
      all-ok? IF gn 1 gat IF depth-of THEN ELSE 0 fin ! THEN THEN
   mnf @ IF open? 0 = IF 9 fail THEN 0 fin ! THEN
   fin @ 0 = open? 0 = and IF 10 fail THEN
   3 tag? sk @ 8 se@ 2 and 0 = and IF 11 fail THEN
   fin @ sk @ 0 tab!  nd-p @ sk @ 4 tab!  nd-l @ sk @ 8 tab! ;

( ---- one word ---- )
: clear    ([ -- ]) 0 top ! 0 serial ! te-hash @ -4 and 1024 FOR ([ x1:cell -- y1 ]) 0 over ! 4 + NEXT drop ;
: groups   ([ -- ]) 2 FOR r@ 1 - cg !  0 gn g!  1 gok g!  -1 gmin g!  0 gns g! NEXT ;
: te-word  ([ k -- ]) sk !  clear groups  0 sp ! 0 rsp ! 0 ng ! 0 mnf ! 0 done !
   64 FOR 129 r@ 1 - 0 term push NEXT
   11 tag? IF 1 fail THEN  sk @ record 2 find-tag IF 1 - ELSE drop -1 THEN want !
   walk verdict ; export
( every definition, 0 to n-1, in order, until one is refused )
: te-all   ([ n -- ]) 0 te-err ! 0 te-at !  0 swap FOR te-err @ 0 = WHILE dup te-word 1 + NEXT drop ; export
END-MODULE
