( formula.fs -- the formula reader [stage F5]. See run-design.md.

  A formula, [ ... ] in a declaration, is Forth in names: the inputs'
  names, A, numbers, and the operations of the vocabulary below. decl.fs
  only marks where each one is: an output item holds the first byte after
  its [, the address of its ], -1, and t, the start of the declaration's
  text; a dec [ ] or where [ ] tag holds start end t as its arguments. This
  reads each formula into the run's nodes [nodes.fs]: an input name
  pushes that input's node, numbered from 0 at the top as at a word's
  start, A the A node, a number a constant, and an operation runs the
  run's step alone, with no precondition. Nothing is executed. Using a
  formula still needs Law 8: the checkers refuse it.

  The input names are read again from the text: the tokens before the
  first --, unless a | or a formula comes first; then there are none. An
  input named like a formula word is refused, so a name means one thing.
  Inputs are read untyped, 0..$ffffffff: a formula is read, not checked
  against the inputs' rules.

  fo-all reads every formula in the table, after decl-table: fo-err, fo-at,
  the first error in log order and its declaration's log cell, or 0. The
  codes are decl.fs's: 2 a number outside 32 bits, 22 a token that is no
  name, number or operation, 23 not exactly one value left, or more than 32
  at once, 27 an input named like a formula word, 28 no room in the run.
  decl_table.py's formulas is the reference.                               )

( the vocabulary: each row, the operation's opcode; its row in the op table
  gives how many values it takes )
MODULE formula-words
ROW: + 8 ,   ROW: - 9 ,   ROW: * 10 ,   ROW: and 14 ,   ROW: or 15 ,   ROW: xor 16 ,
ROW: invert 17 ,   ROW: lshift 18 ,   ROW: rshift 19 ,   ROW: arshift 20 ,   ROW: = 21 ,
ROW: u< 22 ,   ROW: < 23 ,   ROW: select 24 ,
END-MODULE
formula-words 4 + @ CONSTANT fop-root

MODULE formula
IMPORT reader
IMPORT nodes

0 VARIABLE fo-err export   0 VARIABLE fo-at export
( this formula's first error, and how many values it holds )
0 VARIABLE fo-code   0 VARIABLE fo-d
: fo-fail  ([ code -- ]) fo-code @ IF drop ELSE fo-code ! THEN ;
: fop-find ([ a n -- en ]) fop-root rd-look ;
: fo-a?    ([ a n -- f ]) 1 = IF c@ 65 = ELSE drop 0 THEN ;

( ---- the input names, into decl.fs's in-names: the declaration's text is
  the log's NOTE, its length in the cell before t ---- )
0 16 BUFFER: fo-cx   0 VARIABLE fo-done   0 VARIABLE fo-dash
: fo-name  ([ a n -- ]) over over is-dd? IF drop drop 1 fo-dash ! 1 fo-done ! ELSE
   over over is-bar? >r over over opens? r> or IF drop drop 1 fo-done ! ELSE in-name! 1 nin +! THEN THEN ;
: fo-len   ([ t -- n ]) 4 - -4 and @ $fffffff and ;
: fo-names ([ t -- ]) 0 nin ! 0 fo-done ! 0 fo-dash !  dup fo-len dup >r fo-cx rd-span
   r> FOR fo-cx rd-token fo-done @ 0 = and WHILE fo-cx rd-tok fo-name NEXT
   fo-dash @ 0 = IF 0 nin ! THEN ;
( an input named like a formula word; a bare rule has no name )
: fo-bad?  ([ a n -- f ]) dup IF over over fop-find IF drop drop 1 ELSE fo-a? THEN ELSE drop drop 0 THEN ;
: fo-check ([ -- ]) n-names FOR n-names r@ - in-slot dup @ swap 4 + @ fo-bad? IF 27 fo-fail THEN NEXT ;

( ---- the tokens: each pushes one node, or runs one step ---- )
: fo-room? ([ -- f ]) fo-d @ 32 u< dup 0 = IF 23 fo-fail THEN ;
: fo-in1   ([ k -- ]) nin @ 1 - swap - >r 0 -1 0 0 r> rn-input 1 fo-d +! ;
: fo-in    ([ k -- ]) fo-room? IF fo-in1 ELSE drop THEN ;
: fo-reg   ([ -- ]) fo-room? IF areg@ push 1 fo-d +! THEN ;
: fo-lit   ([ v -- ]) fo-room? IF rn-lit 1 fo-d +! ELSE drop THEN ;
: fo-takes ([ op -- k ]) 63 and op-row 4 + @ ;
: fo-op1   ([ op -- ]) dup fo-takes 1 - 0 swap - fo-d +!  row! step ;
: fo-op    ([ op -- ]) dup fo-takes fo-d @ swap u< IF drop 23 fo-fail ELSE fo-op1 THEN ;
: fo-num   ([ a n -- ]) rd-number dup IF nip nip 2 = IF 2 ELSE 22 THEN fo-fail
   ELSE drop 2 = IF 0 swap - THEN fo-lit THEN ;
: fo-word  ([ a n -- ]) over over nm-find IF nip nip fo-in ELSE drop
   over over fo-a? IF drop drop fo-reg ELSE
   over over fop-find dup IF nip nip >row @ fo-op ELSE drop fo-num THEN THEN THEN ;

( ---- one formula: start end t ---- )
: fo-toks  ([ a n -- ]) dup >r fo-cx rd-span  0 fo-d !  64 nd-start  0 rn-err ! 0 nd-err !
   r> FOR fo-cx rd-token fo-code @ 0 = and WHILE fo-cx rd-tok fo-word NEXT ;
: fo-end   ([ -- ]) rn-err @ nd-err @ or IF 28 fo-fail ELSE fo-d @ 1 = 0 = IF 23 fo-fail THEN THEN ;
: fo-read  ([ start end t -- ]) 0 fo-code !  fo-names fo-check  over -
   fo-code @ IF drop drop ELSE fo-toks fo-code @ 0 = IF fo-end THEN THEN ; export

( the first error in log order: the smallest log cell; within one
  declaration, the first found )
: fo-note  ([ t -- ]) fo-code @ IF 4 - dt-log @ - 2 rshift
   dup fo-at @ u< fo-err @ 0 = or IF fo-at ! fo-code @ fo-err ! ELSE drop THEN ELSE drop THEN ;
: fo-go    ([ start end t -- ]) dup >r fo-read r> fo-note ;
( an output item: start end -1 t; a dec [ ] or where [ ] tag: key start end t )
: fo-item  ([ a:cell -- ]) dup 8 + @ -1 = IF dup @ swap dup 4 + @ swap 12 + @ fo-go ELSE drop THEN ;
: fo-tag   ([ a:cell -- ]) dup @ dup 10 = swap 11 = or IF dup 4 + @ swap dup 8 + @ swap 12 + @ fo-go ELSE drop THEN ;
: fo-items ([ r:cell -- n ]) dup @ dup -1 = IF drop 0 THEN swap 4 + @ + ;
: fo-rec   ([ r -- ]) -4 and dup IF dup fo-items over 12 + swap FOR ([ x1:cell -- y1 ]) dup fo-item 16 + NEXT drop
   tags FOR ([ x1:cell -- y1 ]) dup fo-tag 24 + NEXT drop ELSE drop THEN ;
: fo-all   ([ -- ]) 0 fo-err ! 0 fo-at !  ndef @ dup FOR dup r@ - record fo-rec NEXT drop
   dt-pw @ -4 and dup @ FOR dup r@ 4 * + -4 and @ fo-rec NEXT drop ; export
END-MODULE
