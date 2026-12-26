# Verified Forth — Design Decisions Log

Running record of choices made for the project, and why.

## 2026-11-22

### Goal: program verification, not mathematics
The checker exists to prove that programs (cryptographic code, safety- and infrastructure-critical code) **cannot fail in stated ways**, the way Bend's "laws" do. The base must be small enough to verify foundationally, and it must be a compact, portable VM. Laws come in two tiers:
1. **Automatically checkable laws.** These need a small analyzer, not hand-written proofs. Examples: stack balance, memory bounds, and constant time (secret values never reach a branch or a memory address).
2. **Laws that need a proof.** Example: the output equals the specification. The proof is checked by a small Metamath-style kernel.

### Portability: per-CPU work is only the bottom layer
Each CPU needs proofs for its own native layer and nothing else. Everything above that layer is shared, and its proofs are written once. The shared layer is proven against a single **strictest-common HAL spec**, so it must not rely on any one CPU's quirks: shift ranges, endianness, alignment, the Z flag, scratch registers, branch range. RISC-V is the first target. It has an official formal ISA model, and covers microcontrollers such as the ESP32-C3/C6, CH32V and GD32V.

### Real numbers: "sane float", a posit with the regime fixed at 2 bits
- Every field sits at a fixed position, so decode and encode are straight-line shifts and masks, which also makes them constant time.
- One rounding mode, a single NaR, no signed zero, no subnormals, no flags.
- Ordering matches two's-complement integer order, so comparison reuses the integer `<`.
- The quire is a small fixed-width integer accumulator, because the dynamic range is limited.
- Transcendental functions use the Minefield / RLIBM style: polynomials that hit the correctly rounded result directly.
- **32-bit and smaller: verify exhaustively** (all 2³² inputs against a high-precision reference).
- **64-bit: left as the first application** verified *inside* the framework.
- Conversion to and from IEEE 754 is part of the trusted set. *(Revised 2026-12-21: float arithmetic and conversions are a checked library, not trusted; exhaustive testing is how one-input operations establish their summaries. Study §22, architecture-review.md §2.8.)*

### New HAL instructions are acceptable
Adding one or two HAL instructions to support sane floats is fine, since each one is only one more small proof per CPU. Candidates:
- `um*,`: unsigned 32×32 → 64-bit multiply (high and low halves). RISC-V `mulhu`, ARM `umull`, x86 `mul`. Needs a software fallback on cores without the RISC-V M extension, such as the RV32EC CH32V003.
- Add-with-carry, or a carry-out primitive, for multi-word quire arithmetic. RISC-V has no carry flag, so it's done with `sltu`.

### The HAL is itself a Quarter-style one-character translator; Forth is written in HAL
We diverge from DuskOS here. In Dusk, the HAL code generators are written in Forth, so they depend on a large hand-written assembly kernel.

In the new design **the HAL is the bottom layer**. It's a tiny native program on each CPU, built like Nick Chapman's Quarter Forth, that reads HAL source one character at a time. Each character looks up a flat 128-entry table indexed directly by its ASCII code, and the routine it finds emits that HAL operation's machine code. **The Forth interpreter and compiler are written in HAL source.** That HAL text is identical on every CPU, and it is translated by the HAL and runs as native code.

Layering:
1. **HAL abstract machine spec**, the central contract. Its state is W, A, S, PSP, RSP, memory and Z. For each HAL character it gives the before and after state. It's written once.
2. **Per-CPU translator:** the dispatch loop plus one emitter per HAL character. Each one is proven to emit code that matches the abstract-machine spec for that character.
3. **Forth, written in HAL:** proven once against the abstract-machine spec, and therefore correct on every CPU that has a verified translator.

Rules that keep the per-CPU proof simple:
- **Each character translates on its own, with no optimization across characters.** Correctness then composes: if every character's expansion is right, every program is. One cross-character optimization would break this.
- **Keep operand modes few.** Dusk's operand modifiers (`&)`, `dir)`, `8b)`, `+)` and so on) multiply the proof cases. A reduced HAL with fixed operation forms suits this project better, because performance is secondary.
- **Branches and labels are the hard part.** Branch offsets depend on each CPU's code size, so there's a small per-CPU label mechanism: mark here, branch back to a mark, patch a forward branch. That needs careful proof.
- **Required housekeeping characters:** accumulating a numeric literal, starting and naming a definition, and running the code just translated.

Estimated per-CPU trusted code: dispatch loop + about 40 emitters + `key`/`emit`, probably a few hundred lines. Related prior art for tiny trusted bootstraps: the bootstrappable-builds "stage0" chain.

### HAL control flow: tail calls only, no forward branches (draft 1)
- IF/ELSE/THEN and BEGIN/UNTIL/WHILE are dropped. Control is now: call, `;`, `Jc` (tail-jump to word c) and `Uc` (tail-jump to c if f = 0). **Loops are words that tail-jump to themselves.** Branch arms and join points are words.
- Why:
  - Code space is write-once (nothing is ever patched).
  - Every jump goes to a known, already-existing address.
  - Word bodies have no internal merge points, so stack-effect, `{ }` balance and secret-tracking checks are a single left-to-right pass.
  - The call graph is a DAG plus self-loops, because mutual recursion is impossible.
- Considered and rejected: keeping the loop address on the return stack. It forces every exit to pop it, and it hides `{` values from `R`.
- **Branchless select `?`** ( a b f -- x ) was added for constant-time choices on secret data.
- **`B … E` scopes** free helper names and keep only the last definition. Chosen instead of nested definitions, which would need forward jumps and forward references.
- **Consequence for the Forth layer:** if the Forth syntax keeps IF/ELSE/THEN, its compiler reads a whole definition first, then emits the pieces bottom-up.

### Trust boundary: laws are checked on the compiled HAL, not on Forth source
- **Phase 1:** the law checker reads the compiled HAL word graph, the code that actually runs. The Forth compiler is **untrusted**: a compiler bug can only produce a program that fails the check, never a wrong program that passes.
- **Trusted chain:** the HAL spec, each CPU's emitters, and the law checker.
- **Phase 2:** prove the Forth compiler correct. It's small, and it's itself a HAL program, so it can be verified with the framework's own tools. This would be one of the first self-hosted proofs.

### Checkers written in HAL read HAL text; the translator will keep an emission log
- Code space can't be read as data, by design. So checkers written in HAL read **HAL text** from data memory instead. That's equivalent, because translation is one character at a time and each character's translation is proven.
- Code built at run time (`D C Z` and backtick) has no source text. So the translator must keep an **append-only log of the HAL it emits**, in data space, writable only by the translator. Checkers read that log.
- **Error-reporting rule:** checkers report the **first error in text order**. This was adopted after the HAL checker and the Python prototype disagreed on words with two errors.

### Clarification: code space is write-protected; reading is a portability question, not a safety one
- **The safety rule is that only emitters write code space.** The earlier wording "not addressable as data" went further than that, and no reason was given for it.
- **Reading native code doesn't threaten safety.** It's restricted only because native bytes differ per CPU. Checked programs that depended on them would no longer have one meaning across all ports.
- **Inspection words:**
  - `seeHAL` reads the emission log: portable, freely readable.
  - `see` is built on the log plus Forth names.
  - A per-port `see-native` reads raw bytes for debugging. Checked code can't use it, or treats its result as an unknown value.

### Native decoder: optional cross-check, not the checker input
- **The log stays the checkers' input.** It carries what native code can't: declarations, which literals are word addresses, and definition boundaries. It's identical on every CPU, adds no per-port proof work, and doesn't stop emitters from merging ops later.
- **A per-port decoder (native code back to HAL) may be added later** as an optional check that code space matches the log. That catches translator storage bugs and memory corruption. A decoder bug can only raise a false alarm, never make a bad program pass.

### Memory-constrained targets: translate on a host, flash the image
- **The host carries the emission log and runs the checkers**, plus the optional decoder cross-check, with no memory cost on the target.
- **The host must produce exactly the target translator's output.** Preferred: run the target port's own verified translator under the executable formal ISA model (the Sail RISC-V model can run binaries), so there's no second emitter to trust.
- **The image is flashed with a hash, checked at boot.**
  - A CRC is enough against random corruption.
  - If tampering matters, use SHA-256 or a signature. The boot check is then a small trusted routine itself.
- **The check results act as a certificate tied to the image hash.**

### Words form a Merkle DAG of hashes; checked results are certificates
- **This is well-defined because of the call structure.** References only go to earlier words or to the word itself (DAG plus self-loops), so there are no cycles.
- **Content hash = the hash of the word's HAL log record,** with each reference replaced by the callee's content hash, *at its position in the body*. A self-reference uses a fixed "self" marker. The declaration is included; the display name is not. The hash is the same on every CPU.
- **Certificate =** (content hash, law results such as stack effect, peaks, termination and open obligations, **hash of the checker that produced it**). Per port, it also ties the content hash to the hash of the native code.
- **Loaded code is re-checked, not trusted on its certificate.** Re-checking is incremental: a word needs only its own body plus its callees' certificates. A changed word changes the hashes of exactly its dependents, and only those are re-checked.
- **Hash function: SHA-256,** to be written after the Forth layer exists, since it's much easier in full Forth than in raw HAL.

### Base Forth design (see forth-design.md)
- **The compiler checks nothing.** Types, laws and proofs are libraries over the emission log.
- **Every word must have a stack comment,** which serves as its declaration and later its type.
- **Names are unique** within a module (tentative).
- **No code-as-values in the checked base.** Typed references come later as Typed execution tokens.
- **Laws are equations between code fragments, proven by rewrite steps plus induction.** Termination's measures supply the induction. Before/after laws about state come later.
- **HALforth** (hand-written HAL) handles straight-line definitions only. **ForthRight** (Forth) adds the control structures.
- **IF/loops compile to unnamed helper words,** emitted bottom-up after the compiler has read the whole definition. RECURSE/EXIT inside an IF is only allowed when that IF ends the word.

### Forth design round 2 (see forth-design.md §9)
- **The A register is available to Forth** (`>a a> @a+ !a+`), and **`HAL: … ;` blocks write HAL inline.** Blocks allow straight-line HAL only.
- **RECURSE/EXIT-in-IF rule accepted** as a known quirk.
- Bootstrap compiler words are `:0` and `;0`.
- **Prefixed, hash-identified imports:** `import sha256`, `import sha256 as h`, and optional pinning `import sha256 @<hash>`.
- **Strings** are address + length.
- **No exceptions:** words that can fail return a flag.
- **A new HAL character for signed less-than.** The software trick was about 7× slower than native `slt`.
- **Little-endian; `select` flag exactly 0 or 1; translator halts with an error code; interrupts deferred.**
- **Signed less-than is HAL character `T`.** `law1.hal`'s helpers `T` and `W` were renamed to `8` and `9`. Implemented in the model and all checkers, and all tests re-run clean.
- **File access is a goal.** Raw ASCII into the input stream is enough for now. Next comes a file protocol over the host link, then storage on the target, all governed by the capability / I/O law.
- **Inline HAL:** `CODE: … ;CODE` with readable mnemonic words in full Forth, and `c0de: … ;c0de` with raw HAL characters in HALforth. This replaces `HAL: … ;`.
- **HAL character choice is to be revisited for mnemonics.** The meanings are fixed; only the letters change.
- **HAL in Forth is named CODE words, inlined automatically** (`CODE: name ( … ) mnemonics ;CODE`; in HALforth, `c0de: … ;c0de` with raw characters). This replaces inline blocks.
  - Every HAL fragment gets a name, a declaration and a certificate.
  - Colon definitions contain only Forth words.
  - Primitives are CODE words, so there's no built-in primitive table.
  - Inlining is an untrusted-compiler optimization: no trust or speed cost.

### Name: Forthright. Characters are spelling; opcodes are identity
- **The project's Forth is named "Forthright".**
- **The log and content hashes store fixed opcode numbers** (append-only `OPCODES` list), **not characters.** Reassigning a HAL character therefore changes no hash (tested in `test_merkle.py`). Weak single-character choices are acceptable; they only show up in rare `c0de:` words.
- **Mnemonic changes:** over `V`→`O`, emit `O`→`.`, rshift `\`→`>`. Converted with `hal_convert.py`. All tests, fuzz runs and cross-checks give the same results as before.

### HALforth built (see halforth.md)
- **`halforth.hal`:** 64 words, about 1,580 HAL characters.
  - Words: `:0 … ;0` (straight-line), `c0de: … ;c0de` (inlined, also callable), `c0de-inline:` (inline only, needed for `>r r> r@`), `immediate`, comments, and numbers in decimal, `$hex` and negative.
- **New HAL operation `W ( addr len -- )`:** attaches a declaration NOTE to a `D` definition, right after `D`. Forth-compiled words carry checked stack comments through it.
- **`prims.fs`:** 35 primitives as `c0de:` words, each with a stack comment that Stack effects checks.
- **Results:** compiled Forth passes Stack effects, Max stack depth and Termination and gets certificates. The HAL Stack effects checker agrees with Python on every compiled word. HALforth itself is untrusted, since it uses `X`; only its output is checked.

### ForthRight control structures built (see forthright.md)
- **`forthright.fs`:** 99 definitions, written in Forth in tail-call style with bootstrap `J0`/`U0`, compiled by HALforth.
  - The real `:` reads the whole definition into items, then emits bottom-up: helpers first, the main word last, with its declaration via `W`.
  - Non-tail `IF` becomes a called selector. A tail `IF` stays inline, and is inverted when its ELSE holds RECURSE. Loops become self-jumping helpers.
- **Results:**
  - Compiled user words and their helpers pass Stack effects, Max stack depth and Termination, with certificates; the HAL Stack effects checker agrees.
  - Termination rejected a test word (`fct`) that would loop about four billion times on input 0.
- **Termination now understands the guard `(n < c) == 0`, meaning n ≥ c.**
- **HALforth now publishes its internals for ForthRight.** Its start-up values are set at the top of the file.
- **Not yet:** guard clauses (a possible rewrite is noted), `CODE:`, `CONSTANT`, `BUFFER:`, `import`, general tail calls.

### Renamed: `HAL: … ;HAL` (was CODE:) and `hal0: … ;hal0` (was c0de:)
- **They aren't direct assembly as in a traditional Forth,** so they're named for HAL.
- **`HAL:` is implemented in ForthRight.**
  - Its body may hold only inline words (primitives, hal0 words, other HAL: words) and numbers; their raw HAL is joined.
  - It's inlined at every use, and also compiled once as a callable word whose stack comment Stack effects checks.
- **There's no separate mnemonic vocabulary:** `HAL:` bodies use the ordinary primitive names.
- **`CONSTANT`, `VARIABLE` and `BUFFER:` are built.** Each is an inline word whose raw HAL is one literal, so constants and addresses compile into callers at zero cost, with an automatic `( -- n )` declaration. Memory comes from the heap, cell-aligned.
  - **Open for Memory safety:** buffer sizes aren't yet recorded where a checker can see them.

### No local variables
- **Values within a word live on the stacks, with the A register as scratch.** Program state goes in VARIABLEs.
- **The A register belongs to the word using it now;** any call may overwrite it.
- **ForthRight's fixed-cell scratch is a bootstrap leftover,** not a pattern for new code.
- **A-register convention: `a:keep` in a stack comment** promises A is restored on every exit; untagged words may clobber A. To be checked by a later law. The same idea covers HAL scratch registers per port.

### Max stack depth checker written in Forthright (see law2-forth-checker.md)
- **`law2.fs`:** 34 colon definitions, 64 lines. It reads the log and takes Stack effects results as input, as certificates.
- **Checked by the laws themselves:** Stack effects, Max stack depth and Termination pass on it, every word finishes, and it needs at most 8 data-stack and 19 return-stack cells.
- **Agrees with `depth_check.py` on 1,248 random programs.** That includes 423 with true recursion and 395 that produce errors.
- **Found:** the Python rec:N<1 error didn't name the word. Fixed.

### CASE OF ENDOF ENDCASE, and an EXIT fix
- **CASE compiles to a flat chain of arm words joined by tail jumps:** one call per CASE, and return-stack use stays at +1 whatever the number of arms.
  - Measured on an 8-way dispatch against a nested IF chain: about 26% fewer steps to the last arm, 7 fewer words, and return-stack use +1 instead of +8.
  - The Max stack depth checker now uses CASE: return-stack need 19 → 12 cells, cross-check unchanged.
- **Fixed: EXIT compiled to HAL `;`, which also ends the definition.** It's now a tail jump to `noop`, the HAL way to return mid-word.

### Noted for later: top two stack items in registers (not adopted)
- **Idea:** keep NOS in a register as well as TOS, on ports with registers to spare.
- **Portable by construction:** it's per-port register allocation, below the HAL. Semantics, log, hashes and laws are unchanged; only the native emitters and their per-port proofs differ. See hal-underlayer-spec.md §9, item 7.
- **XOR swap rejected** for the current layout, where only TOS is in a register: RISC-V can't XOR against memory, so a load into scratch is needed anyway, and the XOR form is 5 instructions instead of 3. For a two-register layout too: no gain, and an extra proof side condition.
- **Priority now:** functionality and proof integrity.

### Value ranges draft 0 (see range-law.md)
- **What it proves:** shift amounts ≤ 31, divisors ≠ 0, select flags 0 or 1, cell addresses aligned, callers meet callee contracts, and Termination's `rec:N` bounds, which discharges Termination's obligations.
- **Method:** Termination's single pass, with unsigned intervals plus known-zero low bits in place of terms. `U` tests narrow values on both sides.
- **Contracts are colon tokens inside the stack comment** (`u:..31`, `b:1..`, `a:cell`), so every existing declaration parser is unchanged. A word's input contract is its loop invariant.
- **Words without contracts are checked at each use, on their actual arguments.** Loop invariants and output ranges are inferred, and entry points are checked on their own. Without this, law1.hal had 30 errors, all of them `#20 v @`.
- **Cell invariants** (`@9000:cell`) cover values kept in variables: checked at every store, assumed at every fetch. A computed store that might hit one becomes a **Memory safety obligation**.
- **Results:** sound on about 23,000 fuzzed model runs. law1.hal passes, with 2 cell invariants and 1 contract added. law2.fs passes, after a real fix: it re-read a variable it had already tested.
- **Open:** a Forthright spelling for cell invariants on VARIABLEs; signed ranges; whether "checked at use" words need a marker for the interactive prompt.

### The REPL and "checked at use": options C + D adopted
- **C: every prompt line is checked as a use before it runs,** with Value ranges's rules. Values left on the stack by earlier lines count as unknown. Needs Value ranges on the target; until then, prompt calls are unchecked (option A) as a stopgap.
- **D: every word carries a label:** **safe anywhere** (it passes on its own, from its contract) or **safe as used** (proven only at its checked uses). The prompt warns when a "safe as used" word is called. The label also says which words are fit to export or pass around.
- **Cell invariants are needed;** their Forthright spelling is still being chosen.

### Principle: a minimal base, with comfort built on it, at every level
- **Each layer provides the smallest base that the more convenient forms can be built from, in the layer above or by users.** HAL has tail jumps, not IF; Forthright builds IF, loops and CASE from them.
- **The same holds for every new feature:** a small base primitive first, then the comfortable forms built from it, and room for users to build their own. That preserves Forth's extensibility.

### Memory invariants and starting values (Forthright spelling: option 1, with buffers)
- **Base primitives:** `holds` records a rule as text for a region; `starts` fills a region and records its starting value. Built on them: `holds-range` and `holds-cell`. Sugar: `0 VARIABLE x ( 0..99 )` and `0 n BUFFER: t ( cell )`. Users can build typed variables (`FLAG`) the same way.
- **Every rule needs an explicit starting value that keeps the rule.** There's no hidden default of 0, which could otherwise have let 0 into a divisor that must never be 0.
- **HALforth gained `unread`** (a token pushback) so ForthRight can peek for the optional rule list. It's a base feature for future syntax too.
- **Boot duty, per port:** data space is zero except for the declared starts.
- **Merkle, to do:** Value ranges certificates must record the memory invariants they relied on.
- **Results:** law1.hal and law2.fs both pass Value ranges, the latter with `0 VARIABLE log-addr ( cell )`.

### VARIABLE and BUFFER: take their starting value from the stack
- **`5 VARIABLE d ( 1..10 )`, `0 8 BUFFER: t ( cell )`.** The stack holds the value, and the comment holds only rules. An `=5` written in the comment was rejected as ugly and un-Forth-like.
- **The programmer is responsible for the value being there.** A missing value is a stack underflow; once prompt lines are checked, Stack effects reports it first.
- **It differs from standard Forth**, where `VARIABLE` takes nothing and `BUFFER:` takes only a size. It gives every variable an explicit start, so there's no hidden default.
- **Defining words are top-level:** they run while the source is read, so the literal before them is ordinary interpreted Forth. A user's defining word passes the value through: `: FLAG ( f -- ) VARIABLE ;`.

### Design review (design-review.md): first answers
- **`[ … ]` is the declaration bracket at both levels, HAL and Forthright.** `( … )` is only ever a comment.
- **Ranges are declarations, not values:** `5 VARIABLE d [ 1..10 ]` and `[ x u -- y  u 0..31 ]`.
- **Unused HAL operations are not removed just for being unused.** The HAL is also for users writing efficient code by hand. Instead, review what the HAL's set of operations should be, by explicit criteria.
- **The duplicated allocator is fixed by using the base, not by removing it.** HALforth should use the HAL's own DHERE (`$` and `,`) in place of its private heap pointer.
- **Order agreed:** declarations, then the HAL operation review, then moving Value ranges's inference into an untrusted tool, then ForthRight control structures as registered builders.

### Declarations are `([ … ])`; `( … )` is only ever a comment (step 1 of the review, done)
- **One form at both levels:** `:f ([ a b -- c ]) + ;` in HAL, `: f ([ a b -- c ]) + ;` in Forthright, `5 VARIABLE d ([ 1..10 ])`.
- **In HAL it's a comment whose first character is `[`.** So the translator needs one character of lookahead, and HAL's own `[ … ]` (run at translation time) keeps its meaning. `[( … )]` was ruled out because HAL `[` starts translation-time code.
- **Logged, never emitted.** Right after a name, it's that word's declaration. Between definitions, it's a **program-wide declaration**: a NOTE record outside any definition. `W` with no definition open does the same at run time. Memory rules now use it, so the fake words in the log are gone.
- **Forthright keeps standard `[ … ]` and `LITERAL`,** built from HALforth's published `interpret`. `[ 3 4 * ] LITERAL` compiles `#c`.
- **The tokens inside a declaration are unchanged for now** (`rec:47`, `u:..31`, `cell`). A single grammar for them is a later, separate step, since it touches the HAL-written checkers' parsers.
- **Converted:** every source and test, using `decl_convert.py`, which scans text the way the translator and Forth reader do. Every suite, fuzzer and cross-check passes unchanged.

### Declarations become typed: ranges on the stack items (approved; not built yet)
- **Each stack item is one token:** a bare name (any cell), a range (`0..31`), a named range (`u32`), or a name with a range (`sh:0..31`). Example: `([ x:u32 sh:0..31 -- y:u32 ])`. Stack effects still just counts items on each side of `--`.
- **Tags about the whole word go after `|`:** `([ n -- n! | rec 13 forever a:keep ])`. Each law claims its own keywords there, and Stack effects stops counting at `|`.
- **Named ranges are resolved by the checker, not pasted in by the compiler.** `RANGE u32 ([ 0..$ffffffff ])` records a program-wide declaration. The log keeps the name, and the compiler still never interprets a declaration. A named range may include alignment: `RANGE ptr ([ 0..$ffffffff cell ])`.
- **Signed ranges by sign marker:** a bound written with `+` or `-` makes the range signed (two's complement), and plain bounds are unsigned. `-128..+127`, `+0..+$7fffffff`. The sign goes before the `$`, as in Forthright numbers. The checker needs intervals that can wrap around zero.
- **Unsigned stays the default reading.** The HAL has both signed and unsigned compare, and addresses and shift amounts are unsigned, so the checker needs both interpretations anyway.

### HAL prefix characters (approved in principle; table to be approved)
- **One level only.** A prefix character is never an operation on its own. Seeing one means "look the next character up in this prefix's own table". So the translator stays a pure lookup table, now two-level.
- **Hybrid:** a small set of frequent operations stays single-character, and most operations move into category tables. Raw HAL gets longer, which doesn't matter: tiny targets get an image built on a host, with no log on the target.
- **Machine code, per-CPU proofs, opcodes, the log and hashes are unaffected.** Only the spelling of raw HAL changes.

### HAL prefix tables, two-character names, 9 new operations (built)
- **13 single-character operations:** `" _ % O { } + - @ ! = < X`.
- **8 prefix tables:** `S` stack, `N` numbers, `L` logic and bits, `C` compare and select, `M` memory, `A` the A register, `I` I/O, `T` translator. One level only; a prefix is never an operation by itself. Lowercase second characters fetch, uppercase ones store (`Mb`/`MB`).
- **Lowercase letters are only name prefixes.** A user word is one character (digits, `H V \`, and the freed characters `K G P Y F Q D Z W R & | ^ ~ > ? / , $ .`) or a lowercase letter plus **any printable character** (`sq`, `a(`, `x#`).
- **Kernel characters: 54 → 32,** with about 2,400 two-character names available.
- **New operations:** `Sd` depth, `Nd` um/mod (64/32 bits; d ≠ 0 and hi < d), `Ll`/`Lr` rotate (the amount taken mod 32, so no precondition), `Lz` count leading zeros (32 for 0), `Mw`/`MW` 16-bit fetch and store (even address), `Ab`/`AB` byte at A with A += 1. Opcodes 43–51 are appended, so no existing hash changes. Forth names: `depth um/mod rotl rotr clz w@ w! c@a+ c!a+`.
- **Log:** a new cell kind, `A` NAME2, carries a name's second character after its DEF. The checkers written in HAL and Forthright skip it with no change, as an unknown kind.
- **`Th`** (compile one character) feeds the translator exactly as source text does, so a prefix waits for its second character. HALforth's raw-HAL replay works unchanged.
- **Converted:** HALforth, law1.hal, the primitives and ForthRight's raw bodies, plus every test, using `hal_prefix_convert.py`. Older docs carry a spelling note on their examples.

### Typed declarations (built)
- **Grammar:** `items -- items [ | tags ]`. An item is a name, a rule (a range or a RANGE name), or `name:rule`. Tags are `rec N`, `dec N`, `forever`, `a:keep`, and memory rules. Stack effects counts every item and stops at a lone `|`.
- **`RANGE name ([ rules ])`** records the program-wide declaration `range name rules`. The checker resolves names; the compiler never reads the text.
- **Signed ranges** have a bound written with `+` or `-`. One that crosses zero is two unsigned intervals: checked exactly at calls and exits, treated as any value when assumed on entry, for now.
- **A bare `cell` is a plain name,** as in Forth stack comments. Found when law1.hal's `cc ([ cell -- ])` was read as an alignment rule. Alignment is `a:cell`, or inside a RANGE.
- **Value ranges now keeps the caller's test across a call.** Arguments keep their identity and how each flag was made. Found when law2.fs's new tag reader nested an IF in an ELSE, and ForthRight moved the test's `U` into a helper.
- **All four declaration readers agree:** Python Stack effects, Max stack depth, Termination and Value ranges, law1.hal and law2.fs. Existing declarations were migrated with `decl_typed_convert.py`.

### Foundation review (foundation-review.md): decisions
- **R2: helpers are marked as parts of their parent (option a).** ForthRight records "part of definition N" for each helper, and checkers always treat parts as inlined into their parent, by rule. Their certificate is the parent's. The HAL and every per-CPU proof are unchanged.
- **R2 follow-on: "safe as used" is dropped.** Every named word gets a contract (written, or proposed by a tool), so every named word is "safe anywhere", and checking prompt lines needs no labels.
- **R3: one declaration parser,** a Forthright library that turns declaration text into a fixed table. It is the standard: every checker on the system reads the table, never the text. The translator still copies text unparsed.
- **R4: certificates cite, by hash, every program-wide declaration and witness they used.**
- **R1: witness checking, adopted.** Each law's trusted part only verifies supplied information, in one pass, and never searches. A **witness** is information handed to the checker: a loop's **invariant** (a statement about the stack cells and A that holds at the top of every pass, so one pass through the body proves the whole loop), a word's contracts, Termination's measure and its rule. Witnesses come from the programmer's declarations, or from an untrusted inference tool, which writes them to a contract file keyed by content hash. A wrong or missing witness can only cause a rejection.
- **Build order:** (1) helpers marked as parts; (2) the shared declaration parser; (3) witnesses and the inference tool; (4) certificates citing what they used. Then the documentation rewrite.

### Step 1 built: helpers are parts
- **ForthRight tags every helper `([ | part ])`,** using `begin-part` in place of `begin-def`. The behaviour and the emitted code are unchanged; only the log's declaration cell is new.
- **Value ranges groups parts with their parent,** the next definition that isn't a part. It checks that only the group references a part, that no part's address is taken, and that every part has a parent. Parts are analysed only inline.
- **Stack effects, Max stack depth and Termination still check parts standalone.** Their results don't depend on the values passed, so inlining wouldn't change them.

### Declaration table (decl-table.md): decided
- **One number syntax:** `$` hex, `#` decimal, no prefix decimal, a sign first (`-$80`, `+#127`). This matches the Forth 2012 standard. **HAL's hex literal is now `$1f`,** and `#` is reserved in HAL code, so `#` never means hex anywhere. Memory rules too: `@$2000+$10:..9`. The log stores the value, so no hash changes. Converted with `hal_dollar_convert.py`. HALforth's number reader accepts `#` and `+`.
- **law1.hal keeps its own small counter** (items on each side of `--`, up to a lone `|`), so Stack effects can check the parser before anything depends on it. Its counts are cross-checked against the table.
- **Part grouping is its own small library,** beside the parser: parent cells and the reference check.
- **Principle, restated for the parser:** Forth's strength is small words that each do one thing and can each be checked, composed into larger ones. Not large words with many options.

### The declaration table, built (decl-table.md §9)
- **`decl.fs` (Forthright) and `decl_table.py` (reference) build the same table, cell for cell,** checked on random, error and real programs. decl.fs passes Stack effects, Max stack depth, Termination and Value ranges itself.
- **Tag keywords are registered with `KEYWORD`, saying what kind of argument the tag takes,** not which word reads it: calling through a stored address needs `X`, which can't be checked before Typed execution tokens.
- **Stricter than today's parsers:** `--` must be written apart (`a--b` is an error), and a declaration with no `--` is all tags, so a stray word there is an unknown tag. law1.hal keeps its own lenient counter.
- **Every loop is a count-down,** the shape Termination proves; searches see every entry.

### HAL literals: `$1f` and `#31`; too big is an error
- **HAL now has decimal literals too,** for readability: `#31` alongside `$1f`. `#` means decimal everywhere, so it never means hex anywhere.
- **A literal that doesn't fit 32 bits is an error,** in the translator and in both of HALforth's number readers (Forth numbers, and raw HAL replayed from `hal0:` bodies). Before, the translator silently kept the low 32 bits.

### Helper words stay; return-stack values don't cross control structures
- **Considered: inline fragments.** A word's branches and loops become label-marked fragments inside its own code, laid out before its entry point, so every jump still goes backward and nothing is patched. The return stack then works as in standard Forth, and there are no helper calls.
- **Rejected for now:** fragments bring loops and merge points inside a word. Helper words keep every word a single straight-line pass, each a closed Merkle node, which keeps the laws and the prover simpler. That's worth a known restriction.
- **Also rejected: ForthRight moving saved values between the stacks at helper boundaries.** The compiler shouldn't insert hidden moves the programmer didn't write.
- **The rule:** a value saved with `>r` is used and taken back inside the same branch, CASE arm or loop pass; the whole word takes back all it saved, before its end and before EXIT. ForthRight checks it and refuses a definition with `?rstack`, leaving it out of the dictionary. Before, these mistakes stopped the translator and ended the session.

### Part grouping, built (decl-table.md §10)
- **`parts.fs` (Forthright) and `parts.py` (reference)** write one parent cell per definition and check that a part has a parent, is used only from its own group, and never has its address taken. They agree cell for cell, and the reference agrees with Value ranges's current grouping.
- **A malformed table is error 4, checked at run time:** a record address read back from memory must be a multiple of 4. The check is also what lets Value ranges accept the fetch.

### Step 2 complete: every checker reads the declaration table (decl-table.md §11)
- **The Python Stack effects, Max stack depth, Termination and Value ranges and merkle read `decl_table.Decls`;** law2.fs reads decl.fs's table through shared reader words. law1.hal keeps its own counter, cross-checked against the table.
- **Every law now refuses a malformed declaration,** naming the word. Before, Stack effects accepted anything it could count.
- **A memory rule among the stack items is error 18** in the table, so the check isn't Value ranges's alone.

### Witnesses: first decisions (witnesses.md §7)
- **Witnesses live in the source,** as declarations: a named word's contract, and a loop's invariant and measure right after `BEGIN` (`BEGIN ([ dec 1 ])` at least). A's rule is the tag `A:rule`.
- **A named word with no input rules is checked from any input values;** callers that need more ask it for a contract. "Checked at use" goes.
- **Content hashes are SHA-256 truncated to 64 bits** while the system is built. Later, a library's exposed words get the full 256 bits, since they cross a trust boundary.

### Addressing: the DuskOS model, plus three A operations (witnesses.md §8)
- **`@ !` take their address from the stack; A is for walking buffers and for structure bases.** DuskOS works this way at its Forth level. A-only addressing, as on Chuck Moore's F18A, was considered: our own checker code makes 355 of its 444 memory accesses to variables, and those would cost about twice as much through A.
- **New HAL operations:** `Ac`/`AC` fetch or store the cell at A without moving A, and `A+` adds to A. Forth: `@a !a a+`. Opcodes 52–54. Byte versions are left out: `A< Mb` costs the same.

### New loop and conditional words: what's possible, and what's planned
- **Today:** an immediate Forthright word can add ForthRight's own structure items (BEGIN, WHILE, REPEAT, words, numbers) to the definition being read, so a new loop that can be written with the existing ones works now: `TIMES … END-TIMES` was tried.
- **Not in HAL alone:** a `HAL:` body is straight-line, with no jumps, so it can't hold a loop.
- **Planned: structures as registered builders.** ForthRight builds IF, loops and CASE from HAL's translator operations: `Td` for a helper word, `Tr` for calls and jumps, `Th` and `Tl` for code, plus compiling a range of the definition's items. Exposing that, with a registration table like decl.fs's `KEYWORD`, lets a library define a genuinely new structure, such as a counted FOR loop with its own helper shape, the same way ForthRight's own are made. The output is checked by the laws, so this adds no trust.

### Metaprogramming: three layers, all built on checked output (decided 2026-11-25)
- **Goal: no friction to extending the language.** New loops, conditionals and other structures can be defined by users, and everything they produce is ordinary HAL that the laws check.
- **Layer 1, built: `POSTPONE` and `POSTPONE: … ;POSTPONE`** (forthright.md §6d), for new structure words that expand into existing ones.
- **Layer 2, next, with witnesses: `HLPR: name … ;HLPR`**, helper words written by hand. Each is a part of the next named definition, and its name is freed at that definition's end. Inside, the readable jumps `JUMP name` (HAL `J`) and `0JUMP name` (HAL `U`). Its declaration carries witnesses.
- **Jumps are allowed in ordinary `:` definitions too,** not only in `HLPR:` bodies. HAL already allows `J`/`U` anywhere, so checking isn't harder. Rules: the return stack must be empty at a jump, as at `EXIT`; the target is an `HLPR:` word of the same group, the word itself, or any earlier named word (a tail call); code after an unconditional `JUMP` in the same branch never runs.
- **Layer 3, after that: registered builders,** for structures that aren't expansions. ForthRight's own IF, loops and CASE could become builders too.
- **`HAL:` stays straight-line and inlined.** A word that jumps can't be pasted into its callers without breaking part grouping. `HAL:` can still grow declarations and rules, since those are declaration text.

### FOR … NEXT: the count on R, inside the loop word (for-next-study.md)
- **Studied Chuck Moore's F18A FOR … NEXT** (count in R; `next` tests, then decrements, after the body; c + 1 passes). A counter register was ruled out: more registers make the HAL less portable, and Moore himself kept the count on the return stack.
- **Built, to the user's design:** the loop word stashes the count, runs the body inline, unstashes, decrements and jumps back. Tested before decrementing, so n passes and `0` runs nothing. `r@` in the body reads the count. Two POSTPONE words in ForthRight; no new HAL operation.

### Two loop classes: iterative from FOR, and forever loops (decided 2026-11-27)
- **Only two kinds of loop.** Iterative loops, which end, all descend from `FOR … NEXT`, the canonical base loop because of its simplicity. Forever loops, for control loops on embedded systems, are their own structure, `BEGIN … AGAIN`, so they're easy to prove.
- **`FOR … NEXT` is ForthRight's own primitive structure,** not an expansion of WHILE. Its count is read-only (`r@` reads it, `r>` may not take it), so each pass carries the witness `dec 1`, true by construction.
- **`BEGIN … UNTIL` and `BEGIN … WHILE … REPEAT` are removed.** All existing code was moved over: counted loops became `FOR`, and loops that read input became `BEGIN … WHILE … AGAIN`.
- **Exits: any number of `WHILE`s in a loop pass,** in either kind of loop, with the pieces of the pass between them setting up each flag. At every `WHILE` the stack must be as it was at the top of the pass, with nothing extra left; a reason for leaving goes in a variable.
- **Termination's classes:** a word ends, or is `may-end` (it may run forever; if it returns, its effect is right), or `forever` (it never returns, checked). A `BEGIN` loop with no `WHILE` is tagged `forever`, and one with exits `may-end`. The tags spread to callers, which must declare one too.
- **Faults:** stopping a control loop on a fault can also be done by calling a word that never returns, such as a reset.

### Step 3 built: witnesses (witnesses.md §9, 2026-11-28)
- **A loop's witness goes right after `FOR` or `BEGIN`,** in the full form `([ ins -- outs | tags ])`, describing one pass as if it were a word. The `--` is needed, since without it a declaration is all tags. In a FOR the count isn't written; ForthRight adds it.
- **Termination never searches:** a loop or recursion needs `dec N`, or the word is `may-end` or `forever`.
- **Value ranges checks every word once,** from its declaration, or from any input if it has no rules. A loop is checked from its invariant, at entry and at every jump back. Only IF and CASE parts stay inline. The fixpoint, widening and "checked at use" are gone.
- **A passes through a call when the callee's one check shows it leaves A alone,** computed like an output range, so most words need no `a:keep`. `a:keep` itself is now checked.
- **`witness.py` holds the inference, untrusted.** It proposes lazily and weakest first: only for the word the checker refuses, `cell` before exact ranges. 21 witnesses in decl.fs, parts.fs and law2.fs, all `cell`.
- **law1.hal uses literal variable addresses** (`$9018`, not `$18 vv`), as Forthright's VARIABLE already compiles. A helper checked once can't tell its caller which variable it returned (user's choice of three options).
- **`HLPR: … ;HLPR`, `JUMP`, `0JUMP` built:** hand-written helper parts, their names freed at the parent's end. Jumps are allowed wherever `EXIT` is, with the return stack taken back first.

### Content hashes: the full SHA-256 (2026-12-01)
- **Truncation to 64 bits is dropped.** Reusing a certificate trusts that equal hashes mean equal words, so collision resistance is a soundness assumption for incremental checking (checking from scratch doesn't need it). 64 bits can be collided with about 2³² work, in reach of an adversarial program generator.
- **The cost is in the certificate store, not the program:** one 32-byte hash per word, kept by whatever does the checking. A target holds only code, plus at most one image hash.

### The goal, and the laws it needs (laws-study.md, decided 2026-12-02)
- **The goal is Bend's promise with a small trusted surface:** the programmer writes laws about program state, far simpler than the program ("can't enter the vault room without the vault key"), and code that could break one is refused. The functional code need not be proven correct; it can't produce a state a law forbids.
- **User laws are Forthright words tagged `law`:** a short test returning a flag. The cells it reads are the state it guards. A law is checked at every store into a guarded cell, inductively, using the path's own tests; anything undecided is an obligation for the proof kernel.
- **Order of kinds:** invariants, then transitions (old and new value at a store), then per-element laws over buffers.
- **Liveness is out of scope,** but the design keeps room for a separate liveness proof library: law kinds are open tags, obligations are named by kind, certificates have open result slots, and Termination's measures and the HAL semantics stay available to it.
- **Required base laws:** Memory safety with per-word footprints, an interference law (memory shared with interrupt handlers or devices is declared; every read of it is fresh), and refusing `X` and the translator operations in checked code. A user law is only as strong as the weakest way around it. Typed execution tokens leaves the base.
- **Order:** step 4, Memory safety with footprints, the interference law, refusing unchecked code, user laws, then the proof kernel for what's left.

### Red-team run 1: three bugs fixed (2026-12-03, issues #2–#4)
- **Stack effects: a word that never returns still takes inputs (#2).** Its effect records how many, its declaration must cover them, and every caller must supply them. Both Stack effects checkers fixed; this was a real hole, which Value ranges exposed by crashing.
- **Value ranges: starting values are claims (#3).** With the machine at hand, every declared start is read from memory and must be true. A declaration could claim a start on compiler memory, and Value ranges believed it.
- **Cross-check reporting (#4):** no checker bug. Both declaration tables refused the program (error 7, unknown tag); law1.hal deliberately doesn't validate declarations, since the table runs first. The tool now says so, and is about 400 times faster (its checkers are in the snapshot).
- **The red-team setup earned its keep:** two genuine soundness holes in Stack effects and Value ranges, found in the first three episodes.

### Red-team run 2: `rec N`'s bound belongs in the declaration (2026-12-04, issue #5)
- **The hole:** `rec N` limits recursion only for small enough inputs (Termination works out the limit, e.g. n ≤ 4 for `rec 5` on n−1). Value ranges checked that limit only at calls inside the program. Called from outside, `100 aa` recursed 100 deep, past Max stack depth's predicted peaks.
- **The fix follows the witness rule that every word is safe from any input its declaration allows:** the limit must be the word's own input rule (`n:..4`), and Value ranges refuses a recursive word whose declaration allows more. Callers, the prompt included, are then checked against it like any input rule.
- Found by the new `attack` on words that never return within half an hour of it shipping; the issue's diagnosis (a forever loop) was off, but the reproduction was exact.

### One definition of a blank (2026-12-04, issue #6)
- **Only space, tab, line feed and carriage return separate tokens,** everywhere: the HAL translator, decl.fs, law1.hal, and now every Python parser too (`decl_table.tokens`). Python's own `split()` also treated vertical tab, form feed, 0x1c–0x1f, 0x85 and 0xa0 as spaces, so a declaration like `a<VT>b -- c` meant two inputs to the Python checkers and one to the Forthright and HAL ones. Other control bytes are now part of the token they're in, in every parser. The declaration cross-check's random programs include them from now on.
- Not a soundness hole in any one checker, but a disagreement between them about what a declaration says. That's the kind of seam a reference/implementation pair exists to catch.

### Future: unsafe words, marked as their own trust surface (noted, not designed)
- **Idea, like `unsafe` in Rust:** a marked kind of word that the laws don't prove, such as code that uses `X`, raw hardware access, or anything a law can't decide yet.
- **Kept distinct, never mixed in silently:** each one is a new trust surface. It's marked in its declaration and in its certificate, and it's listed wherever it's used. A word that calls one is no longer fully proven, and its certificate says so.
- **To look into later:** how the mark propagates to callers, how a certificate names the unsafe words it depends on, and what an unsafe word must still satisfy (probably Stack effects and Max stack depth at least).

### Testing: quick and full
- **`run_tests.py`** runs the unit tests, HALforth/B and the checkers on themselves, in under 3 minutes. **`run_tests.py full`** adds the cross-checks and soundness fuzzers, about 5 minutes more, for changes to a checker's analysis and at milestones.
- **ForthRight is compiled once and copied for each test** (`forth_on`). Same log and stack as compiling it fresh; ForthRight's suite went from 6 minutes to 20 seconds.

### Goal: once the HAL is final, ASCII spelling replaces opcode numbers
- **The translator already dispatches Quarter-style:** the character code indexes a table of emitter addresses (`table + c*4`, then an indirect jump). A prefix character's entry points to its own second table, indexed by the next character. Opcode numbers are never used in dispatch.
- **Opcode numbers exist only in the emission log and the hashes,** so that spellings could change while the HAL was still being designed.
- **When the vocabulary is frozen,** the log and hashes will record the spelling itself (one or two character codes) instead of an opcode number. Then the translator, log readers and hashes all use the same table.
- **Until then, opcodes stay,** so the remaining spelling changes don't change any hash.

### Red-team run 3: recursion is never excused, spans stay spans (2026-12-04, issues #7, #8)
- **`may-end` and `forever` excuse a loop, not recursion.** A loop runs in fixed return-stack space; each recursive call takes another level. So recursion needs a proven measure (`dec N`) in every class, and `rec N` is then proven, never believed. Before this, `rec N` on an open-ended word was trusted by Max stack depth and the program overflowed the return stack.
- **Value ranges keeps declared memory as spans.** A starting value or rule over billions of cells crashed the checker with MemoryError when it listed each cell. Clashes, coverage and the memory check now work on whole spans, and the memory check stops at the end of memory.
- **Not changed:** the untrusted witness tool (`witness_ranges.py`) still lists cells one by one. A huge span can make it slow or crash it, but it can't make the checker accept anything.

### Stack arenas replace the heap (2026-12-12, stack-arenas-study.md)
- **Arenas, not a heap library.** Each arena is a declared, fixed-capacity block of RAM holding one stack. No default size; no reliance on virtual memory.
- **Switching moves the data-stack pointer,** through a set of switching words. Data moves between arenas through the return stack, which keeps the order of n items.
- **Overflow is proven by Max stack depth.** Each arena gets a declared depth range, which the overflow proof needs for arenas that persist between calls.
- **Interrupt handlers switch to their own stack on entry.**
- **Stale reads, in stages:** depth ranges come with the arenas, and underflow and constant-offset reads come with them. Computed indexes come after Memory safety footprints, and are refused until then unless the ranges alone prove them (§7).
- **Noted for later:** kernel/user separation without hardware: an operation whitelist, footprints, an exported call interface, and timer preemption (§9).
- **Noted for later:** threads as data arena plus return arena, switched by `pause` (§8).
- **User threads choose:** accept a preempting timer, or prove they reach `pause` within N steps. The proof is Max stack depth-shaped: before, between and after counts per word. A loop that pauses each pass needs no pass count, and other loops share the pass-count product with arena overflow (stack-arenas-study.md §9a).

### Arena numbering; incremental compilation planned (2026-12-19)
- **Arena 0 is the return stack, arena 1 the first data stack;** every other arena is a data stack. All twelve refinements in stack-arenas-study.md §10 are adopted.
- **After the hashes, certificates and Merkle store are final:** incremental compilation and caching, with checking run in parallel waves over the call graph. The open points are recorded in merkle.md (parallelism bounded by depth, the sequential reader, early cutoff, relocatable native code).

### Positioning, dispatch sets, optimizer libraries (2026-12-19, positioning.md)
- **Forthright's place:** the small verified root that checks checkers, and a controller language for embedded and real-time code. Not a general-purpose rival to Bend or Rattle.
- **Declared dispatch sets are planned:** a run-time choice among a fixed, read-only list of words with one shared stack effect, checked like a CASE. `X` stays refused.
- **Optimizers are per-architecture libraries.** They supply proven faster native bodies for existing words, keyed by content hash. Hashes, laws and portable code don't change, and no new HAL operation enters the portable language. Each optimized body must be proven equivalent to its portable definition by the library's author.
- **Accepted costs:** no mutual recursion, untyped cells, no closures, and no parallelism beyond cooperative threads.

### Step 4 built: certificates cite what they rely on; the store file (2026-12-19, merkle.md §3–5)
- **Certificates (format `CERT1`) cover Stack effects, Max stack depth, Termination and Value ranges.** Each cites its declaration and witnesses (each claim with the law that checked it), its callees, the program-wide memory declarations when it rests on them, and the checker.
- **Memory reliance is transitive:** a caller of a word that rests on memory rests on it too, because the callee's result can change while its hash doesn't. The random comparison caught the first version missing this.
- **The store file** is sorted text, one certificate per line. The same program gives the same bytes. It's a cache, not evidence: the target re-checks on load, and a release build starts empty.
- **Program-wide Value ranges checks** (rule coverage, starting values against memory, rec bounds) run on every build.

### The foundation grows only where a library can't do the job (2026-12-19)
- **Principle:** every addition to the trusted foundation must be something a library cannot provide. The laws check what a library generates, so libraries never need trust.
- **Structs:** a library, laid out as a structure of arrays; field rules are ordinary contiguous memory rules. Strided memory rules are not added unless a real need appears.
- **Arenas, proposed minimal design (stack-arenas-study.md §11):** an arena is a `BUFFER:`, a descriptor `VARIABLE` and a memory rule on it, built by a library `ARENA:`. The depth range is that memory rule. The foundation adds one exchange operation, pairing and current-stack tracking in Stack effects, arena-pointer checks in Value ranges using the existing memory rules, and an entered-arenas set against re-entry.

### Arenas built (2026-12-19, stack-arenas-study.md §11, §13)
- **`Sx` (opcode 55) exchanges PSP with a descriptor cell.** The minimal design is built across the model, Stack effects, Max stack depth, Termination and Value ranges, with certificates carrying each word's arena use.
- **An arena's pointer rule is an ordinary memory rule on its descriptor cell.** Overflow and underflow are checked against it, and room is tested by reading the cell before switching in.
- **Left for later:** unguarded filling loops (needs pass counts), the `ARENA:` library word, `Sx` in law1.hal and in the witness tool.
- **The red-team snapshot** now records the versions of the model and the Forth checkers, so a stale snapshot is rebuilt rather than loaded.

### Purity is declared, not imposed; concatenation is composition (2026-12-19)
- **A word is a function from stack to stack.** Writing two words in a row composes their functions, which is the idea behind concatenative languages (Joy, Factor). Stack effects already uses this algebra on counts. The proof kernel (Functional correctness) should use the same idea on meanings: a word's meaning is the composition of its operations' meanings, each one a small equation from the HAL spec.
- **Purity is explicit:** a word whose footprint (Memory safety) is empty is pure, and its certificate says so. A word made only of pure parts is an algebraic function of its inputs. Impure words are functions of (stack, memory), with footprints giving the frame.
- **Caveats the kernel must carry:** arithmetic is modulo 2^32, so `n*n` equals the integer square only where Value ranges proves no overflow. A branch gives a piecewise function, and a loop needs induction on its `dec N` measure.
- **Style guidance for Forthright programs:** a functional core and an imperative shell. Most words are pure, and few touch memory or devices.
- **The proof kernel's shape fits Forth directly (noted 2026-12-19).** A Metamath proof is already an RPN program run on a stack machine: each step pushes a hypothesis, or applies a theorem that pops its hypotheses and pushes its conclusion. So the Functional correctness kernel can be a Forthright stack machine in which a theorem acts like a word, `( hypotheses -- conclusion )`. Its hard part is substitution and the distinct-variable conditions, not notation. Shunting-yard translates infix formulas to RPN. The reverse direction, from a word to the formula it computes, is symbolic execution, which the Termination checker already does on its symbolic stack.
- **Substitution belongs in the proof kernel, written in Forthright, not in the foundation (2026-12-19).** It is pure symbol manipulation, so a library can do it. Written in Forthright, the kernel gets Stack effects, Max stack depth, Termination, Value ranges and Memory safety's guarantees (memory-safe, terminating, bounded stacks), while code in the foundation would just be trusted. Metamath supplies substitutions in the proof itself, so checking is matching (no search), plus a disjointness test for distinct-variable conditions. The kernel is also a natural first real program for arenas: formulas live in arenas, linked by index.
- **Three preparations instead of a re-plan:**
  1. purity in certificates (empty footprint), coming with Memory safety;
  2. **obligations as structured terms** rather than English strings, starting with Memory safety, so that whatever a law leaves open can become a kernel goal unchanged;
  3. each HAL operation's meaning written once as an equation (spec as data), the kernel's axioms about the machine.
- **Standard: every formula is RPN (2026-12-19).** Obligations, kernel goals, theorems and the HAL operation equations are all written in postfix, read with the same tokenizer as declarations (only blanks separate tokens). Readable infix is a library on top, never something the trusted parser reads.
  - **Operators use the HAL spellings,** so a formula over machine values is ordinary Forthright text: `in1 #13 <` for "input 1 is at most 12" (unsigned `<`, so below 13), and `$9000 @` for "the cell at $9000". Connectives the HAL lacks (`and`, `or`, `implies`, `forall`) are a few named words in a small fixed vocabulary.
  - **A formula can therefore be run:** on concrete values it evaluates to a flag. Obligations can be tested by the fuzzers before anything tries to prove them, and the kernel proves the same text the machine runs.
- **Debug library: prove first, search for a counterexample on failure (2026-12-19).** Checking is one pass per word and takes milliseconds for whole programs; fuzzing takes thousands of model runs. So the checker always runs first. When a law refuses, an untrusted debug library runs a fuzzer targeted at the refusal point, using what the refusal records: the word, the call path, the value ranges the law saw, and the failed condition in RPN. A counterexample means a real bug, and is shown as concrete inputs that reproduce it in the model. Finding none suggests the law needs a witness, a guard or a proof, and the witness tool takes over. Refusals should therefore carry that context as structured data, alongside the message.

### Memory model for Memory safety (decided 2026-12-19)
1. **No general pointers in the foundation.** Concrete regions, plus **declared tables**: one mechanism for a read-only table chosen by a proven index. It covers dispatch sets (tables of words), several identical peripherals (tables of base addresses) and arena sets.
2. **A descriptor cell may be stored to while its arena is inactive,** with a value meeting its pointer rule. That makes release and mark-and-release one store, as in Goose. While the arena is switched in, the cell can't be touched.
3. **Arena items are read and written by index from P,** and walked with A:
   - **bounds:** the address is tested against `hi`, a constant, with plain range reasoning;
   - **freshness:** a value tagged "P + something non-negative" (P's identity, carried through a non-wrapping add or A stepping) must match the arena's current P at the access. The tag is dropped once the arena is pushed or popped, here or by a callee (ArenaUse).
   
   Goose can't index its growable arrays, because their elements vary in size. Ours are cells, so item k is at P + 4k.

### Requirements for the Memory safety design (2026-12-19)
Data structures and functional idioms are otherwise covered by libraries:
- terms as RPN sequences in arenas (a postfix sequence is a tree written out);
- sharing as indices into declared tables;
- maps as a crit-bit library;
- map and fold as FOR plus a typed xt;
- closures as an xt plus an arena frame;
- pattern matching as CASE on a tag;
- backtracking as mark-and-release;
- generators as threads.

What no library can supply is what the laws are able to *say*. Three abilities are therefore part of the foundation, and the first shapes Memory safety from the start:
1. **Invariants that relate cells, not only rules on each cell.** Real structures need these:
   - a tag decides the payload's layout (sum types, AST nodes);
   - a stored length decides how much of a buffer is valid;
   - an index stays within a table's count.

   The arena pointer rule is one such invariant, built in specially. Memory safety's obligation language (structured RPN terms) must allow multi-cell invariants in general, so that each case is a declared user law whose obligations Functional correctness discharges, not another built-in special case.
2. **Measures over data, for Termination.** Recursion over a term ends because the subterm is shorter: a measure computed from declared memory, not from a stack value. Termination's witnesses must allow measures that are RPN expressions over declared regions, or the proof checker's own recursion can't be proven to end.
3. **Structural induction in the proof kernel.** Loop declarations are already invariants, so folds are covered. Facts about RPN terms need induction over their structure as a kernel rule; that is a Functional correctness decision.

None of the three adds run-time machinery; the trusted run-time surface stays the same.

### Port early; targets (2026-12-19)
- **Port the checkers to Forthright early,** before more features are added in Python. Reasons: testing on real targets, fuzzing speed (native code in QEMU instead of the Python model), and finding gaps in the language by programming in it. Python stays as the executable spec, cross-checked against the port.
- **Targets:** RISC-V bare metal (QEMU's `virt` machine for fast fuzzing, then a Raspberry Pi Pico 2, whose RP2350 has Hazard3 RISC-V cores) and WebAssembly (browser and server).
  - **WebAssembly fits well:** it is itself a stack machine with a formal semantics, and Forthright's tail jumps map to Wasm tail calls.
  - **WebAssembly's limits:** its call stack is hidden, so return addresses can't live in an arena, and threads (switching return arenas) wait for Wasm stack switching. A web page still needs a small JavaScript shim to reach the DOM or a canvas.
  - **Planned showcase:** the language's landing page, served and rendered by Forthright.
- **Held for later** (from the 2026-12-19 review): device regions, ring-buffer queues and interrupt masking; no `THROW`; read-only regions derived from footprints; a red-team run on arenas.
- **The on-target translator is written in HAL (2026-12-19).** It is portable, checked by the laws like any program, and proven once. Per port, only the **emitter table** remains trusted: machine-instruction templates for each HAL operation, each proven against the CPU's formal model (Sail for RISC-V). The table is the single source both for the Python cross-emitter (step 1: native images for QEMU) and for the HAL translator (step 3), which the cross-emitter compiles once to bootstrap.

### RISC-V step 1 built (2026-12-19, riscv-port.md)
- **The emitter table, a self-contained RV32IM assembler (checked against llvm-mc), and bare-metal images for QEMU `virt`.** Native runs match the model on every operation, on random programs, on arenas, and on law1.hal itself.
- **HAL addresses are kept abstract through a base register (x9),** so programs and declarations need no relocation.

### Seed mechanics and a smaller instruction set (2026-12-19)
- **Seed (the HAL seed) design, decided:**
  - the raw character code indexes the table, and op prefixes and name prefixes share one second-table mechanism;
  - calls and jumps are absolute (`lui` + `jalr`), so one patch routine serves literals, calls and both tail jumps;
  - no top-level execution: the seed compiles definitions, then runs the last one;
  - `(` skips to `)`, which skips declarations too.
- **Retired from the instruction set (built):** `Sd` (depth: a debugging aid that arenas made meaningless), `Nd` (64/32 division) and `Lz` (count leading zeros). The last two have no instruction on small CPUs, so each port would have needed a routine and a proof. They are now Forthright words in `arith.fs` (branchless `clz`; restoring-division `um/mod`), checked by Stack effects, Max stack depth, Termination and Value ranges and proven once for every port. Their opcode numbers (43, 44, 47) are retired, never reused, and law1.hal refuses them.
- **Decided, to be carried out with the HAL translator:** compiling leaves the instruction set. The `T` operations, `'` and `X`, `D … ;`, `[ ]` and `B … E` become stage-1 kernel words, and writing code space becomes a kernel privilege under Memory safety. Raw HAL keeps operations, prefixes, names, `:` `;`, `J`/`U`, the two literals, `(` comments and `{ }`.
- **Literals, decided:** `$` + exactly 8 digits from `0–9 J–O` (the low nybble of each character is its value), and `#` + exactly 10 decimal digits. Both run in one loop, `value × base + digit`. The model refuses any other digit character; the seed doesn't check.
- **Literal migration built (2026-12-19).** The model reads only the fixed-width forms, and all raw HAL was converted by `hal_literal_convert.py`: law1.hal, halforth.hal, the examples, and the raw-HAL strings in the tests and tools. That converter reads text the way the translator does, so comments, declarations and names are untouched. Forthright source and declarations keep ordinary numbers, since ForthRight and the checkers read those, not the seed.
- **Fuzzers and cross-checks are sharded (2026-12-19, shard.py).** Each case is seeded from its own number, so any number of shards together runs exactly the cases of one run. `run_tests.py -j N` splits them by cost; at `-j 24` the costliest gets 16 shards. The wall time is then set by the slowest unsharded test, about two minutes.
- **Shared build cache (2026-12-19, build_cache.py).** The sharded run showed every shard spending most of its time compiling ForthRight and the declaration system inside the model. Translated systems and whole-file Forthright compiles are now cached in `.cache/`, keyed by their source and the model's own source, with a lock so that one process builds while the others wait. Shards that took 170–450 s take 1–12 s. The once-per-suite comparisons of the cross-checks get a shard of their own.

### Names for the layers (2026-12-19)
From the bottom up:
- **the HAL seed:** per-CPU machine code; raw HAL in, native code out, no checks;
- **the HAL translator:** written in raw HAL, compiled once by the seed; adds the emission log, declarations, balance checks, scopes and the compiling words;
- **HALforth:** the basic Forth compiler, written in raw HAL (was "stage A", `halforth.hal`);
- **ForthRight:** the full Forthright compiler, written in basic Forth (was "stage B", `forthright.fs`).

Today the Python model plays the seed and the HAL translator.
- **HALforth's dictionary is a crit-bit tree over its creation-order list (2026-12-19, halforth.md).** Nodes live in the headers of the words that made them, with no separate table or undo log. `unlink` and `relink` keep the tree and list together, newest first, and redefinition shadows. Compiles are about 2.9× cheaper. The tree is tested node for node against a Python reference.

## 2026-12-19: ForthRight matches structures in one pass

- **Decision:** after a definition is read, one left-to-right pass finds every opener's closer and middle (its first ELSE) and keeps them in a table at $7c000, two cells per item. `close` and `mid` become table reads; the depth-counting forward scans `cl` and `md` are gone.
- **The pass's stack lives inside the table:** while an opener is open, its closer cell links to the opener outside it, and $7105c holds the innermost. Openers left open at the end get the closing `;`, which is what the old scans returned.
- **Why:** `prepare` called `close` on every item, so a definition cost length × nesting to emit. Emitting is still bottom-up (every jump goes to a word that already exists), so the whole definition must still be read first; only the finding is now linear.
- **Effect:** compiling ForthRight takes 4.8M HAL operations (6.9M before), and with decl.fs 9.5M (18.8M before). The WHILE and OF scans in `hw` and `cs` remain; each covers only its own structure.

## 2026-12-19: "heap" renamed to data space and `here`

- **Decision:** the pointer at $7000c is `here`, the data-space pointer, and ForthRight's `hp` and `hp-c,` are now `dp` and `c,`. `dp` holds `here`, as in fig-Forth: standard `HERE` returns the address itself, so naming the cell `here` would mislead. Docs and comments say "data space", not "heap".
- **Why:** it was never a heap. It's one pointer that only moves up; nothing is allocated at run time or freed, which is the memory model the arena decision chose. "Heap" suggested an allocator we deliberately don't have. (The arena study's "heap" means a real heap, the thing we rejected, so it stays.)

## 2026-12-19: The QEMU batch driver

- **Decision:** one native image runs a checker over a batch of cases. Before each case it restores HAL data memory from a pristine copy and resets the stacks, so every case starts from the translated state, exactly as after a fresh boot.
- **Why the full reset:** it makes "fresh state" a guarantee rather than an assumption about what the checker writes. It costs about 90% of a Max stack depth case, which is still about 1–2 ms under QEMU. It can be narrowed to a word's write footprint once Memory safety exists.
- **First user:** law2.fs. `native_law2.py` cross-checks it natively against the Python prototype on 20,000 programs per full run, against 600 in the model. The quick suite checks the driver and law2.fs natively in the RISC-V emulator.
- **Found on the way:** law2.fs redefined decl.fs's `sr`, so every load of the Max stack depth system printed `? sr` (renamed `self-rp`).

## 2026-12-19: Termination in Forthright, on a term arena

- **Decision:** symbolic terms live in one append-only arena of postfix nodes (`tag a b`, operands are earlier nodes), with constants and operations interned. Terms are RPN with shared steps, and equality is one compare. Chosen over copied RPN sequences, which grow exponentially under `dup`, and presented as the meeting point of the two: optimizing RPN in an arena (lengths, hashes, references instead of copies, interning) ends at exactly this structure. Metamath's compressed proofs use the same form, so it serves Functional correctness too.
- **Process change (the user's question):** designs start from the list of operations a structure must serve and their frequency, and the representation is chosen from that, not from data-structure labels.
- **law3.fs** cross-checks against term_check.py in the model (crosscheck_law3) and natively (native_law3); its own words pass Stack effects, Max stack depth, Termination and Value ranges. Obligations are written as records (caller, callee, argument, limit).

## 2026-12-19: Value ranges review; notation; no Python prototype

- **Termination and Value ranges become one walk over one term arena,** in Forthright: every node carries its known range; narrowing on each side of a U uses an undo trail; Termination's decrease test becomes a lookup of the measure's lower bound; joins keep a node where every exit has it.
- **Values become arcs** (lo..hi wrapping, plus alignment), the form the declaration table has always stored. Add, subtract and invert become exact mod 2³², signed compares can be decided, and the Rule class goes away.
- **Inline parts are walked in place** (later step), replacing the memo and its key.
- **No Python prototype for the new walker.** It is written directly in Forthright, which also tests the language. Its oracles: the soundness fuzzers that run programs in the model; range_check.py and term_check.py frozen as a regression oracle (whatever they accept, the new walker must accept); hand cases with known answers. Merkle, the witness tool and the red-team harness keep the frozen Python Value ranges until they are switched to the Forthright one.
- **Notation:** memory regions are `@first..last` (the old `@addr+len` is error 19); `dec` may name its input; `dec [ … ]` is reserved (error 20) for measure formulas. Value rules (`lo..hi`, signed bounds, `cell`, RANGE names) are sets, not formulas, and stay as they are.

## 2026-12-20: Walker design decisions; formulas, notation and the term store

- **Walker:** memory values are nodes (a trailed map of known cells); facts from `and` (≠ 0) and `or` (= 0) for any values, with each operand's own facts; interning by hash with generation stamps and refresh on hit; nodes made after a mark die at release; inline-part frames as in walker-design §9.5.
- **Formulas in declarations:** `[ … ]` in Forth names (input names, numbers, primitive operations; no stack shuffles), as an output's value `f:[ … ]`, a measure `dec [ … ]`, or a tag `where [ … ]`; `$addr @` reserved for Memory safety.
- **Storage:** fixed-size records plus one term store of interned postfix nodes in the walker's own layout; an item or tag argument is a range or a formula's root (option C, over a token area or variable-length records).
- **Formula use is substitution, so it comes with Functional correctness** (the kernel library). Until then the table stores formulas and the walker reports "needs Functional correctness".
- **Why not look into callees:** each word is checked once against its declaration; callers see only the declaration. That keeps certificates incremental, cost linear, and loops free of fixpoints. Facts cross a call only through a declaration (later, an output formula).

## 2026-12-20: Formulas and the term store, built

- decl_table.py and decl.fs parse `[ … ]` formulas into one interned term store and agree cell for cell (crosscheck_decl, with formulas generated); new errors 21–25, code 20 retired.
- law1.hal (and its mirror) counts a formula as one item.
- Every checker refuses formulas with a message naming Functional correctness (term_check.py, law3.fs error 17, range_check.py): formula use is substitution, which comes with the proof kernel.

## 2026-12-20: The walker core, built

- walker.fs: Value ranges on nodes with ranges (hash interning, the trail, facts with `and`/`or`, back-narrowing, constants from single-value ranges), cross-checked against the frozen range_check.py by regression, soundness (model runs) and precision; natively too. Five kinds of correct code the old Value ranges refuses are now accepted. Its own words pass Stack effects, Max stack depth, Termination and Value ranges.
- Two bugs found by the oracles: arcs.fs's join (sound, never precise: test_arcs now checks exactness), and swapped operands for u/mod (caught by a model run).
- Next: Termination folded in, then memory, arenas, inline parts (walker-design §7).

## 2026-12-20: Arc joins of unsigned ranges use the hull

- native_walker found one regression in 20,000 programs: an arc join picked the smaller, wrapping cover of $fffffffc and $1f, which held 0 after `1 +`. **Decision:** two non-wrapping arcs join as the unsigned hull; otherwise the smallest arc. Arcs are never less precise than the old unsigned ranges; joins of non-wrapping values lose signed precision. A second, unsigned range per node stays an option if needed.

## 2026-12-20: Walker tables sized from the program

- Measured node bounds per word (at most 202 + 65 over every checker) against a fixed 4,096-node table. The walker now lays its tables out per program from one region: summaries by word count, nodes by the largest bound, a power-of-two hash, the trail in the rest; error 45 if it can't fit. Arena-backed tables and index-from-P access belong to Memory safety (that's where bounds on indexed access get checked).
- Until memory rules are read (walker step 4), a fetch a memory rule may cover is refused with its own error (46).

## 2026-12-20: Termination folded into the walker

- The measure is checked on node structure at each jump back or self-call, using the ranges known on that path; dead passes don't count, so results are equal to law3.fs's or sharper. The shape of the word still decides whether a witness is needed.
- Single-value ranges no longer turn nodes into constants; the value is read from the range, so operations stay visible to Termination.
- `rec N` by subtraction needs the input rule to bound the measure at `N 1 - c *` (error 47); call sites are then checked by the input rules. `dec N` beyond the inputs is error 4.
- Next: memory rules in the walker (step 4).

## 2026-12-20: Step 4 paused for a study: one abstract HAL machine

- The walker plan was piling up cross-dependencies between laws (arenas need stack peaks, the memory map needs the stack areas, calls need footprints, formulas wait on the proof kernel). abstract-machine-study.md proposes checking every law on one run of the HAL abstract machine with nodes for values: PSP and RSP as nodes, the stacks as memory, one operation table, one summary per word. Not decided yet.

## 2026-12-20: No Python in the trust chain

- Python (hal_model.py, the prototypes) is an untrusted test oracle only: it may find bugs, never vouch for anything. Nothing in the chain from the HAL seed to the checkers may depend on a Python result, including the first build of the checkers.

## 2026-12-20: The native translator, and Tr kind 3

- tr.hal (portable) and tr-rv32.hal (the RISC-V port) translate HAL natively. The whole checker system now builds on the target in about half a second, the same as the model's build, byte for byte in the log. The native suites use it.
- `Tr` kind 3 compiles a word's address, logged as a reference; ForthRight's `[']` uses it. Before, `[']` put the port-specific address into the log as a literal.

## 2026-12-20: The seed, and tr.hal made portable

- seed-rv32.hex is the per-CPU root: a minimal translator, the port's routines, and every operation's template. tr.hal holds nothing machine-specific; it reaches the port through a port block at HAL `$CB800`. tr-rv32.hal is gone.
- Input is one stream: text in memory ending with EOT, or else the UART until EOT. An image is the seed and tr.hal; everything else is sent.
- QEMU's virt machine with `-bios none` starts at the base of RAM, not at the ELF entry; rvemu now does the same.

## 2026-12-20: The character table is the dispatch, as designed

- One table indexed by the character code: an operation's entry, a prefix's table, or tr.hal's routine for a translation character. No class table and no opcode-indexed table in between. The opcode stays in each entry only for the emission log. The seed fills the operations; tr.hal fills its translation characters at start.

## 2026-12-20: What is written is what is compiled

- Forthright stays ruthlessly explicit, close to assembly: shorter, tighter source gives a shorter, tighter binary matching the algorithm one for one. The compiler does no hidden optimisation that changes representation; where two representations exist (a word table and a value table), the programmer picks one with its own keyword.

## 2026-12-20: `B … E` scopes removed

- HAL names bind statically: a call resolves the name when it is translated, so redefining a helper never affects earlier callers. Removing every `B` and `E` from halforth.hal and law1.hal gave byte-identical code and emission logs. What scopes added beyond that (hiding helpers afterwards, restoring an outer name) was unused.
- Calling an old helper by mistake after redefining its name is the programmer's concern, not the language's. Hiding with enforcement belongs to ForthRight's modules.
- Removed from the model, tr.hal (the undo log, `sb se su ke ub`, errors 2, 23, 39; the translator went from 6,333 to 5,730 words), the HAL sources and the spec. `B` and `E` are ordinary names now. Earlier docs (emission-log, law1-hal-checker) describe scopes historically.

## 2026-12-20: Modules: every word in one, no globals, newest-first unloading

- Every word belongs to a module; the top level is an implicit `main`. Even pure global words were rejected: rebinding names in a shared dictionary during another compilation is unsafe once there is concurrency.
- A module owns its regions (checked by footprints), is hashed by its exported summaries, and lives in its own arenas. Unloading is newest-first; hot-swap goes through `defer:`. Study §19.

## 2026-12-20: Hot swap happens only at a thread's loop boundary

- A running thread may change to a new build only between iterations of its top-level loop. There, both stacks have a declared shape, and the old and new builds must agree on it.
- The swap is a context switch that never returns, the same register save and load as an interrupt.
- Still open: who triggers the swap, and how state is handed over. Both depend on how contexts communicate, which is undecided; channels are only a proposal.

## 2026-12-21: Concurrency is GALS: synchronous islands in a Kahn network

*Superseded the same day by "One dataflow model replaces the free-running Kahn level" and "Paced and free threads" below; the crossings and island delays stand. Study §20 gives the final design.*

- The top level is Kahn: blocking reads, no select. Synchronous islands are Kahn nodes, never the reverse.
- Crossings are explicit per channel: `recv` or `sample` in; blocking send or latest-value mailbox out.
- Island channels have a one-tick delay, so no causality check is needed and islands are deadlock-free by construction. This keeps the checker small, which matters most for safety-critical use.
- Study §20.

## 2026-12-21: Interrupts: latch only by default, handlers are threads

- The kernel's latch is the only default code in interrupt context. Its slots can be replaced by a library, under a contract; the proof is the library's.
- Handlers are ordinary prioritised threads blocked on the interrupt's channel. Scheduling is preemptive, which ownership and Kahn determinism make safe.
- An island's tick is a `recv` on a timer channel. Study §20.

## 2026-12-21: Interrupt channel types and the port boundary

- The built-in channel types are ring (drop the new value, count overruns), one-cell mailbox, and counter. Libraries can add types (a latch word plus a reader word, under a contract); the built-in ones use the same mechanism.
- The port block gains `p_save`/`p_load`, `p_irq_on`/`p_irq_off`/`p_irq_ack`, `p_timer` and `p_fence`. Everything above it is portable. Study §20.

## 2026-12-21: Hot swap is triggered by a message at the loop boundary

- The thread being replaced receives "new build ready" at its loop boundary, checks the certificate, and swaps itself with one store. Study §20.

## 2026-12-21: Time: a counter as logical time, power-of-two sub-clocks, timing law later

- One base timer drives a counter channel. Island deadlines advance by `next += k`, and missed periods are counted.
- Sub-clocks inside an island use power-of-two periods with a mask test and a phase. Independent rates are separate islands.
- The timing law comes later; for now, ticks never wait, loop bounds inside ticks are numeric, and the port block gets a cycle-cost table. Study §20.

## 2026-12-21: One arena primitive; rings replace send/give; checkers as a pipeline

- An arena is memory plus a chain of counters, each private (moves both ways) or published (only grows). Stacks, frozen modules, rings, pools and pipelines are configurations of it.
- A structure forgets for free when it writes only at the top and points only down. Threads branch only above frozen arenas.
- The one-run checker will be stages over the emission log through a chain of counters; whether the log is a ring or a frozen per-module arena is open (architecture-review.md D3). Study §20.

## 2026-12-21: Interning tables forget by counter check; dictionary per module

- Slots pointing at or above the node arena's counter read as empty, so newest-first forgetting needs no undo.
- Each module has its own crit-bit tree and import map, frozen with it; freezing `main` ends a module. Study §20.

## 2026-12-21: Maps: fixed hash tables and crit-bit maps; growable tables are a library

- Interning sizes its table from the word's length, so it never fills; a full interning table must fail rather than duplicate.
- A growable hash table lives alone in its own arena: build bigger above, re-insert, slide down. Study §20.

## 2026-12-21: One dataflow model replaces the free-running Kahn level

- Each iteration receives one message per input and sends one per output ("absent" allowed); every cycle contains a delay; each ring holds at least its initial messages + 1. This proves deadlock freedom (marked graphs).
- Islands are the same network with a timer input. Free-running threads are a library *(revised the same day: free threads are core, see "Paced and free threads")*. Study §20.

## 2026-12-21: Paced and free threads

- Free threads get select, non-blocking tests and timeouts; paced-to-free channels are crossings on the paced side, so free threads look like devices.
- Ownership still forbids races everywhere; free threads give up only determinism and proved deadlock freedom. A module's summary records whether it has free threads. Study §20.

## 2026-12-21: Failure: (a)+(f)+(e), faults to a hardware-aware handler, PMP optional

- A word that can fail is a total word with a declared default, optionally returning its flag.
- Software faults are proved absent in checked code; hardware faults go to a fault handler, with rigour pay-as-you-go.
- PMP only as an explicit port library. Study §21.

## 2026-12-21: Two message states; fault latch slot; main is free by default

- Present and absent only, so present flags drive `C?` directly.
- Faults go to a replaceable fault latch slot that never returns to the faulting context.
- `main` is free by default. Words that can fail need no new syntax: `find?` and `find? _`. Study §21.

## 2026-12-21: main may stay free, become paced, or boot paced

- A thread's kind belongs to its build; changing it is a hot swap. A production image may boot `main` paced with no console, which locks console access out structurally. Study §21.

## 2026-12-21: Sane floats are the first-class real numbers

- Sane floats: b-posits with a 2-bit regime, fixed fields, posit identities. 32-bit: sign 1, regime 2 (fixed), es 6, fraction 23. Order operations are integer operations; arithmetic is a checked portable library, replaceable by port-specific libraries under rule 2; literals converted by Forthright; NaR is the failure default. Study §22.

## 2026-12-21: 32-bit cells first and standard; a native 64-bit runtime later

- Wide values are little-endian runs, low cell on top. 32-bit cells on every port, with 64-bit values native where available (option C).
- A later 64-bit runtime may host 32-bit threads; width-specific checker parts are per-runtime libraries; hashes include cell width. Study §22.

## 2026-12-21: Wide values by value up to two cells; UM* is Nm; mod 2^64 in the checker

- Up to two cells on the stack, larger by address; stack values never addressed.
- `UM*` (exact widening multiply) is the existing HAL operation `Nm`, and `Nc` gives the carry; the checker reasons mod 2⁶⁴ for wide values. Study §22.
- **Corrected the same day:** this entry first said `Nh` (high multiply) would join the HAL. `Nm` and `Nc` have been in the HAL since its early drafts, so nothing was added (architecture-review.md §1.1).

## 2026-12-21: Tags: declared, local, erased static types

- Tags on stack slots and region cells, checked per call against declarations, erased from the code. User-defined tags with explicit conversion. Tag variables with tag sets for generic words, one copy of code. Study §23.

## 2026-12-21: Families are the one mechanism for code that differs by type

- A family is a closed compile-time table indexed by tag; instantiating a generic word adds a named case. Cases added elsewhere are visible only in their module, so imports never change calls. Study §23.

## 2026-12-21: Variants are a library on families and tables

- A closed, locally numbered set of kinds; the tag is data; dispatch is a table call through the family; range and completeness are checked. Study §23.

## 2026-12-21: Exact arithmetic by default; hardware protection chosen per build

- `+ - *` mean exact results, proved to fit; `+% -% *%` wrap, `UM*` widens, saturation is a library. Study §24.
- PMP protection levels per build: none, unproved code only, or everything (against hardware faults). Study §21.

## 2026-12-21: D1: the one-run checker, for every law

- One run of each word on the HAL abstract machine, with nodes in place of values, checks every law (study §1–10). law1.hal, law2.fs, law3.fs and parts.fs become test oracles until the run matches them, then retire. No separate root checker: a second Stack effects implementation would not show that the checker checks correctly.

## 2026-12-21: The checker as producer and verifier, with cross-checks

- An untrusted producer builds each word's summary; a small trusted verifier re-checks it in one pass. Cheap redundancy where two modules can compute one fact. Laws as modules over the shared run. The trusted part is the verifier plus the operation table. Study §10a.

## 2026-12-21: D2: interface and code hashes

- Interface hash = hash of the canonical summary; code hash = own HAL record with callees by interface hash. Certificates keyed by code hash; an image hash pins what runs. Imports pin the interface hash by default, with an explicit form for exact code. Supersedes merkle.md §2's callee-content-hash rule. Study §18.

## 2026-12-21: D3: the emission log is kept or streamed, per build

- Kept (default): a frozen arena per module, read through counters that never wrap. Streamed: a ring released after the last checker stage, so a small microcontroller can compile and check the whole system. Same primitive either way; the build declares which.

## 2026-12-21: D9: subroutine threading by default; inline per word; token threading in the seed

- Default code is a call per HAL operation: smaller, readable back to HAL by lookup, and a simpler per-port proof (each routine once, plus one generic call step). Inline emission is explicit, per word, for performance-critical code. Token threading runs the HAL text directly through the character table. Same meaning, log and hashes for all three.

## 2026-12-21: D4: the pause-step law is retired; `pause` is a scheduling hint

- Ownership makes switching anywhere safe, so no law bounds steps between pauses. `pause` remains as a hint with no meaning of its own, for timerless ports and for running as an operating-system process. Supersedes stack-arenas-study §8–§9a's cooperative design.

## 2026-12-21: D5: `X` is checked by its operand's node

- No dedicated table or defer operations. `X` is accepted only when its operand is a load from a table region or a `defer:` cell. General, and adds nothing to the HAL; waits on regions in the one run.

## 2026-12-21: D6: TAG and RANGE; one-token items; untagged accepts any tag

- Ranges compare by contents, tags by name. Items are `name:tag:range`. Untagged parameters accept any tag. Built-in tags `u32 s32 addr flag char sf32` give exact arithmetic its signedness. Study §23.

## 2026-12-21: D7: `Nm` and `Nc` move to low-on-top

- New opcodes for um* (`hi lo`, low on top) and um+ (`carry sum`); opcodes 11 and 12 retired. One convention for wide values from the HAL up. Built with the other HAL and seed changes.

## 2026-12-21: D8: the criterion for HAL operations

- Capability, a semantic role in checking, speed where the language depends on it, or very frequent and cheap natively. Rarely used and cheaply composed means it leaves. With subroutine threading every operation is a routine anyway, so "one instruction" matters less than the number of routines to prove. Current set unchanged; `Lz` stays retired.

## 2026-12-21: Library operations are words with native bodies

- Required portable HAL body; optional per-port native bodies; no new opcodes or characters. Native bodies must be proved equivalent; unproven ones are listed as trusted code in the build's summary and can be refused. Study §22.

## 2026-12-21: A frozen module keeps only its exports' summaries and names

- Internal summaries and dictionary entries are released at freeze by sliding the exports down. Summaries are the largest memory item when checking (size-feasibility.md), and this brings them from about 240 KB to about 60–100 KB for the projected system. Study §19.

## 2026-12-21: `#` is a one-byte literal in HAL

- `#` plus two low-nybble digits gives 0..255, zero-extended; 97% of small literals in the walker build fit. HAL's decimal literal goes. Log and hashes unchanged. Built with the seed batch. checker-review.md P7.

## 2026-12-21: Formulas are read by the interpreter, through a formula module

- The interpreter loop (never the compiler) reads a formula with the search order set to a formula module whose words run the checker's step. One dictionary lookup serves code and formulas. Whole declarations through a declaration vocabulary noted for later. checker-review.md P1.

## 2026-12-21: Refined: formulas reuse the interpreter's words, not the interpreter

- The interpreter is rewritten as modular words (tokenizer, lookup in a given tree, number conversion) plus its loop. The formula reader is its own small loop over the same words, so it executes nothing and touches no interpreter state. checker-review.md P1.

## 2026-12-21: Formula names: the formula module outranks program words; colliding input names refused

- Program words can't shadow formula operations (reach them by prefix). Inputs named like operations are refused, since e.g. an input `dup` would make `[ x dup + ]` silently mean `x x +`. Formula words check their node stack.

## 2026-12-21: Plain intervals replace wrapping arcs

- Exact arithmetic makes wrapped results errors, and tags give each value one reading, so ranges are plain intervals. Deliberate wrapping gives "any value". Range checks use two compares (`within`); free-running counters use relational invariants. Less trusted code, fewer soundness corners, easier to verify. checker-review.md P2.

## 2026-12-21: One operation table, in Forthright

- A row per opcode drives one generic step in the run, the formula reader, node-count bounds and the port proofs; cross-checked against hal_model.py. Replaces the walker's category table, cost table, identities and arc dispatch. checker-review.md P3.

## 2026-12-21: Checker bookkeeping cut

- No whole-program layout pass (incompatible with streaming); per-word arenas and interning tables. No generation stamps. One log reader. Test driver out of the trusted build. checker-review.md P4.

## 2026-12-22: The log is a variant; its readers are families

- Packed 4-bit tag, item lengths declared once. Each reader is a family instantiated from one `walk-log`, with exhaustiveness checked; a group reader on top serves checking and streamed release. `CASE` dispatch until D5's regions exist. checker-review.md P4.

## 2026-12-22: Narrowing stays in the verifier, simplified by plain intervals

- Back-propagation through `±c`, `c−x` and invert is a one-pass check, not a search, so it stays trusted; with exact arithmetic and plain intervals each step is trivial. checker-review.md P5 (revised).

## 2026-12-22: Declaration numbers always carry a prefix

- `$` or `#` on every number, each range bound separately; read by the interpreter's number conversion. Declarations are Forthright text even inside raw HAL, where `#` in code is the one-byte literal; the difference is accepted.

## 2026-12-22: Forthright numbers: bare decimal in code, standard hex digits

- Bare numbers are decimal in code (no BASE, so never ambiguous); declarations alone require `$`/`#`. Hex digits 0–9 a–f, `A–F` accepted, written lowercase. J–O digits are HAL's seed spelling only.

## 2026-12-22: `Sp`: helper parts read their parent's return-stack values

- `Sp ( k -- x )` reads the return stack k cells down. `r@` inside arms and loop bodies compiles to it, removing the reason for most variables in today's code. Only parts may read into their parent's frame, checked per group. checker-review.md P6.

## 2026-12-22: Module and thread-local variables; still no per-word locals

- Module variables as designed; `TVARIABLE` gives one copy per thread in its context block, so stateful modules can run in several threads. Per-word named locals stay out, so stack code stays stack code. Study §20.

## 2026-12-22: D9 built: subroutine threading by default, `^` for inline

- Each operation is a seed routine and its entry is a call; a literal is a call to `r_lit` plus the value cell; every return is one jump to a shared `r_ret`. `X` stays inline. Native code for the walker system: 220 KB → 123 KB.
- Entries carry an inline form after their words. `^` before `:` makes the next definition inline. It isn't logged, so the log and hashes are unchanged; error 39 inside a definition. The spelling `^` is provisional.
- `p_lit` fills either literal form, so tr.hal stays portable. Token threading is not built yet: its design is open.

## 2026-12-22: The seed as the one back end, fed ASCII (under discussion)

- Direction agreed: tr.hal becomes a front end only; the seed is the only thing that turns HAL into machine code, and it reads only ASCII HAL, from source at bootstrap and from tr.hal afterwards.
- B decided: the seed becomes a routine fed one character at a time; top-level code still needs a "compile into scratch and run now" signal.
- C decided: the emission log stores primitives as 1-byte opcodes, which are module 0 definition numbers (54 live primitives plus about 9 structural items, of 256). Compiling and token threading both expand each opcode on demand to its ASCII name from module 0's dictionary and feed that to the seed. The extra lookup and slowdown are accepted.
- A decided, for now: a mailbox name. tr.hal reserves one name, `&`, and writes its cell in the seed's name table itself. A reference to definition N: store N's address there, then send `&`, `J&`, `U&` or `'&`. A definition: send `:&`, then read the new address back into tr.hal's definition table. One store per reference; no new seed code beyond one more bindable character.
- Literals use the same cell: the seed's `'` compiles whatever the name cell holds as a literal, so a value goes into `&`'s cell and `'&` is sent. The seed refuses a zero cell as undefined, so 0, and every value below 256, goes as `#` and two digits instead. No new spelling.
- The seed's design is to be revisited in depth soon. It is an abstraction the rest runs on, so this interface can change later without much disturbance.
- A primitive's 1-byte opcode is its definition number in module 0, so the opcode order is module 0's dictionary order. Module 0 is frozen and append-only, so a retired primitive keeps its number and it is never reused.
- Token threading runs with no scratch code: the seed treats HAL as the instruction set of a theoretical CPU. Each character goes through the character table to its routine, which is called at once, as the NC4000 and the J1 ran Forth primitives in hardware. Scratch code stays only for compiling.
- Leaning, for the seed redesign: the token interpreter acts as a CPU with its own instruction pointer, fetching from the stored byte log and expanding through module 0 inside its fetch step. Calls push that pointer on the return stack.

## 2026-12-22: Rings and stack arenas built as a library (ring.fs)

- Ring counters count modulo 2N. `RING:` and `ARENA:` write descriptors under memory rules; the operations are inline only, so every use is checked with literal ring and stage. Ownership rules wait for Memory safety. Study §20, "Built".

## 2026-12-22: Modules: import-local slots, export numbers, 12/20; HALforth's dictionary a linked list

- A reference across modules is (import slot, export number): the slot indexes the referencing module's own import table, slot 0 is always module 0. No system-wide module limit; only a module's direct imports are limited. Inside a module, references are definition numbers. 12 bits of slot and 20 of number: 4,096 direct imports, about a million definitions per module. Swapping a library with the same interface rebinds one import cell.
- HALforth's dictionary becomes a plain linked list; the slower first compile of Forthright is accepted. After Forthright is compiled, dictionaries are crit-bit trees, one per module.
- To study: merging HALforth into tr.hal, and what the translator does with declarations before the full checker (translator-merge-study.md).
- Decided: a vocabulary entry is a name plus a row, read by one shared action per reader, as with CREATE … DOES>. Declaration keywords, formula words and module 0's checker rows (opcode, stack effect, range combination, cost) are all rows; a row is data, so a library adding a keyword adds no trusted code. Operand forms are a small fixed set; nesting is handled by the reader's action.
- Decided: the merged translator accepts only Forthright's number rules (bare decimal, `$` standard hex, `#` decimal for one byte); 0-9/J-O digits stay inside the seed, which reads only tr.hal.
- Built: HALforth's dictionary is a plain linked list (find walks it newest first; unlink and relink are one store each). The 3 cells before each entry are kept spare so data addresses don't move. Measured in the model: building ForthRight plus decl.fs went from 11.2 million to 57.2 million steps, about 5 times, because ForthRight's own compiler also finds words through it until modules bring crit-bit trees. test_dictionary.py now checks the list.
- Working rule (2026-12-22): the user runs the Python test suites on the workstation; Claude runs at most a single targeted test, and otherwise hands over the commands.

## 2026-12-22: The `pure` tag approved; exhaustive CASE a proposal (functional-study.md)

- `pure` in a declaration: no stores outside the word's own stack cells, no I/O, no `Sx`, and only pure callees; checked in one pass over the log from module 0's rows and callees' tags. Approved. Details to settle when built: whether it also forbids reading memory stored after start-up, and its place in the declaration grammar.
- Exhaustive `CASE` over tags: a proposal. The analysis of what to take from functional languages, and what not to, is in functional-study.md.

## 2026-12-22: The crit-bit tree built over HALforth's list

- HALforth keeps only the list, plus four cells it calls through: find, after a new entry, unlink, relink, starting as the list's own.
- ForthRight's first section (cb-* in forthright.fs) is the crit-bit tree in Forth. `cb-build` inserts every entry already listed, oldest first, using the 3 cells before each entry as its node, then stores the tree's words in the four cells. Root at $70058.
- Only the words before it (prims and ForthRight's first lines) are found by walking the list. Measured in the model: ForthRight plus decl.fs takes 13.0 million steps, against 11.2 million with the old tree in HAL and 57.2 million with the list alone.
- test_dictionary.py again checks that the tree is exactly the crit-bit tree of the listed names, after unlinking, after a failed definition and with shadowing.

## 2026-12-23: The staged reader; tr.hal's dictionary replaced after the switch

- The merge is staged, as Forth is: tr.hal stays a minimal character reader with cells it calls through for looking up and binding names. halforth.hal's raw-HAL prelude installs a word tokenizer and the list in them and hands the input to its loop; the rest of the file is read word by word. Each stage's syntax is defined by the source above it. Supersedes the "whole names first" rule of translator-merge-study.md §2.
- After the switch, tr.hal's 1-2-character table is replaced by HALforth's list: one dictionary for both levels. Raw HAL after the switch reads a name up to the next blank; names bound before the switch stay private unless published.
- `Th` compiles characters only; names compiled at run time go through `Tr` with an address.
- The log carries no names. A definition is identified by its module and its definition number in that module, which references already use; module 0's numbers are one byte. Names live only in the dictionary, with any name-for-number table for display kept outside the log and the hashes.

## 2026-12-23: Step 2 of the merge built: the lookup and bind cells, the Th rule

- tr.hal looks names up and binds them through SYSVARS +10 and +14, the two SYSVARS cells a program may write (in the model too). 0 means its own table. HALforth puts its lookup and bind there at its last line, after taking every name it still needs, and publishes its outer interpreter as `halforth`; the test harnesses restart it by that name.
- `Th` refuses names in tr.hal and the model (error 35); names go through `Tr`.
- The log carries no names (step 1). Step 3, splitting halforth.hal into a raw-HAL prelude and the rest in its own word syntax, is next.

## 2026-12-23: Modules next; how they are written and exported

- A module is written `MODULE name … END-MODULE`; a file is just text containing one.
- Exports are explicit: a name is visible outside its module only if marked `export`. Core libraries export generously, so other modules reuse their words instead of duplicating code.
- Order: (1) a module is an arena with a descriptor (starts and tops, its own crit-bit root, definition counter, import table, export list), and unloading the newest is stores; (2) the search order from the import list, slot 0 always module 0; (3) freeze keeps exports and releases internals; (4) module 0 is the HAL spellings as entries, opcode = number, prims.fs as aliases, then merge step 3; (5) last, the log switches to per-module numbering, since every checker keys on global numbers.

## 2026-12-23: Tu built; what a module sees

- `Tu ( a -- )`, opcode 59, gives back main code space from `a` (option a of the three). Only outside every definition, `a` between the start of main code and CHERE, error 40. The log and the definition counter are never rewound. In the model, tr.hal and the seed; the checkers refuse it for now, like `Sp`.
- The structural entries' opcode cells moved to 240-245, apart from the operations' numbers they used to overlap.
- A new module imports module 0 and the module it was started inside automatically, plus anything named with `IMPORT name`; libraries can depend on libraries. A module's name is a word in the module that defines it, giving its descriptor.

## 2026-12-23: Modules steps 1-3 built (forthright.fs, last section)

- `MODULE name … END-MODULE`, `export`, `IMPORT name`, `UNLOAD name`. A module's descriptor (44 bytes) holds the module it was started in, its tree's root while suspended or ended, where code, data and the list were before its name, whether it ended, its imports in slot order, where they ended, and its name's entry. The current module's root stays the live one at $70058; its descriptor is at $70078.
- Finding a word: the current tree, the current module's imports, then outwards through the modules each was started in, with their imports. Imports are not passed on: importing m2 gives m2's exports, not those of m2's imports. A module's exports are visible only where it is imported, including in the module that defined it.
- END-MODULE rebuilds the module's tree from its exported entries, oldest first, through the same node cells; the rest are released.
- UNLOAD takes back the newest module only, and only one that ended inside the current module with nothing made after it: its name leaves the tree, `Tu` gives back its code, and data goes back to before its name. The log keeps everything.
- A name already visible can't be defined again inside a module, as everywhere in ForthRight; whether a module may shadow an outer name is left open.
- `sysvars` is published by HALforth (a `hal0:` body can't spell `T$`: `$` starts a number there). `rot` is now in ForthRight.
- Not yet: module 0 (step 4) and per-module numbers in the log (step 5). The system itself is the first module, with no parent.
- `REEXPORT name` (2026-12-23): imports a module and passes its exports on to whoever imports this one, as if they were this module's own; it chains. Import records are now three cells: next, descriptor, passed-on flag.

## 2026-12-23: Module 0 built; shadowing; T$ in raw bodies

- Module 0 is `HAL`, an ordinary module, visible only where imported: no man behind the curtain. Its 55 entries are the live spellings, each inline only (no definition, nothing logged until used), exported, written out in forthright.fs with its opcode beside it. They are the root words that `see` and the checker trace down to; the opcode becomes the module 0 definition number at step 5. Most HAL a programmer writes will use ForthRight's readable names for the same primitives.
- Shadowing (option i): a name may be defined again unless the current module already has it. Search order: the module's own words, its imports in slot order, then outwards. So ForthRight keeps standard Forth: its `<` is signed and `u<` unsigned, and a module that imports HAL sees HAL's unsigned `<`. HALforth's redefinition check goes through a cell (vv 88), which ForthRight sets to a find of the current module's own tree.
- In `hal0:` bodies a literal starts only at the start of a token, so `T$` is spelled as HAL; before, the `$` began a number.
- Fixes after the full suite (2026-12-23): the module layer's `rot` is private (`md-rot`), since a user may define `rot`; test_dictionary checks the system's tree and module HAL's tree separately, a module's own entries running from its list end down to its name's entry; the decl/parts harness's log copy area grew to 128 KB (ForthRight + decl.fs + law2.fs is about 100 KB) and both entry points now refuse a log that doesn't fit, where parts used to overwrite its index silently.

## 2026-12-23: One-run checker plan approved (one-run-checker-plan.md)

- Stages A-G as planned. Exact arithmetic and tags (D) come before the run (F), so range functions are written once, for plain intervals.
- A Python converter turns version 2 logs into version 1 during the transition, so the old Forth checkers keep running until the run replaces them.
- A producer in Forth is a later step, but soon: it would speed up testing a great deal.

## 2026-12-23: Modules in the log as declarations (supersedes per-module numbering in the log)

- Log definition numbers stay global and append-only. Identity across runs is the content hash (references hashed as callees' hashes), so per-module numbers and (slot, number) references in the log are not needed; the import slots stay as a dictionary matter. The 12/20 split no longer applies to the log.
- MODULE, END-MODULE, export and UNLOAD write program-wide declarations through `Tw`: `module`, `end-module`, `export` (right after the definition it marks; none for an inline-only word, which has no definition), `unload`. decl.fs and decl_table.py accept the four keywords (keys 11-14; moved to 12-15 the same day, since 11 is `dec [ … ]`'s), with no effect on the laws yet. The converter is not needed.
- Later, the run can compute module interface hashes from the marks and check that references crossing a module boundary go to exports or out to an enclosing module, which makes ForthRight's visibility rules a checked property.

## 2026-12-23: Stage B, first part: module 0's rows

- `op-rows`, 64 rows of 32 bytes indexed by opcode; `row` after each HAL entry fills one: the naming entry, data taken and given, return taken and given, effect bits 1 reads memory, 2 writes memory, 4 reads A, 8 writes A, 16 input, 32 output, 64 translator, 128 control transfer (X), 256 stack switch (Sx), 512 reads the return stack in place (Sr, Sp). Cells +24 and +28 wait for the range function (stage E) and the formula operator (stage F).
- test_ops.py: each row names its primitive; on 1,800 model runs the data and return counts, the cells left untouched below, and the memory, A, input and output effects all match what the model actually did; every operation with inputs underflows with one fewer. A deliberately corrupted row is caught.

## 2026-12-23: Stage C, first part: the reader kit

- Module `reader`, the first library written as a module: a context block (+0 position, +4 end, +8 token, +12 length); `rd-span ( a n ctx -- )`, `rd-token ( ctx -- f )`, `rd-tok ( ctx -- a n )`, `rd-number ( a n -- v sign st )` with the declaration table's rules and status codes, `rd-find ( ctx root -- en )` in a given tree, `rd-blank?`. Loops are FOR loops bounded by what's left of the span, so they end by construction.
- rd-find uses the crit-bit key cells as scratch, so one reader runs at a time for now.
- test_reader.py: 407 tokens on random texts and 324 numbers agree with decl_table.py, including the error kinds; lookups search exactly the tree given; the kit's words pass Laws 1-4, except rd-find, which waits on a termination witness for cb-look's loop.
- Next in C: the declaration vocabulary (name-plus-row keywords) and moving decl.fs onto the kit, cross-checked against decl_table.py as now. The formula reader moves to stage F, since it builds the run's nodes.
- Fix (2026-12-23): descriptors grew to 48 bytes; +44 links every module, newest first, from $7008c (UNLOAD unlinks it), so tools can find them all. test_dictionary now checks each module's tree against its exported entries, and the system's tree against every entry in no module; it had assumed HAL was the only module.

### Stage C finished: vocabularies, and decl.fs on the reader kit (2026-12-23)
- **Vocabularies are modules of rows.** `ROW: name` makes an exported entry with no code; the cells after it, laid down with `,`, are its row; `>row ( en -- a )` finds the row at the first whole cell after the name. A reader looks a token up in the vocabulary's tree with `rd-look` and reads the row: `CREATE … ,` without `DOES>`, the action belonging to the reader. The interpreter refuses to run a row's entry (its code address is 0), and a vocabulary puts nothing in the log but the module notes.
- The kit gained `rd-look ( a n root -- en )`, for names that aren't the context's current token; `rd-find` is now `rd-tok` plus `rd-look`.
- **`cb-look` has a termination witness.** `cb-down` takes fuel, `dec 1`, and stops when it's used up. Each node on a path tests a later bit than the one above it, and a name is at most 256 bytes (the token buffer), so no path is deeper than 2048; the fuel is 4096 and is never used up. `cb-mem=` got its `dec 1`. `cb-kid` masks the node address to a whole cell and `cb-same` takes a `cell` entry, so Value ranges can see the reads are aligned. Every kit word now passes Laws 1-4.
- **decl.fs reads with the kit.** Its own tokenizer, number reader, `KEYWORD` table and `FOP` table are gone. Tag keywords are the vocabulary `tag-words`, and formula operations are `formula-words`. Same output: crosscheck_decl agrees on every error code. decl.fs went from 23.3 KB to 21.8 KB of source.
- RANGE names and input names stay linear tables: they're filled while reading a program, not fixed vocabularies.
- test_reader.py checks a vocabulary: rows are found and read back, a row's entry won't run, and the log is unchanged.
- Next: stage D, exact arithmetic and tags.
- Fix (2026-12-23): test_decl_forth refused `kw-find`, since Value ranges couldn't see that an entry from `rd-look` is a whole cell. `>row` now masks the entry first (no change for a real entry); the finders return the entry or 0, and the callers apply `>row` once they know it isn't 0, passing the row straight to the reader. decl.fs + parts.fs: 454 words pass Laws 1-4.

### Stage D: exact arithmetic and tags, decided and begun (2026-12-23)
- **Decided (A):** `+%` compiles to `um+ nip`, `*%` to `um* nip`, `-%` to `swap invert um+ nip invert`. Wrapping is visible in the HAL as dropping a high part; plain `+ - *` (opcodes 8 9 10) are read by the checkers as "must not wrap". No annotation, no HAL change.
- **Decided (B):** only what exact arithmetic needs: the built-in tags `u32 s32 addr flag char` on items; signedness beside each range; a literal or untagged operand takes the other operand's reading. User `TAG`, families and variants wait for the run.
- **Decided (C):** both checkers enforce it: range_check.py and walker.fs. arcs.fs keeps its arcs until stage E.
- **Decided (D):** hal_model.py's `exact` mode raises when `+ - *` really wraps in both readings; the reading is erased from the code, so a wrap in one reading can't be judged there.
- **Decided (E):** the rule sits behind a switch, `FR_EXACT=1`, until every source has moved over; then it becomes the default and the fuzzers follow.
- **Built:** items are 4 cells, lo hi tz and a tag (0 none, 1 u32, 2 s32, 3 addr, 4 flag, 5 char), in decl_table.py and decl.fs (the vocabulary `tag-names`), cross-checked; item forms `name`, `rule`, `name:rule`, `tag`, `name:tag`, `name:tag:rule`, `tag:rule`; under s32 a range is read as signed; error 26 for a non-tag middle. range_check.py: values carry a signed interval beside their unsigned view, exact `+ - *` in their reading, signed `<` and s32 contracts compared in the signed view. walker.fs: nodes are 32 bytes with a reading flag; inputs and callee outputs take theirs from the tag cell; error 48; signed products from their corners (arcs.fs `ar-fits?`, `ar-smul`). merkle.py: the switch is part of the checker hash, and signed summaries survive certificates. exact_audit.py (untrusted) lists every refusal at once.
- **Found:** with the switch on, about 280 refusals across the reader kit, arith, decl, law3 and walker. Most are address arithmetic: a `cell` has no upper bound, so `ctx 8 +` may carry. Pending a decision on bounding addresses.

### Stage D: tags decide (2026-12-23, revises §24 and E above)
- **The strict rule, every `+ - *` exact, cost too much:** about 280 refusals in the existing sources, mostly pointer offsets, counters and bit work, where the value is a machine word and no one cares about it as a number; every future word would carry the same burden of bounds.
- **Decided: tags decide.** An untagged value is a machine word: `+ - *` wrap, and a result that may wrap is any value, as Value ranges always did. A tagged value is a number: its `+ - *` must give the true result in its reading, signed if either operand is an `s32`, else unsigned. A literal or untagged operand mixed in takes the tag and must fit it. One concept, the tag, gives both the reading and the promise.
- **What it settles:** no migration and no switch (FR_EXACT is gone); `cell` stays alignment only; the `addr` tag's own rule is 0 up to the memory top, the model's 1 MB for now, so `a:addr 8 +` fits; stage E still gets a reading for every tagged value. `+% -% *%` stay as small library words for a tagged value that should wrap; their result is untagged.
- **The cost, accepted:** code that never tags gets no overflow check unless an output range catches the result: the same rule as every other property, checked against what is declared.
- Built: range_check.py values carry `t` (None, 'u', 's'); tags pass through copies, joins, narrowing and tagged callee outputs; certificates keep them. walker.fs node reading cell is 0, 1 or 2, error 48 on a tagged number. law1.hal's items named `addr` were renamed `a`, since `addr` is now a tag. The model's exact mode is for programs whose arithmetic is all tagged. Tests: test_range_check and test_walker have the tag cases, and the two checkers agree on each.

### Stage E: plain intervals, ivals.fs (2026-12-23)
- **One representation for both readings.** A value is `lo hi tz rd`: rd 0 untagged, 1 tagged unsigned, 2 s32; lo and hi are stored xor a bias, `$80000000` for s32 and 0 otherwise, so the order is `u<` on the stored cells in every reading and lo <= hi. Join, meet, containment and the compares need one implementation, not two. Between readings a value is re-biased, and one that would cross the other reading's seam is every value there.
- **Uniform arithmetic:** a sum is x' + y' - b and a difference x' - y' + b, each checked for fit with a carry; only `*` needs the corners in the signed reading. On a tagged number a misfit sets `iv-bad`; on a machine word it gives every value.
- **ivals.fs is a module** exporting the `iv-` words: iv-add iv-sub iv-mul iv-and iv-or iv-xor iv-inv iv-eq iv-ult iv-slt iv-lsh iv-rsh iv-ash iv-rotl iv-rotr iv-umul iv-uadd iv-umod iv-join iv-keeps? iv-retag, with X Y in and Z W out. 10.7 KB against arcs.fs's 14.2 KB.
- **The walker stays on arcs** until stage G retires it; the run (stage F) is the first user of ivals.fs.
- range_check.py's inline rules for invert, rotates, um*, um+ and N/ became the functions `inv rot umul uadd umod`, so the test checks the Forth against the oracle's own code.
- test_ivals.py: 1181 random cases in all three readings agree with range_check cell for cell, the 79 tagged refusals included; every sampled exact result is a member of Z and W; keeps? is never true when a member falls outside; ivals.fs's 183 words pass Laws 1-4.
- Three spots where the caller's guarantee had to be visible to Value ranges: a left shift's fit test written as `hi <= $ffffffff >> c`, which works for every c from 0 to 31; shift amounts masked with `31 and`; the divisor passed through `nz`. None changes a result.

### Fixes from the outside review (2026-12-23)
A read-only review of the repo (Gemini, in Antigravity) listed bugs; each was checked against the code before fixing.
- **Tag key 11 was used twice:** by `dec [ … ]` (DECF) and by `module`, so `([ -- | module ])` read as a formula tag. The module keys are now 12-15 in decl_table.py and decl.fs; crosscheck_decl runs a `dec [ ]` and the four module keywords.
- **Tags were dropped entering an inline part** (range_check `inline_use`), so exact arithmetic wasn't enforced inside IF branches. Arguments now keep their tag and signed interval, and both are in the part's cache key. test_range_check has the case.
- **merkle.py:** a certificate now cites the word's declaration as the table reads it, RANGE names resolved, so redefining a RANGE re-checks the words that use it (test_merkle has the case); parts.py is in the checker hash; A's tag survives a stored certificate; a certificate checked to Law 3 only reloads.
- **tr_native.translate** decides failure by the emulator's exit status, so the seed's own stops (99, 38) are errors, and output that only begins with a hex E is not.
- **test_seed and test_tr_native** are in the full suite again.
- Fix: test_tr_native, back in the suite, failed on the `HAL` module descriptor's code mark (+8). A code mark is "code here", which in the model equals the next definition's address, while natively Td starts that definition one header later, so the one-to-one rule for code addresses fired. Not a system bug: tr_native's `_diff` now lets a descriptor's code marks (+8, +32) differ as long as they lie in the code area.

### Mixed readings by value (2026-12-23)
- **The hole:** an s32 meeting a tagged u32 was read in the signed reading, the u32's bits reinterpreted, so `n:u32 x:s32 +` could be "proved" exact for a sum whose true value doesn't fit an s32.
- **Decided (b), convert by value, with proof:** a tagged unsigned value read as an s32, in `+ - *`, in signed `<`, or where paths meet, must mean the same number there: 0..2**31-1, or the word is refused. Untagged values and literals stay bits, so `-1` still means -1. One rule throughout: untagged is bits, tagged is a number. Explicit conversions need no mechanism: an empty inline word whose input range proves the fit and whose output carries the new tag, e.g. `^: >s32 ([ n:u32:..$7fffffff -- s:s32 ]) ;`.
- Built in range_check.py (`as_signed`, used by exact, compare and join), ivals.fs (`u-fits?`; iv-add, iv-sub, iv-mul, iv-slt, iv-join set iv-bad), and walker.fs for arithmetic (error 48); the walker may still accept more at compares and merges, and retires at stage G. Tests: test_range_check, test_walker, and test_ivals, whose random cases now include 88 tagged refusals, all agreeing.
- Also: test_range_check's "signed < on an s32" case used HAL `<`, which is unsigned; it now uses `Cs`.

### Errors and guards, before stage F (2026-12-23)
- **Decided:** a definition with an error is abandoned. Errors count up (HALforth `$70010`, the compiler `$7100c`); `:` and `HLPR:` take the count before reading, and if reading added one, unlink the name and emit nothing; if emitting added one, they unlink the name, and the log keeps the partial record. Cascades from one mistake stop there.
- **Structure is checked before emitting** (`struct-ok?`), so an unmatched `IF`, a stray `THEN`, or `BEGIN … NEXT` is `?ctl` rather than a crash or bad code.
- **Guards** (from the outside review): `'` of an unknown name (a bootstrap `tk` makes `J0 U0 [']`, since the guarded `'` needs `U0`); `IMPORT`/`REEXPORT`/`UNLOAD` find a module by its name entry on the module list, not by running the name; only an ended module may be imported, which also stops a module importing itself; `END-MODULE` needs an open module; `export` needs a definition since `MODULE`/`END-MODULE` (`$70094`); a body that starts with a comment no longer reads before the item list; a `ROW:` entry in a definition is `? name`, and HALforth's `compile,` refuses an entry with no code.
- test_forthright's behaviour cases cover each (103 now); its combined program had `nest` twice, which is now refused, so the second is `nest2`.
- Fix: the bootstrap tick was named `tk`, which test_reader's driver also defines; with duplicates now refused, that was an error. It is `bootstrap-tick`: the system module's names are everyone's, so a short one is easily taken. No other source defines any of the new system words. test_dictionary's shadowing case makes its second `sh` with CONSTANT, which still makes a duplicate entry after the report, so the tree's shadowing is still tested.

## 2026-12-24: Stage F1, the log reader and the group reader

- **The log's kinds are declared once**, in module `logs` in forthright.fs, beside the reader kit. `lg-item ( a -- pay kind )`, given each log cell in turn after `lg-start`, gives a head's payload and kind, and kind 0 for a cell inside an item (a LIT's value, a NOTE's text). The skip count that decl.fs and parts.fs each kept is now only here. `lg-ok` says every head was a known kind and the log didn't end inside an item.
- **`lg-index ( log n tab -- nd )`** writes where each definition's DEF head is, then where the log ends, so definitions j..k are the span from `j lg-def@` to `k+1 lg-def@`. Definitions must be numbered 0, 1, 2 … in order, or `lg-ok` fails.
- **The group reader** is `gr-span ( s -- a0 a1 p )` in parts.fs. A group is a parent with the parts just before it, so groups follow each other in the log. Given a group's first definition, it gives the group's log span and its parent; the next group starts at p+1. That is O(1) per group, with no backward search.
- decl.fs's walk and parts.fs's reference check now use `lg-item`. `+!` moved from decl.fs to forthright.fs, since the log reader needs it.
- The index address is masked (`-4 and`), as `>row` is, rather than declaring `lg-tab` as holding a cell. A declared invariant cell would add a Law 5 obligation to every store to an unknown cell in the program, the reader kit's included.
- **Tested** by crosscheck_logs.py. The Forth side decides the structure (each cell's payload and kind, the index, the groups), and Python only puts the words back together and compares them with program.py's `from_log` and parts.py's parents. It runs on crosscheck_parts' random programs and on the real programs (ForthRight + decl.fs + parts.fs, 1142 words, 821 groups). test_reader checks that the log reader's words pass Laws 1–4.
- Not yet: decl-table doesn't report a malformed log (`lg-ok` false). The translator writes the log, so it can't be malformed today. An error for it would need a matching code in decl_table.py.

- Fix: crosscheck_decl's real-program case (ForthRight + decl.fs + law2.fs) failed after F1. Its declaration records had reached exactly 48 KB, the size of the harness's records area, and ran over into the program-wide table beside it. Nothing in decl.fs was wrong. The harness's layout now gives the records 80 KB (the tables move up: PW $56000, RNG $57000, PARENT $58000). decl_forth_harness also checks `dt-here` after every run, and crosscheck_logs checks it too, so an overflow is reported by name instead of as a table mismatch.

## 2026-12-24: Stage F2, the rows' range function and precondition, and the step

- **+24, the range function, is a number, not an ivals word's address.** Calling through an address is `X`, which can't be checked until Law 6, and the run's hooks were already decided to be compiled-in calls (P4). So the row names its range function: 0 none (a special case of the run), 1–18 the ivals operations (+ - * and or xor invert = u< < lshift rshift arshift rotl rotr um* um+ um/mod), 19 select. One word, `range`, maps the number to its ivals word with a CASE. That CASE is the only per-operation code, and it has one arm per range function, not per opcode.
- **Shuffles are rows too.** Range function 20 says the outputs are copies of the inputs: output j, counted from the deepest, is input k from the top, with k in bits 8+4j. `dup drop swap over nip` need no code of their own.
- **+28, the precondition, applies to the top input:** 0 none, 1 at most 31 (shifts), 2 at least 1 (the divisor), 3 0 or 1 (select's flag), 4 a multiple of 4, 5 even (fetch and store addresses, kept for the special cases). The run checks it with `iv-keeps?` against the rule in the unsigned reading, which is range_check's own test.
- test_ops checks both cells against range_check's treatment, and checks the shuffles' picks against the model.
- **run.fs, module `run`.** Nodes are 40 bytes: the operation, three operands, the interval, and the next node in the bucket. They are interned on (operation, operands) in a table of 2^n cells and live in an arena that `rn-start` releases. A second result is its opcode + 64, a constant is 128, and an input is 129. `step` pops by the row, checks the precondition, computes the interval with the row's range function, interns and pushes. A select with a decided flag is a or b itself; otherwise it is their join, keyed by all three operands. Errors: 1 an operation the run doesn't do yet (the special cases, F3), 2 underflow, 3 a precondition, 4 exactness, 5 the arena is full, 6 the stack is full.
- ivals exports `iv-k` (a constant) and `iv-z!` (a value set directly), for the run's leaves.
- **Tested** by test_run.py: random straight-line HAL words with typed and tagged input rules. range_check checks each word, and the run then runs it from the same input values. On 1,050 words every output agreed cell for cell, and every refusal matched (precondition → 3, exactness → 4). Equal expressions are one node, and the run's words, with ivals and logs, pass Laws 1–4 (350 words, 3 stores left for Law 5).

## 2026-12-24: Stage F3a, the run's simple special cases

- F3 is built in three steps: F3a the return stack, A and opaque values; F3b `U` tests, narrowing, parts inline and calls by summary; F3c contracts from the declaration table, loop-backs and memory rules.
- **Narrowing will match range_check first:** from `=` against a constant and from unsigned `<`. Narrowing back through `x+c`, `x−c`, `c−x` and invert (P5, revised 2026-12-22) comes after F3, as a named difference from range_check, so that exact agreement can be tested while F3 is built.
- **The return stack is a second stack of nodes.** `>r r> r@` move nodes between the two stacks and compute nothing.
- **A is a node.** At a word's start it is a node of its own (operation 130), set by `rn-a!`. `a+` adds on the machine words, untagged, as range_check's `binop` does: an address moves, it isn't a number. `c@a+` gives 0..255 and adds 1 to A.
- **Opaque values** (key, the system variables, a new definition, a byte or 16-bit fetch, an address taken) are each a node of their own: their opcode and a serial number, so no two are treated as equal. A 16-bit fetch keeps its even-address precondition from the row.
- Consumers (emit, `,`, the T operations) only pop.
- The precondition check moved from the step to `rn-op`, so it covers the special cases too.
- test_run's generator adds these operations, with the return stack kept balanced, and compares A at the end as well as the outputs. It agreed on all 450 words, with every refusal matching.

## 2026-12-24: Stage F3b, the run's control: U tests, narrowing, parts inline, calls by summary

- **No recursion in the run.** range_check analyses an inline part by calling itself. The run keeps an explicit **frame stack** instead (64 frames): a part run inline is a frame in its caller's stack, with its base below its inputs, where the caller goes on, and how it was entered (a call goes on after it, a jump makes its result an exit of the caller). A **stack of saved paths** holds each `U` test's fall-through while the jump side runs, as range_check does: jump side first, then fall-through. The main loop is a small state machine (run an item, record an exit, take the next saved path, finish a frame) under a fuel of 2^20 steps, so Law 3 sees it end.
- **Exits are joined where a part returns**, and its outputs are fresh values, as range_check's `after` makes them. A part's A is the single exit's A itself, or a fresh joined value when there are several. A frame with no exits gives every output, and A, as any value.
- **Calls to any other word take its summary**, written when that word was run: its outputs, whether it keeps A, A's interval, and each output's interval. The callee's inputs are replaced by fresh outputs, and A is kept or becomes fresh. A call before the callee has a summary is error 10.
- **Narrowing at a U test follows range_check's facts exactly:** the flag itself, `=` against a constant (with `(g = 0)` read through to g), and unsigned `<` (and a `<` that reads as unsigned). A narrowed value is a new node that keeps its identity (operation 133, its root). Each fact narrows the current value of that identity, so facts accumulate, and every slot of the frame with that identity is replaced: the stack above the frame's base, the return stack above its base, and A. Slots below the base belong to the caller, and a part's test doesn't narrow them, since range_check's part sees only its arguments. A path whose narrowed value is empty can't happen, and is dropped.
- ivals gains `iv-u@` (the unsigned view) and `iv-narrow`, checked against range_check's `narrow` in test_ivals.
- logs gains `lg-next`, which decodes the item at any head, for a reader that jumps.
- Recursion and loop-backs (a call or jump to the word itself) are still error 1, for F3c. For now the stack effects and which words are inline parts are inputs (`rn-eff`), filled by the test from Law 1 and range_check. The run will work these out itself in F4 (Stack effects) and from parts.fs.
- **Tested:** test_run adds programs with a normal word and a group: called selectors with else parts, calls by summary, and at the end a tail IF, a `U` to the normal word, or a tail jump. Every word checked from its declaration is run in order. On about 700 such programs every summary agreed with range_check cell for cell, and every refusal matched. Refusals for a call's contract, which is Value ranges (F4), are set aside. A hand case checks that narrowing decides a result (x − 10 past `x < 10` gives 0..90 rather than every value). The run's words, with ivals and logs (568), pass Laws 1–4, with 36 stores left for Law 5.

## 2026-12-24: Stage F3c, the run's contracts, loop-backs and recursion

- **Contracts come from the declaration table.** The run reads each word's record (decl.fs, with decl-table run on the same log). `rn-check k` builds the word's inputs from its input rules and its A from its A rule, then runs it. An item that is a plain untagged name has no rule. An item given by a formula is error 16 (Law 8).
- ivals gains `iv-entry` (the value a rule gives at entry) and `iv-meets?` (whether a value meets a rule). A rule is an arc from lo to hi, which wraps when lo is above hi. A rule tagged s32 is the same arc seen with the sign bit flipped: one interval unless it wraps there too, and every value when its pieces touch, as range_check's `Rule.sparts` merges them. test_ivals checks both words against range_check's `Rule.entry` and `Rule.meets`.
- **Every call and jump checks what it hands over** against the target's input rules and A rule (range_check's `into`). The errors: 12 an argument, 14 A, 13 at a jump back to the word itself, where the rules are the loop's invariant. **Each exit's outputs must meet the output rules**, error 15. **A tagged output rule retags the output** in the word's summary, and in a part's result.
- **A jump back to the word itself** (J or the jump side of U) checks the invariant and ends the path, with no exit. **A call to the word itself** (recursion) checks the arguments, then gives the outputs as the contract's output rules do, or any value, and A becomes any value.
- Not yet: the `rec N` bound on a recursive call's argument (range_check's `needs`), and refusing a whole program over a `where` tag. Both are rare, and both come with F4.
- **Tested:** test_run's programs add a recursion, a FOR-style loop part with an invariant, rules on inputs and outputs (tagged and untagged), and A rules. Contract refusals are now compared rather than set aside. On 600 group programs over four seeds, every summary and refusal agreed with range_check but one. The run's words, now with decl.fs's readers, pass Laws 1–4 (662 words, 323 stores left for Law 5).
- **Open: an s32 value narrowed by an unsigned test.** range_check keeps two intervals for such a value: its signed interval, and a separately narrowed unsigned view. ivals keeps one interval per value, so the run keeps only the signed one, and the unsigned view is recomputed from it. Example: s in −5..195 after `100 < s` (unsigned) is true. range_check keeps −5..195 signed and 101..$ffffffff unsigned; the run keeps −5..195, whose unsigned view is every value. The values s can hold are −5..−1 and 101..195, which neither view alone gives as one interval. The run is sound here but less precise. It was the one disagreement in 600 programs (seed 7, case 19). Settled the same day: see the next entry.
- test_run is shardable (3), with the fixed checks in their own shard.

## 2026-12-24: An s32 read as unsigned, by `u<`, must be non-negative

- **Decided (user):** refuse the mixed reading. An s32 value in an unsigned `<` must lie in 0..2^31−1, where its unsigned and signed readings are the same number. This mirrors decision (b) of 2026-12-23, under which a tagged unsigned read as an s32 must lie in the same range. Both checkers do it: range_check's `as_unsigned` in `compare`, and ivals' `iv-ult` (error 4 in the run, "read as unsigned" in range_check). `=` is the same in both readings, and the bit operations work on machine words, so neither is affected.
- **With it, an s32 keeps one interval in range_check too.** `narrow` recomputes an s32's unsigned view from its narrowed signed interval, so the view can't drift apart from it. Before, a test such as `s 0 =` being false on s in −5..5 left range_check with an unsigned view of 1..$ffffffff beside the signed −5..5, and a later bit operation read the narrower view. The run keeps one interval per value, so the two checkers now agree by construction.
- The disagreement found in F3c (seed 7, case 19: `100 < s` unsigned on an s32 in −5..195) is now refused by both. test_run agrees on that seed, and test_range_check, test_ivals (114 tagged refusals agree), fuzz_range_check and test_merkle pass.


## 2026-12-24: Stage F3d, the run's memory rules

- **Regions come from every record's tags** (key 6: start, end, then the rule's lo hi tz), words' and program-wide alike, gathered once by `rn-regions` after decl-table. **Each region is kept by its last byte**, not its end, so a region that ends at 2^32 (end 0) needs no 33-bit arithmetic: its last byte is $ffffffff. The run holds up to 64 regions (error 17 past that).
- **A fetch** (`@`, and the cell fetches through A) meets the rules of every region holding all the cells it could read, piece by piece, as range_check's `Rule.__and__`. One piece left is an interval, more is every value, and none is error 19. The result is a fresh value, as range_check's `fetched` makes it, given by `iv-entry` of the met rule.
- **A store** (`!`, `c!`, `w!` and the stores through A) must keep every rule it could touch. A cell store must meet the rule, and a byte or 16-bit store is fine only where the rule is every value. One that certainly lands in a region and may break its rule is error 18. One that only might reach it is an obligation for Law 5, counted in `rn-obl`.
- A cell operation through A needs A to be a multiple of 4: error 3, a precondition.
- Not yet: checking the starting values against the rules (range_check refuses a program whose rule has no starting value, or one outside the rule), and arenas (Sx, descriptor cells). Both come with F4.
- **Tested:** test_run's groups add memory rules on $2000..$2007 with a starting value, and fetches and stores at known, partly known and unknown addresses, direct and through A. On 600 programs over four seeds every summary and refusal agreed with range_check, about 100 of them store refusals. The run's words pass Laws 1–4 (733 words, 380 stores left for Law 5).

## 2026-12-24: Stage F4a, Stack effects as the run's first law module

- **Stack effects is its own module, effects.fs**, not a hook inside the range run. stack_check isn't path-based: it reads a word's operations once, in order, keeping the depth d and the lowest depth m, and takes each callee's effect from a table. So Law 1 is a short, linear pass over each word, from the operation rows (cells taken and given). It runs before the range run, which needs each callee's and each part's effect up front: a part runs inline in its caller's stack, with its base below its inputs.
- **The pass, as stack_check:** an operation taking i and giving o makes d − i + o and m = min(m, d − i). An exit has the effect −m -- d−m, so its net change is d, and every exit's must be the same (error 1). A jump back to the word itself must leave the depth unchanged (error 2). A call to itself needs a declared effect (error 3). A call to a word that never returns takes its inputs from this stack and ends the path, except a U's fall-through. A word with no exit never returns: its effect is its inputs and 0 outputs, flagged. A declared effect must change the depth the same way (error 4) and have enough inputs (error 5); a wider one is fine. X and Sx are error 6, and a callee not yet checked is error 7.
- **The table, se-eff:** inputs, outputs and flags per definition. Flag 1 is a part run inline (tagged part, and it doesn't call or jump to itself), as range_check's `inline`. Flag 2 means it never returns. The range run reads the same table, so the test no longer supplies the effects from Python. A call or jump to a word that never returns ends the path in the run, as in range_check.
- **Tested:** crosscheck_effects.py (shardable, 3) runs random programs of up to six words: random operations, the return stack (balanced at every jump), calls, U and J to earlier words, counting loops, recursion, words that never return, and declared effects that are sometimes wrong. The run's effects table must equal stack_check's effects and range_check's inline parts, and a refusal must match in reason. On 600 programs over two seeds all agreed: about 90 accepted, the rest refused for all five reasons. test_run checks the table on its programs too. effects.fs's words join the law check.

## 2026-12-24: Stage F4b, Max stack depth as a law module

- **depth.fs, module `depth`**, is the same kind of linear pass as Stack effects, after it, reading its table through `se@`. Two peaks per word above its entry heights, as depth_check: P for the data stack and Rp for the return stack, not counting the caller's return address. Operations move d and r by their rows: the data cells and the return cells taken and given, so `>r r>` need no case of their own. A call to t raises P to d + t's P and Rp to r + 1 + t's Rp. A jump raises P to d + t's P and Rp to t's Rp, since r is 0 at a jump. A jump back to the word itself starts the next pass at the same heights. True recursion needs `rec N`: P gains (N−1) × the highest d at a self-call (at least 0), and Rp (N−1) × (the highest r there + 1). Errors: 1 recursion with no `rec N`, 2 N below 1, 3 X or Sx.
- The table, `dp-peak`: P and Rp per definition, signed.
- **Tested** in crosscheck_effects, which now also compares every word's peaks with depth_check's wherever Law 1 accepts. Its generator adds `rec N` tags (N sometimes 0) and recursive words with and without a usable bound. On 600 programs over two seeds every peak and refusal agreed, including 24 Law 2 refusals.
- A comment in depth.fs first wrote "P(t)": the parentheses closed the comment early. (Third time; brackets or words, never parentheses, inside a Forth comment.)

## 2026-12-24: Stage F4c, Termination as a law module

- **term.fs, module `term`**, is a linear pass after Stack effects, as term_check: every stack slot holds a term built from the word's inputs (64, input 0 on top), and an operation on constants folds (+ − * and or xor = u<, and shifts by less than 32). **Terms are interned** in an arena with a 1024-cell table, so equal terms are one term, and term_check's structural comparisons, such as `m & (m-1)`, become one pointer comparison. **Operations go by their rows**: the range function says which fold, shuffles use the row's picks, operations with no range function pop and push opaque values by their counts, and only the return stack, X and Sx are named.
- **The measure is named by `dec N`, so each pass is checked where it is met.** At a jump back or a recursive call, the term in the measure's slot must shrink the input by one of term_check's rules (m − c with m ≥ c shown; m >> c or m & (m−1) with m ≠ 0 shown), from the lower bounds the U tests on the path give. No stack snapshots are kept: the passes' results are gathered per group (loops, recursions), with how many there were, whether all shrank the measure, the smallest c of a subtraction, and whether any shifted.
- **The verdict follows term_check:** dec N given but not shrinking (3); a loop or recursion with no measure and no may-end or forever (4); recursion with no measure even when open-ended (6); a shifting measure needs rec N ≥ 33 (8); calling a word that may not finish needs may-end or forever (9); forever must not return (11); a call passing a constant above a bounded recursion's limit (13). A recursion with rec N whose measure shrinks by subtraction gets the limit (N−1)·c on its measure: the table `te-tab` holds it, with whether each word finishes, for callers and for Value ranges' program-wide check.
- **Bug found while testing:** `and` runs both its sides. A test written `dup kind 22 = over ta const? and` looked inside an input term, whose operand is a number, not a term. The kind is now tested before descending.
- **Test memory:** the term arena was first placed at $70000, where HALforth and ForthRight keep their own variables, and the summaries' area ran into decl.fs's term store at $6e000. The test's areas now all lie below $6e000.
- **Tested** in crosscheck_effects, which now also compares each word's termination result (whether it finishes, and a recursion's limit) with term_check's, wherever Laws 1 and 2 accept. Word 0 is an identity, for U to leave through, so its loops can have real witnesses. The generator adds counting loops with `dec 1`, may-end and forever, shrinking recursions with `rec N dec 1`, and callers that pass constants to them. On 900 programs over three seeds every result agreed, with Law 3 refusals for reasons 3, 4, 9, 11 and 13. Reasons 1, 6 and 8 aren't reached by the generator yet. The run's words with all three law modules (1107) pass Laws 1–4, with 609 stores left for Law 5.

## 2026-12-24: Stage F4d, the program-wide part of Value ranges

- **`rn-prog`** runs once per program, after decl-table, `rn-regions` and Termination, in range_check's order: a `where` tag in any word (error 21, Law 8); a rule given by a formula in any word (16); the memory rules' starting values; and each bounded recursion's limit.
- **Starting values** (tag key 7) are kept as first cell, last byte and value, like the regions. A second start giving a cell a different value is error 22. Every cell of every region must be given a start that keeps its rule: the starts on the region's cells (same alignment), taken lowest first, must leave no gap (23), and each must meet the rule (24). Instead of sorting, each step takes the lowest unused start that falls on the region. Reaching 2^32 is tracked as done, so no 33-bit arithmetic is needed.
- **A bounded recursion's limit** (rec N with a measure that shrinks by subtraction, from Termination's table, now readable through `te@`) must be in its measure's own input rule: that rule's largest value must be at most the limit, or the program is refused (25). That way every caller, the prompt included, is checked against it.
- **`a:keep`** is checked per word where its exits are joined: a word tagged `a:keep` that may leave A changed is error 20.
- **Bug found while testing:** the run's own word for recording an exit was named `record`, which hid decl.fs's `record` in every word defined after it. Words defined before it, such as `cr-set`, still reached decl.fs's. It is now `exit!`. A name a module defines shadows an imported one only from that point on, which makes such a clash easy to miss.
- `fill-cells`, a trusted word in forthright.fs, doesn't pass Law 4: it stores to an address it doesn't know is a cell. So the run clears its byte flags with `c!` instead of calling it.
- **Tested:** test_run now compares range_check's program-wide refusals (raised by `prepare`, which the test used to skip) with `rn-prog`'s. The group generator adds memory declarations with a gap, a start outside the rule, two starts for one cell, two adjoining starts, and starts on cells around the region; `rec N` on the recursion, sometimes below its input rule's bound; and `a:keep`. On 600 programs over four seeds every result agreed, with program-wide refusals 22–25 and `a:keep` refusals. `where` and formula rules aren't generated yet. The run's words with the law modules (1186) pass Laws 1–4, with 609 stores left for Law 5.

## 2026-12-24: F5, the formula reader (reader only)

- **Decision (user):** F5 is the reader only. Formulas are read and checked for form; every checker still refuses using one as needing Law 8 (run errors 16 and 21, term error 1). Checking output formulas and `dec [ … ]` measures comes with Law 8. **Also decided, for then:** an output equals its formula when the interned nodes are the same, with the operands of `+ * and or xor =` compared in a fixed order, so `x 1 +` equals `1 x +`.
- **decl.fs only marks formulas.** Its parser, operator table and term store (`dt-terms`, `$6e000`) are gone. An output formula item is `start end -1 t`; `dec [ … ]` is key 11 and `where [ … ]` key 10, with `start end t` as arguments. `start` is the first byte after the `[` token, `end` the `]` token, `t` the declaration's text in the log copy, where the input names are. decl_table.py keeps text offsets and `Table.image` makes them addresses.
- **formula.fs, module `formula`** (after run.fs): the reader kit's tokenizer, lookup and numbers over a vocabulary of the 14 formula operations (rows holding the opcode; the op table gives the operand count). An input name pushes that input's node, `A` the A node, a number a constant, and an operation runs the run's step alone (`rn-step`, no precondition: a formula is read, not run). Inputs are read untyped for now; matching the word's entry intervals comes with Law 8. Exports `fo-read ( start end t -- )`, `fo-all`, `fo-err`, `fo-at`.
- **Input names** are read again from the text: the tokens before the first `--`, unless a `|` or a formula comes first. Per P1, an input named like a formula word (an operation or `A`) is refused: new error 27. A full run arena is 28. Error 25 (term store full) is retired.
- **Order:** the formula pass runs after the whole table is read, in log order (`Table.formulas()`, `fo-all`; Decls does the same for the Python checkers), so a table error always comes first.
- **Not yet:** program words in formulas (a call node from the summary), and reading formulas with the inputs' rules.
- **Tests:** test_formula.py (quick, shardable 2): random programs with formulas, good and broken, fo-all against `Table.formulas()`; every formula error by hand; 32 values at once is allowed and 33 is not; formulas are read into nodes by the step. test_decl_table and crosscheck_decl now check the marks; test_run's system loads formula.fs, and its Laws 1–4 check covers the `fo-` words.

## 2026-12-24: F6, the one-run checker cross-checked as a whole

- **run_harness.py** holds the one-run system (ForthRight, decl.fs, parts.fs, ivals.fs, effects.fs, depth.fs, term.fs, run.fs, formula.fs) and a driver word, `one-run ( n -- d s p t q k e )`: the declaration table and formulas, Stack effects, Max stack depth, Termination, the program-wide part of Value ranges and then the groups of parts (part-table), then each word that is not an inline part, up to the first refusal. A refusal stops what follows, except Max stack depth's, which is independent. The same word runs in the model and natively, and one `judge` compares everything with stack_check, depth_check, term_check and range_check: every stage's verdict and reason, effects with the inline flag, peaks, termination results, and every summary cell for cell.
- **parts.fs joins the run's pipeline.** The run had no check of part groups (no parent, used from outside, address taken); range_check makes it inside `prepare`, after the program-wide checks, so part-table runs right after rn-prog, with its codes 1-3.
- **A difference found and fixed:** the run refused an output that broke its rule (15), and a failed join (4), at the exit where it happened; range_check tells both only after all paths, so a later path's store error (18) came first there. Frames grew to 208 bytes: +192 keeps what went wrong at an exit, told when the frame is done, 15 before 4, before a:keep's 20, as range_check does.
- **Suites:** crosscheck_run.py (test_run's words and groups, and the programs of many words, now in gen_programs.py) in the model; native_run.py, the system built on the target by tr.hal, about 1200 programs in 14 s under rvemu, judged the same way, with native == model on the first cases. test_run's random cases use the same judge; crosscheck_effects.py's comparison is gone, its generator kept as gen_programs.py. test_formula sets up through `or-setup`.
- **Against the old checkers:** not compared directly. law1.hal, law2.fs, law3.fs and walker.fs are each cross-checked against the same oracles (crosscheck_law1/2/3, crosscheck_walker), so they agree with the run through them; the walker's own differences from range_check (arcs) are already counted there.

## 2026-12-24: Stage G, the old checkers retired

- **Decisions (user):** retire all five old checkers, swapping in the one-run checker wherever a test used one as a subject or a native test, and dropping law1.hal's uses as an independent second check; the red-team sandbox's crosscheck tool now offers the one-run checker.
- **Gone:** law1.hal, law2.fs, law3.fs, walker.fs, arcs.fs; law1_hal_harness, law2_forth_harness, law3_forth_harness, walker_harness; crosscheck_law1/2/3, crosscheck_walker, crosscheck_walker3, native_law2/3, native_walker, test_law2_forth, test_law3_forth, test_walker, test_arcs; native.py's per-checker sections; stack_check.parse_comment, the Python mirror of law1.hal's counter. decl.fs's formula parser went in F5. The version 1 log converter was never built: the log kept its shape.
- **Swapped in:** test_rv and test_rv_batch run the one-run checker natively (against the model and the oracles); test_tr_native builds the one-run system on the target, from memory and over the UART (2527 words in 1.9 s); test_decl_table, crosscheck_decl and crosscheck_parts read ForthRight with the one-run checker as their big real program (2497 declarations, 1031 parts); test_build_cache layers ivals.fs; exact_audit's sets are decl, run, reader, arith.
- **The decl harness's copy area grew** to fit that program: a 160 KB log, an index of 3072 definitions, 124 KB of records, below $70000 (decl_forth_harness.py; crosscheck_logs' dump is bounded by the program-wide area).
- **Red team:** `crosscheck` compares decl.fs with decl_table.py, then the one-run checker with the Python checkers (run_harness.judge); a log longer than the harness's 32 KB is reported, not compared. The snapshot holds the one-run system and is stale when any of its sources changes. The sandbox's isolation and the host-only token are unchanged.
- **Docs:** law1-hal-checker, law2-forth-checker, law3-forth-checker and walker-design carry a retirement note and stay as records.

## 2026-12-24: The decision audit, and what it settled (decision-audit.md)

- **Decided (user):** fix the deviations the audit found.
  - **One run for every law, as approved** (run-design §1): Stack effects, Max stack depth and Termination become hook modules called by the run at each item of the word being checked, not passes of their own. Termination works on the run's nodes, so there is one interning mechanism.
  - **Helper parts:** every definition is run once, in log order. A part run inline (tagged `part`, no reference to itself) is run alone first, for Laws 1–3 only, with Value ranges' checks off; its parent's run takes it inline for Value ranges, as now.
  - **Errors:** the run stops at the first refusal in log order: declarations and formulas first, then the program-wide checks, then word by word; within one word, Stack effects, Max stack depth, Termination, the word's `rec N` bound, then Value ranges. Reported as stage, word and code.
  - **Arenas (`Sx`) in the trusted checker,** at the checks the Python oracles already make, before the Memory safety design.
  - **Starting values against memory:** the checker takes the image's data space as an input, an address and a length with the program address it starts at, like the log copy. On the target that is live memory, on a host the image file; the certificate is tied to the image hash.
  - **Interning as decided** (2026-12-21): tables sized from the word's length, entries at or above the node arena's counter read as empty, nothing cleared.
  - **Narrowing back through ±c, c−x and invert,** as decided (P5), in the run and in range_check together, so they still agree exactly.
- **How the run serves Laws 1–3:** they read the items of the word being checked in log order, which the run visits exactly once each: a `U`'s jump side runs only its target, and its fall-through resumes at the next item. A path Value ranges finds impossible is not dropped in the word's own frame: the rest of it runs with Value ranges' checks off, since Laws 1–3 don't prune paths. Inputs are 64 nodes pushed at the start, numbered from the top, the declared rules on the top ones, so Stack effects can find how many a word uses.

## 2026-12-24: The audit's fixes built: one run, arenas, the image, interning, narrowing back

- **One run (1a):** nodes.fs holds the nodes, the stacks and A, interning and the step; effects.fs, depth.fs and term.fs are hooks the run calls at each item of the word being checked, before the run runs it. `rn-all` runs every word in log order and stops at the first refusal, reported as stage, word and code (stages 1 declarations and formulas, 2 program-wide, 3 Stack effects, 4 Max stack depth, 5 Termination, 6 the `rec N` bound, 7 Value ranges). Inline parts run alone first with Value ranges off. Commit 0145468.
- **Arenas in the one run (1b):** the checks range_check and stack_check/depth_check already made, no more.
  - Stack effects: `lit D Sx` pairs within a word, the descriptor cell as a literal (10), switch out before leaving (9), no re-entry through a call (11), at most 24 descriptor cells in a program (12). A word's flags carry the descriptor cells its arenas enter (bits 8 up), which calls use.
  - Max stack depth: while an arena is in, only the return stack counts.
  - Termination: `Sx` is no longer refused; only `X` is.
  - Value ranges: the pointer's rule is the memory rule on the descriptor cell (27 none, 28 not one range of cell-aligned addresses). While an arena is in, its stack has 16 placeholder items below its base; how deep it went and how many items it took that were already there are checked at the switch out against the pointer as the path knows it (29 overflow, 30 underflow). A fetch from a descriptor cell gives that value, so a test on it narrows the next switch; reading it while its arena is in is 31. Only `Sx` writes a descriptor cell: a store at a known address is 32, one that might reach it an obligation for Law 5. A part's exits join the descriptor values, and a call forgets those of the arenas its callee enters. Frames grew to 384 bytes for this.
- **Starting values against the image (1c):** `rn-img`, `rn-img-at` and `rn-img-n` give the image's data space; a declared start the image doesn't hold is refused (26). The harness passes the program image; crosscheck_run boots declared starts four times in five so both outcomes are tested.
- **Interning as decided (1d):** a table of 2^bits cells sized from the word's length, entries outside the node arena's used part read as empty, nothing cleared.
- **Narrowing back (1e, P5):** a fact on a value made by x + c, x − c, c − x or invert, where the operation can't have wrapped (for the operand's range, and for the narrowed range), narrows x as well, and so on down the chain. At most 32 facts per test. Built in run.fs and range_check.py together (`made`, `back`, a worklist in `refine`), so they still agree exactly.
- **Tests:** gen_programs.arena_src makes programs with two arenas, guarded parts, nested switches, calls and pointer reads; crosscheck_run and native_run include them. test_run has three hand cases for narrowing back (0..60 through +c, through 200 − x and through invert). The run's 1612 words pass Laws 1–4, with 938 stores left for Law 5.
- **Still from the audit's §3 backlog:** the Memory safety design itself.


## 2026-12-24: Memory safety, the first answers (recorded late)

These were given in the Memory safety discussion before the decision audit and weren't written down then.
- **Allow-list by default (user):** every load and store must lie inside a region the word is allowed to use; anything else is refused. This is Law 5 as law-roadmap.md states it.
- **Footprints (user):** inferred by default, from each word's loads and stores, with optional declarations (`writes R`, abstract-machine-study §18) that are checked against what is inferred.
- **Variables and buffers in a module's arena (user):** a module's variables and buffers are cells of its own data arena, accessed at a fixed offset from the base; the checker proves at compile time that each offset lies within the arena. This is the constant-offset access decided 2026-12-12, and module ownership of regions (2026-12-20).
- **What the first version proves about structures (user):** capacity bounds and index-typed cells (§16, `@nodes: -> nodes`). "An index stays below a stored count" and "a tag decides the payload's layout" are left to user laws and Functional correctness.

## 2026-12-24: Memory safety: one copy per load; unplaced accesses refused

- **Decided (user):** a module's ordinary variables have one copy per load. Per-thread state uses `TVARIABLE`; per-object state goes in records in an arena, addressed by index, as a library. Every variable's address is a constant after loading.
- **Decided (user):** a load or store must provably land in one region. One that might fall in either of two regions is refused, even if both are allowed, so footprints stay exact.
- **Settled from the record:** a module's fixed data area is automatic (study §19.3); a stack arena exists only where the code writes `ARENA:` ("what is written is what is compiled"). `main`'s variables are `main`'s, since the top level is an implicit module (2026-12-20).
- **Noted:** error 32 (2026-12-24) refuses every store to a descriptor cell, copied from range_check. The 2026-12-19 memory model allows a store while the arena is inactive, with a value meeting its pointer rule; Memory safety relaxes it to that.
- memory-safety-design.md gathers the design, proposed for approval.

## 2026-12-24: Memory safety approved; M1's log additions

- **Approved (user):** memory-safety-design.md and its build order, M1 to M5.
- **Decided (user): imports and exported regions go into the log.** `IMPORT` writes an import mark naming the module; `export` after a `VARIABLE` or `BUFFER:` marks its region exported. M2 then checks reads exactly as designed: a word's own module's regions, and the exported regions of modules it imports.
- **Decided (user): hand-placed memory is declared, then moved.** M1 adds a raw region declaration for memory not made by a defining word, owned by the module it appears in. M5 declares ForthRight's own areas with it, and moves the checker's work areas (today addresses held in variables, such as `rn-arena @`) into buffers and arenas of its own, since a pointer held in a variable can't be placed in a region.

## 2026-12-24: Memory safety M1 built: regions, owners and imports in the log

- **Decided (user), the plan as asked:** a region is `@$first..$last:kind`, kind one of var, buffer, arena, ring, memory, so those words can't be RANGE names (decl error 29). Its owner is the module the log has it in; it belongs to the definition just before it, and is exported when that definition is. Modules are numbered by their module marks, from 1; everything outside every module is module 0, so main and the kernel are one module in the log for now. `table:`, `values:` and `TVARIABLE` get regions when they are built. M1 only gathers; nothing is refused until M2.
- **ForthRight:** `VARIABLE` records a var region and `BUFFER:` a buffer region, right after the word's definition; `ARENA:` records its descriptor and its cells, and `RING:` its descriptor with the counters and its elements, both after the name's definition; `a n memory` records hand-placed memory. `MODULE` numbers each module (descriptor +48, counter at $70090); `IMPORT` and `REEXPORT` write `import N` or `reexport N`.
- **decl.fs and decl_table.py:** region tags, key 16 (start, end, kind); `import` 17 and `reexport` 18, each with a number; error 29 for a RANGE named like a kind.
- **mem.fs** (module mem, the Memory safety law module) and **mem_check.py**, its oracle: one walk of the log after decl-table gives each definition's module, the regions (start, end, kind, owner, definition, exported), the imports, and each module's enclosing module. In the run's program-wide stage, after `rn-prog` and before the groups of parts. Codes 33 to 37: a table full, or module marks that don't nest.
- **Harness:** the copy area moved up 16 KB (LOG at $34000; the node arena 48 KB, the summaries 16 KB), since ForthRight's data space had reached $30000; Memory safety's tables at $64000 to $67400, read back natively too. The judge compares them cell for cell.
- **Tests:** test_mem.py (ForthRight's defining words, exports, imports, nesting); gen_programs.memory_src in crosscheck_run and native_run; crosscheck_decl's fuzzer has the new forms and error 29. The checker's own words, mem.fs's included, pass Laws 1–4 (1904 words; 1278 stores left for Memory safety).

## 2026-12-25: Memory safety M2 planned: placement, permissions, nested modules

- **Decided (user): a nested module may read every region of the modules around it**, internal ones included, as their names are visible inside (test_modules), and what those modules import; it writes only its own regions (§19.1).
- **Approved (user), the M2 plan:**
  - Checked: `@ ! c! w! c@ w@` and the operations through A. The bytes an access could touch must lie inside one region the word's module may use: write only its own, read its own, the enclosing modules', and the exported regions of what they import, through reexports.
  - Codes, stage 8 (Memory safety), first error in log order within a word as now: 38 an access touching no region, 39 one not inside one region, 40 a store to another module's region, 41 a load the module may not make, 42 a memory rule not inside one region (program-wide).
  - A store that might touch cells under a memory rule must meet it or is refused (18); one that might touch a descriptor cell is refused (32). The "might touch" obligations end.
  - An unload mark releases the newest loaded module's regions and those of the modules inside it.
  - Arena and ring regions are plain regions until M4. Starting values are not accesses and aren't checked against regions.
  - Test programs get region declarations, so they still test what they did.

## 2026-12-25: Memory safety M2 built: placement and permissions

- **Built as planned (2026-12-25 entry above).** mem.fs: `ms-for` (a module's read sets, two bit sets of modules, held until the module changes), `ms-place` (codes 38–41), `ms-rules` (42), and unload (43); mem_check.py: `perms`, `place`, `rules`, and unload in `gather`. range_check calls `place` from its Value ranges pass when given a layout (`Checker.mem`); the run calls `place` at every access, with the module of the frame's definition.
- **The run:** the byte and half-word fetches and `c@a+` moved from the special cases to the memory operations, after `place` is defined; a store's "might touch" branches are refusals. The stage of a pass error is 8 for codes 38–41.
- **range_check keeps a mode without Memory safety** (no layout): the trusted code's Laws 1–4 tests (test_forthright, test_decl_forth, the run's own words) use it until M5, and there "might touch" stays an obligation.
- **Test programs:** test_run's straight-line words and gen_programs' programs declare all of memory one region, so they test the same laws as before; test_run's groups declare the regions their accesses use; the arena programs declare their descriptor cells. gen_programs.memory_src now plans regions and has words load and store in and near them, with unloads. test_mem.py has 20 hand cases for codes 38–43 and 18.

## 2026-12-25: Memory safety M3 planned: footprints, `writes`, `pure`

- **Decided (user): ForthRight resolves `writes name`.** The log stays name-free: ForthRight looks the name up while compiling the declaration, runs it for the address it gives, and writes `writes $a`; the checker reads the region holding a. The name must be a constant: `const,` marks its entries with flag 64 (VARIABLE, BUFFER:, ARENA:, RING: and the like). Anything else is a compile error; an address in no region is refused by the checker (46). This is the option chosen, with one address in place of the range, since ForthRight's dictionary doesn't hold a region's size.
- **Decided (user): `pure` means an empty footprint:** no loads, no stores, no `Sx`, no I/O or translator operations, and callees likewise; refusal 45. This settles the detail left open on 2026-12-22 (reads are forbidden too). Callees count by what they do, from their footprints, not by their tags.
- **The plan (sent 2026-12-25):** read and write sets of regions, a bit each by their place in mem.fs's table, in the run's summaries and range_check's results, compared by the judge; loads, stores and calls add to them, inline parts add to the word running them, only paths with Value ranges on count; `lit D Sx` writes the regions holding D and those its pointer's range touches; 44 a write outside a declared `writes`.

## 2026-12-25: Memory safety M3 built: footprints, `writes`, `pure`

- **As planned (entry above),** with these specifics:
  - mem.fs keeps the word's footprint (fpr, fpw, fpx), recorded while Value ranges is on (`ms-rec`, set by the run before each hook); `ms-sx`, `ms-add` (a callee's footprint from its summary), `ms-fx`, `ms-check` (46, 44, 45 in that order); a summary ends with 17 cells, reads, writes, fpx. The run's `fp-told` checks at the word's end, after a:keep and before the summary.
  - range_check: `fp` per body pass, returned in each result and unioned at every call; `fp_check` in `summary`; IMPURE (mem_check) are the operations whose rows have effect bits 16, 32, 64, 128 or 256.
  - ForthRight: `:` passes its declaration through `decl-hook` ($70098, set to `fix-writes` once it exists); `const,` marks constants with flag 64, so `writes` runs only a constant for its address; any other name is an error.
- **Certificates get footprints with M5,** not now: merkle.py's checks of the trusted code run range_check without a layout until then. range_check's per-word results (check_one) carry them, by the words owning the regions.
- **Tests:** test_mem.py adds 12 M3 hand cases and ForthRight's `writes` resolution; gen_programs.memory_src tags words `pure` or `writes` and chains calls; the judge compares every summary's footprint.
- **Fix (2026-12-25, test_merkle):** merkle.py restores summaries from certificates without footprints, so a call to such a callee failed with KeyError. range_check now reads a missing footprint as empty when it has no layout, and refuses the call when it has one (a certificate can't vouch for a footprint until M5 puts footprints in certificates).

## 2026-12-25: The outside review's issues fixed (Grok, of ff80b8e)

- **Red-team snapshot:** `snapshot_version()` hashes every text in `run_harness.SOURCES` and the driver, plus the harness files, so nodes.fs, mem.fs, halforth.hal and prims.fs can't go stale.
- **The image window: a distinct refusal, 47.** A declared start reaching past the window the checker is handed (program addresses 0..$3fff in the harness) is refused as not checkable, not as error 26 ("the image does not hold it"); the oracle's window check does the same. The window stays 16 KB: the harness's copy area has no room for all of data space.
- **The red team reports both verdicts:** `check` gives the Python checkers' verdict and, under `one_run`, the trusted checker's own (stage, word, code), for logs that fit its 32 KB harness; longer logs are said so. The cap is documented in KNOWN_GAPS; raising it waits for M5's move of the harness's work areas.
- **At most 8 arena descriptor cells (was 24, my number when building Sx):** the run keeps what each path knows of 8; effects.fs's error 12 and stack_check.descriptor_cells now agree, checked before any word; test_mem has 8- and 9-arena programs.
- **exact_audit.py:** the run set includes nodes.fs and mem.fs, with the current roots (decl-table, rn-regions, rn-prog, rn-all, fo-all, part-table, ms-gather); a root that isn't defined stops it. It audits 2069 words of the run set, all passing.
- **merkle.CHECKER_FILES** also hashes the trusted checker's Forth sources and mem_check.py, so a change to the checker voids every certificate.
- **Docs:** README (the native emitter, Memory safety's status, mem.fs and nodes.fs), KNOWN_GAPS, the test docstrings naming the retired HAL Law 1 checker, run.fs's frame size. test_rv says plainly when llvm-mc isn't installed.
- **CI:** docs/ci-tests.yml (to be copied to .github/workflows/ by the user: this session's GitHub access may not add workflows) runs the quick suite on every push and pull request, and the full suite nightly and by hand, with llvm installed.
- **Left for M5, as decided:** ForthRight's hand-placed addresses, the harness's fixed copy areas, and the Python DRIVER string.

## 2026-12-25: Memory safety M4 planned: arenas

- **Approved (user), the M4 plan:** an arena's cells while it is switched in: no access by address (48); a load from them while it is out needs a live item, at or above the pointer, known from the ranges or because the address is `P + c` (c ≥ 0) for the very value the path holds as the pointer (49); the arena of a cells range is the one whose pointer rule's range it touches.
- **Decided (user): stores to an arena's free cells are allowed** while it is switched out; only loads need a live item.
- **Decided (user): index-typed cells are written `@first..last:index R`**, R an address in a region (ForthRight resolves a name, as for writes): each cell holds an index i with R's start + 4i inside R; stores must meet it, loads get 0..count−1.
- **Decided (user): a descriptor store is written `lit D !`,** the cell as a literal just before `!`, as Sx requires; it counts as entering that arena in Stack effects, so re-entry (11), callers forgetting the pointer, and parts handing the new value back all apply. While the arena is switched in, it is refused (32), and any other store that might reach a descriptor stays refused (32). This is how the 2026-12-19 "store while inactive" is built.

## 2026-12-25: Memory safety M4 built: arenas

- **As planned and decided (entry above).** The run: `ac-chk` after placement (48, 49, with `rel?` for P + c by node identity), `d-exact?`/`d-st` for `lit D !` (dv set to the stored node), `reg-ix` and mem.fs's `ms-count` for index rules (50), `d-meet` factored out of `d-rule`. effects.fs and stack_check: a `lit D !` adds D to the arenas the word enters. range_check: `arena_cells` in the pass, `pointer_range`, `store(... lit, frames, desc)`, index rules resolved in the Checker from the layout (any value without one). The program-wide stage now gathers Memory safety's tables first, then the run's rules and starts, in both checkers. Stage 8 is codes 38–49.
- **Tests:** test_mem.py has 17 M4 hand cases and ForthRight's `index name`; test_arena's descriptor-store case follows the decision (lit D ! allowed; not literal, switched in, or breaking the rule refused); gen_programs' arena programs declare their cells and store descriptors and touch cells; crosscheck_decl fuzzes `index`, `writes` and `pure`. The checker's own words pass Laws 1–4 (2105); exact_audit's run set, 2126 words.

## 2026-12-25: Memory safety M5 planned: the trusted code

Measured first: with Memory safety on, 291 of the checker's 1021 words are refused: about 250 for addresses passed as values (records, reader context blocks, dictionary nodes, table bases held in variables), 12 for writes to another module's variables, and the dictionary's memory is allotted between regions.
- **Decided (user): an address-in-region rule.** `r:in R` on a stack item, or `in R` as a memory rule, means a cell-aligned address inside region R; `in R/16` the address of a 16-byte record in R, so `r 12 + @` places. ForthRight resolves R's name, as for `writes` and `index`. The code mostly stays as it is.
- **Decided (user): setter words in the owner.** §19.1 stands: a module exports words that write its variables, and other modules call them.
- **Decided (user): the innermost region decides.** When regions nest, an access is placed in the smallest region holding it; that region's owner, permissions, footprint bit and rules decide. Regions that overlap without nesting: an access held by both is refused (39). This revises M2's "every region holding it must allow it".
- **Decided (user): the harness tables are declared and stay in place,** revising 2026-12-24's "move the checker's work areas into its own buffers": the driver declares each table with `a n memory`, and the variables holding their addresses get `in R` rules. Data space doesn't grow.

## 2026-12-25: M5 (a) built: the innermost region decides

- Both checkers pick, for an access, the smallest live region holding all its bytes (the first of equal ones). Every other region holding the bytes must hold that one; otherwise 39.
- That region alone decides write (40) and read (41) permission and is the one added to the footprint. `writes $a` names it, and index rules count its cells.
- An Sx adds the descriptor's innermost region plus every region touching the pointer range, as before.
- No deviation from the approved decision.

## 2026-12-25: M5 (b) decided: the address-in-region rule (user)

- Written `name:in R/S` on stack items (inputs and outputs) and `@a..b:in R/S` on variables. `in` takes the next token as the region; `/S` is the item size in bytes, default 4. Not in RANGE definitions yet.
- ForthRight rewrites R to the address its name gives: `in $a/16`.
- Meaning: take the innermost region holding a, among the regions declared before the word. The values are start..end−S, cell-aligned (tz 2).
- S must be a multiple of 4; otherwise it's a declaration error. No such region, or a region smaller than S, gives code 51 (program-wide).

## 2026-12-25: M5 (b) built: address-in-region rules

Built as decided, in both readers (decl.fs and decl_table.py), both checkers (mem.fs `ms-ins` and mem_check `resolve_ins`, with range_check reading the result), and ForthRight (`fix-writes` for `q:in name/S`, `in-rule` for VARIABLE and BUFFER: rules).

Choices made inside the decision:
- **Unresolved in the table.** The rule is stored as `a S -2` (tz −2, like a formula's −1) and rewritten in place once the regions are gathered. This happens in the program-wide stage, before the memory-rule check (42).
- **"Declared before the word"** means regions of definitions up to the word's own. A region belongs to the definition before it, so a VARIABLE's own region counts. Program-wide declarations see every region.
- **Unloaded regions count.** The resolution is static, and the words of an unloaded module go with it.
- **Overlap.** Regions holding R that overlap without nesting give 51, the same way placement gives 39.
- **Names only.** As with `writes`, ForthRight requires a constant's name. A raw `$a` in ForthRight source is an error. The log form `in $a/S` is only what ForthRight writes.
- **Reserved names.** `in` joins the names a RANGE may not take (29). A token ending in `:in` is always an in-rule item.
