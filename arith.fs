( arith.fs -- arithmetic that is not a HAL operation. Written once, in
  Forthright, for every port: a port proves only its emitters, and these are
  checked by the laws like any other code. They replace the retired HAL
  operations Nd [64/32 division] and Lz [count leading zeros], which most
  small CPUs have no instruction for. )

( clz: count the leading zero bits of a, without a loop or a branch: five
  steps halve the window, each adding s to the count and shifting a left by s
  when a is below t. )
: clz1 ([ n a t s:..16 -- n a ])
  >r >r dup r> u< r> *   dup >r lshift swap r> + swap ;
: clz ([ a -- n ])
  0 swap  $10000 16 clz1  $1000000 8 clz1  $10000000 4 clz1  $40000000 2 clz1  $80000000 1 clz1
  0 = + ;

( um/mod: the 64-bit number hi:lo divided by d, giving the remainder and the
  quotient. Restoring division, one bit per pass, 32 passes. It needs hi < d
  for the quotient to fit 32 bits; with hi >= d it still runs safely, but the
  answer is wrong: that condition is about correctness, not safety. )
: udm-step ([ lo hi d -- lo hi d ])
  >r  dup 31 rshift >r  1 lshift over 31 rshift or  swap 1 lshift swap  r>
  over r@ u< 1 xor or
  dup r@ * >r swap r> - >r or r> r> ;
: um/mod ([ lo hi d -- rem quot ])
  32 FOR ([ lo hi d -- lo hi d ]) udm-step NEXT  drop swap ;
