( decl.fs -- the declaration table, in Forthright. See decl-table.md.

  Reads every declaration in an emission log once, and writes fixed-size
  records that every checker reads in place of the text. decl_table.py is
  the reference; crosscheck_decl.py compares the two cell for cell.

  Inputs:   dt-log dt-n      the log copy, and its length in cells
            dt-index         one cell per definition: its record, or 0
            dt-recs          where records are written
            dt-pw            count, then the address of each program-wide record
            dt-rng           count, then 5 cells per RANGE: name address,
                             name length, lo, hi, tz
  Outputs:  the four tables, and dt-err dt-at: the first error's code and
            the log cell of its declaration, or 0.

  A record: n-in, which is -1 when there is no --, then n-out, n-tags, then
  4 cells per item, lo hi tz and its tag, in written order, then 6 cells per tag: its
  key and 5 arguments.

  Every loop counts a value on the stack down to zero, so Law 3 can see it
  end. Text is read with the reader kit [module reader, forthright.fs]: each
  token goes to the handler for the current mode. Tag keywords and formula
  operations are vocabularies, modules of rows found with rd-look.        )

IMPORT reader

( ---- inputs and outputs ---- )
0 VARIABLE dt-log ([ cell ])   0 VARIABLE dt-n   0 VARIABLE dt-index ([ cell ])
0 VARIABLE dt-recs ([ cell ])  0 VARIABLE dt-pw ([ cell ])   0 VARIABLE dt-rng ([ cell ])
0 VARIABLE dt-err   0 VARIABLE dt-at   0 VARIABLE dt-here ([ cell ])

: +!    ([ n a:cell -- ]) swap over @ + swap ! ;
: umax  ([ a b -- m ]) over over u< IF swap THEN drop ;

( the first error wins, with the log cell of its declaration )
0 VARIABLE cur-at
: fail  ([ code -- ]) dt-err @ IF drop ELSE dt-err ! cur-at @ dt-at ! THEN ;

( ---- bytes ---- )
: cmove   ([ s d n -- ]) FOR over c@ over c! 1 + swap 1 + swap NEXT drop drop ;
0 VARIABLE same
: same-c  ([ a b -- ]) c@ swap c@ = same @ and same ! ;
: bytes=  ([ a b n -- f ]) 1 same ! FOR over over same-c 1 + swap 1 + swap NEXT
   drop drop same @ ;
: str=    ([ a n b m -- f ]) >r swap r> over = IF bytes= ELSE drop drop drop 0 THEN ;

( a counted text: its length, then its bytes. CTEXT name text makes one )
: count   ([ a:cell -- a n ]) dup 4 + swap @ ;
: CTEXT   ([ -- ]) 36 allot dup const, >r word tok dup 32 u< 0 = IF drop 32 THEN
   dup r@ ! r> 4 + swap cmove ;
CTEXT range$ range   CTEXT cell$ cell

( ---- finding a character, or two of one in a row: every byte is looked at,
  and the first hit is kept. Not found gives the length ---- )
0 VARIABLE fb   0 VARIABLE fl   0 VARIABLE fk   0 VARIABLE fc
: unfound? ([ -- f ]) fk @ fl @ = ;
: one-hit  ([ p -- ]) dup c@ fc @ = unfound? and IF fb @ - fk ! ELSE drop THEN ;
: two-hit  ([ p -- ]) dup c@ fc @ = over 1 + c@ fc @ = and unfound? and IF fb @ - fk ! ELSE drop THEN ;
: ones     ([ p r -- ]) FOR dup one-hit 1 + NEXT drop ;
: twos     ([ p r -- ]) FOR dup two-hit 1 + NEXT drop ;
: find-set ([ a n c -- a ]) fc ! dup fl ! fk ! dup fb ! ;
: index    ([ a n c -- k ]) over >r find-set r> ones fk @ ;
: pair     ([ a n c -- k ]) over >r find-set r> dup IF 1 - twos ELSE drop drop THEN fk @ ;
: found?   ([ n k -- n k f ]) over over swap u< ;
: after    ([ a n k -- a2 n2 ]) 1 + swap over - >r + r> ;
: has-dots? ([ a n -- f ]) dup >r 46 pair r> u< ;
: has-dd?  ([ a n -- f ]) dup >r 45 pair r> u< ;
: is-dd?   ([ a n -- f ]) 2 = IF dup c@ 45 = swap 1 + c@ 45 = and ELSE drop 0 THEN ;
: is-bar?  ([ a n -- f ]) 1 = IF c@ 124 = ELSE drop 0 THEN ;

( ---- numbers: the kit's rd-number: $hex, #decimal or decimal, after an
  optional + or -. Every digit is read, so a bad digit is reported before an
  overflow, as in the reference. Status: 0 fine, 1 cannot read it, 2 outside
  32 bits ---- )
: num       ([ a n -- v s st ]) rd-number ;
: read-number   ([ a n -- v s ]) num dup IF fail ELSE drop THEN ;
: read-unsigned ([ a n -- v ]) num dup IF fail ELSE drop THEN IF 1 fail THEN ;
0 VARIABLE ucode
: unsigned-as   ([ a n code -- v ]) ucode ! num or IF ucode @ fail THEN ;

( ---- rules: lo hi tz, 3 cells ---- )
0 12 BUFFER: rule-t   0 12 BUFFER: rs
: rule-set  ([ lo hi tz r:cell -- ]) >r r@ 8 + ! r@ 4 + ! r> ! ;
: rule-any  ([ r:cell -- ]) >r 0 -1 0 r> rule-set ;
: rule-cell ([ r:cell -- ]) >r 0 -1 2 r> rule-set ;

( one end of a range; signed bounds must fit -$80000000..+$7fffffff )
: sbound  ([ v s -- v ]) 2 = IF dup $80000000 swap u< IF 2 fail THEN 0 swap -
   ELSE dup $7fffffff swap u< IF 2 fail THEN THEN ;
: bound   ([ a n sg -- v ]) >r read-number r> IF sbound ELSE drop THEN ;

( lo..hi, either end left out; a bound written with + or - makes it signed )
0 VARIABLE force-s   0 VARIABLE ar ([ cell ])   0 VARIABLE ra   0 VARIABLE ran   0 VARIABLE r-bound   0 VARIABLE rbn   0 VARIABLE rsg
: signed?  ([ a n -- f ]) IF c@ dup 43 = swap 45 = or ELSE drop 0 THEN ;
: lo-of    ([ -- lo ]) ran @ IF ra @ ran @ rsg @ bound ELSE rsg @ IF $80000000 ELSE 0 THEN THEN ;
: hi-of    ([ -- hi ]) rbn @ IF r-bound @ rbn @ rsg @ bound ELSE rsg @ IF $7fffffff ELSE -1 THEN THEN ;
: below?   ([ hi lo -- f ]) rsg @ IF < ELSE u< THEN ;
: a-range  ([ a n r:cell -- ]) ar !  over over 46 pair dup ran ! >r over ra ! r> 1 + after rbn ! r-bound !
   ra @ ran @ signed?  r-bound @ rbn @ signed? or  force-s @ or rsg !
   lo-of hi-of over over swap below? IF 3 fail THEN 0 ar @ rule-set ;

( the values both rules allow. Each rule is an arc on the circle of 2**32
  values, from lo up to hi; the overlap must be one arc )
0 VARIABLE mr ([ cell ])   0 VARIABLE ms ([ cell ])
: len       ([ r:cell -- l ]) dup 4 + @ swap @ - ;
: lr        ([ -- l ]) mr @ len ;
: ls        ([ -- l ]) ms @ len ;
: o-s       ([ -- o ]) ms @ @ mr @ @ - ;
: o-r       ([ -- o ]) mr @ @ ms @ @ - ;
: le        ([ a b -- f ]) swap u< 0 = ;
: fits      ([ o l lim -- f ]) >r um+ swap 0 = swap r> le and ;
: s-in-r?   ([ -- f ]) o-s lr le ;
: r-in-s?   ([ -- f ]) o-r ls le ;
: s-inside? ([ -- f ]) o-s ls lr fits ;
: r-inside? ([ -- f ]) o-r lr ls fits ;
: m-s       ([ -- ]) ms @ @ mr @ !  ms @ 4 + @ mr @ 4 + ! ;
: m-from-s  ([ -- ]) ms @ @ mr @ ! ;
: m-to-s    ([ -- ]) ms @ 4 + @ mr @ 4 + ! ;
: m-one     ([ -- ]) s-in-r? IF m-from-s ELSE r-in-s? IF m-to-s ELSE 5 fail THEN THEN ;
: m-two     ([ -- ]) s-in-r? r-in-s? and IF 6 fail ELSE m-one THEN ;
: m-arcs    ([ -- ]) s-in-r? s-inside? and IF m-s ELSE r-in-s? r-inside? and 0 = IF m-two THEN THEN ;
: m-tz      ([ -- ]) mr @ 8 + @ ms @ 8 + @ umax mr @ 8 + ! ;
: meet      ([ r:cell s:cell -- ]) ms ! mr ! m-tz lr -1 = IF m-s ELSE ls -1 = 0 = IF m-arcs THEN THEN ;

( ---- RANGE names: a look-up that sees every entry, the first match kept ---- )
0 VARIABLE fa   0 VARIABLE fn   0 VARIABLE fe ([ cell ])
: e-match?  ([ e:cell -- f ]) dup @ swap 4 + @ fa @ fn @ str= ;
: rf-step   ([ e:cell -- ]) dup e-match? fe @ 0 = and IF fe ! ELSE drop THEN ;
: rf-loop   ([ e:cell k -- ]) FOR ([ x1:cell -- y1 ]) dup rf-step 20 + NEXT drop ;
: rng-find  ([ a n -- e ]) fn ! fa ! 0 fe ! dt-rng @ dup 4 + swap @ rf-loop fe @ ;

( keywords: the tag vocabulary. A row: the key, and 1 if a number follows.
  A new law's tag is one line. Keys are 1..31 )
MODULE tag-words
ROW: rec 1 , 1 ,   ROW: dec 2 , 1 ,   ROW: forever 3 , 0 ,   ROW: a:keep 4 , 0 ,
ROW: part 5 , 0 ,   ROW: may-end 8 , 0 ,   ROW: where 10 , 1 ,
( what the log records about modules: program-wide, no effect on the laws yet )
( keys 12-15: 11 is dec [ ... ]'s )
ROW: module 12 , 0 ,   ROW: end-module 13 , 0 ,   ROW: export 14 , 0 ,   ROW: unload 15 , 0 ,
END-MODULE
tag-words 4 + @ CONSTANT tag-root
: kw-find   ([ a n -- en ]) tag-root rd-look ;

( ---- one rule, and one stack item ---- )
0 VARIABLE sr ([ cell ])   0 VARIABLE ir ([ cell ])
: rule3     ([ a n -- ]) rng-find dup IF 8 + sr @ 12 cmove ELSE drop 4 fail sr @ rule-any THEN ;
: rule2     ([ a n -- ]) over over has-dots? IF sr @ a-range ELSE rule3 THEN ;
: read-rule ([ a n r:cell -- ]) sr ! over over cell$ count str= IF drop drop sr @ rule-cell ELSE rule2 THEN ;
: item2     ([ a n -- ]) over over has-dots? IF ir @ read-rule ELSE over over rng-find
   IF ir @ read-rule ELSE drop drop ir @ rule-any THEN THEN ;
( an item's tag: 0 none, or a built-in tag from the vocabulary tag-names,
  stage D. A row: the tag's number, then its own rule, lo hi tz. addr is an
  address inside memory, up to the memory top: the model's 1 MB for now )
0 VARIABLE it-tag
MODULE tag-names
ROW: u32 1 , 0 , -1 , 0 ,   ROW: s32 2 , 0 , -1 , 0 ,   ROW: addr 3 , 0 , $fffff , 0 ,
ROW: flag 4 , 0 , 1 , 0 ,   ROW: char 5 , 0 , 255 , 0 ,
END-MODULE
tag-names 4 + @ CONSTANT tagn-root
: tag-find  ([ a n -- en ]) tagn-root rd-look ;
( a tag: its number, and its own rule as the item's )
: tag-row   ([ row:cell -- ]) dup @ it-tag !  4 + ir @ 12 cmove ;
( the rule written after a tag, met with the tag's own; a range is signed under s32 )
: tag-rest  ([ a n -- ]) it-tag @ 2 = force-s !  rs read-rule  0 force-s !  ir @ rs meet ;
( the item's text, and where its first colon is, or its length )
0 VARIABLE ia   0 VARIABLE ib   0 VARIABLE ik
: it-head   ([ -- a n ]) ia @ ik @ ;
: it-rest   ([ -- a n ]) ia @ ib @ ik @ after ;
: it-colon? ([ -- f ]) ik @ ib @ u< ;
( tag  or  tag:rule )
: it-tag1   ([ en -- ]) >row tag-row  it-colon? IF it-rest tag-rest THEN ;
( name:tag  name:tag:rule  name:rule; a third part after anything but a tag is an error )
: it-tag2   ([ a n k en -- ]) >row tag-row  over over swap u< IF after tag-rest ELSE drop drop drop THEN ;
: it-named  ([ a n k -- ]) over over swap u< IF drop drop drop 26 fail ir @ rule-any ELSE drop ir @ read-rule THEN ;
: it-name   ([ -- ]) it-rest over over 58 index >r over r@ tag-find r> swap
   dup IF it-tag2 ELSE drop it-named THEN ;
: read-item ([ a n r:cell -- ]) ir ! 0 it-tag !  over c@ 64 = IF 18 fail THEN
   over over 58 index ik ! ib ! ia !
   it-head tag-find dup IF it-tag1 ELSE drop it-colon? IF it-name ELSE ia @ ib @ item2 THEN THEN ;

( ---- writing records ---- )
: r,        ([ v -- ]) dt-here @ ! 4 dt-here +! ;
: rule,     ([ r:cell -- ]) dup @ r, dup 4 + @ r, 8 + @ r, ;
: zeros,    ([ n -- ]) FOR 0 r, NEXT ;

( ---- tags ---- )
0 VARIABLE ntg   0 VARIABLE seen   0 VARIABLE pend   0 VARIABLE pkey
: seen-check ([ key -- ]) 31 and 1 swap lshift dup seen @ and IF 9 fail THEN seen @ or seen ! ;
0 VARIABLE kat ([ cell ])
: kw-hit    ([ e:cell -- ]) dup @ dup pkey ! dup seen-check  dt-here @ kat !  r, 1 ntg +! 4 + @ IF 1 pend ! ELSE 5 zeros, THEN ;
: kw-tag    ([ a n -- ]) kw-find dup IF >row kw-hit ELSE drop 7 fail THEN ;
( the inputs' names, deepest first, 2 cells each, so  dec n  can name one;
  the top-most input of that name is meant. A bare rule or tag has no name )
0 VARIABLE nin   0 512 BUFFER: in-names   0 VARIABLE nhit   0 VARIABLE nm-ta   0 VARIABLE nm-tn
: in-slot   ([ k -- a ]) 8 * in-names + ;
: name-of1  ([ a n -- a n2 ]) over over 58 index found? IF nip ELSE drop
   over over has-dots? IF drop 0 ELSE over over rng-find IF drop 0 THEN THEN THEN ;
( a bare tag, or one with a rule after it, has no name )
: name-of   ([ a n -- a n2 ]) over over 58 index >r over r> tag-find IF drop 0 ELSE name-of1 THEN ;
: in-name!  ([ a n -- ]) nin @ 64 u< IF name-of nin @ in-slot 4 + ! nin @ in-slot ! ELSE drop drop THEN ;
: nm-step   ([ k -- ]) dup in-slot dup @ swap 4 + @ nm-ta @ nm-tn @ str= IF nhit ! ELSE drop THEN ;
: n-names   ([ -- n ]) nin @ dup 64 u< 0 = IF drop 64 THEN ;
: nm-find   ([ a n -- k f ]) nm-tn ! nm-ta ! -1 nhit !  n-names FOR n-names r@ - nm-step NEXT
   nhit @ dup -1 = 0 = ;
: dec-name  ([ a n -- ]) over over nm-find IF nip nip nin @ swap - r, ELSE drop 8 unsigned-as r, THEN ;
: tag-num   ([ a n -- ]) pkey @ 2 = IF dec-name ELSE pkey @ 10 = IF drop drop 24 fail 0 r, ELSE 8 unsigned-as r, THEN THEN
   4 zeros, 0 pend ! ;

( ---- formulas: [ ... ] in Forth names: input names, numbers, operations. Each
  is stored in the term store as interned postfix nodes, tag a b, as in
  decl_table.py's Terms: 0 a constant, 1 input a with 0 the top, 3 the A
  register, 5 a pair for select's last two operands, 16 + opcode an
  operation, b being -1 for invert. The store: its count, then 3 cells a node ---- )
$6e000 VARIABLE dt-terms ([ cell ])
0 VARIABLE ft-hit   0 VARIABLE ft-t   0 VARIABLE ft-a   0 VARIABLE ft-b
: ft-node   ([ i -- a ]) 12 * dt-terms @ + 4 + ;
: ft-same?  ([ i -- f ]) ft-node dup @ ft-t @ =  over 4 + @ ft-a @ = and  swap 8 + @ ft-b @ = and ;
: ft-look   ([ -- ]) -1 ft-hit !  dt-terms @ @ FOR dt-terms @ @ r@ - dup ft-same? IF ft-hit ! ELSE drop THEN NEXT ;
: ft-add    ([ -- i ]) dt-terms @ @ dup 680 u< IF
      dup ft-node >r  ft-t @ r@ !  ft-a @ r@ 4 + !  ft-b @ r> 8 + !  1 dt-terms @ +!
   ELSE drop 25 fail 0 THEN ;
: ft-intern ([ t a b -- i ]) ft-b ! ft-a ! ft-t !  ft-look  ft-hit @ -1 = IF ft-add ELSE ft-hit @ THEN ;

( the operations: a vocabulary. A row: the opcode, and how many operands )
MODULE formula-words
ROW: + 8 , 2 ,   ROW: - 9 , 2 ,   ROW: * 10 , 2 ,   ROW: and 14 , 2 ,   ROW: or 15 , 2 ,
ROW: xor 16 , 2 ,   ROW: invert 17 , 1 ,   ROW: lshift 18 , 2 ,   ROW: rshift 19 , 2 ,
ROW: arshift 20 , 2 ,   ROW: = 21 , 2 ,   ROW: u< 22 , 2 ,   ROW: < 23 , 2 ,   ROW: select 24 , 3 ,
END-MODULE
formula-words 4 + @ CONSTANT fop-root
: fop-find  ([ a n -- en ]) fop-root rd-look ;

( the formula being read: its stack of nodes, what it is for -- 0 nothing,
  after an error or where none may go, 1 an output item, 2 dec, 3 where --
  and the cell its root goes into )
0 128 BUFFER: fm-stk   0 VARIABLE fm-sp   0 VARIABLE fm-on   0 VARIABLE fm-kind   0 VARIABLE fm-at ([ cell ])
0 VARIABLE fm-x   0 VARIABLE fm-y   0 VARIABLE fm-f   0 VARIABLE fm-o
: fm-quit   ([ code -- ]) fail 0 fm-kind ! ;
: fm-push   ([ i -- ]) fm-sp @ 32 u< IF fm-sp @ 4 * fm-stk + ! 1 fm-sp +! ELSE drop 23 fm-quit THEN ;
: fm-pop    ([ -- i ]) -1 fm-sp +!  fm-sp @ 4 * fm-stk + @ ;
: fm-in     ([ k -- ]) nin @ swap - 1 -  1 swap 0 ft-intern fm-push ;
: fm-reg    ([ -- ]) 3 0 0 ft-intern fm-push ;
: fm-op1    ([ op -- ]) 16 + fm-pop -1 ft-intern fm-push ;
: fm-op2    ([ op -- ]) fm-o !  fm-pop fm-y !  fm-pop fm-x !  fm-o @ 16 + fm-x @ fm-y @ ft-intern fm-push ;
: fm-op3    ([ op -- ]) fm-o !  fm-pop fm-f !  fm-pop fm-y !  fm-pop fm-x !
   5 fm-y @ fm-f @ ft-intern >r  fm-o @ 16 + fm-x @ r> ft-intern fm-push ;
: fm-op     ([ e:cell -- ]) dup 4 + @ fm-sp @ swap u< IF drop 23 fm-quit ELSE
   dup @ swap 4 + @ CASE 1 OF fm-op1 ENDOF 2 OF fm-op2 ENDOF 3 OF fm-op3 ENDOF swap drop ENDCASE THEN ;
: fm-num    ([ a n -- ]) num dup IF nip nip 2 = IF 2 ELSE 22 THEN fm-quit
   ELSE drop 2 = IF 0 swap - THEN 0 swap 0 ft-intern fm-push THEN ;
: fm-a?     ([ a n -- f ]) 1 = IF c@ 65 = ELSE drop 0 THEN ;
: fm-word   ([ a n -- ]) over over nm-find IF nip nip fm-in ELSE drop
   over over fm-a? IF drop drop fm-reg ELSE
   over over fop-find dup IF nip nip >row fm-op ELSE drop fm-num THEN THEN THEN ;
: is-close? ([ a n -- f ]) 1 = IF c@ 93 = ELSE drop 0 THEN ;
: opens?    ([ a n -- f ]) dup IF + 1 - c@ 91 = ELSE drop drop 0 THEN ;
: fm-open   ([ kind at:cell -- ]) fm-at ! fm-kind ! 0 fm-sp ! 1 fm-on ! ;
: fm-close  ([ -- ]) 0 fm-on !  fm-kind @ IF fm-sp @ 1 = IF fm-pop fm-at @ ! ELSE 23 fail THEN THEN ;
: fm-token  ([ a n -- ]) over over is-close? IF drop drop fm-close ELSE fm-kind @ IF fm-word ELSE drop drop THEN THEN ;
( an output item that is a formula: its root, 0, and -1 in the tz cell )
: fm-item   ([ -- ]) dt-here @  0 r, 0 r, -1 r, 0 r,  1 swap fm-open ;
( dec [ ... ] becomes the tag key 11, where [ ... ] stays 10; anything else is an error )
: tf-ok     ([ -- ]) pkey @ 2 = IF 11 kat @ ! THEN  dt-here @ 0 r, 4 zeros,  0 pend !
   pkey @ 2 = IF 2 ELSE 3 THEN swap fm-open ;
: tag-formula ([ -- ]) pend @ pkey @ 2 = pkey @ 10 = or and IF tf-ok ELSE 24 fail 0 0 fm-open THEN ;

( memory tags: @addr:rule  @lo..hi:rule  @addr:=v  @lo..hi:=v. A region is an
  inclusive range of byte addresses, written like a value range; it covers
  every cell it touches. + is refused: the old form @addr+len is a formula )
0 VARIABLE wa   0 VARIABLE wn   0 VARIABLE sa   0 VARIABLE sn   0 VARIABLE pa   0 VARIABLE pn
0 VARIABLE has-n   0 VARIABLE ma   0 VARIABLE mend
: m-split   ([ a n k -- ]) >r over 1 + wa ! r@ 1 - wn ! r> after sn ! sa ! ;
: m-where   ([ -- ]) wa @ wn @ over over 43 index found? IF drop drop drop 19 fail 0 has-n !
   ELSE drop over over 46 pair found? IF dup >r 1 + after pn ! pa ! r> wn ! 1 has-n !
   ELSE drop drop drop 0 has-n ! THEN THEN ;
: m-bad?    ([ -- f ]) wn @ 0 = sn @ 0 = or  has-n @ pn @ 0 = and  or ;
: m-last    ([ -- v ]) has-n @ IF pa @ pn @ read-unsigned ELSE ma @ 3 + THEN ;
( the end, exclusive: one past the last cell the region touches; 0 means 2**32 )
: m-head    ([ -- ]) wa @ wn @ read-unsigned ma !  m-last  ma @ 3 and IF 11 fail THEN
   dup ma @ u< IF 12 fail THEN  4 + -4 and mend ! ;
: m-start   ([ -- ]) 7 r, ma @ r, mend @ r, sa @ 1 + sn @ 1 - read-number 2 = IF 0 swap - THEN r, 0 r, 0 r, ;
: m-rule    ([ -- ]) 6 r, ma @ r, mend @ r, sa @ sn @ rule-t read-rule rule-t rule, ;
: m-body    ([ -- ]) m-where m-bad? IF 10 fail ELSE m-head sa @ c@ 61 = IF m-start ELSE m-rule THEN
   1 ntg +! THEN ;
: mem-tag   ([ a n -- ]) over over 58 index found? IF m-split m-body ELSE drop drop drop 10 fail THEN ;
( A:rule, the rule on the A register: key 9, the rule in its first 3 arguments )
: a-tag?    ([ a n -- f ]) 2 u< IF drop 0 ELSE dup c@ 65 = swap 1 + c@ 58 = and THEN ;
: a-tag     ([ a n -- ]) 9 seen-check 9 r, 2 - swap 2 + swap rule-t read-rule rule-t rule, 2 zeros, 1 ntg +! ;
: tag-kind  ([ a n -- ]) over c@ 64 = IF mem-tag ELSE over over a-tag? IF a-tag ELSE kw-tag THEN THEN ;
: read-tag  ([ a n -- ]) over over opens? IF drop drop tag-formula ELSE pend @ IF tag-num ELSE tag-kind THEN THEN ;

( ---- the token handlers, one per mode. A value kept with >r can't be read
  inside IF: ForthRight makes each branch its own word, so variables hold it ---- )
0 VARIABLE tk-mode   0 VARIABLE tk-i
0 VARIABLE ts   0 VARIABLE te   0 VARIABLE is-r   0 VARIABLE nm-a   0 VARIABLE nm-n
0 VARIABLE ndash   0 VARIABLE dash-at   0 VARIABLE bar-at   0 VARIABLE bar-end
0 VARIABLE nout   0 VARIABLE tk-a

( mode 1: is the first token  range ? )
: t-first   ([ a n -- ]) tk-i @ IF drop drop ELSE range$ count str= is-r ! THEN ;
( mode 3: before reading items: -- written apart, the first lone bar, and
  the -- before it )
: pre-dash  ([ a n -- ]) over tk-a ! is-dd? bar-at @ te @ = and IF ndash @ 0 = IF tk-a @ dash-at ! THEN
   1 ndash +! THEN ;
0 VARIABLE p3-f
: pre-out   ([ a n -- ]) over over opens? IF drop drop 1 p3-f ! ELSE
   over over is-bar? bar-at @ te @ = and IF drop dup bar-at ! 1 + bar-end ! ELSE pre-dash THEN THEN ;
: pre-tok   ([ a n -- ]) over over has-dd? >r over over is-dd? 0 = r> and IF 14 fail THEN
   p3-f @ IF is-close? IF 0 p3-f ! THEN ELSE pre-out THEN ;
( mode 4: range NAME rules... )
: t-range   ([ a n -- ]) tk-i @ dup 1 = IF drop nm-n ! nm-a ! ELSE IF rs read-rule rule-t rs meet
   ELSE drop drop THEN THEN ;
( mode 5: a declaration: items before and after --, then tags after the bar;
  with no --, every token but the first lone bar is a tag )
: t-item    ([ a n -- ]) rule-t read-item rule-t rule, it-tag @ r, ;
: t-out1    ([ a n -- ]) over over opens? IF drop drop fm-item ELSE t-item THEN ;
: t-outs    ([ a n -- ]) over bar-at @ u< IF t-out1 1 nout +! ELSE over bar-at @ = IF drop drop
   ELSE read-tag THEN THEN ;
: t-in1     ([ a n -- ]) over over opens? IF drop drop 24 fail 0 0 fm-open ELSE over over in-name! t-item 1 nin +! THEN ;
: t-typed   ([ a n -- ]) over dash-at @ u< IF t-in1 ELSE over dash-at @ = IF drop drop
   ELSE t-outs THEN THEN ;
: t-untyped ([ a n -- ]) over bar-at @ = IF drop drop ELSE read-tag THEN ;
: t-decl    ([ a n -- ]) fm-on @ IF fm-token ELSE ndash @ IF t-typed ELSE t-untyped THEN THEN ;
: on-token  ([ a n -- ]) tk-mode @ CASE 1 OF t-first ENDOF 2 OF drop drop ENDOF 3 OF pre-tok ENDOF
   4 OF t-range ENDOF 5 OF t-decl ENDOF >r drop drop r> ENDCASE  1 tk-i +! ;

( ---- reading the text ts..te: each token of the kit's to on-token. There
  are fewer tokens than bytes, so the pass count is a bound ---- )
0 16 BUFFER: dt-cx
: scan      ([ mode -- ]) tk-mode ! 0 tk-i !  ts @ te @ over - dt-cx rd-span
   te @ ts @ - FOR dt-cx rd-token WHILE dt-cx rd-tok on-token NEXT ;

( ---- one declaration ---- )
0 VARIABLE cur   0 VARIABLE hd ([ cell ])
: rule=     ([ r s -- f ]) 12 bytes= ;
: rng-add   ([ -- ]) dt-rng @ dup @ 20 * + 4 + >r nm-a @ r@ ! nm-n @ r@ 4 + ! rule-t r> 8 + 12 cmove
   1 dt-rng @ +! ;
: rng-def   ([ -- ]) nm-a @ nm-n @ rng-find dup IF 8 + rule-t rule= 0 = IF 16 fail THEN ELSE drop rng-add THEN ;
: range-decl ([ -- ]) 2 scan tk-i @ 3 u< IF 17 fail ELSE rule-t rule-any 4 scan rng-def THEN ;
: pw-add    ([ r0 -- ]) dt-pw @ dup @ 1 + over ! dup @ 4 * + ! ;
: owned?    ([ -- f ]) cur @ -1 = 0 = ;
: slot      ([ -- a ]) dt-index @ cur @ 4 * + ;
: reg       ([ r0 -- ]) owned? IF slot ! ELSE pw-add THEN ;
: decl      ([ -- ]) owned? IF slot @ IF 13 fail THEN THEN
   dt-here @ dup hd ! reg  12 dt-here +!
   0 ntg ! 0 seen ! 0 pend ! 0 nin ! 0 nout !  0 p3-f ! 0 fm-on !
   te @ bar-at ! te @ bar-end ! 0 ndash !  3 scan  p3-f @ IF 21 fail THEN  1 ndash @ u< IF 15 fail THEN
   5 scan  pend @ IF pkey @ 10 = IF 24 ELSE 8 THEN fail 4 zeros, THEN
   ndash @ IF nin @ nout @ ELSE -1 0 THEN hd @ 4 + ! hd @ !  ntg @ hd @ 8 + ! ;

( ---- the log, one cell at a time ---- )
0 VARIABLE pass   0 VARIABLE ndef   0 VARIABLE skip
: text!     ([ a n -- ]) swap 4 + dup ts ! + te ! ;
: is-range? ([ -- f ]) 0 is-r ! 1 scan is-r @ ;
: note1     ([ -- ]) owned? 0 = IF is-range? IF range-decl THEN THEN ;
: note2     ([ -- ]) owned? IF decl ELSE is-range? 0 = IF decl THEN THEN ;
: note-at   ([ a n -- ]) over dt-log @ - 2 rshift cur-at !  dup 3 + 2 rshift skip !  text!
   pass @ 1 = IF note1 ELSE pass @ 2 = IF note2 THEN THEN ;
: k-def     ([ c -- ]) $fffff and dup cur ! 1 + dup ndef @ u< IF drop ELSE ndef ! THEN ;
: k-cell    ([ a c -- ]) dup 28 rshift CASE 1 OF nip k-def ENDOF 8 OF drop drop -1 cur ! ENDOF
   4 OF drop drop 1 skip ! ENDOF 2 OF $fffffff and note-at ENDOF >r drop drop r> ENDCASE ;
: walk-cell ([ a:cell -- ]) skip @ IF drop -1 skip +! ELSE dup @ k-cell THEN ;
: walk      ([ p -- ]) pass ! -1 cur ! 0 skip ! dt-log @ dt-n @
   FOR ([ x1:cell -- y1 ]) dup walk-cell 4 + NEXT drop ;
: zero-index ([ -- ]) dt-index @ ndef @ FOR ([ x1:cell -- y1 ]) 0 over ! 4 + NEXT drop ;

( pass 0 counts definitions, pass 1 reads RANGE names, pass 2 the rest )
: decl-table ([ -- ]) 0 dt-err ! 0 dt-at ! 0 ndef ! dt-recs @ dt-here !  0 dt-terms @ !
   0 walk zero-index  0 dt-pw @ !  0 dt-rng @ !  1 walk 2 walk ;

( ---- reading the table: for the checkers ----
  record gives definition k's record, or 0 if it has no declaration. A record
  address that isn't a multiple of 4 means the table is malformed: dt-bad is
  set and 0 is given. On the other path the low bits are already 0; clearing
  them changes nothing, and lets Law 4 see the address is aligned. find-tag
  gives the first argument of the record's first tag with this key, and
  whether there was one )
0 VARIABLE dt-bad
: record    ([ k -- r ]) 4 * dt-index @ + @ dup 3 and IF drop 1 dt-bad ! 0 ELSE -4 and THEN ;
: tags      ([ r:cell -- t n ]) dup @ dup -1 = IF drop 0 THEN over 4 + @ + 16 * over + 12 + swap 8 + @ ;
0 VARIABLE tg-key   0 VARIABLE tg-hit   0 VARIABLE tg-arg
: tag-step  ([ t:cell -- ]) dup @ tg-key @ = tg-hit @ 0 = and IF 4 + @ tg-arg ! 1 tg-hit ! ELSE drop THEN ;
: tag-loop  ([ t:cell n -- ]) FOR ([ x1:cell -- y1 ]) dup tag-step 24 + NEXT drop ;
: find-tag  ([ r:cell key -- a f ]) tg-key ! 0 tg-hit ! 0 tg-arg ! dup IF tags tag-loop ELSE drop THEN
   tg-arg @ tg-hit @ ;
