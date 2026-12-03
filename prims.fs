( prims.fs -- the Forthright primitives: one hal0 word per HAL operation.
  Each body is the operation's HAL spelling: one character, or a prefix and one.
  Each is inlined wherever it is used, so these cost nothing at run time.
  >r r> r@ are inline-only: alone they would unbalance the return stack.
  They must balance inside every word that uses them. )

hal0: dup      ([ a -- a a ]) " ;hal0
hal0: drop     ([ a -- ]) _ ;hal0
hal0: swap     ([ a b -- b a ]) % ;hal0
hal0: over     ([ a b -- a b a ]) O ;hal0
hal0: nip      ([ a b -- b ]) Sn ;hal0
hal0-inline: >r ([ a -- ]) { ;hal0
hal0-inline: r> ([ -- a ]) } ;hal0
hal0-inline: r@ ([ -- a ]) Sr ;hal0
hal0: +        ([ a b -- n ]) + ;hal0
hal0: -        ([ a b -- n ]) - ;hal0
hal0: *        ([ a b -- n ]) N* ;hal0
hal0: um*      ([ a b -- lo hi ]) Nm ;hal0
hal0: um+      ([ a b -- sum carry ]) Nc ;hal0
hal0: u/mod    ([ a b -- rem quot ]) N/ ;hal0
hal0: and      ([ a b -- n ]) L& ;hal0
hal0: or       ([ a b -- n ]) L| ;hal0
hal0: xor      ([ a b -- n ]) L^ ;hal0
hal0: invert   ([ a -- n ]) L~ ;hal0
hal0: lshift   ([ a u -- n ]) L< ;hal0
hal0: rshift   ([ a u -- n ]) L> ;hal0
hal0: arshift  ([ a u -- n ]) Ls ;hal0
hal0: =        ([ a b -- f ]) = ;hal0
hal0: u<       ([ a b -- f ]) < ;hal0
hal0: <        ([ a b -- f ]) Cs ;hal0
hal0: select   ([ a b f -- x ]) C? ;hal0
hal0: @        ([ a -- n ]) @ ;hal0
hal0: !        ([ n a -- ]) ! ;hal0
hal0: c@       ([ a -- c ]) Mb ;hal0
hal0: c!       ([ c a -- ]) MB ;hal0
hal0: >a       ([ a -- ]) A> ;hal0
hal0: a>       ([ -- a ]) A< ;hal0
hal0: @a+      ([ -- n ]) A@ ;hal0
hal0: !a+      ([ n -- ]) A! ;hal0
hal0: key      ([ -- c ]) Ik ;hal0
hal0: emit     ([ c -- ]) Ie ;hal0
hal0: depth    ([ -- n ]) Sd ;hal0
hal0: um/mod   ([ lo hi d -- rem quot ]) Nd ;hal0
hal0: rotl     ([ a u -- n ]) Ll ;hal0
hal0: rotr     ([ a u -- n ]) Lr ;hal0
hal0: clz      ([ a -- n ]) Lz ;hal0
hal0: w@       ([ a -- n ]) Mw ;hal0
hal0: w!       ([ n a -- ]) MW ;hal0
hal0: c@a+     ([ -- c ]) Ab ;hal0
hal0: c!a+     ([ c -- ]) AB ;hal0
hal0: @a       ([ -- n ]) Ac ;hal0
hal0: !a       ([ n -- ]) AC ;hal0
hal0: a+       ([ n -- ]) A+ ;hal0
