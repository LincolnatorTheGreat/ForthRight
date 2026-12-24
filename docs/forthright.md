# Forthright ForthRight: Control Structures (Draft 0)

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

ForthRight is written **in Forth** and compiled by HALforth. It provides the real `:` and `;`, with `IF ELSE THEN`, the two loops `FOR … NEXT` and `BEGIN … AGAIN` (each with any number of `WHILE` exits, §6e), `CASE`, `RECURSE` and `EXIT`.

**Files:** `forthright.fs` (about 115 definitions) and `test_forthright.py`.

---

## 1. How a definition is compiled

1. **`:`** makes the dictionary entry, reads the stack comment, then **reads the whole body into a list of items**: words, numbers and control words, up to `;`.
2. **Bottom-up emission.** HAL only allows jumps to words that already exist, so the innermost structures are emitted first, as **unnamed helper words**. Each `IF`, `BEGIN` or `FOR` item then records its helper's address.
3. **Every helper is tagged as a part.** Its declaration, sent through `W` by `begin-part`, is `([ | part ])`. Checkers then treat it as inlined into the main word, which follows it (range-law.md §3). The helpers' code is unchanged.
4. **The main word comes last.** It gets its stack comment through `W`, right after `D`.

| Forth | Becomes |
|---|---|
| `IF a ELSE b THEN` with code after it | a called **selector**: `U else-helper  a ;`, with `else-helper = b ;` |
| an `IF … THEN` that ends the word | **inlined** in the main word: `U helper  a ;` |
| …and its `ELSE` part holds `RECURSE` | **turned round**: the test is inverted, so the `ELSE` part stays inline and the `THEN` part becomes the helper |
| `n FOR body NEXT` | a loop helper `" U noop { body } $1 - J self ;`; the word calls it, then drops the count |
| `BEGIN body AGAIN` | a loop helper `body J self ;`, called from the word |
| `WHILE` in a `BEGIN` pass | `U noop`, an exit from the loop helper |
| `WHILE` in a `FOR` pass | `} % U noop {`: the count comes off R, under the flag, for the exit |
| `RECURSE` | `J self` if it's last on its path; otherwise a call to self |
| the word's own name in its body | treated as `RECURSE` |

Example, as `seeHAL` shows it:
```
: ab ([ n -- m ]) dup 0 < IF 0 swap - THEN ;
  →  helper#185 ;
     :ab ( n -- m ) " #0 T U helper#185  #0 % - ;

: sum ([ n -- s ]) 0 swap FOR r@ + NEXT ;
  →  helper ([ | part dec 1 ]) " U noop { Sr + } $1 - J helper ;
     :sum ( n -- s ) $0 % helper _ ;
```

## 2. The rule, as implemented

These are allowed:
- `RECURSE` and `EXIT` in the **inline** branch of an `IF` that ends the word;
- `RECURSE` in its `ELSE` branch, by inverting the test;
- `EXIT` in its `ELSE` branch, since the helper is jumped to, not called, so its return leaves the word.

These are refused, with `?ctl`:
- `RECURSE` or `EXIT` inside an `IF` with code after it, or inside a loop (a loop leaves by `WHILE`);
- `WHILE` outside a loop pass, including inside an `IF` within one;
- a loop closed by the wrong word: `FOR … AGAIN` or `BEGIN … NEXT`;
- `RECURSE` in both branches of one `IF`.

The words in question are reported and then left out.

## 2a. The return stack across control structures

Every branch, CASE arm and loop pass is its own helper word, and HAL makes every word balance its own `{ }`. So:

- **A value saved with `>r` is used and taken back inside the same branch, arm or loop pass.**
- **A value saved before an IF, CASE or loop can't be seen inside it,** only after it: `>r IF … THEN r>` works, `>r IF r@ … THEN r>` doesn't.
- **The whole word takes back everything it saved,** before its end and before `EXIT`.
- **A `FOR` pass starts with the count on R, and the count is read-only.** `r@` reads it, but `r>` may not take it, and so it can't be changed either: `FOR r> 1 + >r NEXT` is refused. That's what makes the pass's `dec 1` witness true by construction (§6e). Inside an `IF` in the pass, the count can't be read, as with any value saved before an IF.
- **At every `WHILE`, the pass has taken back what it saved,** because a jump may not leave anything on R; in a `FOR` pass, only the count is there.

ForthRight counts `>r`, `r>` and `r@` through each definition before emitting it. A definition that breaks the rule is refused with **`?rstack`**, and its dictionary entry is removed, so the name is free and a later use reports `? name`. Before this check, the same mistakes stopped the translator itself (HAL's `{ }` rule), which ended the whole session.

This is stricter than standard Forth, where only `DO … LOOP` limits the return stack, because there IF and loops compile in place. It's the price of keeping every word a single straight-line pass (see design-decisions.md, 2026-11-24). Values that must cross a structure go on the data stack, in a VARIABLE, or in A.

## 3. Written in tail-call style

HALforth only compiles straight-line words, so ForthRight is written the way `law1.hal` is, using two bootstrap words:
- `J0 name`: tail-jump. It's HAL's `J`.
- `U0 name`: jump to `name` if the flag is zero. It's HAL's `U`.

Conditionals are chains of small words, and loops are words that jump back to themselves. ForthRight also uses these HALforth parts, published in the dictionary: `word find number error header decl-text skip-comment compile,`. It adds `' ['] execute lit, ref, char, begin-def decl,`.

**ForthRight is untrusted, like HALforth.** It uses `execute` (HAL `X`) to run immediate words. Only its output is checked.

## 4. Results

**54 behaviour cases pass** (control structures, `HAL:` in §5, constants and variables in §6, `CASE` and `EXIT` in §7–8, declarations, and the return-stack rule in §2a):
- tail and non-tail `IF`, nested `IF/ELSE`, signed and unsigned tests;
- `RECURSE` in either branch, including two-way recursive `fib`: `20 fib` gives 6765;
- `FOR` and `BEGIN … AGAIN` loops, with one and with several `WHILE` exits;
- both refused patterns.

**Laws on the output:**
- **18 user words (including `HAL:` words, constants, variables and `CASE`) plus 22 helper words all pass Stack effects, Max stack depth and Termination** and get certificates. Each user word's effect matches its stack comment, and every one is proven to finish.
- **The HAL-written Stack effects checker agrees** on all of them.

**Termination once caught a real bug in a test word,** an `UNTIL` loop that decremented before testing, so `0 fct` wrapped round to 4,294,967,295 and looped about four billion times. That class of bug is now gone by construction: `UNTIL` no longer exists, and `FOR` tests before it decrements. `: fct ([ n -- f ]) 1 swap FOR r@ * NEXT ;` gives `0 fct` = 1.

**(2026-11-28)** 89 behaviour cases; 22 user words plus 31 helpers pass Stack effects, Max stack depth and Termination; loop declarations and `HLPR:` helpers pass Stack effects, Max stack depth, Termination and Value ranges. Every `FOR` pass carries `dec 1` and Termination confirms measure 1 for each; `BEGIN` loops are sorted into `forever` and `may-end` (§6e).

**One small addition to Termination** was needed for `fib`'s inverted test. It now understands the guard "`(n < c) == 0` was true", meaning n ≥ c.

## 5. `HAL: name ( decl ) words ;HAL`

**A `HAL:` word is built only from inline words** (the primitives, `hal0:` words and other `HAL:` words) **and numbers.** Their raw HAL is joined into the new word's own raw HAL, with numbers written as `#hex` literals.
- **Inlined wherever it's used,** exactly like a `hal0:` word.
- **Also compiled once as a callable word,** so it works at the prompt and its stack comment is checked by Stack effects.
- **A colon word or control word inside the body is an error.**

```
HAL: sum3 ([ a b c -- n ]) + + ;HAL
: avg3 ([ a b c -- n ]) sum3 3 u/mod nip ;      →  avg3 compiles to  + + #3 / N ;   (no call)
HAL: rot ([ a b c -- b c a ]) >r swap r> swap ;HAL    ( inline-only words are fine inside )
```
The tests cover all of these, and the compiled words pass Stack effects, Max stack depth and Termination, with Stack effects confirming each `HAL:` word's stack comment.

**Naming:** `HAL: … ;HAL` for readable HAL in full Forth, and `hal0: … ;hal0` / `hal0-inline:` for raw HAL characters in HALforth. These were renamed from `CODE:` and `c0de:`, since they aren't direct assembly as in a traditional Forth.

## 6. `CONSTANT`, `VARIABLE`, `BUFFER:`

```
42 CONSTANT answer      0 VARIABLE count      0 16 BUFFER: buf
: f ([ -- n ]) answer 1 + ;          →  #2a #1 + ;
: bump ([ -- ]) count @ 1 + count ! ; →  #1151c @ #1 + #1151c ! ;
```
- **Each makes an inline word whose raw HAL is a single literal,** so a constant's value, or a variable's or buffer's address, is compiled straight into the caller with no call.
- **The stack comment `( -- n )` is written for it automatically.** Each also gets a callable copy for the prompt.
- **`VARIABLE` and `BUFFER:` take their memory from data space,** at `here`, aligned to whole cells. `here` only moves up: nothing is ever freed, so there is no heap.
- **Both take their starting value from the stack:** `5 VARIABLE d` starts at 5. `0 16 BUFFER: buf` fills all 16 bytes' cells with 0, so the stack picture is `( v n -- )`. Making sure the right value is there is the programmer's job. With nothing on the stack, it's a stack underflow. Once prompt lines are checked, Stack effects will report it before the line runs. This differs from standard Forth, where `VARIABLE` takes nothing and `BUFFER:` takes only a size.
- **They take an optional list of memory rules** for Value ranges, in parentheses after the name: `5 VARIABLE d ([ 1..10 ])`, `0 8 BUFFER: ptrs ([ cell ])`. See §6a.
- **Written with ForthRight's own `:`.** These are the first ForthRight words that don't need the tail-call bootstrap style.

**Note for Memory safety:** a buffer's *size* isn't recorded anywhere a checker can see yet. Memory safety will need that, probably as a region table kept alongside the dictionary.

## 6a. Memory invariants: `holds`, `starts`, and rules on VARIABLE and BUFFER:

These are built in layers, each from the one below (range-law.md §4):

```
holds        ( a n rule-addr rule-len -- )   base: record a rule, as text, for every cell of a region
starts       ( a n v -- )                    base: fill every cell with v, and record it as the start
holds-range  ( a n lo hi -- )                built on holds: the rule lo..hi
holds-cell   ( a n -- )                      built on holds: the rule cell, meaning a multiple of 4
var,         ( n -- a )                      allot n bytes, name them from the input; the address
v n BUFFER: x ([ rules ])                       allot, fill with v, record the start, then the optional rules
v VARIABLE x ([ rules ])                        is  4 BUFFER:
: FLAG ([ f -- ]) >r 4 var, dup 4 r> starts 4 0 1 holds-range ;     user-built typed variable
1 FLAG ready?                                 starts at 1; 2 FLAG x is rejected by Value ranges
```

- **Each rule and each start becomes an unnamed word** whose declaration is the checker's form, `-- @$first..$last:rule` or `-- @$first..$last:=$v`. It's never called. The checker reads it from the log.
- **The compiler never interprets a rule's text.** A new kind of rule, such as a secrecy tag for Constant time, needs only checker support.
- **The optional list needs a peek at the next token.** HALforth gained one base feature for that, **unread**: a flag at `#70040` that makes the next `word` give back the token already read. ForthRight's `unread` sets it. If the token after a VARIABLE's name isn't `(`, it's unread and the interpreter handles it as usual.
- **The starting value always comes from the stack.** Every VARIABLE and BUFFER: records one, so any rule added later, by `holds` or a user's defining word, already has a start to check.

## 6b. Declarations, `[ … ]` and `LITERAL`

- **A declaration is `([ … ])`, and `( … )` is only a comment.** `: f ([ a b -- c ]) + ;`. The rules after a VARIABLE or BUFFER: name use the same brackets: `5 VARIABLE d ([ 1..10 ])`.
- **At top level, `([ … ])` is a program-wide declaration.** The word `([` reads the text and records it with `W` while no definition is open. `holds` and `starts` record memory rules this way, so there are no fake words in the log any more.
- **`[ … ]` inside a definition runs its words while compiling,** and `LITERAL` compiles the number on the stack, as in standard Forth: `: f ([ -- n ]) [ 3 4 * ] LITERAL 1 + ;` compiles `#c #1 + ;`. `[` loops over tokens up to `]` and hands each to HALforth's `interpret`.

## 6c. `RANGE` and typed declarations

```
RANGE u32 ([ 0..$ffffffff ])      RANGE i8 ([ -128..+127 ])      RANGE ptr ([ 0..$ffffffff cell ])
: shl ([ x:u32 n:0..31 -- y:u32 ]) lshift ;
: fact ([ n -- n! | rec 13 ]) … ;
```
- **`RANGE name ([ rules ])` records the program-wide declaration `range name rules`.** It copies the text and never reads it; the checker resolves the name wherever it's used.
- **The rules on items, and the tags after `|`, are copied by `:` like any declaration.** At run time `shl` is just `L< ;`: typing costs nothing.

## 6d. `POSTPONE` and `POSTPONE: … ;POSTPONE`: new structure words

**The standard Forth way to write a new structure word as an expansion of existing ones.** Inside a definition, `POSTPONE x` compiles code that, when the definition runs, adds `x` to whatever definition is being compiled at that moment:
- **an ordinary word** is called there;
- **a structure word** such as `FOR`, `IF` or `NEXT` takes its place in that definition's structure;
- **an immediate word** is called there, instead of now.

**`POSTPONE: … ;POSTPONE` does it for every token up to `;POSTPONE`,** so you don't write `POSTPONE` before each one. A number there is compiled as a literal, and comments are skipped.

```
: TIMES     ([ -- ]) POSTPONE: FOR ;POSTPONE ; immediate
: END-TIMES ([ -- ]) POSTPONE: NEXT ;POSTPONE ; immediate
: dots ([ n -- ]) TIMES 46 emit END-TIMES ;          3 dots  →  ...
```

- **`POSTPONE ;` is refused:** ending some other definition from inside a structure word would leave ForthRight's item list in an unknown state.
- **A postponed word must exist when the structure word is defined,** as in standard Forth.
- **How it works:** it compiles `v k add`, which adds the item (value v, kind k) to the item list of the definition being read when the structure word runs. ForthRight then builds helpers for those items exactly as if they'd been typed.
- **Nothing new to trust:** the words it produces are compiled and checked like any others. `dots` and its helpers pass Stack effects, Max stack depth and Termination, and Termination proves its loop ends.
- ForthRight also gains `1+` and `1-`, as `HAL:` words.

## 6e. The two loops: `FOR … NEXT` and `BEGIN … AGAIN` (2026-11-27)

There are exactly two kinds of loop (design-decisions.md, 2026-11-27). Both are ForthRight's own primitive structures, not expansions of each other.

**Iterative: `n FOR pass NEXT`.** Runs the pass n times; `0` runs none.
- One loop word: `" U noop { pass } $1 - J self ;`. The count is tested on the data stack, then sits on the return stack for the pass, so the pass has the data stack to itself and `r@` reads n down to 1. The caller drops the count the loop word leaves.
- **The count is read-only** (§2a), so every pass shrinks it by exactly 1. ForthRight tags the loop word `([ | part dec 1 ])`: its witness for Termination, true by construction, which Termination checks.
- **Early exits:** any number of `WHILE`s in the pass. Each compiles to `} % U noop {`: the count comes off R, under the flag; a zero flag leaves the loop with the count on the stack (dropped by the caller as at the normal end), and otherwise the count goes back. "Until" is `flag 0= WHILE`.
- Every iterative loop descends from `FOR`. `BEGIN … UNTIL` and `BEGIN … WHILE … REPEAT` are gone; a loop that once used them with a counter is a `FOR`.

**Forever: `BEGIN pass AGAIN`.** For control loops and anything that waits on the outside world.
- One loop word: `pass J self ;`. Each `WHILE` is `U noop`, an exit.
- With no `WHILE`, ForthRight tags the loop word `forever`: it never returns. With one or more, `may-end`: it may run forever, but if it returns, it does so with its declared effect.
- **What's proven:** each pass balances, and at every `WHILE` the stack is as it was at `BEGIN` (Stack effects sees the exits and the jump back agree), so the loop leaves the stack as it found it however many passes run. Each pass's depth is bounded (Max stack depth). Termination doesn't claim the loop ends; see termination-law.md.
- **Named words declare it too.** A word containing a `may-end` loop must itself say `may-end` (or `forever` if it can't return); Termination checks the claim, and the tag spreads to callers. If Termination can show a `may-end` loop ends anyway (a countdown written with `BEGIN`), the word counts as ending, and its tag is just a weaker claim than needed.

```
: upto ([ n -- ]) FOR r@ 3 = 0 = WHILE 42 emit NEXT ;            6 upto  →  ***
: wait ([ -- | may-end ]) BEGIN key 113 = 0 = WHILE AGAIN ;        waits for q
: main ([ -- | forever ]) BEGIN poll act AGAIN ;
```

The study behind `FOR` is for-next-study.md.

**Loop declarations: the loop's witness (2026-11-28).** Right after `FOR` or `BEGIN`, in the usual form, describing one pass as if it were a word: the data stack at the top of the pass, and what the loop leaves.
```
: sum ([ n -- s ]) 0 swap FOR ([ s:0..100 -- s ]) r@ + NEXT ;
: cd2 ([ n -- ]) BEGIN ([ | dec 1 ]) dup WHILE 1 - AGAIN drop ;     proven to end: no may-end
: wq ([ -- | may-end ]) BEGIN ([ | A:cell ]) key 113 = 0 = WHILE AGAIN ;
```
- **The loop helper's declaration is made from it.** In a FOR the count isn't written: ForthRight adds `count` on both sides, on top, with `dec 1`. Every loop gets `part`, and a BEGIN loop also gets `forever` or `may-end`. `sum`'s helper declares `s:0..100 count -- s count | part dec 1`.
- **The rules are copied, never read.** ForthRight only finds the `--` and the lone `|` to add its own items and tags.
- **Stack effects checks the effect;** Value ranges checks the invariant where the loop is entered and at every jump back (range-law.md).
- **Kept apart from the word's own declaration:** the word's declaration is saved at `:` time, since reading a loop's reuses the same buffer.
- A loop made by a POSTPONE word (`TIMES`) can't take a declaration yet.

## 6f. `HLPR: … ;HLPR`, `JUMP` and `0JUMP` (2026-11-28)

**A helper word written by hand,** as a part of the next named definition (metaprogramming layer 2, design-decisions.md 2026-11-25):
```
: zap ([ n -- ]) drop ;
HLPR: st-h ([ n -- | dec 1 ]) dup 0JUMP zap 42 emit 1 - JUMP st-h ;HLPR
: stars ([ n -- ]) st-h ;                     3 stars  →  ***
HLPR: sq ([ n:..$ffff -- n ]) dup * ;HLPR
: f ([ n -- n ]) $ff and sq 1 + ;              sq is unknown after f
: g ([ n -- n ]) 1 + JUMP f ;                  a tail call
```
- **`JUMP name` and `0JUMP name`** are HAL's `J` and `U`: jump to a word, or jump if the flag is zero. The word's own name means itself, so a helper's loop is `JUMP` to itself.
- **Where a jump may be:** wherever `EXIT` may be, that is the word itself and the ELSE part of a tail IF. A jump from a called branch or a loop pass would land back in its parent, so it's refused with `?ctl`. The return stack must be taken back before a jump, as at `EXIT` (`?rstack`).
- **Targets:** a helper of the same group, the word itself, or any earlier named word.
- **A helper's declaration gets the tag `part`,** and holds its witnesses: `dec 1` for a loop, input rules for its invariant or contract. It's flagged 32 in the dictionary, and unlinked when its parent definition ends, so its name is free again.
- **The next definition must be its parent,** since a part's parent is the next definition that isn't one: no CONSTANT, VARIABLE or `HAL:` word in between.
- **Checked like ForthRight's own helpers:** a helper that loops is checked once from its declaration; one that doesn't is checked inline in its parent. `sq`'s rule is checked where `f` calls it.


## 6g. Vocabularies: `ROW:`, `,` and `>row` (2026-12-23)

```
MODULE tag-words
ROW: rec 1 , 1 ,   ROW: dec 2 , 1 ,   ROW: forever 3 , 0 ,
END-MODULE
tag-words 4 + @ CONSTANT tag-root
: kw-tag ([ a n -- ]) tag-root rd-look dup IF >row kw-hit ELSE drop 7 fail THEN ;
```
- **A vocabulary is a module of named rows.** `ROW: name` makes an entry with no code and exports it; the cells laid down after it with `,` are its row. In memory, the row starts at the first whole cell after the entry's name, so `>row ( en -- a )` is one line of arithmetic: `-4 and dup 20 + @ + 27 + -4 and` (the first mask changes nothing for a real entry, and lets Value ranges see the read is aligned).
- **A reader finds a token in the vocabulary's tree** (the module descriptor's +4) with `rd-look`, and reads the row with `>row`. That's the classic `CREATE … ,` shape. The difference: the action isn't stored in the entry (no `DOES>`); it belongs to the reader, so one reader serves the whole vocabulary.
- **A row's entry can't be run.** Its code address is 0, so the interpreter reports `? name`. Nothing about a vocabulary goes in the log except the module notes: it's data, read by its reader.
- **Apply `>row` where the entry is known not to be 0,** as above, and pass the row straight on: Value ranges then knows it's a whole cell. A `cell` result can't be 0, so a finder that returned "a row or 0" couldn't declare one.
- **A vocabulary is never imported.** Its names would shadow ordinary words, such as `+` in the formula vocabulary.
- `,` is `4 allot !`. `allot` now declares that its result is a whole cell, which it always was.

## 6h. Tags and wrapping on purpose: `+%`, `-%`, `*%` (2026-12-23)

```
: area ([ w:u32:..1000 h:u32:..1000 -- a:u32 ]) * ;     exact: proven to fit
: hash ([ h c -- h ]) swap 31 *% +% ;                    untagged: a machine word
```
- **Tags decide.** `+ - *` on a tagged number (`u32 s32 addr flag char`) must give the true result in its reading, or the word is refused. On an untagged value, a machine word, they wrap as the hardware does.
- `+%` is `um+ nip`, `*%` is `um* nip`, and `-%` is `swap invert um+ nip invert`: each keeps the whole result and drops the high part, so the wrap is plain in the HAL. Use them for a tagged value that should wrap; the result is untagged.

## 6i. Errors and guards (2026-12-23)

- **Errors count up:** HALforth's at $70010, the compiler's at $7100c.
- **A definition whose reading adds an error is abandoned:** its name is unlinked and nothing is emitted. One whose emitting adds an error loses its name the same way. The log keeps what was emitted, since the log is the record and is never rewound, but nothing can call it by name.
- **Structure is checked after reading, before emitting:** each `IF BEGIN FOR CASE` has its own closer, and no `THEN AGAIN NEXT ENDCASE ELSE WHILE OF ENDOF` stands outside one.
- **Misused words report instead of crashing:** `'` of an unknown name; `IMPORT`, `REEXPORT` and `UNLOAD` of something that isn't a module (found by its name entry on the module list, never by running the name); importing a module that hasn't ended, which includes itself; `END-MODULE` with no module open; `export` with nothing defined since `MODULE` or `END-MODULE`; a `ROW:` entry used in a definition, or compiled by any other path.
- A duplicate name is reported, and the second definition is abandoned. Defining words other than `:` and `HLPR:` still make the duplicate entry after the report; the error count marks the build as failed.

## 6j. The log reader: module `logs` (2026-12-24)

The emission log's kinds are declared once, for every checker written in Forthright. The log is a run of items. Each starts with a head cell: its kind in the top 4 bits (1 DEF, 2 NOTE, 3 OP, 4 LIT, 5 CALL, 6 TJ, 7 TJZ, 8 END, 9 ADDR) and a payload below. A LIT head is followed by one value cell, and a NOTE head by its text, the payload's bytes rounded up to cells.

| Word | Effect | |
|---|---|---|
| `lg-start` | `( -- )` | before a walk |
| `lg-item` | `( a -- pay kind )` | call on each cell in turn: a head gives its payload and kind, a cell inside an item gives kind 0 |
| `lg-ok` | `( -- f )` | every head was a known kind, and the log didn't end inside an item |
| `lg-index` | `( log n tab -- nd )` | writes each definition's DEF head address, then the log's end |
| `lg-def@` | `( k -- a )` | from that index: definitions j..k are the span `j lg-def@` to `k+1 lg-def@` |

A walk is a `FOR` over the log's cells that calls `lg-item` on each and acts on the kind, as decl.fs's `walk` and parts.fs's `check-refs` do. parts.fs adds the group reader, `gr-span ( s -- a0 a1 p )`: given a group's first definition, its span in the log and its parent. The next group starts at p+1.

## 7. `CASE … OF … ENDOF … ENDCASE`

```
: cls ([ n -- c ]) CASE 1 OF 100 ENDOF 2 OF 200 ENDOF 2 3 + OF 500 ENDOF 999 swap ENDCASE ;
```
This is standard Forth semantics:
- `x OF` compares the selector with x, which may be computed (`2 3 + OF`). On a match it drops the selector and runs the arm.
- Code before `ENDCASE` is the default, and sees the selector.
- `ENDCASE` drops the selector.

**How it compiles: a flat chain.** Each arm becomes one word: `" <test> = U next-arm  _ <body> ;`. On a mismatch it **tail-jumps** to the next arm; on a match it drops the selector and runs the body. The default arm is `<default> _ ;`. They're emitted default first, then the arms last to first, so every jump goes to a word that already exists. The word **calls** the first arm, or **jumps** to it when the `CASE` ends the word. So there's one call into the chain however many arms it has.

**Measured against the same 8-way dispatch written as nested `IF … ELSE IF …`,** timing the word alone:

| | Words | Ops in code | Steps, 1st arm | 4th arm | 8th arm | default | Return-stack use |
|---|---|---|---|---|---|---|---|
| nested `IF` chain | 17 | 77 | 11 | 29 | 53 | 53 | grows by 1 per level, up to +8 |
| `CASE` | 10 | 64 | 11 | 23 | 39 | 40 | **always +1** |

**Rules:**
- Arms can hold `IF`s, loops and nested `CASE`s.
- `EXIT` inside an arm is allowed when the `CASE` ends the word, because the arms are then reached by jumps, not calls.
- `RECURSE` inside a `CASE` is refused, as inside any helper.

**In use:** the Max stack depth checker's cell dispatcher was rewritten with `CASE`. Its worst-case return-stack need dropped from **19 to 12 cells**, it uses 7 fewer helper words, and its cross-check against Python gives identical results.

## 8. Fix: `EXIT`

`EXIT` used to compile to HAL's `;`. But `;` also *ends the definition*, so any code after an `EXIT` broke. HAL has no "return in the middle of a word". Instead, `EXIT` now compiles to a **tail-jump to `noop`**, an empty word, which returns straight to the caller. Tests now cover `EXIT` in either branch of a tail `IF`, and in a tail `CASE` arm. Before, only the refused case had been tested.

## 9. Not yet

- **Guard clauses** (`… IF EXIT THEN rest`) are refused under the rule. One way to allow them: the compiler rewrites them as `IF ELSE rest THEN`, and compiles tail-else helpers with the same tail analysis as the main word, so chains of guards work too.
- **`import`.**
- **Tail calls to other words** (a final call becoming a jump) are done for `RECURSE` only so far.
