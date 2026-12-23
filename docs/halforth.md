# Forthright HALforth: the Bootstrap Compiler (Draft 0)

HALforth is the **only hand-written HAL in the Forth system**. It's a deliberately tiny Forth interpreter and compiler. Everything else, starting with every primitive, is Forth source that HALforth reads after itself, from the same input stream.

**Files:**
- `halforth.hal`: the compiler
- `prims.fs`: the primitives
- `forth_harness.py`: runs Forth source inside the HAL model and hands the compiled words to the checkers
- `test_halforth.py`: the tests

---

## 1. What it knows

| Word | Meaning |
|---|---|
| `:0 name ([ decl ]) words ;0` | a colon definition. **Straight-line only**: control structures come later, in ForthRight. |
| `hal0: name ([ decl ]) raw-HAL ;hal0` | a word written in raw HAL characters. It's **inlined at every use**, and also compiled once as a callable word, so it can run at the prompt. |
| `hal0-inline: name ([ decl ]) raw-HAL ;hal0` | **inline only**, for `>r r> r@`. On its own, such a word would unbalance the return stack, which the translator rightly refuses. Using one at the prompt is reported as an error. |
| `immediate` | marks the newest word to run while compiling. That's how ForthRight's control structures will be written. |
| `( … )` | comment |
| numbers | decimal `42`, hex `$2a`, negative `-7` |

**Every definition must have a declaration,** written `([ a b -- c ])` right after the name. HALforth attaches its text to the new word's log record with `W`, the translator's run-time declaration operation, so the law checkers see it exactly as they would a HAL `:c ([ … ])`. A plain `( … )` is only a comment. A missing declaration, or a name already in use, is reported, and HALforth carries on.

**Also published for ForthRight:** `interpret`, HALforth's handler for one token: run a word, push a number, skip a comment. ForthRight's `[ … ]` uses it.

**Errors** print `? token` and set an error flag. There are no exceptions, as decided in the Forth design.

## 2. How it works

| Part | How |
|---|---|
| Tokenizer | reads one character at a time with `I`. Blank = space, tab, CR, LF. The end of input sets a flag. |
| Dictionary | a linked list of entries in data space, laid down at `here`, the data-space pointer. An entry holds: link, code address, flags (immediate, inline, inline-only), raw HAL text address and length, name. Lookup is a linear search, newest first. |
| Numbers | built without branches from `select`. A digit's value is computed for each possible base in one pass. |
| Interpreting a word | runs it with `X`. A number is pushed. |
| Compiling a word | a normal word gets a call (`Z`). An inline word has its raw HAL **replayed** into the definition through `` ` ``, with `#hex` turned into `C` literals. An immediate word runs. A number is compiled with `C`. |
| unread | a flag at `#70040`: when set, the next `word` gives back the token already in the buffer instead of reading a new one. It's how ForthRight peeks at the next token, used for the optional rule list after a VARIABLE or BUFFER: name. |
| Built-in words | `:0 ;0 hal0: hal0-inline: immediate` are HAL words entered into the Forth dictionary at start-up. The start-up code reads their names straight from the input stream, so there's no string table. |

**Size:** 64 words and about 1,580 characters of HAL, plus comments. That's comparable to the Stack effects checker.

**HALforth is untrusted, by design.** It uses `X`, which Stack effects can't check yet, so HALforth's own words aren't certified. That's fine: it's the compiler, and only its **output** is trusted, after checking.

## 3. The primitives, `prims.fs`

**Since 2026-11-24:** HALforth's own HAL is spelled with the prefix tables, and its word names are two characters (`vv`, `ww`, …; the old single lowercase names doubled). 9 new primitives: `depth um/mod rotl rotr clz w@ w! c@a+ c!a+`.

There are 35 primitives, one per HAL operation, named as in standard Forth: `dup drop swap over nip >r r> r@ + - * um* um+ u/mod and or xor invert lshift rshift arshift = u< < select @ ! c@ c! >a a> @a+ !a+ key emit`. Each has a stack comment, so **each primitive's declaration is itself checked by Stack effects**: the callable copy has to match it.

## 4. Results

The tests cover:
- the interpreter: numbers in all three forms, comments, unknown words;
- every primitive, run directly, including signed vs unsigned compare;
- colon definitions: nesting, inlining, and `>r r@ r>` balancing inside a word;
- the errors: a duplicate name, and a missing stack comment;
- an **immediate word** that compiles a literal into the word being defined.

**Laws on compiled Forth:**
- **Stack effects, Max stack depth and Termination:** for example `:0 hyp2 ( a b c -- f ) >r sumsq r> sq = ;0`, where `3 4 5 hyp2` gives true. All 48 compiled Forth words pass Stack effects, Max stack depth and Termination, primitives included (35 at first, 44 since the new HAL operations), and every effect matches its declaration. All get certificates.
- **A wrong stack comment is caught**, with the Forth name: `sq: declared ( 1 -- 2 ) but body does ( 1 -- 1 )`.
- **The HAL-written Stack effects checker agrees with the Python one on every compiled Forth word.** That's the first time the HAL checker has checked code produced by a compiler.

## 5. Next: ForthRight

In Forth, compiled by HALforth:
- **the real `:` and `;`**, which read a whole definition before emitting it;
- **`IF ELSE THEN`, `BEGIN UNTIL`, `BEGIN WHILE REPEAT`, `RECURSE`, `EXIT`**, compiled bottom-up into helper words (`forth-design.md` §5);
- **`HAL: … ;HAL`**, mnemonic HAL words. This is nearly free: a definition made only of inlined primitives is already straight-line HAL;
- `CONSTANT`, `BUFFER:`, `import`.

## The dictionary: a crit-bit tree over a creation-order list (2026-12-19)

Words stay on the classic linked list, newest first, which is the creation history. A crit-bit tree over the names' bits, rooted at `v 48`, finds them:
- **Nodes:** each internal node is three cells (bit position, child for 0, child for 1), stored in the three cells just before the entry whose arrival made it.
- **Links:** a child link with its low bit set is a leaf, meaning an entry.
- **Bits:** bit p of a name is bit 7 − p mod 8 of byte p / 8, most significant first; bytes past a name's end are 0.

**Lookup (`find`):** one walk down the tree, testing one bit of the token per node, then one whole-name comparison at the leaf.

**Insert (`kk` → `qc`):**
1. Walk the new name to a leaf.
2. Find the first bit where the two names differ (`q7` finds the byte, `q8` the bit).
3. Splice a node testing that bit in where it belongs.

Exactly one existing link changes.

**Shadowing:** a name defined again takes over the leaf. The new entry keeps the older one in its node cells (−c), with 0 at −8 to mark it; no real child link is 0.

**`unlink` and `relink`,** published for ForthRight, take the newest entry off the list and out of the tree, or put an entry back on top of both. A tree's shape depends only on its set of names, so taking out the newest entry gives exactly the tree from before it arrived: its own node is its leaf's parent, and those cells are free again. ForthRight's `free-hlpr` (unlink the definition, then its helpers, then relink the definition) and its error path both use them, always newest first.

**Effect:** compiling ForthRight took 20.2 million HAL operations and now takes 6.9 million. Adding decl.fs went from 52.7 to 18.8 million. Lookup was about 70% of compile time and is now about 17%; most of the rest is ForthRight's scanning for matching control words.

**Tested by `test_dictionary.py`:** the tree in memory must equal a Python reference crit-bit tree of the names on the list, node for node, and every leaf must be the newest entry of its name. It's checked for ForthRight, with decl.fs, after helpers are unlinked, after a failed definition, and with shadowing.

A name defined twice is still reported (`? name`), and the new entry shadows the old. decl.fs once redefined ForthRight's `rt` and `rb`, and law2.fs decl.fs's `sr`; all three were renamed (2026-12-19), so the system loads with no errors.

## 2026-12-23: HALforth hands tr.hal its dictionary

At its last line, HALforth stores its own lookup and bind routines (`tq`, `tb`) in SYSVARS `+10` and `+14`, then starts its outer interpreter. From then on, any raw HAL that tr.hal reads finds names in HALforth's dictionary, read up to a blank, and HALforth's two-letter HAL names stay private. The outer interpreter is published as `halforth`, so a harness restarts it by sending ` halforth ` rather than the private ` aa `.
