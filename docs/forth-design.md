# Forthright: Base Forth Design (Draft 0)

**Forthright** is the name of this Forth.

The goal is a **simple base Forth** with the law checkers and the Bend-like proof checker layered on top **as libraries**. The focus is functional code with predictable behaviour, bound by stated laws. Mathematical proof is possible as a side effect but isn't the target; that's Lean's job.

---

## 1. Principles

1. **The compiler checks nothing.** It's an untrusted text-to-HAL translator. Types, laws and proofs are libraries that read the emission log and issue certificates. A compiler bug can only produce code that fails checking.
2. **Smallest possible HAL part.** Only what can't be written in Forth is hand-written in HAL. Everything else is Forth, compiled by the stage before it.
3. **Values are plain 32-bit cells at run time.** Types exist only in declarations and are checked statically, so they cost nothing at run time.
4. **First-order in the checked base.** No code-as-values in checked programs yet. The syntax is reserved, and typed references come later as Typed execution tokens.
5. **Laws are equations first.** A claim plus a proof by rewriting and induction. Before/after conditions on state come later.

## 2. Decisions so far

| # | Decision |
|---|---|
| 1 | **Every word must have a declaration**, which is its stack effect and its types: `: sq ([ n -- n2 ]) dup * ;`, `: shl ([ x:u32 n:0..31 -- y:u32 ]) lshift ;`. A missing declaration is a compile error. `( … )` is only ever a comment. (Changed 2026-11-24: declarations used to be the stack comment.) |
| 2 | **Names are unique** within a module (tentative). Laws refer to words by name, so a name must mean exactly one word. Identity is the content hash anyway; names are labels. |
| 3 | **Code as values: not in the checked base.** The interactive interpreter still runs typed-in words internally, but it's a development tool, not checked code. |
| 4 | **Laws are equations between pieces of code**, proven by rewrite steps and induction. Termination's measures supply the induction. |

## 3. Layers

| Layer | Written in | Contents |
|---|---|---|
| 0 HAL | native, per port | done |
| 1 HALforth | **HAL, by hand** (**built**, see `halforth.md`) | tokenizer, number parsing, dictionary, `:0` `;0` for **straight-line** definitions, `hal0: … ;hal0` (raw-HAL words, inlined, and also callable), `hal0-inline:` (inline only, for `>r r> r@`), `( )` comments, `immediate`. **No primitive table:** primitives are `hal0:` words in `prims.fs`. |
| 2 ForthRight | **Forth**, compiled by HALforth (**control structures built**, see `forthright.md`) | `IF ELSE THEN`, `BEGIN UNTIL`, `BEGIN WHILE REPEAT`, `RECURSE`, `EXIT`, `CONSTANT`, `BUFFER:`. These are written as immediate words, as in classic Forth. |
| 3 Libraries | Forth | strings, sane floats, SHA-256, … |
| 4 Laws | Forth | the law checkers reading the log; certificates |
| 5 Proof checker | Forth | `LAW:`, `PROOF:`, the rewrite kernel |

HALforth is the only new hand-written HAL. Control structures are ordinary Forth code that uses the translator-access characters (`D C Z` `` ` ``), so they need no special support in HAL.

## 4. Base vocabulary

**Primitives:** each compiles inline to one HAL operation: a single character, or a prefix and one character (hal-underlayer-spec §5).

| Forth | HAL | Forth | HAL | Forth | HAL |
|---|---|---|---|---|---|
| `dup` | `"` | `+` | `+` | `and` | `L&` |
| `drop` | `_` | `-` | `-` | `or` | `L\|` |
| `swap` | `%` | `*` | `N*` | `xor` | `L^` |
| `over` | `O` | `um*` | `Nm` | `invert` | `L~` |
| `nip` | `Sn` | `um+` | `Nc` | `lshift` | `L<` |
| `>r` | `{` | `u/mod` | `N/` | `rshift` | `L>` |
| `r>` | `}` | `um/mod` | `Nd` | `arshift` | `Ls` |
| `r@` | `Sr` | `=` | `=` | `rotl` `rotr` | `Ll` `Lr` |
| `depth` | `Sd` | `u<` | `<` | `clz` | `Lz` |
| `@` `!` | `@` `!` | `<` (signed) | `Cs` | `select` | `C?` |
| `c@` `c!` | `Mb` `MB` | `w@` `w!` | `Mw` `MW` | `key` `emit` | `Ik` `Ie` |
| `>a` `a>` | `A>` `A<` | `@a+` `!a+` | `A@` `A!` | `c@a+` `c!a+` | `Ab` `AB` |

**Defining words:** `:` `;` `CONSTANT` `BUFFER:` (named, fixed-size data; the base has no allocator) `IMMEDIATE`.

**Control:** `IF ELSE THEN` `BEGIN UNTIL` `BEGIN WHILE REPEAT` `CASE OF ENDOF ENDCASE` `RECURSE` `EXIT`.

**Literals, comments and declarations:** decimal `42`, hex `$2a`, `( comment )`, `([ declaration ])`. `[ … ] LITERAL` computes a value while compiling, as in standard Forth.

**The A register is available to Forth**, as part of the aim of lightweight, efficient runtimes: `>a` (HAL `A`), `a>` (`Y`), `@a+` (`F`), `!a+` (`Q`).

**HAL in Forth: named HAL: words, inlined automatically.**
```
HAL: sum3 ([ a b c -- n ]) + + ;HAL
: avg3 ([ a b c -- n ]) sum3 3 u/ ;
```
- **A HAL: word is a whole definition written in HAL mnemonic words,** with a required stack comment. It's checked and certified on its own like any word, so errors stay local and laws can be stated about it.
- **HAL: words are straight-line HAL,** so the compiler **inlines** them: their HAL is copied into each caller in place of a call. That's an optimization in the untrusted compiler. The caller is checked with the copied HAL in place, so it costs no trust and no speed.
- **Colon definitions contain only Forth words.** There are no HAL blocks inside them.
- **Primitives are not special.** `dup`, `+`, `@` and the rest are one-line HAL: words in Forth source, so there's no built-in primitive table.
- **The words inside a `HAL:` body are just the inline Forth words:** the primitives (`dup`, `+`, …), `hal0:` words and other `HAL:` words, plus numbers. There's no separate mnemonic vocabulary. A colon word inside a `HAL:` body is an error.
- **Inside a HAL: word, only straight-line HAL is allowed:** simple instructions, literals and `{ }`. No `: ; J U ' [ ] B E`.
- **HALforth has the same thing with raw HAL characters:** `hal0: name ( … ) raw-HAL ;hal0`. HALforth stores the raw text and replays it through the translator at each use, which is how it inlines.

## 5. How control structures compile

HAL allows jumps only to words that already exist, plus self-loops. The compiler therefore **reads a whole definition, then emits it bottom-up**. Branches and loops become **unnamed helper words** (`D` words), emitted before the named word. They take no names, so there's no pressure on the name table.

| Forth | Compiles to |
|---|---|
| `IF b ELSE c THEN` with **more code after** | a **called selector** `s = ( flag ) U e  b ;` with `e = c ;`. The word calls `s`, then carries on. |
| `IF b ELSE c THEN` **at the very end** of the word | **tail form**: the word ends `… U e  b ;`, with `e = c ;`. Nothing returns to the word, so no call is needed. |
| `BEGIN body UNTIL` | a **loop helper** `l = body U l ;`, which jumps back to itself until the flag is true. The word calls `l`. |
| `BEGIN cond WHILE body REPEAT` | a **loop helper** `l = cond U q  body J l ;`, where `q` is an empty word that returns. The word calls `l`. |
| `RECURSE` | `J self` when it's the last thing on its path, otherwise a non-tail self-call (needs `rec:N`) |
| any call that is the last thing on its path | a tail jump (`J`) in place of call + return |

Termination of loops is checked by Termination on the loop helper, whose loop state is on the stack. Every helper is in the log, so every helper is checked and certified like any other word.

### The one constraint: `RECURSE` and `EXIT` inside `IF`

Two pieces of code can't jump to each other unless they're the same word. This rule is what makes the call graph cycle-free, and the laws depend on it. So:

- **`RECURSE` / `EXIT` inside an `IF` that ends the word: allowed.** The compiler puts the recursive branch inline in the word itself, as the fall-through, and inverts the test if needed so the other branch is the helper. That covers the usual recursive shapes:
  ```
  : count ([ n -- ]) dup IF 1 - RECURSE ELSE drop THEN ;
  : fib ([ n -- f | rec 47 ]) dup 2 u< IF ELSE dup 1 - RECURSE swap 2 - RECURSE + THEN ;
  ```
- **`RECURSE` / `EXIT` inside an `IF` with more code after it: not allowed.** That branch lives in a called helper. A `RECURSE` there would be the helper jumping back to a later word, and an `EXIT` there would only leave the helper.
- **`RECURSE` in both branches of one `IF`: not allowed.** Compute the differing arguments with `select` and recurse once after the `IF`.

The compiler reports these as errors with the fix. Loops written with `BEGIN … UNTIL` / `WHILE … REPEAT` aren't affected.

## 6. Dictionary

An entry holds: the name (up to 31 characters), the definition number of the named word (the key into the log and the certificate table), flags (`IMMEDIATE`), and a pointer to the declaration text. **Lookup is a linear search, newest first**, which is simple and easy to check. Names are unique, so the order doesn't change results.

## 7. Laws and proofs: placeholder syntax

These are defined by the proof library (layer 5), not by the base:
```
LAW: double-swap   swap swap  ==  ;
LAW: add-zero      0 +  ==  ;
PROOF: add-zero  ...rewrite steps / induction... ;
```
If a word has a law with no valid proof, that word gets **no certificate**, and the build fails. That's the Bend-style gate. The detailed syntax and the kernel come later; the base only needs to stay out of the way.

### Planned: file access
At first, everything is loaded by sending raw ASCII into the input stream. That's enough for testing. **Useful file access is a goal.**
- **First**, a simple file protocol over the same link to a host.
- **Later**, storage on the target itself, such as a flash filesystem.

Files are a device, so file words come under the capability / I/O law (law roadmap §3). `import` then reads libraries through them, in place of relying on the host build tool.

## 7a. No local variables

Forthright has **no local variables**. Values within a word live on the data and return stacks, with the **A register** as scratch, in the way Moore intended. Locals would need storage, scope rules and nesting rules, all of which complicate the compiler and the checkers, and stack code is usually cleaner and faster anyway.
- **Program state is kept in `VARIABLE`s.** That's state for the whole run of a program (a checker's current word, a parser's position), not a local.
- **The A register belongs to whichever word is using it right now.** Any word you call may overwrite it unless that word promises otherwise. It's safe as scratch across stack shuffling, not across calls.
- **Convention: the tag `a:keep`, after the `|` in the declaration,** marks a word that restores A before it finishes on every exit, typically with `a> >r … r> >a`. Like DuskOS's `*A*` tag. A word with no tag is assumed to clobber A. Tokens with a colon are already skipped as stack-item names, so this needs no change to Stack effects. A later law checks both directions:
  - every `a:keep` word really restores A;
  - code that relies on A across a call only calls `a:keep` words.

  The same idea, at the port level, covers which HAL scratch registers each emitter uses.
- **ForthRight's internals don't follow this yet.** They use fixed memory cells as scratch, a leftover of how ForthRight was bootstrapped. That's acceptable in untrusted bootstrap code, but new code, the checkers especially, shouldn't copy it.

## 8. Flexibility kept and given up (compared with DuskOS Forth)

| Kept | Given up, for the sake of checking |
|---|---|
| compile-time execution: `IMMEDIATE`, `[ ]`, words that write code | code-as-values in checked code, until Typed execution tokens |
| inline HAL, A register, direct memory access | `RECURSE`/`EXIT` anywhere inside an `IF` (§5) |
| `CREATE … DOES>`-style defining words, done by generating a word per instance at compile time | reading or writing native code; self-modifying code |
| interactive interpreter, for development | dynamic allocation in the base; it comes later as a library |

## 9. Decisions (2026-11-23)

| # | Question | Decision |
|---|---|---|
| 1 | `RECURSE`/`EXIT` inside `IF` (§5) | **Accepted**, as a known quirk of this Forth |
| 2 | How the full compiler replaces the bootstrap `:` `;` | HALforth's words are named `:0` `;0`. ForthRight's words take the real names. |
| 3 | Modules | **Prefixed imports**, Python-like: `import sha256`, or `import sha256 as h`. Words become `sha256:round`. A library marks its exports; the rest are hidden, as in `B … E`. A library's identity is the hash of its exports. Optional pinning, `import sha256 @<hash>`, fails the build if the content changed. Shared dependencies are compiled once (same hashes). At first, imports are resolved by the host build tool, which feeds the library source into the input stream. |
| 4 | Strings | **address + length** on the stack |
| 5 | Run-time errors | **No exceptions.** Words that can fail return a flag. `ABORT` exists only in the interactive interpreter. |
| 6 | Signed arithmetic | **Add one HAL character for signed less-than.** The sign-flip trick costs about 20 instructions against about 3 native (`slt` on RISC-V), roughly 7× slower in tight loops. Forth `<` and `>` (swap, then `<`) map onto it. Other signed operations live in a Forth library. Signed division waits until something needs it. |
| 7 | Byte order | Little-endian everywhere. A big-endian port pays for byte swaps. |
| 8 | `select` flag | Must be exactly 0 or 1. Value ranges proves it. |
| 9 | Translator errors and limits | Halt with an error code. Limits are set once the bootstrap's size is known. |
| 10 | Interrupts | Deferred until a port needs them. Each emitter's scratch registers stay documented. |
| 11 | HAL in Forth | **Named HAL: words, inlined automatically:** `HAL: name ( … ) words ;HAL`, and in HALforth `hal0: name ( … ) raw ;hal0`. There are no HAL blocks inside colon definitions. Primitives are defined this way, so the primitive table goes away. |
| 12 | HAL character choice | **Revisited 2026-11-24:** 13 single-character operations, 8 prefix tables (`S N L C M A I T`, one level, a prefix is never an operation itself), and lowercase letters reserved as two-character user-name prefixes. See hal-underlayer-spec §5. |
