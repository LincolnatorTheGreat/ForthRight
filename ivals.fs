( ivals.fs -- plain intervals: the value domain of the run, stage E.

  A value is lo hi tz rd. rd is its reading: 0 an untagged machine word,
  1 a tagged unsigned number, 2 an s32. lo and hi are stored biased: as they
  are for rd 0 and 1, and xor $80000000 for rd 2, so that in every reading
  the order is u< on the stored cells and lo <= hi. tz is the count of low
  bits known zero. An interval never wraps: a result that would is every
  value in its reading, and on a tagged number that is an error, iv-bad.

  Operations read X and Y and write Z, and W for a second result, as the
  retired arcs.fs did. range_check.py is the reference, cell for cell, and
  test_ivals.py checks both against sampled members. Decided 2026-12-23.  )

MODULE ivals
IMPORT HAL

0 VARIABLE ix-lo   0 VARIABLE ix-hi   0 VARIABLE ix-tz   0 VARIABLE ix-rd
0 VARIABLE iy-lo   0 VARIABLE iy-hi   0 VARIABLE iy-tz   0 VARIABLE iy-rd
0 VARIABLE iz-lo   0 VARIABLE iz-hi   0 VARIABLE iz-tz   0 VARIABLE iz-rd
0 VARIABLE iw-lo   0 VARIABLE iw-hi   0 VARIABLE iw-tz   0 VARIABLE iw-rd
( 1 when + - * on a tagged number may not give the true result )
0 VARIABLE iv-bad export

: umin     ([ a b -- m ]) over over u< IF drop ELSE nip THEN ;
: umax     ([ a b -- m ]) over over u< IF nip ELSE drop THEN ;
: ctz      ([ v -- n ]) dup 0 = IF drop 32 ELSE 0 swap 32 FOR dup 1 and 0 = WHILE 1 rshift swap 1 + swap NEXT
   drop THEN ;
: mask     ([ h -- m ]) dup 1 rshift or dup 2 rshift or dup 4 rshift or dup 8 rshift or dup 16 rshift or ;

( ---- setting a value: tightened to its tz, lo rounded up and hi down. A
  tz of 32 means the value is 0: 0 if the interval holds it, else empty.
  Empty is lo above hi ---- )
0 VARIABLE tm
: empty!   ([ -- ]) 1 iz-lo ! 0 iz-hi ! ;
: t-low    ([ tz:..31 -- ]) 1 swap lshift 1 - tm !  iz-hi @ tm @ invert and iz-hi !
   iz-lo @ tm @ um+ swap IF drop empty! ELSE tm @ invert and iz-lo ! THEN ;
: bias     ([ rd -- b ]) 2 = IF $80000000 ELSE 0 THEN ;
( is 0 in Z, in its reading )
: has0?    ([ -- f ]) iz-rd @ bias dup iz-lo @ u< 0 = swap iz-hi @ swap u< 0 = and ;
: t-zero   ([ -- ]) has0? IF iz-rd @ bias dup iz-lo ! iz-hi ! ELSE empty! THEN ;
: tighten  ([ -- ]) iz-tz @ dup 32 u< IF dup IF t-low ELSE drop THEN ELSE drop t-zero THEN ;
: z!       ([ lo hi tz rd -- ]) iz-rd ! 32 umin iz-tz ! iz-hi ! iz-lo ! tighten ;
: w!       ([ lo hi tz rd -- ]) iw-rd ! 32 umin iw-tz ! iw-hi ! iw-lo ! ;
: iv-x!    ([ lo hi tz rd -- ]) ix-rd ! ix-tz ! ix-hi ! ix-lo ! ; export
: iv-y!    ([ lo hi tz rd -- ]) iy-rd ! iy-tz ! iy-hi ! iy-lo ! ; export
: iv-z@    ([ -- lo hi tz rd ]) iz-lo @ iz-hi @ iz-tz @ iz-rd @ ; export
: iv-w@    ([ -- lo hi tz rd ]) iw-lo @ iw-hi @ iw-tz @ iw-rd @ ; export
: k!       ([ v -- ]) dup dup ctz 0 z! ;
( for the run: a constant, and a value set directly, tightened as every result is )
: iv-k     ([ v -- ]) k! ; export
: iv-z!    ([ lo hi tz rd -- ]) z! ; export
: any!     ([ tz rd -- ]) >r >r 0 -1 r> r> z! ;
: flag!    ([ -- ]) 0 1 0 0 z! ;

( ---- views. Between readings: xor the bias, unless the interval crosses
  $80000000 as stored, where it would have to wrap: then every value ---- )
: flip     ([ lo hi -- lo2 hi2 ]) over $80000000 u< over $80000000 u< 0 = and
   IF drop drop 0 -1 ELSE swap $80000000 xor swap $80000000 xor THEN ;
( an s32's unsigned view that has become every value keeps its alignment )
: tmask    ([ tz -- m ]) dup 32 u< IF 1 swap lshift 1 - invert ELSE drop 0 THEN ;
: xu       ([ -- lo hi ]) ix-lo @ ix-hi @ ix-rd @ 2 = IF flip dup -1 = IF ix-tz @ tmask and THEN THEN ;
: yu       ([ -- lo hi ]) iy-lo @ iy-hi @ iy-rd @ 2 = IF flip dup -1 = IF iy-tz @ tmask and THEN THEN ;
: xs       ([ -- lo hi ]) ix-lo @ ix-hi @ ix-rd @ 2 = IF ELSE flip THEN ;
: ys       ([ -- lo hi ]) iy-lo @ iy-hi @ iy-rd @ 2 = IF ELSE flip THEN ;
: xk?      ([ -- f ]) xu = ;
: yk?      ([ -- f ]) yu = ;
: xl  ([ -- v ]) xu drop ;   : xh  ([ -- v ]) xu nip ;   : yl  ([ -- v ]) yu drop ;   : yh  ([ -- v ]) yu nip ;
: sxl ([ -- v ]) xs drop ;   : sxh ([ -- v ]) xs nip ;   : syl ([ -- v ]) ys drop ;   : syh ([ -- v ]) ys nip ;
: tz-min   ([ -- tz ]) ix-tz @ iy-tz @ umin ;
: tz-sum   ([ -- tz ]) ix-tz @ iy-tz @ + 32 umin ;
( a reading: the stronger of X's and Y's, s32 first )
: rd       ([ -- rd ]) ix-rd @ iy-rd @ umax ;

( ---- untagged + - *: machine words; a result that may wrap is every value ---- )
: cy?      ([ a b -- f ]) um+ drop ;
: u-add    ([ -- ]) xh yh cy? IF tz-min 0 any! ELSE xl yl + xh yh + tz-min 0 z! THEN ;
: u-sub    ([ -- ]) xl yh u< IF tz-min 0 any! ELSE xl yh - xh yl - tz-min 0 z! THEN ;
: hi0?     ([ a b -- f ]) um* drop 0 = ;
: u-mul    ([ -- ]) xh yh hi0? IF xl yl * xh yh * tz-sum 0 z! ELSE tz-sum 0 any! THEN ;

( ---- tagged + - *: the true result must fit the reading, or iv-bad ---- )
: bad!     ([ -- ]) 1 iv-bad !  0 rd any! ;
( unsigned: a constant result is a constant, with its own tz )
: e-uset   ([ lo hi tz -- ]) >r over over = r> swap IF drop drop k! 1 iz-rd ! ELSE 1 z! THEN ;
: eu-add   ([ -- ]) xh yh cy? IF bad! ELSE xl yl + xh yh + tz-min e-uset THEN ;
: eu-sub   ([ -- ]) xl yh u< IF bad! ELSE xl yh - xh yl - tz-min e-uset THEN ;
: eu-mul   ([ -- ]) xh yh hi0? IF xl yl * xh yh * tz-sum e-uset ELSE bad! THEN ;
( signed, on the biased views: a sum is fx+fy-2**31 and fits when 2**31 <= fx+fy < 2**32+2**31;
  a difference is fx-fy+2**31 and fits when fy <= fx+2**31 and fx < fy+2**31, in 33 bits )
: s-lo-ok? ([ -- f ]) sxl syl um+ swap IF drop 1 ELSE $80000000 u< 0 = THEN ;
: s-hi-ok? ([ -- f ]) sxh syh um+ swap IF $80000000 u< ELSE drop 1 THEN ;
: es-add   ([ -- ]) s-lo-ok? s-hi-ok? and IF sxl syl + $80000000 + sxh syh + $80000000 + tz-min 2 z!
   ELSE bad! THEN ;
: d-lo-ok? ([ -- f ]) sxl $80000000 um+ swap IF drop 1 ELSE syh u< 0 = THEN ;
: d-hi-ok? ([ -- f ]) syl $80000000 um+ swap IF drop 1 ELSE sxh swap u< THEN ;
: es-sub   ([ -- ]) d-lo-ok? d-hi-ok? and IF sxl syh - $80000000 + sxh syl - $80000000 + tz-min 2 z!
   ELSE bad! THEN ;
( a signed product: its extremes are at the corners. Each positive corner
  must be at most 2**31-1, each negative one's size at most 2**31; then each
  corner's low cell is its true value. Signs and sizes from the biased ends )
: neg?     ([ b -- f ]) $80000000 u< ;
: pos?     ([ b -- f ]) $80000000 swap u< ;
: nsz      ([ b -- n ]) $80000000 swap - ;
: psz      ([ b -- n ]) $80000000 - ;
0 VARIABLE ok
: chk      ([ a b lim -- ]) >r um* r> swap u< 0 = swap 0 = and ok @ and ok ! ;
: s-fits?  ([ -- f ]) 1 ok !
   sxh pos? syh pos? and IF sxh psz syh psz $7fffffff chk THEN
   sxl neg? syl neg? and IF sxl nsz syl nsz $7fffffff chk THEN
   sxl neg? syh pos? and IF sxl nsz syh psz $80000000 chk THEN
   sxh pos? syl neg? and IF sxh psz syl nsz $80000000 chk THEN  ok @ ;
: sv       ([ b -- v ]) $80000000 xor ;
: corner   ([ a b -- c ]) sv swap sv * sv ;
0 VARIABLE c1   0 VARIABLE c2   0 VARIABLE c3   0 VARIABLE c4
: es-mul   ([ -- ]) s-fits? IF sxl syl corner c1 !  sxl syh corner c2 !  sxh syl corner c3 !  sxh syh corner c4 !
   c1 @ c2 @ umin c3 @ umin c4 @ umin  c1 @ c2 @ umax c3 @ umax c4 @ umax  tz-sum 2 z! ELSE bad! THEN ;

( mixed readings, by value: a tagged unsigned read as an s32 must mean the
  same number there, 0..2**31-1. Untagged values are bits, read as they are )
: x-fits?  ([ -- f ]) ix-rd @ 1 = IF $7fffffff ix-hi @ u< 0 = ELSE 1 THEN ;
: y-fits?  ([ -- f ]) iy-rd @ 1 = IF $7fffffff iy-hi @ u< 0 = ELSE 1 THEN ;
: u-fits?  ([ -- f ]) x-fits? y-fits? and ;
: s-add    ([ -- ]) u-fits? IF es-add ELSE bad! THEN ;
: s-sub    ([ -- ]) u-fits? IF es-sub ELSE bad! THEN ;
: s-mul    ([ -- ]) u-fits? IF es-mul ELSE bad! THEN ;

( ---- + - *: tagged if either is, exact in the stronger reading; a pair of
  constants that are both untagged folds, wrapping ---- )
: both-k?  ([ -- f ]) xk? yk? and ;
: iv-add   ([ -- ]) rd CASE 0 OF both-k? IF xl yl + k! ELSE u-add THEN ENDOF 1 OF eu-add ENDOF s-add ENDCASE ; export
: iv-sub   ([ -- ]) rd CASE 0 OF both-k? IF xl yl - k! ELSE u-sub THEN ENDOF 1 OF eu-sub ENDOF s-sub ENDCASE ; export
: iv-mul   ([ -- ]) rd CASE 0 OF both-k? IF xl yl * k! ELSE u-mul THEN ENDOF 1 OF eu-mul ENDOF s-mul ENDCASE ; export

( ---- bit operations, on the unsigned views; results are untagged ---- )
: iv-and   ([ -- ]) both-k? IF xl yl and k! ELSE 0 xh yh umin ix-tz @ iy-tz @ umax 0 z! THEN ; export
: iv-or    ([ -- ]) both-k? IF xl yl or k! ELSE xl yl umax xh yh umax mask tz-min 0 z! THEN ; export
: iv-xor   ([ -- ]) both-k? IF xl yl xor k! ELSE 0 xh yh umax mask tz-min 0 z! THEN ; export
: iv-inv   ([ -- ]) xh invert xl invert 0 0 z! ; export

( ---- compares: always a flag, decided when the views allow ---- )
0 VARIABLE c-lx   0 VARIABLE c-hx   0 VARIABLE c-ly   0 VARIABLE c-hy
: lt       ([ lx hx ly hy -- ]) c-hy ! c-ly ! c-hx ! c-lx !
   c-hx @ c-ly @ u< IF 1 k! ELSE c-lx @ c-hy @ u< IF flag! ELSE 0 k! THEN THEN ;
: iv-eq    ([ -- ]) both-k? IF xl yl = k! ELSE xh yl u< yh xl u< or IF 0 k! ELSE flag! THEN THEN ; export
( an s32 read as unsigned must be 0..2**31-1, decided 2026-12-24 )
: nneg?    ([ lo rd -- f ]) 2 = IF $80000000 u< 0 = ELSE drop 1 THEN ;
: iv-ult   ([ -- ]) ix-lo @ ix-rd @ nneg? iy-lo @ iy-rd @ nneg? and 0 = IF 1 iv-bad ! THEN xl xh yl yh lt ; export
( an untagged < reads unsigned when both are non-negative, else it can't decide )
: iv-slt   ([ -- ]) rd 2 = IF u-fits? IF xs ys lt ELSE 1 iv-bad ! flag! THEN ELSE $7fffffff xh u< $7fffffff yh u< or IF flag! ELSE iv-ult THEN THEN ; export

( ---- shifts: the amount is Y, at most 31, which the caller has checked ---- )
: sh-k     ([ -- c:..31 ]) yl 31 and ;
( hi << c fits exactly when hi <= $ffffffff >> c )
: lsh-k    ([ -- ]) -1 sh-k rshift xh u< IF ix-tz @ sh-k + 0 any!
   ELSE xl sh-k lshift xh sh-k lshift ix-tz @ sh-k + 0 z! THEN ;
: rsh-k    ([ -- ]) xl sh-k rshift xh sh-k rshift ix-tz @ sh-k u< IF 0 ELSE ix-tz @ sh-k - THEN 0 z! ;
: iv-lsh   ([ -- ]) yk? IF lsh-k ELSE ix-tz @ 0 any! THEN ; export
: iv-rsh   ([ -- ]) yk? IF rsh-k ELSE xl yh 31 umin 31 and rshift xh yl 31 and rshift 0 0 z! THEN ; export
: iv-ash   ([ -- ]) $7fffffff xh u< IF 0 0 any! ELSE iv-rsh THEN ; export
: iv-rotl  ([ -- ]) both-k? IF xl yl 31 and rotl k! ELSE 0 0 any! THEN ; export
: iv-rotr  ([ -- ]) both-k? IF xl yl 31 and rotr k! ELSE 0 0 any! THEN ; export

( ---- two results: Z on top, W below: low and high, sum and carry,
  quotient and remainder. The divisor is at least 1, which the caller has
  checked ---- )
: hi-of    ([ a b -- h ]) um* drop ;
: iv-umul  ([ -- ]) xl yl hi-of xh yh hi-of 0 0 w!
   xh yh hi0? IF xl yl * xh yh * tz-sum 0 z! ELSE tz-sum 0 any! THEN ; export
: iv-uadd  ([ -- ]) xh yh cy? IF xl yl cy? IF 1 1 0 0 w! ELSE 0 1 0 0 w! THEN tz-min 0 any!
   ELSE 0 0 32 0 w! xl yl + xh yh + tz-min 0 z! THEN ; export
( the divisor is at least 1; nz shows Value ranges so, and changes nothing then )
: nz       ([ v -- v ]) dup IF ELSE drop 1 THEN ;
: iv-umod  ([ -- ]) 0 xh yh 1 - umin 0 0 w!  xl yh nz N/ nip xh yl nz N/ nip 0 0 z! ; export

( ---- join: either value, in the stronger reading ---- )
: iv-join  ([ -- ]) rd 2 = IF u-fits? 0 = IF 1 iv-bad ! THEN sxl syl umin sxh syh umax tz-min 2 z!
   ELSE xl yl umin xh yh umax tz-min rd z! THEN ; export
( does X meet the rule Y, an interval in its reading: inside it, in that
  reading, and aligned at least as Y asks )
: inside?  ([ lo hi -- f ]) iy-hi @ swap u< 0 = swap iy-lo @ u< 0 = and ;
: iv-keeps? ([ -- f ]) iy-tz @ dup IF ix-tz @ swap u< 0 = ELSE drop 1 THEN
   iy-rd @ 2 = IF xs ELSE xu THEN inside? and ; export
( X read as rd: its interval in that reading )
: iv-retag ([ rd -- ]) dup iz-rd ! 2 = IF xs ELSE xu THEN ix-tz @ iz-rd @ z! ; export
( X's unsigned view, as a U test reads it )
: iv-u@    ([ -- lo hi ]) xu ; export
( X after an unsigned test kept it inside lo..hi, as range_check's narrow:
  the unsigned view is narrowed and tightened; an s32 keeps the part of its
  signed interval that view allows, or all of it if none )
: n-u      ([ lo hi -- ]) xh umin swap xl umax swap ix-tz @ ix-rd @ z! ;
: n-s2     ([ -- ]) iz-lo @ iz-hi @ flip ix-hi @ umin swap ix-lo @ umax swap
   over over swap u< IF drop drop ix-lo @ ix-hi @ THEN ix-tz @ 2 z! ;
: n-s      ([ lo hi -- ]) xh umin swap xl umax swap ix-tz @ 0 z!
   iz-hi @ iz-lo @ u< IF 2 iz-rd ! ELSE n-s2 THEN ;
: iv-narrow ([ lo hi -- ]) ix-rd @ 2 = IF n-s ELSE n-u THEN ; export

( ---- rules, as the declaration table gives them: lo hi tz tag, an arc
  from lo up to hi that wraps past $ffffffff when lo is above hi. A tag of
  2, s32, reads it signed: then it is the arc seen with the sign bit
  flipped, one interval unless it wraps there too. Any other tag reads it
  unsigned. As range_check's Rule ---- )
0 VARIABLE r-lo   0 VARIABLE r-hi   0 VARIABLE r-tz   0 VARIABLE r-s
: r-set    ([ lo hi tz tag -- ]) 2 = r-s ! r-tz ! r-s @ IF $80000000 xor swap $80000000 xor swap THEN r-hi ! r-lo ! ;
: r-wraps? ([ -- f ]) r-hi @ r-lo @ u< ;
( the value a word assumes for an input with this rule )
: e-u      ([ rd -- ]) >r r-wraps? IF 0 -1 r-tz @ ELSE r-lo @ r-hi @ over over = IF over ctz r-tz @ umax
   ELSE r-tz @ THEN THEN r> z! ;
: iv-entry ([ lo hi tz tag -- ]) dup >r r-set r> CASE 0 OF 0 e-u ENDOF 2 OF r-wraps? IF 0 -1 ELSE r-lo @ r-hi @ THEN
   r-tz @ 2 z! ENDOF 1 e-u ENDCASE ; export
( does X meet the rule: inside one of its pieces, in its reading, aligned as
  it asks. A signed rule whose pieces touch is every value )
: piece?   ([ lo hi -- f ]) r-tz @ r-s @ IF 2 ELSE 0 THEN iv-y! iv-keeps? ;
: whole?   ([ -- f ]) r-s @ r-lo @ r-hi @ 1 + = and ;
: iv-meets? ([ lo hi tz tag -- f ]) r-set r-wraps? IF whole? IF 0 -1 piece? ELSE 0 r-hi @ piece? r-lo @ -1 piece? or THEN
   ELSE r-lo @ r-hi @ piece? THEN ; export
END-MODULE
