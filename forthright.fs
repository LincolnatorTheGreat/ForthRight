( forthright.fs -- Forthright ForthRight, compiled by HALforth.

  Adds the real : and ; with IF ELSE THEN, the two loops FOR NEXT and
  BEGIN AGAIN, each with any number of WHILE exits, CASE, RECURSE and EXIT. A definition is read whole into a list of items first,
  then emitted bottom-up, so that every jump goes to a word that already
  exists: branches and loops become unnamed helper words, emitted first.

  HALforth can only compile straight-line words, so this file is written in
  tail-call style: J0 name jumps to a word, U0 name jumps to it if the flag
  is zero. A word may jump only to itself or to an earlier word.

  Item list at $72000, two cells per item: kind, value.
    kinds: 0 word, value its entry   1 number   2 IF   3 ELSE   4 THEN
           5 BEGIN   6 AGAIN   7 WHILE   8 NEXT   9 RECURSE   10 EXIT
           11 end, the closing ;   12 CASE   13 OF   14 ENDOF   15 ENDCASE
           16 FOR   17 JUMP   18 0JUMP, whose value is the target's entry
    an IF, BEGIN or FOR item's value becomes the address of its helper word.
  Variables at $71000:
    0 item count   4 entry being defined   8 its code address   c error seen
    5c innermost open structure while matching   20 to 2c scratch for jm   30 34 38 j m k for the builders
    3c context: 1 main word, 0 helper, 2 else-helper of a tail IF,
       3 the pass of a BEGIN loop, 4 the pass of a FOR loop
    88 the return-stack base of the current level   8c a WHILE was seen
    40 scratch for the tail scan   48 to 54 the CASE scan
  CASE arms are noted at $73000, three cells each: test start, OF, ENDOF.
  The match table is at $7c000, two cells per item: closer, middle.          )

( ---- HALforth access and bootstrap control ---- )
:0 state   ([ -- a ]) $70000 ;0
:0 latest  ([ -- a ]) $70004 ;0
:0 tok     ([ -- a n ]) $70100 $70008 @ ;0
:0 note    ([ -- a n ]) $70200 $70020 @ ;0
:0 eof?    ([ -- f ]) $70014 @ ;0
hal0: execute    ([ xt -- ]) X ;hal0
hal0: lit,       ([ n -- ]) Tl ;hal0
hal0: ref,       ([ xt k -- ]) Tr ;hal0
hal0: char,      ([ c -- ]) Th ;hal0
hal0: begin-def  ([ -- xt ]) Td ;hal0
hal0: decl,      ([ a n -- ]) Tw ;hal0
:0 ret,  ([ -- ]) 59 char, ;0
( every helper word is a part of the definition being compiled: its
  declaration is the tag  part , so checkers treat it as inlined into its
  parent, the next definition that is not a part. The text is at $70600 )
32 $70600 c!  124 $70601 c!  32 $70602 c!  112 $70603 c!  97 $70604 c!  114 $70605 c!  116 $70606 c!
:0 begin-part  ([ -- xt ]) begin-def $70600 7 decl, ;0
( a loop's helper also carries its witness for Law 3: a FOR pass gets  dec 1 ,
  the count on top; a BEGIN loop gets  forever  if it has no WHILE, and
  may-end  if it has one. Texts at $70610 $70620 $70630 )
32 $70610 c!  124 $70611 c!  32 $70612 c!  112 $70613 c!  97 $70614 c!  114 $70615 c!  116 $70616 c!  32 $70617 c!  100 $70618 c!  101 $70619 c!  99 $7061a c!  32 $7061b c!  49 $7061c c!
32 $70620 c!  124 $70621 c!  32 $70622 c!  112 $70623 c!  97 $70624 c!  114 $70625 c!  116 $70626 c!  32 $70627 c!  109 $70628 c!  97 $70629 c!  121 $7062a c!  45 $7062b c!  101 $7062c c!  110 $7062d c!  100 $7062e c!
32 $70630 c!  124 $70631 c!  32 $70632 c!  112 $70633 c!  97 $70634 c!  114 $70635 c!  116 $70636 c!  32 $70637 c!  102 $70638 c!  111 $70639 c!  114 $7063a c!  101 $7063b c!  118 $7063c c!  101 $7063d c!  114 $7063e c!
( bootstrap-tick, for the words that make jumps; ' itself, below, reports
  an unknown name, which needs U0. A long name, since the system's names are
  everyone's: a short one would be taken from user programs )
:0 bootstrap-tick ([ -- xt ]) word find 4 + @ ;0
:0 [']   ([ -- ]) bootstrap-tick 3 ref, ;0 immediate
:0 J0    ([ -- ]) bootstrap-tick 1 ref, ;0 immediate
:0 U0    ([ -- ]) bootstrap-tick 2 ref, ;0 immediate
:0 noop  ([ -- ]) ;0
( ' of an unknown name is an error, and gives 0 )
:0 t-none ([ z -- z ]) error ;0
:0 '     ([ -- xt ]) word find dup U0 t-none 4 + @ ;0
( a colon definition's declaration, once read, goes through the word in
  $70098 before it is kept, once Memory safety's writes is defined; 0 before )
:0 hk-none ([ z -- ]) drop ;0
:0 decl-hook ([ -- ]) $70098 @ dup U0 hk-none execute ;0

( ---- the crit-bit dictionary, built first: HALforth keeps a plain list ----
  Each entry has 3 cells just before it, its node: -12 the bit it tests,
  -8 the child for 0, -4 the child for 1. A child link with its low bit set is
  a leaf, an entry; otherwise it is a node. Bit p of a name is bit 7 - p mod 8
  of byte p / 8, most significant first, and bytes past the end are 0. The
  tree's shape depends only on which names are in it, so taking the newest
  entry out leaves exactly the tree from before it arrived. A name defined
  again shadows the old entry: the new one takes the leaf and keeps the old one
  at -12, with 0 at -8 to say so. Walks are by a key, a name at $7006c with
  its length at $70070: the token for find, an entry's own name for insert.
  $70058 root  $70060 the new node's bit  $70064 a link's address
  $70068 the leaf nearest the key.
  cb-build, at the end, puts every entry already listed into the tree, oldest
  first, then stores the tree's find, insert, unlink and relink in HALforth's
  four cells. Everything after it is found by one walk down the tree. )
:0 cb-key!  ([ en -- ]) dup 24 + $7006c ! 20 + @ $70070 ! ;0
:0 cb-tok   ([ -- ]) $70100 $7006c ! $70008 @ $70070 ! ;0
( byte i of the key, 0 past its end; bit p of the key )
:0 cb-byte  ([ i -- c ]) dup $7006c @ + c@ swap $70070 @ u< 0 swap select ;0
:0 cb-bit   ([ p -- d ]) dup 3 rshift cb-byte swap 7 and 7 swap - rshift 1 and ;0
( the child link a node's bit selects for the key, from the node's address )
:0 cb-kid   ([ node -- a ]) -4 and dup @ cb-bit 4 * + 4 + ;0
( from a link, follow the key's bits down to a leaf. k is fuel, so the
  loop has a witness: each node tests a later bit than the one above it, and
  a name is at most 256 bytes, 2048 bits, so 4096 is never used up )
:0 cb-dn0   ([ r k -- r ]) drop ;0
:0 cb-down  ([ r k -- r | dec 1 ]) dup U0 cb-dn0  over 1 and 1 xor U0 cb-dn0  1 - swap cb-kid @ swap J0 cb-down ;0
( n bytes at two addresses equal )
:0 cb-t3    ([ a b n -- f ]) drop drop drop 1 ;0
:0 cb-f3    ([ a b n -- f ]) drop drop drop 0 ;0
:0 cb-mem=  ([ a b n -- f | dec 1 ]) dup U0 cb-t3 >r over c@ over c@ = r> swap U0 cb-f3
   1 - >r 1 + swap 1 + swap r> J0 cb-mem= ;0
( does the key equal this entry's name )
:0 cb-no    ([ en -- f ]) drop 0 ;0
:0 cb-same  ([ en:cell -- f ]) dup 20 + @ $70070 @ = U0 cb-no 24 + $7006c @ $70070 @ cb-mem= ;0
( find the key in the tree with this root: the entry, or 0. One walk down,
  one comparison at the leaf. cb-find looks the token up in the current tree )
:0 cb-look  ([ root -- en ]) dup U0 noop 4096 cb-down -4 and dup cb-same 0 swap select ;0
:0 cb-find  ([ -- en ]) cb-tok $70058 @ cb-look ;0
( the leading zero bits of a byte that isn't 0 )
:0 cb-clz   ([ x -- z ]) 0 swap dup 16 u< 4 * dup >r lshift swap r> + swap
   dup 64 u< 2 * dup >r lshift swap r> + swap 128 u< + ;0
( byte i of the nearest leaf's name, 0 past its end )
:0 cb-nb    ([ i -- c ]) dup $70068 @ 24 + + c@ swap $70068 @ 20 + @ u< 0 swap select ;0
( the first byte index where the key and the nearest leaf's name differ )
:0 cb-diff  ([ i -- i ]) dup cb-byte over cb-nb = >r dup $70070 @ u< over $70068 @ 20 + @ u< or r> and
   U0 noop 1 + J0 cb-diff ;0
( from a link, the link where a node testing bit $70060 belongs: the first
  that holds a leaf or a node testing a later bit )
:0 cb-place ([ a -- a ]) dup @ dup 1 and 0 = swap 1 invert and @ $70060 @ u< and U0 noop
   @ cb-kid J0 cb-place ;0
( from a link, the link that holds the key's leaf )
:0 cb-lslot ([ a -- a ]) dup @ 1 and 1 xor U0 noop @ cb-kid J0 cb-lslot ;0
( insert an entry: the first one is the root; a name already in the tree is
  shadowed; otherwise a new node goes in at the first bit where the names differ )
:0 cb-first ([ en -- ]) 1 or $70058 ! ;0
:0 cb-shad  ([ en -- ]) >r $70058 cb-lslot dup @ 1 invert and r@ 12 - !  0 r@ 8 - !  r> 1 or swap ! ;0
:0 cb-sh2   ([ en i x -- ]) drop drop cb-shad ;0
:0 cb-ins   ([ en -- ]) dup cb-key! $70058 @ U0 cb-first
   $70058 @ 4096 cb-down 1 invert and $70068 !
   0 cb-diff dup cb-byte over cb-nb xor dup U0 cb-sh2
   cb-clz swap 3 lshift + $70060 !
   $70060 @ over 12 - !
   $70058 cb-place $70064 !
   dup 1 or over 8 - $70060 @ cb-bit 4 * + !
   $70064 @ @ over 8 - $70060 @ cb-bit 1 xor 4 * + !
   12 - $70064 @ ! ;0
:0 cb-new   ([ -- ]) $70004 @ cb-ins ;0
( unlink the newest entry: off the list, and out of the tree. Its own node is
  its leaf's parent; the leaf's sibling takes the node's place )
:0 cb-pop   ([ -- ]) $70004 @ @ $70004 ! ;0
:0 cb-unsh  ([ en -- ]) $70058 cb-lslot swap 12 - @ 1 or swap ! cb-pop ;0
:0 cb-empty ([ en -- ]) drop 0 $70058 ! cb-pop ;0
:0 cb-par   ([ a -- a ]) dup @ cb-kid @ 1 and 1 xor U0 noop @ cb-kid J0 cb-par ;0
:0 cb-sib   ([ a -- ]) dup @ dup @ cb-bit 1 xor 4 * + 4 + @ swap ! ;0
:0 cb-unlink ([ -- ]) $70004 @ dup cb-key! dup 8 - @ U0 cb-unsh $70058 @ 1 and 1 xor U0 cb-empty
   drop $70058 cb-par cb-sib cb-pop ;0
:0 cb-relink ([ en -- ]) dup $70004 @ swap ! dup $70004 ! cb-ins ;0
( every entry on the list into the tree, oldest first, then the four cells )
:0 cb-z     ([ x -- ]) drop ;0
:0 cb-all   ([ en -- ]) dup U0 cb-z dup >r @ cb-all r> cb-ins ;0
:0 cb-build ([ -- ]) 0 $70058 ! $70004 @ cb-all
   ['] cb-find $70048 !  ['] cb-new $7004c !  ['] cb-unlink $70050 !  ['] cb-relink $70054 ! ;0
cb-build

( ---- the control words: immediate, flag 8, kind in the entry's spare cell ---- )
9 header IF       2 latest @ 12 + !
9 header ELSE     3 latest @ 12 + !
9 header THEN     4 latest @ 12 + !
9 header BEGIN    5 latest @ 12 + !
9 header AGAIN    6 latest @ 12 + !
9 header WHILE    7 latest @ 12 + !
9 header NEXT     8 latest @ 12 + !
9 header FOR     16 latest @ 12 + !
9 header ;HLPR   11 latest @ 12 + !
9 header RECURSE  9 latest @ 12 + !
9 header EXIT    10 latest @ 12 + !
9 header ;       11 latest @ 12 + !
9 header CASE    12 latest @ 12 + !
9 header OF      13 latest @ 12 + !
9 header ENDOF   14 latest @ 12 + !
9 header ENDCASE 15 latest @ 12 + !

( ---- the item list ---- )
:0 n@     ([ -- n ]) $71000 @ ;0
:0 endi   ([ -- i ]) $71000 @ 1 - ;0
:0 item   ([ i -- a ]) 8 * $72000 + ;0
:0 kind@  ([ i -- k ]) item @ ;0
:0 val@   ([ i -- v ]) item 4 + @ ;0
:0 val!   ([ v i -- ]) item 4 + ! ;0
:0 add    ([ v k -- ]) n@ item !  n@ item 4 + !  n@ 1 + $71000 ! ;0
:0 cerr   ([ -- ]) 63 emit 99 emit 116 emit 108 emit 10 emit  $7100c @ 1 + $7100c ! ;0

( ---- reading a definition into items, up to the closing ; ---- )
:0 flags    ([ en -- n ]) 8 + @ ;0
:0 h-bad    ([ n -- ]) drop error ;0
:0 h-num    ([ -- ]) number U0 h-bad 1 add ;0
:0 h-nf     ([ zero -- ]) drop h-num ;0
( an entry with no code that isn't inline, a ROW: or a marker such as ;HAL,
  can't be used in a definition )
:0 h-norow  ([ en -- ]) drop error ;0
:0 h-plain  ([ en -- ]) dup 4 + @ over flags 2 and or U0 h-norow 0 add ;0
:0 h-word   ([ en -- ]) dup $71004 @ = U0 h-plain drop 0 9 add ;0
:0 h-imm    ([ en -- ]) dup flags 1 and U0 h-word 4 + @ execute ;0
( FOR and BEGIN may be followed by a loop declaration, the loop's witness:
  the next token is peeked at, and if it opens a declaration, the hook at
  $71094 turns the text into the loop helper's declaration and stores it;
  the item's value is then its address. Until the hook is set, no peek. )
:0 h-add    ([ kind -- ]) 0 swap add ;0
:0 decl0?   ([ -- f ]) tok 2 = swap dup c@ 40 = swap 1 + c@ 91 = and and ;0
:0 ld-none  ([ kind -- ]) 1 $70040 ! h-add ;0
:0 ld-read  ([ kind -- ]) 1 $70040 ! decl-text  dup $71094 @ execute swap add ;0
:0 ld-peek  ([ kind -- ]) word decl0? U0 ld-none ld-read ;0
:0 h-lp     ([ kind -- ]) $71094 @ U0 h-add ld-peek ;0
:0 h-kind   ([ kind -- ]) dup 5 = over 16 = or U0 h-add h-lp ;0
:0 h-ctl    ([ en -- ]) dup flags 8 and U0 h-imm 12 + @ h-kind ;0
:0 h-look   ([ -- ]) find dup U0 h-nf h-ctl ;0
:0 paren?   ([ -- f ]) tok 1 = swap c@ 40 = and ;0
:0 handle   ([ -- ]) paren? U0 h-look skip-comment ;0
:0 dn-no    ([ -- f ]) 0 ;0
:0 done?    ([ -- f ]) n@ U0 dn-no n@ 1 - kind@ 11 = ;0
:0 eof-err  ([ -- ]) error ;0
:0 parse    ([ -- ]) word eof? 0 = U0 eof-err  handle  done? 0 = U0 noop J0 parse ;0

( ---- matching structure words ---- )
:0 opener?  ([ kind -- f ]) dup 2 = over 5 = or over 12 = or swap 16 = or ;0
:0 closer?  ([ kind -- f ]) dup 4 = over 6 = or over 8 = or swap 15 = or ;0
:0 middle?  ([ kind -- f ]) 3 = ;0
( One pass over the definition finds every structure's closer and middle,
  so nothing is scanned again while emitting. The table at $7c000 has two
  cells per item; for an opener they are its closer and its middle, the
  first ELSE at its own depth, or the closer if it has none. An opener with
  no closer gets the closing ; for both. While an opener is still open, its
  closer cell links to the opener outside it, so the open openers form a
  stack inside the table; $7105c is the innermost, -1 when none is open. )
:0 mt       ([ i -- a ]) 8 * $7c000 + ;0
:0 mt-top   ([ -- a ]) $7105c ;0
:0 mt-none  ([ k -- ]) drop ;0
:0 mt-two   ([ a b -- ]) drop drop ;0
:0 mt-op    ([ k -- ]) mt-top @ over mt !  -1 over mt 4 + !  mt-top ! ;0
:0 mt-mid0  ([ k o -- ]) mt 4 + dup @ -1 = U0 mt-two ! ;0
:0 mt-set   ([ j o -- ]) dup mt @ mt-top !  over over mt !  mt-mid0 ;0
:0 mt-cl    ([ j -- ]) mt-top @ dup -1 = 0 = U0 mt-two mt-set ;0
:0 mt-el    ([ k -- ]) mt-top @ dup -1 = 0 = U0 mt-two mt-mid0 ;0
:0 mt-k3    ([ k kind -- ]) middle? U0 mt-none mt-el ;0
:0 mt-k2    ([ k kind -- ]) dup closer? U0 mt-k3 drop mt-cl ;0
:0 mt-k     ([ k kind -- ]) dup opener? U0 mt-k2 drop mt-op ;0
:0 mt-loop  ([ k -- ]) dup endi u< U0 mt-none  dup dup kind@ mt-k 1 +  J0 mt-loop ;0
:0 mt-left  ([ -- ]) endi mt-top @ dup -1 = 0 = U0 mt-two mt-set J0 mt-left ;0
:0 match    ([ -- ]) -1 mt-top !  0 mt-loop  mt-left ;0
:0 close    ([ i -- j ]) mt @ ;0
:0 mid      ([ i j -- m ]) drop mt 4 + @ ;0

( ---- compiling items into the open definition ---- )
:0 ci-err    ([ k -- next ]) 1 + cerr ;0
:0 ci-word   ([ k -- next ]) dup val@ compile, 1 + ;0
:0 ci-num    ([ k -- next ]) dup val@ lit, 1 + ;0
:0 ci-call   ([ k -- next ]) dup val@ 0 ref,  close 1 + ;0
:0 tail?     ([ k -- f ]) 1 + kind@ dup 3 = over 4 = or swap 11 = or ;0
:0 ci-rec    ([ k -- next ]) $7103c @ 1 = U0 ci-err  dup tail? $71008 @ swap ref,  1 + ;0
( EXIT is a tail jump to the empty word noop, which returns straight to the
  caller. A HAL ; would also end the definition, so it can't be used mid-word. )
:0 ci-exit   ([ k -- next ]) $7103c @ dup 1 = swap 2 = or U0 ci-err  ['] noop 1 ref,  1 + ;0
( FOR's loop word leaves the count, 0 or where a WHILE left, so the caller drops it )
:0 ci-for    ([ k -- next ]) dup val@ 0 ref,  95 char,  close 1 + ;0
( WHILE is a conditional exit, compiled into the loop's pass: U to noop, which
  returns from the loop word. In a FOR pass the count comes off the return
  stack first, under the flag, and goes back after. Anywhere else it's an error. )
:0 cw-for    ([ k -- next ]) 125 char, 37 char,  ['] noop 2 ref,  123 char,  1 + ;0
:0 cw-begin  ([ k -- next ]) ['] noop 2 ref,  1 + ;0
:0 cw4       ([ k -- next ]) $7103c @ 4 = U0 ci-err cw-for ;0
:0 ci-while  ([ k -- next ]) $7103c @ 3 = U0 cw4 cw-begin ;0
( JUMP name and 0JUMP name: HAL's J and U to a word. Allowed only where EXIT
  is: a jump from a called helper would land back in its parent. The word's
  own name means the word itself. )
:0 j-other   ([ en -- xt ]) 4 + @ ;0
:0 j-xt      ([ en -- xt ]) dup $71004 @ = U0 j-other drop $71008 @ ;0
:0 ci-jmp    ([ k -- next ]) $7103c @ dup 1 = swap 2 = or U0 ci-err  dup val@ j-xt 1 ref, 1 + ;0
:0 ci-0jmp   ([ k -- next ]) $7103c @ dup 1 = swap 2 = or U0 ci-err  dup val@ j-xt 2 ref, 1 + ;0
:0 ci-case   ([ k -- next ]) dup val@  over close 1 + kind@ 11 = $7103c @ 1 = and  ref,  close 1 + ;0
:0 c10  ([ k kind -- next ]) 10 = U0 ci-err ci-exit ;0
:0 c9   ([ k kind -- next ]) dup 9 = U0 c10 drop ci-rec ;0
:0 c12  ([ k kind -- next ]) dup 12 = U0 c9 drop ci-case ;0
:0 c18  ([ k kind -- next ]) dup 18 = U0 c12 drop ci-0jmp ;0
:0 c17  ([ k kind -- next ]) dup 17 = U0 c18 drop ci-jmp ;0
:0 c7   ([ k kind -- next ]) dup 7 = U0 c17 drop ci-while ;0
:0 c16  ([ k kind -- next ]) dup 16 = U0 c7 drop ci-for ;0
:0 c5   ([ k kind -- next ]) dup 5 = U0 c16 drop ci-call ;0
:0 c2   ([ k kind -- next ]) dup 2 = U0 c5 drop ci-call ;0
:0 c1   ([ k kind -- next ]) dup 1 = U0 c2 drop ci-num ;0
:0 compile-item  ([ k -- next ]) dup kind@ dup 0 = U0 c1 drop ci-word ;0
:0 p-exit  ([ a b -- ]) drop drop ;0
:0 compile-range  ([ a b -- ]) over over u< U0 p-exit  swap compile-item swap  J0 compile-range ;0
:0 emit-def  ([ a b -- xt ]) begin-part >r compile-range ret, r> ;0

( ---- building the helper words: j m k are in $71030 $71034 $71038 ---- )
:0 hr-yes   ([ a b -- f ]) drop drop 1 ;0
:0 hr-no    ([ a b -- f ]) drop drop 0 ;0
:0 has-rec  ([ a b -- f ]) over over u< U0 hr-no  over kind@ 9 = 0 = U0 hr-yes  swap 1 + swap J0 has-rec ;0
( a tail IF: one branch stays inline in the main word, the other becomes a helper.
  Normally the else part is the helper; if it holds RECURSE, the test is turned
  round and the then part is the helper. The THEN item's value records which. )
:0 bt-inv     ([ -- ]) 2 $7103c !  $71038 @ 1 + $71034 @ emit-def  $71038 @ val!  1 $71030 @ val! ;0
:0 bt-plain   ([ -- ]) 2 $7103c !  $71034 @ 1 + $71030 @ emit-def  $71038 @ val!  0 $71030 @ val! ;0
:0 bi-tail    ([ -- ]) $71034 @ 1 + $71030 @ has-rec U0 bt-plain bt-inv ;0
:0 bi-normal  ([ -- ]) 0 $7103c !  $71034 @ 1 + $71030 @ emit-def
   begin-part swap 2 ref,  $71038 @ 1 + $71034 @ compile-range  ret,  $71038 @ val! ;0
:0 build-if   ([ -- ]) $71030 @ 1 + kind@ 11 = U0 bi-normal bi-tail ;0
( a loop with a declaration: its stored text, length then bytes, already
  holds  | part  and for FOR  dec 1 ; a BEGIN loop's  forever  or  may-end
  is appended here, once it is known whether the pass has a WHILE )
:0 ld-app     ([ p c -- p ]) over dup @ + 4 + c!  dup @ 1 + over ! ;0
:0 ld-ever    ([ p -- p ]) 32 ld-app 102 ld-app 111 ld-app 114 ld-app 101 ld-app 118 ld-app 101 ld-app 114 ld-app ;0
:0 ld-may     ([ p -- p ]) 32 ld-app 109 ld-app 97 ld-app 121 ld-app 45 ld-app 101 ld-app 110 ld-app 100 ld-app ;0
:0 ld-decl    ([ p -- xt ]) begin-def swap dup 4 + swap @ decl, ;0
:0 pf-plain   ([ p -- xt ]) drop begin-def $70610 13 decl, ;0
:0 pm-plain   ([ p -- xt ]) drop begin-def $70620 15 decl, ;0
:0 pe-plain   ([ p -- xt ]) drop begin-def $70630 15 decl, ;0
:0 ld-of      ([ -- p ]) $71038 @ val@ ;0
:0 part-for   ([ -- xt ]) ld-of dup U0 pf-plain ld-decl ;0
:0 part-may   ([ -- xt ]) ld-of dup U0 pm-plain ld-may ld-decl ;0
:0 part-ever  ([ -- xt ]) ld-of dup U0 pe-plain ld-ever ld-decl ;0
( the loops. BEGIN pass AGAIN is one word,  pass J-self ; , and each WHILE
  in the pass is an exit from it. FOR pass NEXT is one word,
  " U-noop { pass } $1 - J-self ;  : the count is tested before the pass, so a
  count of 0 runs none, and it sits on the return stack during the pass. )
:0 hw-hit   ([ k d -- k d ]) dup 0 = >r over kind@ 7 = r> and U0 noop  1 $7108c ! ;0
:0 hw-done  ([ k d -- ]) drop drop ;0
:0 hw  ([ k d -- ]) over $71030 @ = 0 = U0 hw-done  hw-hit
   over kind@ opener? +  over kind@ closer? -  swap 1 + swap  J0 hw ;0
:0 bl-body  ([ xt -- ]) dup  $71038 @ 1 + $71030 @ compile-range  1 ref, ret,  $71038 @ val! ;0
:0 bl-ever  ([ -- ]) part-ever bl-body ;0
:0 bl-again ([ -- ]) 3 $7103c !  0 $7108c !  $71038 @ 1 + 0 hw  $7108c @ U0 bl-ever  part-may bl-body ;0
:0 bl-for   ([ -- ]) 4 $7103c !  part-for dup  34 char,  ['] noop 2 ref,  123 char,
   $71038 @ 1 + $71030 @ compile-range  125 char,  1 lit,  45 char,  1 ref, ret,  $71038 @ val! ;0
:0 need6    ([ -- ]) $71030 @ kind@ 6 = U0 cerr ;0
:0 need8    ([ -- ]) $71030 @ kind@ 8 = U0 cerr ;0
:0 bl-begin ([ -- ]) need6 bl-again ;0
:0 build-loop ([ -- ]) $71038 @ kind@ 16 = U0 bl-begin  need8 bl-for ;0
:0 arm      ([ -- a ]) $71048 @ 12 * $73000 + ;0
:0 arm-i    ([ i -- a ]) 12 * $73000 + ;0
:0 m-of     ([ k d -- k d ]) dup 0 = >r over kind@ 13 = r> and U0 noop  over $71054 ! ;0
:0 m-endof  ([ k d -- k d ]) dup 0 = >r over kind@ 14 = r> and U0 noop
   $71050 @ arm !  $71054 @ arm 4 + !  over arm 8 + !  $71048 @ 1 + $71048 !  over 1 + $71050 ! ;0
:0 cs-done  ([ k d -- ]) drop drop ;0
:0 cs  ([ k d -- ]) over $71030 @ = 0 = U0 cs-done  m-of m-endof
   over kind@ opener? +  over kind@ closer? -  swap 1 + swap  J0 cs ;0
:0 case-default  ([ -- xt ]) begin-part  $71050 @ $71030 @ compile-range  95 char,  ret, ;0
:0 case-arm  ([ next i -- xt ]) begin-part >r  34 char,  dup arm-i @ over arm-i 4 + @ compile-range
   61 char,  swap 2 ref,  95 char,  dup arm-i 4 + @ 1 + over arm-i 8 + @ compile-range  drop ret, r> ;0
:0 ca-done  ([ next i -- xt ]) drop ;0
:0 ca  ([ next i -- xt ]) dup U0 ca-done  1 - dup >r case-arm r> J0 ca ;0
:0 build-case  ([ -- ]) 0 $71048 !  $71038 @ 1 + $71050 !  $71038 @ 1 + 0 cs
   $71030 @ 1 + kind@ 11 = 2 * $7103c !
   case-default $71048 @ ca  $71038 @ val! ;0
:0 bd12   ([ kind -- ]) 12 = U0 noop build-case ;0
:0 bd16   ([ kind -- ]) dup 16 = U0 bd12 drop build-loop ;0
:0 bd5    ([ kind -- ]) dup 5 = U0 bd16 drop build-loop ;0
:0 bd     ([ kind -- ]) dup 2 = U0 bd5 drop build-if ;0
:0 build  ([ k m j -- j ]) $71030 ! $71034 ! $71038 !  $71038 @ kind@ bd  $71030 @ ;0

( ---- prepare: every helper inside items a..b, innermost first ---- )
:0 jm  ([ k -- k m j ]) dup $71020 !  dup close $71024 !  dup $71024 @ mid $71028 !
   dup kind@ opener? $7102c !
   $71028 @ $71020 @ $7102c @ select  $71024 @ $71020 @ $7102c @ select ;0
:0 p-next  ([ a b j -- na b ]) 1 + >r nip r> swap ;0
:0 prepare  ([ a b -- ]) over over u< U0 p-exit  over jm
   over 1 + over prepare  >r over 1 + over prepare r>  build  p-next  J0 prepare ;0

( ---- the main word: a last top-level IF is inlined, so RECURSE works there ---- )
:0 ft-done  ([ k -- k ]) ;0
:0 ft-step  ([ k -- next ]) dup $71040 ! close 1 +  $71040 @ 1 +  $71040 @ kind@ opener? select ;0
:0 find-tail  ([ k -- t ]) dup endi u< U0 ft-done
   dup kind@ 2 =  over close 1 + endi =  and 0 = U0 ft-done  ft-step J0 find-tail ;0
:0 tp-plain   ([ t -- ]) dup val@ 2 ref,  dup dup close mid  swap 1 + swap compile-range  ret, ;0
:0 tp-inv     ([ t -- ]) 0 lit, 61 char,  dup val@ 2 ref,
   dup close dup >r over swap mid 1 + r> compile-range  ret, drop ;0
:0 tail-part  ([ t -- ]) dup close val@ U0 tp-plain tp-inv ;0
:0 emit-body  ([ -- ]) 0 find-tail dup >r 0 swap compile-range  r> dup endi = U0 tail-part drop ret, ;0
( the word's own declaration is kept at $73c00, its length at $73bfc, since a
  loop declaration read later reuses the note buffer )
:0 nc-done  ([ s d n -- ]) drop drop drop ;0
:0 nc-loop  ([ s d n -- ]) dup U0 nc-done >r over c@ over c! 1 + swap 1 + swap r> 1 - J0 nc-loop ;0
:0 save-note ([ -- ]) note dup $73bfc ! $73c00 swap nc-loop ;0
:0 emit-word  ([ -- ]) match  0 endi prepare
   begin-def dup $71008 ! $71004 @ 4 + !  $73c00 $73bfc @ decl,  1 $7103c !  emit-body ;0

( ---- return-stack balance ----
  Each branch, CASE arm and loop pass becomes a helper word, and HAL makes
  every word balance its own { }. So a value saved with >r must be used and
  taken back inside the same branch, arm or pass; one saved before an IF,
  CASE or loop can't be seen inside it, only after it. The whole word must
  take back everything it saved, before its end and before EXIT. A
  definition that breaks this is refused with ?rstack and left out of the
  dictionary. A FOR pass starts with one value already on the return stack,
  the count: r@ may read it, but r> may not take it, so the count is
  read-only and the pass can't change how many passes there are.
  Kept in $71060 to $71070: saved here, saved in all, an error seen, nesting
  depth; $71088 holds the base, the count of values the level starts with,
  1 in a FOR pass and 0 elsewhere. The outer levels are kept at $73800, two
  cells each. The entries of >r r> r@ are at $71074 $71078 $7107c.  )
:0 entry    ([ -- en ]) word find ;0
entry >r $71074 !  entry r> $71078 !  entry r@ $7107c !
:0 rbad     ([ -- ]) 1 $71068 ! ;0
:0 rneed    ([ f -- ]) U0 rbad ;0
:0 rd       ([ -- a ]) $71060 ;0
:0 rt       ([ -- a ]) $71064 ;0
:0 r+       ([ n -- ]) dup rd @ + rd !  rt @ + rt ! ;0
:0 rb       ([ -- a ]) $71088 ;0
:0 rslot    ([ -- a ]) $71070 @ 8 * $73800 + ;0
:0 rpush    ([ base -- ]) rd @ rslot !  rb @ rslot 4 + !  $71070 @ 1 + $71070 !  dup rd ! rb ! ;0
:0 rpop     ([ -- ]) $71070 @ U0 noop  $71070 @ 1 - $71070 !  rslot @ rd !  rslot 4 + @ rb ! ;0
:0 seg0     ([ -- ]) rd @ rb @ = rneed ;0
:0 above    ([ -- ]) rb @ rd @ u< rneed ;0
:0 tot0     ([ -- ]) rt @ 0 = rneed ;0
:0 held     ([ -- ]) rd @ 0 = 0 = rneed ;0
:0 rw-fetch ([ en -- ]) $7107c @ = U0 noop held ;0
:0 rw-from  ([ en -- ]) dup $71078 @ = U0 rw-fetch drop above -1 r+ ;0
:0 rw       ([ en -- ]) dup $71074 @ = U0 rw-from drop 1 r+ ;0
:0 rrec     ([ k -- ]) tail? U0 noop tot0 ;0
:0 rk-none  ([ k kind -- ]) drop drop ;0
:0 rk-exit  ([ k kind -- ]) dup 10 = over 11 = or over 17 = or over 18 = or U0 rk-none drop drop tot0 ;0
:0 rk-rec   ([ k kind -- ]) dup 9 = U0 rk-exit drop rrec ;0
:0 rk-mid   ([ k kind -- ]) dup middle? over 7 = or over 13 = or over 14 = or U0 rk-rec drop drop seg0 ;0
:0 rk-cl    ([ k kind -- ]) dup closer? U0 rk-mid drop drop seg0 rpop ;0
:0 rk-op    ([ k kind -- ]) dup opener? U0 rk-cl nip 16 = >r 1 0 r> select rpush ;0
:0 rk       ([ k kind -- ]) dup 0 = U0 rk-op drop val@ rw ;0
:0 rs-done  ([ k -- ]) drop ;0
:0 rs-step  ([ k -- k ]) dup dup kind@ rk 1 + ;0
:0 rs-loop  ([ k -- ]) dup n@ u< U0 rs-done rs-step J0 rs-loop ;0
:0 rstack-ok ([ -- f ]) 0 rd ! 0 rt ! 0 rb ! 0 $71068 ! 0 $71070 !  0 rs-loop  $71068 @ 0 = ;0
:0 rs-err   ([ -- ]) 63 emit 114 emit 115 emit 116 emit 97 emit 99 emit 107 emit 10 emit
   $7100c @ 1 + $7100c !  unlink ;0

( ---- the colon: name, stack comment, body, semicolon ---- )
( HLPR: words are flagged 32. At the end of a named definition they are
  unlinked from the dictionary: their names were for that definition only.
  Newest first, as the crit-bit tree needs: the definition itself, then its
  helpers, then the definition goes back on top )
:0 fh-loop  ([ -- ]) latest @ flags 32 and U0 noop unlink J0 fh-loop ;0
:0 free-hlpr ([ -- ]) latest @ >r unlink fh-loop r> relink ;0
( ---- structure, checked after reading and before anything is emitted:
  each IF BEGIN FOR CASE has its own closer THEN AGAIN NEXT ENDCASE, and no
  closer or middle word, ELSE WHILE OF ENDOF, stands outside one. A fault is
  at $710a4, the depth at $710a8 ---- )
:0 want    ([ kind -- c ]) dup 2 = 4 *  over 5 = 6 * +  over 16 = 8 * +  swap 12 = 15 * + ;0
:0 so-bad  ([ -- ]) 1 $710a4 ! ;0
:0 so-in   ([ -- ]) $710a8 @ 0 = 0 = U0 so-bad ;0
:0 so-op   ([ k -- ]) dup close kind@ swap kind@ want = U0 so-bad  $710a8 @ 1 + $710a8 ! ;0
:0 so-cl   ([ k -- ]) drop so-in  $710a8 @ 1 - $710a8 ! ;0
:0 so-mid  ([ k -- ]) drop so-in ;0
:0 so-skip ([ k -- ]) drop ;0
:0 so-k3   ([ k kind -- ]) dup 3 = over 7 = or over 13 = or swap 14 = or U0 so-skip so-mid ;0
:0 so-k2   ([ k kind -- ]) dup closer? U0 so-k3 drop so-cl ;0
:0 so-k    ([ k kind -- ]) dup opener? U0 so-k2 drop so-op ;0
:0 so-loop ([ k -- ]) dup endi u< U0 so-skip  dup dup kind@ so-k  1 +  J0 so-loop ;0
:0 struct-ok? ([ -- f ]) 0 $710a4 !  0 $710a8 !  match  0 so-loop  $710a4 @ 0 =  $710a8 @ 0 = and ;0

( errors, decided 2026-12-23: HALforth's count at $70010 and the compiler's at
  $7100c count up. A definition whose reading added an error is abandoned:
  its name is unlinked and nothing is emitted. One whose emitting added an
  error loses its name the same way; the log keeps what was emitted, since
  the log is the record and is never rewound. The count before is at $710a0 )
:0 errs     ([ -- n ]) $70010 @ $7100c @ + ;0
:0 errs!    ([ -- ]) errs $710a0 ! ;0
:0 clean?   ([ -- f ]) errs $710a0 @ = ;0
:0 abandon  ([ -- ]) unlink ;0
:0 c-emit   ([ -- ]) emit-word free-hlpr clean? U0 abandon ;0
:0 c-bad    ([ -- ]) cerr abandon ;0
:0 :  ([ -- ]) errs!  0 header  latest @ $71004 !  decl-text decl-hook save-note  0 $71000 !  $74000 $71090 !  parse
   clean? U0 abandon  struct-ok? U0 c-bad  rstack-ok U0 rs-err  c-emit ;0

( ---- HAL: name, stack comment, words, ;HAL ----
  A word built only from inline words -- the primitives, hal0 words, other HAL:
  words -- and numbers. Their raw HAL is joined into this word's own raw HAL,
  so it is inlined wherever it is used, like a hal0 word. It is also compiled
  once as a callable word, which carries its stack comment for the checkers. )
:0 dp       ([ -- a ]) $7000c ;0  ( holds here, the data-space pointer )
:0 c,       ([ c -- ]) dp @ c!  dp @ 1 + dp ! ;0
:0 bytes,   ([ a n -- ]) dup U0 p-exit  over c@ c,  swap 1 + swap 1 -  J0 bytes, ;0
:0 hexch    ([ d -- c ]) dup 10 u< >r dup 48 + swap 87 + r> select ;0
:0 hx       ([ n c -- ]) dup U0 p-exit  over over 1 - 4 * rshift 15 and hexch c,  1 -  J0 hx ;0
:0 num,     ([ n -- ]) 36 c,  8 hx  32 c, ;0
0 header ;HAL    latest @ $71044 !
:0 hl-num   ([ -- ]) number U0 h-bad num, ;0
:0 hl-nf    ([ zero -- ]) drop hl-num ;0
:0 hl-bad   ([ en -- ]) drop error ;0
:0 hl-word  ([ en -- ]) dup flags 2 and U0 hl-bad  dup 12 + @ swap 16 + @ bytes,  32 c, ;0
:0 hl-tok   ([ -- ]) find dup U0 hl-nf hl-word ;0
:0 hl-step  ([ -- ]) paren? U0 hl-tok skip-comment ;0
:0 hl-end?  ([ -- f ]) find $71044 @ = ;0
:0 hl-loop  ([ -- ]) word eof? 0 = U0 eof-err  hl-end? 0 = U0 noop  hl-step  J0 hl-loop ;0
:0 HAL:  ([ -- ]) 2 header  decl-text  begin-def latest @ 4 + !  note decl,
   dp @ latest @ 12 + !  hl-loop  dp @ latest @ 12 + @ - latest @ 16 + !
   dp @ 3 + 3 invert and dp !
   latest @ compile,  ret, ;0

( ---- CONSTANT VARIABLE BUFFER: ----
  Each makes an inline word whose raw HAL is one literal, so using it costs
  nothing: the value or address is compiled straight into the caller. The
  stack comment, -- n, is written for it. VARIABLE and BUFFER: take their
  memory from data space, at here, aligned to whole cells; fresh memory is zero.
  From dp on, ForthRight's own colon is used. )
: note-n  ([ -- ]) 32 $70200 c!  45 $70201 c!  45 $70202 c!  32 $70203 c!  110 $70204 c!  5 $70020 ! ;
: const,  ([ n -- ]) 66 header  note-n  begin-def latest @ 4 + !  note decl,
   dp @ latest @ 12 + !  num,  dp @ latest @ 12 + @ - latest @ 16 + !
   dp @ 3 + 3 invert and dp !  latest @ compile,  ret, ;
: allot     ([ n -- a:cell ]) 3 + 3 invert and  dp @ 3 + 3 invert and  dup >r + dp !  r> ;
: CONSTANT  ([ n -- ]) const, ;
: var,      ([ n -- a ]) allot dup const, ;

( ---- memory invariants ----
  A memory invariant is a rule on every cell of a region: what values the
  cells may hold. Law 4 checks every store into the region against it and
  assumes it at every fetch. The base is holds: it records the rule as text,
  as a program-wide declaration reading  @$first..$last:rule . The compiler
  never reads the rule; the checker does, so new kinds of rule need no
  compiler change. holds-range and holds-cell write the rule from numbers.
  Memory under a rule must also have a starting value, given with starts: it
  fills every cell and records  @$first..$last:=$value . The checker rejects
  a rule with no starting value, or a start that breaks the rule.
  VARIABLE takes its starting value from the stack, BUFFER: a fill value and
  a size, and both take an optional declaration of rules right after the
  name, such as  1..10  or  cell , in the declaration brackets.  )
: n-c      ([ c -- ]) $70020 @ $70200 + c!  $70020 @ 1 + $70020 ! ;
: n-hx     ([ n k -- ]) FOR dup r@ 1 - 4 * rshift 15 and hexch n-c NEXT drop ;
: n-hex    ([ n -- ]) 36 n-c 8 n-hx ;
: n-str    ([ a n -- ]) FOR dup c@ n-c 1 + NEXT drop ;
: inv-start  ([ a n -- ]) 0 $70020 !  32 n-c 64 n-c  over + 1 - swap n-hex 46 n-c 46 n-c n-hex 58 n-c ;
( with no definition open, decl, records a program-wide declaration )
: inv-end  ([ -- ]) note decl, ;
: holds    ([ a n s len -- ]) >r >r inv-start r> r> n-str inv-end ;
: holds-range  ([ a n lo hi -- ]) >r >r inv-start r> n-hex 46 n-c 46 n-c r> n-hex inv-end ;
: holds-cell   ([ a n -- ]) inv-start 99 n-c 101 n-c 108 n-c 108 n-c inv-end ;
: fill-cells  ([ a n v -- ]) >r 3 + 2 rshift r> swap
   FOR over over swap ! swap 4 + swap NEXT drop drop ;
: starts   ([ a n v -- ]) >r over over r@ fill-cells  inv-start 61 n-c r> n-hex inv-end ;
: unread   ([ -- ]) 1 $70040 ! ;
: close?   ([ -- f ]) tok 2 = swap dup c@ 93 = swap 1 + c@ 41 = and and ;
: decl?    ([ -- f ]) tok 2 = swap dup c@ 40 = swap 1 + c@ 91 = and and ;
( index name among the rules [Memory safety M4]: the cells hold indexes
  into the region of the constant named, written @$first..$last:index $a )
: idx?     ([ -- f ]) tok 5 = IF dup c@ 105 = over 1 + c@ 110 = and over 2 + c@ 100 = and
   over 3 + c@ 101 = and swap 4 + c@ 120 = and ELSE drop 0 THEN ;
: idx-addr ([ en -- a ]) dup flags 64 and IF 4 + @ execute ELSE drop 0 error THEN ;
: idx-rule ([ a n -- ]) word find dup IF idx-addr ELSE error THEN
   >r inv-start 105 n-c 110 n-c 100 n-c 101 n-c 120 n-c 32 n-c r> n-hex inv-end ;
( in name/S among the rules [Memory safety M5]: the cells hold addresses of
  S-byte items inside the region of the constant named, @$first..$last:in $a/S )
: in?      ([ -- f ]) tok 2 = IF dup c@ 105 = swap 1 + c@ 110 = and ELSE drop 0 THEN ;
: sl1      ([ k j -- k2 ]) dup $70100 + c@ 47 = IF nip ELSE drop THEN ;
: slash    ([ n -- n k ]) dup dup FOR r@ 1 - sl1 NEXT ;
: ir-tail  ([ n k -- ]) over over - FOR over r@ - $70100 + c@ n-c NEXT drop drop ;
: in-rule  ([ a n -- ]) word $70008 @ slash dup $70008 !  find dup IF idx-addr ELSE error THEN
   >r >r >r inv-start 105 n-c 110 n-c 32 n-c r> r> r> n-hex ir-tail inv-end ;
: rl-one   ([ a n -- ]) idx? IF idx-rule ELSE in? IF in-rule ELSE tok holds THEN THEN ;
: rule-list  ([ a n -- | may-end ]) BEGIN word eof? 0 = WHILE close? 0 = WHILE over over rl-one AGAIN
   drop drop  eof? IF eof-err THEN ;
: rules    ([ a n -- | may-end ]) word eof? IF drop drop ELSE decl? IF rule-list ELSE drop drop unread THEN THEN ;
( ---- regions, Memory safety M1 [memory-safety-design.md §2] ----
  @$first..$last:kind declares a region. Its owner is the module the log has
  it in; it belongs to the definition just before it, and is exported when
  that word is. Kinds: var buffer arena ring, from their defining words, and
  memory, for memory placed by hand: a n memory )
: k-var    ([ -- ]) 118 n-c 97 n-c 114 n-c ;
: k-buffer ([ -- ]) 98 n-c 117 n-c 102 n-c 102 n-c 101 n-c 114 n-c ;
: k-arena  ([ -- ]) 97 n-c 114 n-c 101 n-c 110 n-c 97 n-c ;
: k-ring   ([ -- ]) 114 n-c 105 n-c 110 n-c 103 n-c ;
: k-memory ([ -- ]) 109 n-c 101 n-c 109 n-c 111 n-c 114 n-c 121 n-c ;
: region-var    ([ a n -- ]) inv-start k-var inv-end ;
: region-buffer ([ a n -- ]) inv-start k-buffer inv-end ;
: region-arena  ([ a n -- ]) inv-start k-arena inv-end ;
: region-ring   ([ a n -- ]) inv-start k-ring inv-end ;
: memory   ([ a n -- ]) inv-start k-memory inv-end ;


: BUFFER:   ([ v n -- | may-end ]) swap >r dup var, swap  over over region-buffer  over over r> starts  rules ;
: VARIABLE  ([ v -- | may-end ]) >r 4 var, 4  over over region-var  over over r> starts  rules ;

( ---- declarations and compile-time code ----
  At top level, a declaration in the declaration brackets is program-wide:
  the text goes to the log with no definition open. Inside a definition,
  [ ... ] runs its words now, while compiling, as in standard Forth, and
  LITERAL compiles the number on the stack into the definition.  )
: ([       ([ -- ]) unread decl-text note decl, ;
: ]?       ([ -- f ]) tok 1 = swap c@ 93 = and ;
: [        ([ -- | may-end ]) BEGIN word eof? 0 = WHILE ]? 0 = WHILE interpret AGAIN ; immediate
: LITERAL  ([ n -- ]) 1 add ; immediate

( ---- RANGE name, then a declaration of rules ----
  A named range for declarations, such as  u32  or  i8 . It is recorded as
  the program-wide declaration  range name rules , which the checker reads
  and resolves; the compiler only copies the text. Scratch text at $70500,
  its length at $70480.  )
: s-c      ([ c -- ]) $70480 @ $70500 + c!  $70480 @ 1 + $70480 ! ;
: s-str    ([ a n -- ]) FOR dup c@ s-c 1 + NEXT drop ;
: RANGE    ([ -- ]) 0 $70480 !  114 s-c 97 s-c 110 s-c 103 s-c 101 s-c 32 s-c
   word tok s-str  32 s-c  decl-text note s-str  $70500 $70480 @ decl, ;

( ---- POSTPONE, for new structure words written as expansions ----
  Inside a definition, POSTPONE x compiles code that, when this definition
  runs, adds x to the definition being compiled then: an ordinary word is
  called there, a structure word such as BEGIN or IF takes its place in the
  structure, and an immediate word is called there rather than now.
  POSTPONE: ... ;POSTPONE does the same for every token up to ;POSTPONE, and
  a number there is compiled as a literal. An immediate word made this way
  is a new structure word: ?FOR, made of POSTPONE: dup FOR ;POSTPONE and
  marked immediate, opens a counted loop that keeps its count. The words it adds are
  compiled and checked like any others.  )
entry add CONSTANT en-add
: add-call ([ v k -- ]) swap 1 add  1 add  en-add 0 add ;
: pp-ctl   ([ en -- ]) 12 + @ dup 11 = IF drop error ELSE 0 swap add-call THEN ;
: pp-word  ([ en -- ]) dup flags 8 and IF pp-ctl ELSE dup flags 1 and IF 0 add ELSE 0 add-call THEN THEN ;
: pp-num   ([ -- ]) number IF 1 add-call ELSE drop error THEN ;
: pp-tok   ([ -- ]) find dup IF pp-word ELSE drop pp-num THEN ;
: POSTPONE ([ -- ]) word find dup IF pp-word ELSE drop error THEN ; immediate
0 header ;POSTPONE   latest @ $71084 !
: pp-more? ([ -- f ]) eof? 0 =  find $71084 @ = 0 =  and ;
: pp-step  ([ -- ]) paren? IF skip-comment ELSE pp-tok THEN ;
: POSTPONE: ([ -- | may-end ]) BEGIN word pp-more? WHILE pp-step AGAIN  eof? IF eof-err THEN ; immediate

HAL: 1+ ([ n -- n ]) 1 + ;HAL
HAL: 1- ([ n -- n ]) 1 - ;HAL

( ---- wrapping on purpose, decided 2026-12-23: study §24, stage D ----
  + - * mean the exact result: Value ranges must prove it fits, in the
  operands' reading, signed if either is an s32. +% -% *% wrap: each keeps
  the whole result, then drops its high part, so the wrap is plain in the
  HAL: um+ or um*, then nip. a - b is invert[ invert[a] + b ]. )
HAL: +%  ([ a b -- c ]) um+ nip ;HAL
HAL: *%  ([ a b -- c ]) um* nip ;HAL
HAL: -%  ([ a b -- c ]) swap invert um+ nip invert ;HAL

( ---- loop declarations: the witness of a FOR or BEGIN loop ----
  Written right after FOR or BEGIN, in the usual form, describing one pass as
  if it were a word: the data stack at the top of the pass, and what the loop
  leaves. In a FOR pass the count is on the return stack, so it isn't written.
      0 swap FOR, then the declaration  s:0..100 -- s , then r@ + NEXT
  The loop helper's declaration is made from it dp. For FOR the count is
  added on both sides, on top, with  dec 1 ; every loop gets  part , and a
  BEGIN loop  forever  or  may-end  later. The rules are copied, never read.
  The text is built at $70700, its length at $71098, and kept at $71090. )
0 VARIABLE ld-for   0 VARIABLE ld-dash   0 VARIABLE ld-bar   0 VARIABLE tk0   0 VARIABLE tkon
: o-c      ([ c -- ]) $71098 @ $70700 + c!  $71098 @ 1 + $71098 ! ;
: o-str    ([ a n -- ]) FOR dup c@ o-c 1 + NEXT drop ;
: o-sp     ([ -- ]) 32 o-c ;
: o-count  ([ -- ]) ld-for @ ld-dash @ and IF o-sp 99 o-c 111 o-c 117 o-c 110 o-c 116 o-c THEN ;
: o-tags   ([ -- ]) o-sp 124 o-c o-sp 112 o-c 97 o-c 114 o-c 116 o-c
   ld-for @ IF o-sp 100 o-c 101 o-c 99 o-c o-sp 49 o-c THEN  1 ld-bar ! ;
: dd?      ([ a n -- f ]) 2 = IF dup c@ 45 = swap 1 + c@ 45 = and ELSE drop 0 THEN ;
: bar?     ([ a n -- f ]) 1 = IF c@ 124 = ELSE drop 0 THEN ;
: o-dash   ([ -- ]) 1 ld-dash ! o-count o-sp 45 o-c 45 o-c ;
: ld-tok   ([ a n -- ]) over over dd? ld-dash @ 0 = and IF drop drop o-dash ELSE
   over over bar? ld-bar @ 0 = and IF drop drop o-count o-tags ELSE o-sp o-str THEN THEN ;
: ld-end   ([ p -- ]) tkon @ IF tk0 @ swap over - ld-tok 0 tkon ! ELSE drop THEN ;
: ld-byte  ([ p -- ]) dup c@ 33 u< IF ld-end ELSE tkon @ IF drop ELSE tk0 ! 1 tkon ! THEN THEN ;
: ld-scan  ([ a n -- ]) 0 tkon ! FOR dup ld-byte 1 + NEXT ld-end ;
: ld-copy  ([ s d n -- ]) FOR over c@ over c! 1 + swap 1 + swap NEXT drop drop ;
( kept: length, the bytes, and room for the 8 bytes of  forever  or  may-end )
: ld-keep  ([ -- p ]) $71090 @  $71098 @ over !  $70700 over 4 + $71098 @ ld-copy
   dup 4 + $71098 @ + 8 + 3 + -4 and $71090 ! ;
: loop-decl ([ kind -- p ]) 16 = ld-for !  0 ld-dash ! 0 ld-bar ! 0 $71098 !
   note ld-scan  ld-bar @ 0 = IF o-count o-tags THEN  ld-keep ;
' loop-decl $71094 !

( ---- HLPR: name, a declaration, words, ;HLPR ----
  A helper word written by hand: a part of the next named definition, which
  may call it or jump to it, as may later helpers of the same group. Its name
  is freed when that definition ends. Its declaration gets the tag  part ,
  and carries the helper's witnesses. JUMP and 0JUMP make its loops and its
  exits: its own name means itself. The next definition must be its parent,
  so no CONSTANT, VARIABLE or HAL: word may come between.  )
: hl-note  ([ p -- ]) dup @ $73bfc !  4 + $73c00 $73bfc @ ld-copy ;
: hl-emit  ([ -- ]) rstack-ok IF emit-word clean? 0 = IF abandon THEN ELSE rs-err THEN ;
: HLPR:    ([ -- ]) errs!  32 header latest @ $71004 !  decl-text  $74000 $71090 !  0 loop-decl hl-note
   0 $71000 !  $74000 $71090 !  parse  clean? IF struct-ok? IF hl-emit ELSE c-bad THEN ELSE abandon THEN ;
: JUMP     ([ -- ]) word find dup IF 17 add ELSE drop error THEN ; immediate
: 0JUMP    ([ -- ]) word find dup IF 18 add ELSE drop error THEN ; immediate


( ---- modules, decided 2026-12-22 and 2026-12-23 ----
  MODULE name ... END-MODULE. A module is an arena of definitions: its code,
  its data, its stretch of the list, and its own crit-bit tree. Its name is a
  word in the module it was started in, giving its descriptor:
    +0 the module it was started in, 0 for the system   +4 its tree's root,
    kept here while another module is current   +8 +12 +16 where code, data
    and the list were before its name was made   +20 1 once ended
    +24 its imports, a list of three-cell records: next, descriptor, 1 if
    passed on to its own importers by REEXPORT, in slot order
    +28 +32 +36 where the list, code and data ended   +40 its name's entry
    +44 the module made before it: every module is on this list, newest
    first, from $7008c, for tools that need them all
  The current module's root is the live one at $70058; the descriptor of the
  current module is at $70078. Finding a word: the current tree, then the
  current module's imports, then the module it was started in, with its
  imports, and so on out to the system. Module 0, the HAL spellings, comes
  with step 4 of the modules order.
  END-MODULE rebuilds the tree from the exported entries only, oldest first:
  everything else is released. export marks the newest definition, flag 16.
  REEXPORT name imports a module and passes its exports on.
  UNLOAD name takes back the newest module: its name, code and data, only if
  nothing was made after it. The log keeps it all: it is the record. )
hal0: rewind   ([ a -- ]) Tu ;hal0
( what the log records about modules, as program-wide declarations written
  with Tw, decided 2026-12-23: module at MODULE, end-module at END-MODULE,
  export right after the definition it marks, unload at UNLOAD. The log's
  definition numbers stay global; a module is the stretch between its marks.
  Texts at $70640 $70650 $70660 $70670 )
32 $70640 c!  109 $70641 c!  111 $70642 c!  100 $70643 c!  117 $70644 c!  108 $70645 c!  101 $70646 c!  32 $70647 c!
32 $70650 c!  101 $70651 c!  110 $70652 c!  100 $70653 c!  45 $70654 c!  109 $70655 c!  111 $70656 c!  100 $70657 c!  117 $70658 c!  108 $70659 c!  101 $7065a c!  32 $7065b c!
32 $70660 c!  101 $70661 c!  120 $70662 c!  112 $70663 c!  111 $70664 c!  114 $70665 c!  116 $70666 c!  32 $70667 c!
32 $70670 c!  117 $70671 c!  110 $70672 c!  108 $70673 c!  111 $70674 c!  97 $70675 c!  100 $70676 c!  32 $70677 c!
:0 md-rot  ([ a b c -- b c a ]) >r swap r> swap ;0
:0 md-cur  ([ -- a ]) $70078 ;0
:0 md-chere ([ -- a ]) sysvars 4 + @ ;0
( stop a search: the entry found, or 0 at the end )
:0 md-ret  ([ x en -- en ]) swap drop ;0
( through a list of import records until one has the key )
( an imported module: its tree, then what it passes on, by REEXPORT. The
  search of passed-on imports goes through a cell, $7007c, set once it exists;
  a record that isn't passed on is searched as an empty module, at $70080 )
:0 md-dp   ([ d en -- en ]) drop 24 + @ $7007c @ execute ;0
:0 md-dl   ([ d -- en ]) dup 4 + @ cb-look dup U0 md-dp swap drop ;0
:0 md-il   ([ rec en -- en ]) over 0 = over 0 = 0 = or 0 = U0 md-ret
   drop dup @ swap 4 + @ md-dl J0 md-il ;0
:0 md-imps ([ rec -- en ]) 0 md-il ;0
:0 md-pl   ([ rec en -- en ]) over 0 = over 0 = 0 = or 0 = U0 md-ret
   drop dup @ swap dup 4 + @ $70080 @ md-rot 8 + @ select md-dl J0 md-pl ;0
:0 md-pass ([ rec -- en ]) 0 md-pl ;0
( a suspended or ended module: its tree, then its imports )
:0 md-mi   ([ m en -- en ]) drop 24 + @ md-imps ;0
:0 md-mod  ([ m -- en ]) dup 4 + @ cb-look dup U0 md-mi swap drop ;0
( outwards through the modules each was started in )
:0 md-up   ([ m en -- en ]) over 0 = over 0 = 0 = or 0 = U0 md-ret
   drop dup @ swap md-mod J0 md-up ;0
:0 md-f2   ([ en -- en ]) drop md-cur @ 24 + @ md-imps md-cur @ @ swap md-up ;0
:0 md-find ([ -- en ]) cb-tok $70058 @ cb-look dup U0 md-f2 ;0
( a new descriptor's cells )
:0 md-new  ([ -- d ]) 52 allot dup 52 0 fill-cells ;0
( a module's number: its module mark's place among the log's module marks,
  from 1; $70090 counts them. 0 is the system, outside every module )
:0 md-num  ([ d -- d ]) $70090 @ 1 + dup $70090 ! over 48 + ! ;0
:0 export1 ([ -- ]) latest @ 8 + dup @ 16 or swap !  latest @ 4 + @ U0 noop  $70660 8 decl, ;0
( export needs a definition made since MODULE or END-MODULE: $70094 holds the
  newest entry as either left it, the module's name or its last word )
:0 export  ([ -- ]) latest @ $70094 @ = 0 = U0 error export1 ;0
( the module's entries, oldest first, the exported ones into the tree: from
  the newest entry down to, not including, the list's mark )
:0 md-x0   ([ en mark -- ]) drop drop ;0
:0 md-xi   ([ en -- ]) dup 8 + @ 16 and U0 cb-z cb-ins ;0
:0 md-ex   ([ en mark -- ]) over over = 0 = U0 md-x0 over >r >r @ r> md-ex r> md-xi ;0
:0 MODULE  ([ -- ]) md-chere latest @ dp @ md-new md-num
   dup 12 + md-rot swap !  dup 16 + md-rot swap !  dup 8 + md-rot swap !
   dup const,  latest @ over 40 + !  $7008c @ over 44 + !  dup $7008c !
   md-cur @ over !  $70058 @ md-cur @ 4 + !  0 $70058 !  md-cur !  $70640 8 decl,  latest @ $70094 ! ;0
( END-MODULE needs an open module: the system's descriptor has no parent )
:0 md-end ([ -- ]) 0 $70058 !  latest @ md-cur @ 16 + @ md-ex
   md-cur @ >r  $70058 @ r@ 4 + !  1 r@ 20 + !
   latest @ r@ 28 + !  md-chere r@ 32 + !  dp @ r@ 36 + !
   r> @ dup md-cur !  4 + @ $70058 !  $70650 12 decl,  latest @ $70094 ! ;0
:0 END-MODULE ([ -- ]) md-cur @ @ U0 error md-end ;0
( IMPORT name: its descriptor, as the next slot of the current module.
  REEXPORT name: the same, and its exports are passed on to whoever imports
  this module, as if they were this module's own )
:0 md-last ([ a -- a ]) dup @ U0 noop @ J0 md-last ;0
( a module by its name: the descriptor whose name entry it is, found on the
  module list; not by running the name, so IMPORT dup is an error, not a dup.
  0 after an error. IMPORT and REEXPORT need an ended module, which also keeps
  a module from importing itself or one it is inside )
0 VARIABLE md-en   0 VARIABLE md-hit
: md-by    ([ en -- d ]) md-en ! 0 md-hit !  $7008c @
   BEGIN dup WHILE dup 40 + @ md-en @ = IF dup md-hit ! THEN 44 + @ AGAIN drop md-hit @ ;
: md-name  ([ -- d ]) word find dup IF md-by ELSE drop 0 THEN dup 0 = IF error THEN ;
: md-ended ([ -- d ]) md-name dup IF dup 20 + @ 0 = IF drop error 0 THEN THEN ;
: md-slot  ([ f d -- ]) 12 allot dup >r 4 + !  r@ 8 + !  0 r@ !  md-cur @ 24 + md-last r> swap ! ;
( the log's mark: import or reexport, and the module's number )
: k-import ([ -- ]) 105 n-c 109 n-c 112 n-c 111 n-c 114 n-c 116 n-c ;
: k-reexp  ([ -- ]) 114 n-c 101 n-c 101 n-c 120 n-c 112 n-c 111 n-c 114 n-c 116 n-c ;
: imp-mark ([ f d -- f d ]) 0 $70020 !  32 n-c  over IF k-reexp ELSE k-import THEN  32 n-c
   dup 48 + @ n-hex  inv-end ;
: md-imp   ([ f -- ]) md-ended dup IF imp-mark md-slot ELSE drop drop THEN ;
:0 IMPORT  ([ -- ]) 0 md-imp ;0
:0 REEXPORT ([ -- ]) 1 md-imp ;0
( UNLOAD name: only the newest thing, and only an ended module started here )
:0 md-ok   ([ d -- f ]) dup 20 + @  over @ md-cur @ = and  over 28 + @ latest @ = and
   over 32 + @ md-chere = and  swap 36 + @ dp @ = and ;0
:0 md-un   ([ d -- ]) dup md-ok U0 h-bad
   dup 44 + @ $7008c !  dup 40 + @ latest !  cb-unlink  dup 8 + @ rewind  12 + @ dp !  $70670 8 decl,  latest @ $70094 ! ;0
: UNLOAD   ([ -- ]) md-name dup IF md-un ELSE drop THEN ;
( the system is the first module; from here on, finding a word searches the modules )
0 $70090 !  md-new md-cur !  md-new $70080 !  ' md-pass $7007c !
' md-find $70048 !
( a name may be defined again unless the current module already has it: so a
  module may shadow a name it imports, or one from a module it is inside )
' cb-find $70088 !

( ---- rows: vocabularies, decided 2026-12-23 ----
  A vocabulary is a module of named rows: ROW: name makes an entry with no
  code, exported, and the cells laid down after it with , are its row. A
  reader looks a token up in the vocabulary's tree, the module's +4, and
  reads the row with >row: it starts at the first cell after the entry's
  name. The interpreter refuses to run a row's entry, and none of it goes in
  the log: a vocabulary is data, read by the one action of its reader. )
: ,      ([ v -- ]) 4 allot ! ;
: ROW:   ([ -- ]) 0 header export ;
: >row   ([ en -- a:cell ]) -4 and dup 20 + @ + 27 + -4 and ;

( ---- module 0: HAL, the primitives by their own spellings, decided 2026-12-23 ----
  Visible only where imported, like any module: IMPORT HAL. Each is inline
  only, with no definition of its own, so it costs nothing until used, and
  using it compiles the operation itself. Its opcode, the number shown after
  each, becomes its definition number in module 0 when the log switches to
  per-module numbers. These are the root words that see and the checker trace
  everything down to. Some mean something else in ForthRight: HAL's < is
  unsigned, where ForthRight's < is signed and u< is unsigned. A module that
  imports HAL sees HAL's meanings first, since imports are searched before the
  module it was started in. )
( the operation table, module 0's rows, decided 2026-12-21 as P3 and built
  2026-12-23: one row per opcode, 32 bytes. Each entry of HAL below is
  followed by its row: opcode, data cells taken and given, return cells taken
  and given, then its effects, one bit each:
     1 reads memory   2 writes memory   4 reads A   8 writes A   16 input
     32 output   64 the translator   128 transfers control, X   256 switches
     stacks, Sx   512 reads the return stack in place, Sr and Sp
  Cells:  +0 the entry that names it  +4 +8 data taken, given  +12 +16 return
  taken, given  +20 effects  +24 the range function  +28 the precondition.
  The range function, stage F, decided 2026-12-24: 0 none, the operation is
  one of the run's special cases; 1 + 2 - 3 * 4 and 5 or 6 xor 7 invert 8 =
  9 u< 10 < 11 lshift 12 rshift 13 arshift 14 rotl 15 rotr 16 um* 17 um+
  18 um/mod 19 select, each done by its ivals word; 20 a shuffle, whose
  outputs are copies of its inputs: output j, counted from the deepest, is
  input k, counted from the top, with k in bits 8+4j to 11+4j. A number, not
  the ivals word's address: the run calls each ivals word directly, since
  X can't be checked until Law 6. The precondition, on the top input:
  0 none 1 at most 31 2 at least 1 3 0 or 1 4 a multiple of 4 5 even.
  test_ops.py checks every row against the HAL model, and the range
  function and precondition against range_check. A primitive's row is found from its opcode, as the log gives it,
  or from its name, by the entry the row records )
0 2048 BUFFER: op-rows
0 VARIABLE rw-a
: op-row   ([ op:0..63 -- a ]) 32 * op-rows + ;
: row      ([ op:0..63 di do ri ro fx rf pre -- ]) >r >r >r >r >r >r >r op-row rw-a !  latest @ rw-a @ !
   r> rw-a @ 4 + !  r> rw-a @ 8 + !  r> rw-a @ 12 + !  r> rw-a @ 16 + !  r> rw-a @ 20 + !
   r> rw-a @ 24 + !  r> rw-a @ 28 + ! ;
MODULE HAL
hal0-inline: "   ([ a -- a a ]) " ;hal0 export  0 1 2 0 0 0 $14 0 row
hal0-inline: _   ([ a -- ]) _ ;hal0 export  1 1 0 0 0 0 $14 0 row
hal0-inline: %   ([ a b -- b a ]) % ;hal0 export  2 2 2 0 0 0 $1014 0 row
hal0-inline: O   ([ a b -- a b a ]) O ;hal0 export  3 2 3 0 0 0 $10114 0 row
hal0-inline: Sn  ([ a b -- b ]) Sn ;hal0 export  4 2 1 0 0 0 $14 0 row
hal0-inline: {   ([ x -- ]) { ;hal0 export  5 1 0 0 1 0 0 0 row
hal0-inline: }   ([ -- x ]) } ;hal0 export  6 0 1 1 0 0 0 0 row
hal0-inline: Sr  ([ -- x ]) Sr ;hal0 export  7 0 1 0 0 512 0 0 row
hal0-inline: +   ([ a b -- c ]) + ;hal0 export  8 2 1 0 0 0 1 0 row
hal0-inline: -   ([ a b -- c ]) - ;hal0 export  9 2 1 0 0 0 2 0 row
hal0-inline: N*  ([ a b -- c ]) N* ;hal0 export  10 2 1 0 0 0 3 0 row
hal0-inline: N/  ([ a b -- r q ]) N/ ;hal0 export  13 2 2 0 0 0 18 2 row
hal0-inline: L&  ([ a b -- c ]) L& ;hal0 export  14 2 1 0 0 0 4 0 row
hal0-inline: L|  ([ a b -- c ]) L| ;hal0 export  15 2 1 0 0 0 5 0 row
hal0-inline: L^  ([ a b -- c ]) L^ ;hal0 export  16 2 1 0 0 0 6 0 row
hal0-inline: L~  ([ a -- b ]) L~ ;hal0 export  17 1 1 0 0 0 7 0 row
hal0-inline: L<  ([ a b -- c ]) L< ;hal0 export  18 2 1 0 0 0 11 1 row
hal0-inline: L>  ([ a b -- c ]) L> ;hal0 export  19 2 1 0 0 0 12 1 row
hal0-inline: Ls  ([ a b -- c ]) Ls ;hal0 export  20 2 1 0 0 0 13 1 row
hal0-inline: =   ([ a b -- c ]) = ;hal0 export  21 2 1 0 0 0 8 0 row
hal0-inline: <   ([ a b -- c ]) < ;hal0 export  22 2 1 0 0 0 9 0 row
hal0-inline: Cs  ([ a b -- c ]) Cs ;hal0 export  23 2 1 0 0 0 10 0 row
hal0-inline: C?  ([ a b f -- x ]) C? ;hal0 export  24 3 1 0 0 0 19 3 row
hal0-inline: @   ([ a -- x ]) @ ;hal0 export  25 1 1 0 0 1 0 4 row
hal0-inline: !   ([ x a -- ]) ! ;hal0 export  26 2 0 0 0 2 0 4 row
hal0-inline: Mb  ([ a -- c ]) Mb ;hal0 export  27 1 1 0 0 1 0 0 row
hal0-inline: MB  ([ c a -- ]) MB ;hal0 export  28 2 0 0 0 2 0 0 row
hal0-inline: A>  ([ a -- ]) A> ;hal0 export  29 1 0 0 0 8 0 0 row
hal0-inline: A<  ([ -- a ]) A< ;hal0 export  30 0 1 0 0 4 0 0 row
hal0-inline: A@  ([ -- x ]) A@ ;hal0 export  31 0 1 0 0 13 0 0 row
hal0-inline: A!  ([ x -- ]) A! ;hal0 export  32 1 0 0 0 14 0 0 row
hal0-inline: Ik  ([ -- c ]) Ik ;hal0 export  33 0 1 0 0 16 0 0 row
hal0-inline: Ie  ([ c -- ]) Ie ;hal0 export  34 1 0 0 0 32 0 0 row
hal0-inline: X   ([ xt -- ]) X ;hal0 export  35 1 0 0 0 128 0 0 row
hal0-inline: T,  ([ x -- ]) T, ;hal0 export  36 1 0 0 0 66 0 0 row
hal0-inline: T$  ([ -- a ]) T$ ;hal0 export  37 0 1 0 0 64 0 0 row
hal0-inline: Td  ([ -- xt ]) Td ;hal0 export  38 0 1 0 0 64 0 0 row
hal0-inline: Tl  ([ n -- ]) Tl ;hal0 export  39 1 0 0 0 64 0 0 row
hal0-inline: Tr  ([ xt k -- ]) Tr ;hal0 export  40 2 0 0 0 64 0 0 row
hal0-inline: Th  ([ c -- ]) Th ;hal0 export  41 1 0 0 0 64 0 0 row
hal0-inline: Tw  ([ a n -- ]) Tw ;hal0 export  42 2 0 0 0 64 0 0 row
hal0-inline: Ll  ([ a b -- c ]) Ll ;hal0 export  45 2 1 0 0 0 14 0 row
hal0-inline: Lr  ([ a b -- c ]) Lr ;hal0 export  46 2 1 0 0 0 15 0 row
hal0-inline: Mw  ([ a -- w ]) Mw ;hal0 export  48 1 1 0 0 1 0 5 row
hal0-inline: MW  ([ w a -- ]) MW ;hal0 export  49 2 0 0 0 2 0 5 row
hal0-inline: Ab  ([ -- c ]) Ab ;hal0 export  50 0 1 0 0 13 0 0 row
hal0-inline: AB  ([ c -- ]) AB ;hal0 export  51 1 0 0 0 14 0 0 row
hal0-inline: Ac  ([ -- x ]) Ac ;hal0 export  52 0 1 0 0 5 0 0 row
hal0-inline: AC  ([ x -- ]) AC ;hal0 export  53 1 0 0 0 6 0 0 row
hal0-inline: A+  ([ n -- ]) A+ ;hal0 export  54 1 0 0 0 12 0 0 row
hal0-inline: Sx  ([ -- ]) Sx ;hal0 export  55 0 0 0 0 259 0 0 row
hal0-inline: Sp  ([ k -- x ]) Sp ;hal0 export  56 1 1 0 0 512 0 0 row
hal0-inline: Nm  ([ a b -- hi lo ]) Nm ;hal0 export  57 2 2 0 0 0 16 0 row
hal0-inline: Nc  ([ a b -- carry sum ]) Nc ;hal0 export  58 2 2 0 0 0 17 0 row
hal0-inline: Tu  ([ a -- ]) Tu ;hal0 export  59 1 0 0 0 64 0 0 row
END-MODULE


( ---- the reader kit, stage C of the one-run checker, 2026-12-23 ----
  The pieces every reader shares, each taking what it reads explicitly: a
  context block, a span of text, a tree to search. The interpreter, the
  declaration reader and the formula reader become loops over these.
  A context block, 4 cells:  +0 where reading is  +4 the end of the span
  +8 the current token  +12 its length. Blanks are space, tab, newline and
  return, as everywhere. Numbers: a sign, then $ for hex or # for decimal,
  else decimal; hex digits are 0-9 a-f. rd-number gives the value, the sign
  0 none 1 + 2 -, and a status 0 good, 1 not a number, 2 more than 32 bits,
  the same as the declaration table's. rd-find looks the token up in the tree
  with the given root, through the crit-bit key cells $7006c and $70070,
  which are scratch: one reader at a time for now. )
MODULE reader
: rd-blank? ([ c -- f ]) dup 32 = over 9 = or over 10 = or swap 13 = or ; export
: rd-span   ([ a n ctx:cell -- ]) >r over + r@ 4 + ! r> ! ; export
: rd-left   ([ ctx:cell -- n ]) dup 4 + @ swap @ - ;
: rd-skip   ([ ctx:cell -- ]) dup rd-left FOR ([ ctx:cell -- ctx ]) dup @ c@ rd-blank? WHILE dup @ 1 + over ! NEXT drop ;
: rd-word   ([ ctx:cell -- ]) dup rd-left FOR ([ ctx:cell -- ctx ]) dup @ c@ rd-blank? 0 = WHILE dup @ 1 + over ! NEXT drop ;
( the next token: 1 with its place and length in the block, 0 at the end )
: rd-token  ([ ctx:cell -- f ]) dup rd-skip  dup @ over 8 + !  dup rd-word  dup @ over 8 + @ - over 12 + !
   12 + @ 0 = 0 = ; export
: rd-tok    ([ ctx:cell -- a n ]) dup 8 + @ swap 12 + @ ; export
: rd-digit  ([ c -- d ]) dup 48 - dup 10 u< IF swap drop ELSE drop 97 - dup 6 u< IF 10 + ELSE drop 99 THEN THEN ;
0 VARIABLE rn-v   0 VARIABLE rn-base   0 VARIABLE rn-bad   0 VARIABLE rn-over   0 VARIABLE rn-sign
: rn-acc    ([ d -- ]) dup rn-base @ u< IF rn-v @ rn-base @ um* swap IF 1 rn-over ! THEN
   um+ swap IF 1 rn-over ! THEN rn-v ! ELSE drop 1 rn-bad ! THEN ;
: rn-skip   ([ a n -- a n ]) 1 - swap 1 + swap ;
: rn-sign?  ([ a n -- a n ]) dup IF over c@ 43 = IF rn-skip 1 rn-sign ! ELSE over c@ 45 = IF rn-skip 2 rn-sign ! THEN THEN THEN ;
: rn-base?  ([ a n -- a n ]) dup IF over c@ 36 = IF rn-skip 16 rn-base ! ELSE over c@ 35 = IF rn-skip THEN THEN THEN ;
: rd-number ([ a n -- v sign st ]) 0 rn-v !  0 rn-bad !  0 rn-over !  10 rn-base !  0 rn-sign !
   rn-sign? rn-base?  dup 0 = IF 1 rn-bad ! THEN
   FOR ([ a -- a ]) dup c@ rd-digit rn-acc 1 + NEXT drop
   rn-v @ rn-sign @  rn-bad @ IF 1 ELSE rn-over @ IF 2 ELSE 0 THEN THEN ; export
( look a name up in the tree with this root: its entry, or 0 )
: rd-look   ([ a n root -- en ]) >r $70070 ! $7006c ! r> cb-look ; export
: rd-find   ([ ctx:cell root -- en ]) >r rd-tok r> rd-look ; export
END-MODULE

( ---- the log reader: the log's kinds, declared once ----
  The log is a run of items. Each starts with a head cell, its kind in the
  top 4 bits and a payload below: 1 DEF 2 NOTE 3 OP 4 LIT 5 CALL 6 TJ 7 TJZ
  8 END 9 ADDR. A LIT head is followed by its value, a NOTE head by its text,
  the payload's bytes rounded up to cells; every other item is its head.
  lg-item, given each cell in turn after lg-start, gives the payload and
  kind for a head, and kind 0 for a cell inside an item. lg-ok says every
  head was a known kind and the log did not end inside an item.
  lg-next decodes the item at any head, for a reader that jumps.
  lg-index writes where each definition's DEF head is, one cell per
  definition, then where the log ends, so definitions j..k are the span
  from j lg-def@ to k+1 lg-def@. Definitions must be numbered 0, 1, 2 ...
  in the log's order, or lg-ok fails. )
: +!       ([ n a:cell -- ]) swap over @ + swap ! ;

( ---- writes name, in a colon definition's declaration [Memory safety M3]:
  the log stays name-free, so the name is replaced by the address it gives,
  writes $a, and the checker reads the region holding a. The name must be a
  constant [flag 64, set by const, for VARIABLE BUFFER: ARENA: RING: and
  the like], run here for its address; anything else is an error. The text is rebuilt in wr-buf, then copied back
  to the note at $70200, its length at $70020 ---- )
0 1024 BUFFER: wr-buf   0 VARIABLE wr-n   0 VARIABLE wr-i   0 VARIABLE wr-s   0 VARIABLE wr-w   0 VARIABLE wr-any
: wr-c     ([ c -- ]) wr-n @ 1023 and wr-buf + c!  1 wr-n +! ;
: nt@      ([ i -- c ]) 1023 and $70200 + c@ ;
: nt-len   ([ -- n ]) $70020 @ 1023 and ;
: blank?   ([ c -- f ]) 33 u< ;
: in-tok?  ([ -- f ]) wr-i @ nt-len u< IF wr-i @ nt@ blank? 0 = ELSE 0 THEN ;
: in-gap?  ([ -- f ]) wr-i @ nt-len u< IF wr-i @ nt@ blank? ELSE 0 THEN ;
( the token wr-s..wr-i: is it  writes  )
: tk-c=    ([ k c -- f ]) swap wr-s @ + nt@ = ;
: writes?  ([ -- f ]) wr-i @ wr-s @ - 6 = IF 0 119 tk-c= 1 114 tk-c= and 2 105 tk-c= and 3 116 tk-c= and
   4 101 tk-c= and 5 115 tk-c= and ELSE 0 THEN ;
: wr-copy  ([ -- ]) wr-i @ wr-s @ - FOR wr-i @ r@ - nt@ wr-c NEXT ;
: wr-hex   ([ n -- ]) 36 wr-c 8 FOR dup r@ 1 - 4 * rshift 15 and hexch wr-c NEXT drop ;
( the name as the token, looked up: the address a constant gives, or 0 after an error )
: wr-const ([ en -- a ]) dup flags 64 and IF 4 + @ execute ELSE drop 0 error THEN ;
: wr-look  ([ n -- a ]) dup $70008 !  FOR wr-s @ $70008 @ + r@ - nt@ $70100 $70008 @ + r@ - c! NEXT
   find dup IF wr-const ELSE error THEN ;
: wr-name  ([ -- ]) wr-i @ wr-s @ - wr-look wr-hex ;
( in name/S [Memory safety M5]: after  in  or a token ending  :in  the name
  before any / is replaced the same way, and /S kept: in $a/S )
0 VARIABLE wr-k
: wr-sl1   ([ j -- ]) dup wr-s @ + nt@ 47 = wr-k @ wr-i @ wr-s @ - = and IF wr-k ! ELSE drop THEN ;
: wr-slash ([ -- ]) wr-i @ wr-s @ - dup wr-k !  dup FOR dup r@ - wr-sl1 NEXT drop ;
: wr-in    ([ -- ]) wr-slash  wr-k @ wr-look wr-hex  wr-i @ wr-s @ - wr-k @ - FOR wr-i @ r@ - nt@ wr-c NEXT ;
: in-w2    ([ -- f ]) wr-i @ 2 - nt@ 105 = wr-i @ 1 - nt@ 110 = and ;
: in-w3    ([ n -- f ]) 2 u< IF 0 ELSE wr-i @ 3 - nt@ 58 = in-w2 and THEN ;
: in-w?    ([ -- f ]) wr-i @ wr-s @ - dup 2 = IF drop in-w2 ELSE in-w3 THEN ;
: wr-do    ([ -- ]) wr-w @ 1 = IF wr-name ELSE wr-w @ 2 = IF wr-in ELSE wr-copy THEN THEN ;
: wr-next  ([ -- s ]) writes? IF 1 ELSE in-w? IF 2 ELSE 0 THEN THEN ;
: wr-tok   ([ -- ]) wr-i @ wr-s !  nt-len FOR in-tok? WHILE 1 wr-i +! NEXT
   wr-do  wr-next wr-w !  wr-w @ wr-any @ or wr-any ! ;
: wr-gap   ([ -- ]) nt-len FOR in-gap? WHILE wr-i @ nt@ wr-c 1 wr-i +! NEXT ;
: wr-back  ([ -- ]) wr-n @ 1023 and dup $70020 !  FOR wr-n @ r@ - wr-buf + c@ $70200 wr-n @ + r@ - c! NEXT ;
: fix-writes ([ -- | may-end ]) 0 wr-n ! 0 wr-i ! 0 wr-w ! 0 wr-any !
   nt-len FOR wr-i @ nt-len u< WHILE wr-gap wr-i @ nt-len u< IF wr-tok THEN NEXT  wr-any @ IF wr-back THEN ;
' fix-writes $70098 !
MODULE logs
0 VARIABLE lg-in   0 VARIABLE lg-bad   0 VARIABLE lg-nd   0 VARIABLE lg-tab
: lg-start ([ -- ]) 0 lg-in ! 0 lg-bad ! ; export
: lg-ok    ([ -- f ]) lg-in @ lg-bad @ or 0 = ; export
: lg-after ([ pay kind -- n ]) dup 4 = IF drop drop 1 ELSE 2 = IF 3 + 2 rshift ELSE drop 0 THEN THEN ;
: lg-known ([ kind -- f ]) dup 0 = 0 = swap 10 u< and ;
: lg-head  ([ c -- pay kind ]) dup $fffffff and swap 28 rshift
   dup lg-known IF over over lg-after lg-in ! ELSE drop 0 1 lg-bad ! THEN ;
: lg-item  ([ a:cell -- pay kind ]) lg-in @ IF drop -1 lg-in +! 0 0 ELSE @ lg-head THEN ; export
: lg-at    ([ k -- a:cell ]) 4 * lg-tab @ + -4 and ;
: lg-def@  ([ k -- a ]) lg-at @ ; export
( the item whose head is at a, for a reader that jumps: the next head's
  address, the payload and the kind )
0 VARIABLE lg-p   0 VARIABLE lg-k
: lg-next  ([ a:cell -- a2 pay kind ]) dup @ 28 rshift lg-k !  dup @ $fffffff and lg-p !
   lg-p @ lg-k @ lg-after 1 + 4 * +  lg-p @ lg-k @ ; export
: lg-def   ([ a pay -- ]) dup lg-nd @ = IF lg-at ! 1 lg-nd +! ELSE drop drop 1 lg-bad ! THEN ;
: lg-ix1   ([ a:cell -- ]) dup lg-item 1 = IF lg-def ELSE drop drop THEN ;
: lg-index ([ log:cell n tab -- nd ]) lg-tab ! 0 lg-nd ! lg-start
   FOR ([ x1:cell -- y1 ]) dup lg-ix1 4 + NEXT  lg-nd @ lg-at !  lg-nd @ ; export
END-MODULE
