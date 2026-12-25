( ring.fs -- ring arenas: memory plus a chain of counters, abstract-machine-study
  §20 "One arena primitive". A ring holds N = 2^n elements of S bytes. Stage 0
  writes elements; stages 1 .. k-1 each take what the stage before passed on,
  work on it in place, and pass it on; stage 0 reuses what the last stage
  passed. Stage j owns the elements between its own counter and the counter
  before it, so the transfer is one store: no copy, no handle.

  Counters count modulo 2N, decided 2026-12-22: every value stays in
  0 .. 2N-1, so the laws check rings with exact arithmetic and no wrapping. The
  index of an element is the counter's low n bits; the extra bit tells a full
  ring from an empty one.

  The descriptor at R, one cell each, all constant but the counters:
    R+0   2N-1, the counter mask        R+4   N-1, the index mask
    R+8   S, bytes per element          R+12  the address of the last counter
    R+16  the address of the elements   R+20  the counters c0 .. c_[k-1]
  Each cell has a memory rule: the constants are single values, the counters
  0 .. 2N-1. Value ranges checks every store against them.

  The operations are inline only, so each use is checked in its caller, where
  the ring and the stage are literals: every address they form is then known.

  Not checked yet, by design of the laws to come: only stage j passes counter
  j, it passes only what ring-ready allowed, and it touches only its own
  elements. Those are Memory safety's ownership rules. On several cores a
  fence goes before each pass; with one core none is needed. )

( the elements stage j works on next: base + S times [c_j and N-1] )
hal0-inline: ring-slot  ([ R j -- a ])
   #04 N* O + #20 + @  O #04 + @ L&  O #08 + @ N*  % #16 + @ + ;hal0
( how many elements stage j, 1 or more, may take: c_[j-1] - c_j, modulo 2N )
hal0-inline: ring-ready ([ R j -- n ])
   #04 N* O + #16 + " @ % #04 + @  { O @ #01 + + } -  % @ L& ;hal0
( how many elements stage 0 may write: N - [c0 - c_last], modulo 2N )
hal0-inline: ring-room  ([ R -- n ])
   " #12 + @ @  O #04 + @ #01 + +  O @ #01 + +  O #20 + @ -  % @ L& ;hal0
( stage j passes one element on: c_j + 1, modulo 2N, one store )
hal0-inline: ring-pass  ([ R j -- ])
   #04 N* O + #20 + " @ #01 + { % @ } L& % ! ;hal0

( RING: name, from n, S and k: N = 2^n elements of S bytes, k stages )
0 VARIABLE rg-n   0 VARIABLE rg-s   0 VARIABLE rg-k   0 VARIABLE rg-r
( one constant cell of the descriptor: its value and the rule that it stays so )
: rg-const ([ v a -- ]) swap >r dup 4 r@ starts  4 r> dup holds-range ;
: RING:    ([ n:1..16 s:4..4096 k:2..16 -- | may-end ])
   rg-k ! rg-s !  1 swap lshift rg-n !
   rg-k @ 4 * 20 + allot rg-r !
   rg-n @ 2 * 1 -               rg-r @ rg-const
   rg-n @ 1 -                   rg-r @ 4 + rg-const
   rg-s @                       rg-r @ 8 + rg-const
   rg-r @ rg-k @ 4 * 16 + +     rg-r @ 12 + rg-const
   rg-n @ rg-s @ * allot        rg-r @ 16 + rg-const
   rg-r @ 20 + rg-k @ 4 *  over over 0 starts  0 rg-n @ 2 * 1 - holds-range
   rg-r @ const,  rg-r @ rg-k @ 4 * 20 + region-ring  rg-r @ 16 + @ rg-n @ rg-s @ * region-ring ;

( ---- stack arenas: one private counter, stack-arenas-study.md §11 ----
  ARENA: name, from n, makes an arena for n items: its cells, and a
  descriptor at D holding the arena's stack pointer while it isn't switched in,
  then its two constant ends, lo and hi. The pointer addresses the top item;
  hi is the empty arena's pointer; the cells run lo .. hi+3, one more than n
  for the cell the exchange spills into. The rule on D is the range lo .. hi
  of cell addresses, which is how Value ranges checks every push and pop.
  Switching in and out is  D switch , the same operation both ways; the
  literal D must come just before it. Before pushing k items, a word tests
  D @  against  lo + 4 [k+1] , and before popping, against hi. )
hal0-inline: switch    ([ -- ]) Sx ;hal0
hal0-inline: arena-lo  ([ D -- lo ]) #04 + @ ;hal0
hal0-inline: arena-hi  ([ D -- hi ]) #08 + @ ;hal0
0 VARIABLE ar-lo   0 VARIABLE ar-hi
: ARENA:   ([ n:1..65536 -- | may-end ])
   dup 2 + 4 * allot ar-lo !  1 + 4 * ar-lo @ + ar-hi !
   12 allot >r
   r@ 4 ar-hi @ starts  r@ 4 ar-lo @ ar-hi @ holds-range  r@ 4 holds-cell
   ar-lo @ r@ 4 + rg-const  ar-hi @ r@ 8 + rg-const
   r@ const,  r> 12 region-arena  ar-lo @ ar-hi @ ar-lo @ - 4 + region-arena ;
