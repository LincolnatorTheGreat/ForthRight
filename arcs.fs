( arcs.fs -- arc arithmetic, the value domain of the merged Law 3 + 4 walker.
  See walker-design.md, section 3.

  An ARC is lo hi tz: the values from lo going up to hi, wrapping past
  $ffffffff when lo is above hi, all with their tz low bits zero. It is the
  form of a rule in the declaration table. Any value is 0 $ffffffff 0. An
  arc is never empty: an operation that would empty one sets ar-empty.

  Operations read the registers X and Y and write Z, and W for the second
  result of um+ um* u/mod. Every result contains the exact result for every
  pair of values in X and Y: that is the soundness rule, and arcs_test.py
  checks it. Add, subtract, negate and invert are exact mod 2**32.

  Views: an arc that doesn't wrap is an unsigned interval; one that doesn't
  cross from $7fffffff to $80000000 is a signed one. Compares and the bit
  operations read the matching view, and an arc that wraps in it is taken
  as every value.                                                           )

0 VARIABLE ax-lo   0 VARIABLE ax-hi   0 VARIABLE ax-tz
0 VARIABLE ay-lo   0 VARIABLE ay-hi   0 VARIABLE ay-tz
0 VARIABLE az-lo   0 VARIABLE az-hi   0 VARIABLE az-tz
0 VARIABLE aw-lo   0 VARIABLE aw-hi   0 VARIABLE aw-tz
0 VARIABLE ar-empty

: ar-min   ([ a b -- m ]) over over u< IF drop ELSE nip THEN ;
: ar-max   ([ a b -- m ]) over over u< IF nip ELSE drop THEN ;
: ar-31    ([ n -- m:..31 ]) dup 31 u< 0 = IF drop 31 THEN ;
: ar-nz    ([ n -- m:1.. ]) dup 0 = IF drop 1 THEN ;
: x-get       ([ -- lo hi tz ]) ax-lo @ ax-hi @ ax-tz @ ;
: y-get       ([ -- lo hi tz ]) ay-lo @ ay-hi @ ay-tz @ ;
: z-get       ([ -- lo hi tz ]) az-lo @ az-hi @ az-tz @ ;
: x-set       ([ lo hi tz -- ]) ax-tz ! ax-hi ! ax-lo ! ;
: y-set       ([ lo hi tz -- ]) ay-tz ! ay-hi ! ay-lo ! ;
: z-set       ([ lo hi tz -- ]) az-tz ! az-hi ! az-lo ! ;
: w-set       ([ lo hi tz -- ]) aw-tz ! aw-hi ! aw-lo ! ;

( trailing zero bits: 32 for 0 )
: ar-ctz   ([ v -- n ]) dup 0 = IF drop 32 ELSE 0 swap 32 FOR dup 1 and 0 = WHILE 1 rshift swap 1 + swap NEXT
   drop THEN ;
( every bit below the highest set bit, set )
: ar-mask  ([ h -- m ]) dup 1 rshift or dup 2 rshift or dup 4 rshift or dup 8 rshift or dup 16 rshift or ;
( is v in the arc lo..hi? )
: ar-in?   ([ v lo hi -- f ]) over - >r - r> swap u< 0 = ;
( the unsigned view: the arc, or every value when it wraps )
: ar-uv    ([ lo hi -- lo2 hi2 ]) over over swap u< IF drop drop 0 -1 THEN ;
( the signed view, with $80000000 flipped so u< compares signed values )
: ar-sv    ([ lo hi -- lo2 hi2 ]) swap $80000000 xor swap $80000000 xor ar-uv ;
: x-k?     ([ -- f ]) ax-lo @ ax-hi @ = ;
: y-k?     ([ -- f ]) ay-lo @ ay-hi @ = ;

( Z's bounds moved in to its alignment; left as they are if no aligned value
  would remain, which a computed arc, holding the real result, never needs )
0 VARIABLE ar-m
: ar-round ([ -- ]) az-tz @ dup 32 u< IF
      1 swap lshift 1 - ar-m !
      az-lo @ ar-m @ + ar-m @ invert and  az-hi @ ar-m @ invert and
      over over swap - az-hi @ az-lo @ - swap u<
      IF drop drop ELSE az-hi ! az-lo ! THEN
   ELSE drop 0 0 32 z-set THEN ;
: z-tz!    ([ tz -- ]) 32 ar-min az-tz ! ar-round ;
: ar-any   ([ tz -- ]) >r 0 -1 r> z-set az-tz @ z-tz! ;
: ar-k     ([ v -- ]) dup dup ar-ctz z-set ;
: ar-flag  ([ -- ]) 0 1 0 z-set ;

( ---- exact mod 2**32 ---- )
: ar-add   ([ -- ]) ax-hi @ ax-lo @ -  ay-hi @ ay-lo @ -  um+ swap nip
   IF ax-tz @ ay-tz @ ar-min ar-any
   ELSE ax-lo @ ay-lo @ +  ax-hi @ ay-hi @ +  ax-tz @ ay-tz @ ar-min z-set THEN ;
: ar-neg   ([ -- ]) 0 ax-hi @ -  0 ax-lo @ -  ax-tz @ z-set ;
( Y is replaced by its negation )
: ar-sub   ([ -- ]) ay-lo @ ay-hi @  0 swap - ay-lo !  0 swap - ay-hi !  ar-add ;
: ar-inv   ([ -- ]) ax-hi @ invert ax-lo @ invert 0 z-set ;

( ---- multiplication and bit operations, on the unsigned views ---- )
: xu       ([ -- lo hi ]) ax-lo @ ax-hi @ ar-uv ;
: yu       ([ -- lo hi ]) ay-lo @ ay-hi @ ar-uv ;
: ar-mul   ([ -- ]) x-k? y-k? and IF ax-lo @ ay-lo @ * ar-k ELSE
   xu nip yu nip um* swap nip IF ax-tz @ ay-tz @ + ar-any
   ELSE xu drop yu drop *  xu nip yu nip *  ax-tz @ ay-tz @ + 32 ar-min z-set ar-round THEN THEN ;
: ar-and   ([ -- ]) x-k? y-k? and IF ax-lo @ ay-lo @ and ar-k ELSE
   0  xu nip yu nip ar-min  ax-tz @ ay-tz @ ar-max z-set ar-round THEN ;
: ar-or    ([ -- ]) x-k? y-k? and IF ax-lo @ ay-lo @ or ar-k ELSE
   xu drop yu drop ar-max  xu nip yu nip ar-max ar-mask  ax-tz @ ay-tz @ ar-min z-set ar-round THEN ;
: ar-xor   ([ -- ]) x-k? y-k? and IF ax-lo @ ay-lo @ xor ar-k ELSE
   0  xu nip yu nip ar-max ar-mask  ax-tz @ ay-tz @ ar-min z-set ar-round THEN ;

( ---- compares: always a flag, 0..1, decided when the views allow ---- )
( do X and Y share a value? as arcs, ignoring alignment )
: ar-meet? ([ -- f ]) ax-lo @ ay-lo @ ay-hi @ ar-in?  ay-lo @ ax-lo @ ax-hi @ ar-in?  or ;
: ar-eq    ([ -- ]) x-k? y-k? and IF ax-lo @ ay-lo @ = ar-k ELSE ar-meet? IF ar-flag ELSE 0 ar-k THEN THEN ;
( given the views of X and Y: lx hx ly hy )
0 VARIABLE c-lx   0 VARIABLE c-hx   0 VARIABLE c-ly   0 VARIABLE c-hy
: ar-lt    ([ lx hx ly hy -- ]) c-hy ! c-ly ! c-hx ! c-lx !
   c-hx @ c-ly @ u< IF 1 ar-k ELSE c-lx @ c-hy @ u< IF ar-flag ELSE 0 ar-k THEN THEN ;
: ar-ult   ([ -- ]) xu yu ar-lt ;
: ar-slt   ([ -- ]) ax-lo @ ax-hi @ ar-sv  ay-lo @ ay-hi @ ar-sv  ar-lt ;

( ---- shifts: the amount is Y; the walker has checked it is at most 31 ---- )
: ar-lsh-k ([ c:0..31 -- ]) dup 0 = IF drop x-get z-set ELSE
   xu nip over 32 swap - rshift IF ax-tz @ + ar-any
   ELSE >r xu swap r@ lshift swap r@ lshift ax-tz @ r> + 32 ar-min z-set ar-round THEN THEN ;
: ar-rsh-k ([ c:0..31 -- ]) >r xu swap r@ rshift swap r@ rshift  ax-tz @ r> - dup 32 u< 0 = IF drop 0 THEN z-set ;
( an arithmetic shift keeps the signed order, so a signed view shifts exactly )
: x-sgn?   ([ -- f ]) ax-lo @ $80000000 xor ax-hi @ $80000000 xor swap u< 0 = ;
: ar-ash-k ([ c:0..31 -- ]) x-sgn? IF >r ax-lo @ r@ arshift ax-hi @ r@ arshift
      ax-tz @ r> - dup 32 u< 0 = IF drop 0 THEN z-set
   ELSE drop 0 ar-any THEN ;
: ar-lsh   ([ -- ]) y-k? IF ay-lo @ 31 and ar-lsh-k ELSE ax-tz @ ar-any THEN ;
: ar-rsh   ([ -- ]) y-k? IF ay-lo @ 31 and ar-rsh-k ELSE
   xu swap  yu nip ar-31 rshift  swap yu drop ar-31 rshift  0 z-set THEN ;
: ar-ash   ([ -- ]) y-k? IF ay-lo @ 31 and ar-ash-k ELSE
   xu nip $80000000 u< IF xu swap  yu nip ar-31 rshift  swap yu drop ar-31 rshift  0 z-set ELSE 0 ar-any THEN THEN ;
: ar-rotl  ([ -- ]) x-k? y-k? and IF ax-lo @ ay-lo @ 31 and rotl ar-k ELSE 0 ar-any THEN ;
: ar-rotr  ([ -- ]) x-k? y-k? and IF ax-lo @ ay-lo @ 31 and rotr ar-k ELSE 0 ar-any THEN ;

( ---- two results: Z the low or remainder, W the high, carry or quotient ---- )
: ar-ump   ([ -- ]) xu nip yu nip um+ swap nip IF ax-tz @ ay-tz @ ar-min ar-any
      xu drop yu drop um+ swap nip IF 1 1 0 ELSE 0 1 0 THEN w-set
   ELSE xu drop yu drop +  xu nip yu nip +  ax-tz @ ay-tz @ ar-min z-set  0 0 32 w-set THEN ;
: ar-umm   ([ -- ]) xu drop yu drop um* swap  xu nip yu nip um* swap
   ( lo-low lo-high hi-low hi-high: W gets the two highs )  >r swap r> 0 w-set
   aw-hi @ 0 = IF ax-tz @ ay-tz @ + 32 ar-min z-set ar-round
   ELSE drop drop ax-tz @ ay-tz @ + ar-any THEN ;
( the walker has checked the divisor is not 0 )
: ar-umod  ([ -- ]) 0  xu nip  yu nip 1 -  ar-min  0 z-set
   xu drop yu nip ar-nz u/mod nip  xu nip yu drop ar-nz u/mod nip  0 w-set ;

( ---- exact arithmetic, stage D: does X op Y fit its reading? The true
  result, not mod 2**32, must lie in 0..$ffffffff for the unsigned reading,
  or -2**31..2**31-1 for the signed one. Unsigned uses the unsigned views.
  Signed uses the views with $80000000 flipped, where a signed s is held as
  s + 2**31: a sum fits when 2**31 <= fx + fy < 2**32 + 2**31, a difference
  when -2**31 <= fx - fy < 2**31. A product's extremes are at the corners:
  each positive corner must be at most 2**31-1, each negative one's size at
  most 2**31. An arc that wraps in a view is every value there, as in the
  compares. )
: fu-add   ([ -- f ]) xu nip yu nip um+ drop 0 = ;
: fu-sub   ([ -- f ]) xu drop yu nip u< 0 = ;
: fu-mul   ([ -- f ]) xu nip yu nip um* drop 0 = ;
: xs       ([ -- lo hi ]) ax-lo @ ax-hi @ ar-sv ;
: ys       ([ -- lo hi ]) ay-lo @ ay-hi @ ar-sv ;
: fs-add   ([ -- f ]) xs drop ys drop um+ swap IF drop 1 ELSE $80000000 u< 0 = THEN
   xs nip ys nip um+ swap IF $80000000 u< ELSE drop 1 THEN and ;
: fs-sub   ([ -- f ]) xs drop $80000000 um+ swap IF drop 1 ELSE ys nip u< 0 = THEN
   ys drop $80000000 um+ swap IF drop 1 ELSE xs nip swap u< THEN and ;
( the signs and sizes of X's and Y's ends, in the signed view )
: xneg?    ([ -- f ]) xs drop $80000000 u< ;
: xpos?    ([ -- f ]) xs nip $80000000 swap u< ;
: yneg?    ([ -- f ]) ys drop $80000000 u< ;
: ypos?    ([ -- f ]) ys nip $80000000 swap u< ;
: xnm      ([ -- m ]) $80000000 xs drop - ;
: xpm      ([ -- m ]) xs nip $80000000 - ;
: ynm      ([ -- m ]) $80000000 ys drop - ;
: ypm      ([ -- m ]) ys nip $80000000 - ;
0 VARIABLE fs-ok
: fs-chk   ([ a b lim -- ]) >r um* r> swap u< 0 = swap 0 = and fs-ok @ and fs-ok ! ;
: fs-mul   ([ -- f ]) 1 fs-ok !
   xpos? ypos? and IF xpm ypm $7fffffff fs-chk THEN
   xneg? yneg? and IF xnm ynm $7fffffff fs-chk THEN
   xneg? ypos? and IF xnm ypm $80000000 fs-chk THEN
   xpos? yneg? and IF xpm ynm $80000000 fs-chk THEN  fs-ok @ ;
( a signed product that fits: each corner's low cell is its true value, so Z
  runs from the least corner to the greatest, compared as signed )
: s<       ([ a b -- f ]) $80000000 xor swap $80000000 xor swap u< ;
: smin     ([ a b -- m ]) over over s< IF drop ELSE nip THEN ;
: smax     ([ a b -- m ]) over over s< IF nip ELSE drop THEN ;
: xs-lo    ([ -- v ]) xs drop $80000000 xor ;
: xs-hi    ([ -- v ]) xs nip $80000000 xor ;
: ys-lo    ([ -- v ]) ys drop $80000000 xor ;
: ys-hi    ([ -- v ]) ys nip $80000000 xor ;
0 VARIABLE sm-a   0 VARIABLE sm-b   0 VARIABLE sm-c   0 VARIABLE sm-d
: ar-smul  ([ -- ]) xs-lo ys-lo *% sm-a !  xs-lo ys-hi *% sm-b !  xs-hi ys-lo *% sm-c !  xs-hi ys-hi *% sm-d !
   sm-a @ sm-b @ smin sm-c @ smin sm-d @ smin  sm-a @ sm-b @ smax sm-c @ smax sm-d @ smax
   ax-tz @ ay-tz @ + 32 ar-min z-set ar-round ;
( op 8 9 or 10, and the reading, 1 for signed )
: ar-fits? ([ op sg -- f ]) IF CASE 8 OF fs-add ENDOF 9 OF fs-sub ENDOF fs-mul swap ENDCASE
   ELSE CASE 8 OF fu-add ENDOF 9 OF fu-sub ENDOF fu-mul swap ENDCASE THEN ;

( ---- join, meet, and does X meet the rule Y ---- )
( the width less one; and does arc a..b hold all of X and Y? )
: ar-w     ([ lo hi -- w ]) swap - ;
0 VARIABLE c-lo   0 VARIABLE c-hi
( is the arc lo..hi inside c-lo..c-hi? every value, however it is written, holds every arc )
: in-c?    ([ lo hi -- f ]) c-hi @ c-lo @ - -1 = IF drop drop 1 ELSE
   c-lo @ - swap c-lo @ -  over over u< 0 = nip  swap c-hi @ c-lo @ - swap u< 0 = and THEN ;
: both-in? ([ lo hi -- f ]) c-hi ! c-lo !  ax-lo @ ax-hi @ in-c?  ay-lo @ ay-hi @ in-c? and ;
( Z: the smallest of X, Y, X.lo..Y.hi and Y.lo..X.hi that holds both )
0 VARIABLE b-lo   0 VARIABLE b-hi
: try-c    ([ lo hi -- ]) over over both-in? IF over over ar-w b-lo @ b-hi @ ar-w u< IF b-hi ! b-lo ! ELSE drop drop THEN
   ELSE drop drop THEN ;
( Two values usually have two covering arcs, and neither is always better.
  When X and Y both go up without wrapping, the join does too: the unsigned
  hull, as an unsigned interval would give, so arcs are never less precise
  than plain unsigned ranges. Otherwise, the smallest arc that holds both. )
: x-up?    ([ -- f ]) ax-hi @ ax-lo @ u< 0 = ;
: y-up?    ([ -- f ]) ay-hi @ ay-lo @ u< 0 = ;
: ar-join  ([ -- ]) x-up? y-up? and IF ax-lo @ ay-lo @ ar-min  ax-hi @ ay-hi @ ar-max ELSE
   0 b-lo ! -1 b-hi !
   ax-lo @ ax-hi @ try-c  ay-lo @ ay-hi @ try-c  ax-lo @ ay-hi @ try-c  ay-lo @ ax-hi @ try-c
   b-lo @ b-hi @ THEN  ax-tz @ ay-tz @ ar-min z-set ;
: x-in-y?  ([ -- f ]) ay-lo @ c-lo ! ay-hi @ c-hi ! ax-lo @ ax-hi @ in-c? ;
: y-in-x?  ([ -- f ]) ax-lo @ c-lo ! ax-hi @ c-hi ! ay-lo @ ay-hi @ in-c? ;
( the overlap of X and Y; two pieces give the smaller arc; none sets ar-empty )
: ar-cut   ([ -- lo hi ]) x-in-y? IF ax-lo @ ax-hi @ ELSE y-in-x? IF ay-lo @ ay-hi @ ELSE
   ax-lo @ ay-lo @ ay-hi @ ar-in?  ay-lo @ ax-lo @ ax-hi @ ar-in?  over over and IF drop drop
      ax-lo @ ax-hi @ ar-w ay-lo @ ay-hi @ ar-w u< IF ax-lo @ ax-hi @ ELSE ay-lo @ ay-hi @ THEN
   ELSE IF drop ay-lo @ ax-hi @ ELSE IF ax-lo @ ay-hi @ ELSE 1 ar-empty ! 0 0 THEN THEN THEN THEN THEN ;
( a meet that rounding would empty is empty: no aligned value is left )
: ar-meet  ([ -- ]) 0 ar-empty !  ar-cut  ax-tz @ ay-tz @ ar-max 32 ar-min z-set
   az-tz @ dup 32 u< IF
      1 swap lshift 1 - ar-m !
      az-lo @ ar-m @ + ar-m @ invert and  az-hi @ ar-m @ invert and
      over over swap - az-hi @ az-lo @ - swap u<
      IF drop drop 1 ar-empty ! ELSE az-hi ! az-lo ! THEN
   ELSE drop 0 az-lo @ az-hi @ ar-in? IF 0 0 32 z-set ELSE 1 ar-empty ! THEN THEN ;
( does every value of X keep the rule Y? as arcs, and in alignment )
: ar-keeps? ([ -- f ]) x-in-y? ax-tz @ ay-tz @ u< 0 = and ;

( ---- a test driver: cases at $40000, 8 cells each: op, X, Y; results at
  $50000, 8 cells each: Z, W, and the empty flag or a test's answer ---- )
$40000 CONSTANT ar-cases   $50000 CONSTANT ar-res
: ar-op    ([ op -- f ]) CASE
     1 OF ar-add 0 ENDOF  2 OF ar-sub 0 ENDOF  3 OF ar-neg 0 ENDOF  4 OF ar-inv 0 ENDOF
     5 OF ar-mul 0 ENDOF  6 OF ar-and 0 ENDOF  7 OF ar-or 0 ENDOF  8 OF ar-xor 0 ENDOF
     9 OF ar-eq 0 ENDOF  10 OF ar-ult 0 ENDOF  11 OF ar-slt 0 ENDOF
     12 OF ar-lsh 0 ENDOF  13 OF ar-rsh 0 ENDOF  14 OF ar-ash 0 ENDOF
     15 OF ar-join 0 ENDOF  16 OF ar-meet ar-empty @ ENDOF  17 OF ar-keeps? ENDOF
     18 OF ar-ump 0 ENDOF  19 OF ar-umm 0 ENDOF  20 OF ar-umod 0 ENDOF
     21 OF ar-rotl 0 ENDOF  22 OF ar-rotr 0 ENDOF  23 OF ax-lo @ ar-k 0 ENDOF
     0 swap
   ENDCASE ;
: ar-case  ([ i -- ]) dup 32 * ar-cases + >r
   r@ 4 + @ r@ 8 + @ r@ 12 + @ x-set  r@ 16 + @ r@ 20 + @ r@ 24 + @ y-set  0 0 0 z-set  0 0 0 w-set
   r> @ ar-op  swap 32 * ar-res + >r
   z-get r@ 8 + ! r@ 4 + ! r@ !  aw-lo @ r@ 12 + !  aw-hi @ r@ 16 + !  aw-tz @ r@ 20 + !  r> 24 + ! ;
: ar-run   ([ n -- ]) dup FOR dup r@ - ar-case NEXT drop ;
