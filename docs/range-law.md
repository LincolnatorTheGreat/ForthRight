# Value ranges (Draft 0, witnesses 2026-11-28)

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

**The law.** Every HAL precondition on a *value* holds on every path:

| Op | Precondition |
|---|---|
| `L` `>` `S` | shift amount ≤ 31 |
| `/` | divisor ≠ 0 |
| `?` | select flag is exactly 0 or 1 |
| `@` `!` `F` `Q` | cell address is a multiple of 4 (for `F` and `Q`, the A register) |

Three further things must hold:
- every call meets its callee's **input contract**;
- every exit meets the word's own **output contract**;
- every call into a recursive word meets Termination's `rec:N` bound. This discharges the obligations Termination left open (`argument 1 must be <= 12 (needs Value ranges)`). **The bound must be on the recursive word's own input rule** (2026-12-04, red-team issue #5), so it holds for callers outside the program too, the prompt included.

The executable version is `range_check.py`, with tests in `test_range_check.py` and a soundness fuzz against the HAL model in `fuzz_range_check.py`. It runs Stack effects and Termination first.

---

## 1. Method: the same single pass as Termination, with ranges instead of terms

Each stack slot, return-stack slot and the A register holds an **abstract value**:
- an unsigned interval `lo..hi`;
- `tz`, the number of low bits known to be zero. `tz ≥ 2` means cell-aligned.

Each op has a rule for its result. For example:
- `a b +` gives `a.lo+b.lo .. a.hi+b.hi` if that can't wrap, otherwise the full range.
- `x #1f &` gives `0..31`.
- `i #4 *` keeps two low zero bits even if the multiply wraps, so `i #4 * base +` is a cell address whatever `i` is.
- Comparisons give a flag `0..1`. They're decided outright when the ranges don't overlap.
- `@` gives the full range, because memory contents are unknown.

**`U` tests narrow values on both sides of the jump.**
- Falling through `" #20 <` means the value is ≤ 31.
- Taking the jump means it's ≥ 32.
- Values keep an identity, so a test on a `dup`'ed or `over`'ed copy narrows the original too.
- Understood tests: `=` `<` and `T` (signed `T` only when both sides are non-negative), plus `#0 =` used as "not" on any of them.
- If a test makes a side impossible, that side isn't checked.

## 1a. Tags decide whether arithmetic is exact (stage D, 2026-12-23)

- **An untagged value is a machine word.** `+ - *` on it wrap as the hardware does; a result that may wrap is any value, as before.
- **A tagged value is a number** (`u32 s32 addr flag char`, later user tags). Its `+ - *` must give the true result in its reading, signed if either operand is an `s32`, else unsigned, or the word is refused. A literal or an untagged operand mixed in takes the tag and must fit it.
- The tag travels: through stack shuffles, joins, narrowing by tests, and a callee's tagged outputs. `<` on an `s32` compares signed; an `s32` contract is compared in the signed view, so `-5..+5` is one interval.
- `+% -% *%` wrap on purpose (`um+ nip`, `um* nip`, `swap invert um+ nip invert`); their result is an untagged machine word.
- The walker (walker.fs) enforces the same rule, error 48, with a reading cell in each node.

## 2. Contracts: rules on the declaration's stack items

**Since 2026-11-24, rules are written on the items of the declaration itself.** The full grammar is in hal-underlayer-spec §4.

```
([ x u:..31 -- y ])            u <= 31  (name:rule)
([ a 1.. -- q ])               the top input is >= 1  (a rule alone)
([ c:0..255 -- d:..9 ])        an input and an output range
([ a:cell -- n ])              a is a multiple of 4
([ x:u32 -- y:i8 ])            RANGE names:  RANGE i8 ([ -128..+127 ])
```

- **Rules are matched by position, not by name.** Names are optional, and only for the reader.
- **Signed ranges** have a bound written with `+` or `-`.
  - A signed range that crosses zero, like `-128..+127`, is two unsigned intervals. It's checked exactly at calls and exits.
  - Assumed on entry, it currently counts as any value; interval arithmetic that wraps around zero is future work.
- **Named ranges come from program-wide `range` declarations.** The checker resolves them, and the compiler never reads them. A RANGE may use names defined before it, and a name defined twice differently is an error. RANGE names also work in memory rules: `@2000:sh`.
- **A bare `cell` is a plain name.** Alignment is `a:cell`, or `cell` inside a RANGE (`RANGE ptr ([ 0..$ffffffff cell ])`).
- **A memory rule written among the items is an error.** It belongs after the `|`.

**Input contracts are assumed on entry and checked at every use:** at every call, at every tail jump, and at every **loop-back**. A loop is a self-jump, so the word's own input contract *is* the loop invariant.

**Output contracts are checked at every exit.**

**Tests made by a caller still count inside a helper it calls** (since 2026-11-24). Arguments keep their identity and how each flag was made, so ForthRight's IF helpers, which receive their caller's flag, narrow values correctly.

## 3. Each word checked once, from its declaration (revised 2026-11-28, witnesses.md §9)

> Until 2026-11-28 a word without a contract was checked at each use, on the values it was given, and a loop's invariant was found by repeating its body until the ranges settled, with widening after 3 rounds. That inference is now the untrusted `witness_ranges.py`, which `witness.py` uses to propose witnesses. The trusted checker only verifies them.

- **A named word is checked once:** from its input rules, or from **any input values** if it has none. Its outputs are computed in that one check (the join over all exits), and every caller gets that one summary. A flag-returning word still hands `0..1` to its callers automatically.
- **A loop is checked once, from its invariant.** A loop is a ForthRight loop part, an `HLPR:` helper, or any word that jumps to itself. Its invariant is its declaration's input rules plus `A:rule`, written after `FOR` or `BEGIN` (forthright.md §6e). It must hold:
  - where the loop is entered, checked in the parent like any call;
  - again at every jump back (*at the jump back, input 2 may be 0..20, but the invariant says ..10*).

  Between those, the body is analysed once, assuming it.
- **IF and CASE parts stay inline:** analysed in their parent with the values it passes, since they have no loop and run once per use. That's the only per-use analysis left, and it stays inside one definition.
- **A:** its rule at entry is `A:rule`, checked at calls and jump backs like an input rule. A passes through a call unchanged when the callee's one check shows it leaves A as it found it. That's computed in the same pass, like an output range. `a:keep` promises it, and a word tagged `a:keep` that may change A is refused.
- **A constant rule carries its alignment:** `$9018..$9018` is known to be a multiple of 4.
- **Errors name the word,** or the chain of inline parts (`walk-cell -> D758: @ address must be …`).

**Parts (foundation review R2).** A definition whose declaration carries the tag `part` belongs to its **parent**: the next definition in the log that is not a part.
- **References are restricted, and checked:** a call, tail jump or `U` to a part must come from its own group (the parent, or another part of the same parent). Anything else is rejected, e.g. `bb: uses pp, which is a part of aa`.
- **Taking a part's address is rejected,** since an `X` through it could run it with values nobody checked. A part with no parent after it is rejected too.

**"Checked at use" and "safe as used" are gone.** Every word is checked on its own, so every word is safe anywhere, and a prompt line needs only the same check as any caller.

**What it cost in annotations.** In decl.fs, parts.fs and law2.fs, witness.py wrote 21 witnesses, all `cell` on an address. law1.hal needed one change of style: its variable helper `vv` (`$18 vv` for `$9018`) was replaced by literal addresses. A word checked once can't tell a caller which variable it returned, so each variable's rule was lost through it. Forthright's VARIABLE already compiles to the literal address.

## 4. Memory invariants: values kept in variables and buffers

Values read from memory are unknown, so a pointer kept in a variable loses its alignment. A **memory invariant** is a rule on every cell of a region of memory: what values those cells may hold.

- **Checked at every store** that could land in the region, at `!` and at `Q`.
- **Assumed at every fetch** that must land inside it.
- **Every cell under a rule needs a stated starting value,** and that value must keep the rule. A missing or rule-breaking start is an error. There's no hidden default: `5 VARIABLE d ([ 1..10 ])` is a safe divisor from the moment it exists, and `0 VARIABLE d ([ 1..10 ])` is rejected.
- **Rules from several regions on the same cell combine,** by taking the overlap.
- **A store that might land in a region without meeting its rule:**
  - If it certainly lands there, it's an error.
  - If it only might, it's an obligation for Memory safety, for example: `finish: store to 0..4294967292 cell must not hit 0x11a6c (… needs Memory safety, memory)`. Ruling it out is exactly memory safety.
- **Byte stores into a ruled region** are handled the same way.
- **Invariants are program-wide.** They're read from the whole emission log, compile-time words included, not only from the words being checked.

### Layers, from the base up

Following the project rule of a minimal base with comfort built on it:

| Layer | Form | What it is |
|---|---|---|
| checker | `@A+N:rule`, `@A+N:=v` in any declaration | the only thing the checker reads. `@A:` means one cell. Hex addresses. Rules: `lo..hi`, `cell`. |
| base word | `holds ( a n rule-addr rule-len -- )` | records a rule **as text**, in an unnamed word's declaration. The compiler never reads the rule, so new kinds of rule need no compiler change. |
| base word | `starts ( a n v -- )` | fills every cell with v and records `=v` |
| built on them | `holds-range ( a n lo hi -- )`, `holds-cell ( a n -- )` | write the rule from numbers |
| sugar | `0 VARIABLE x ([ 0..99 ])`, `0 8 BUFFER: t ([ cell ])` | the starting value from the stack, then an optional list of rules after the name |
| user-built | `: FLAG ( f -- ) >r 4 var, dup 4 r> starts 4 0 1 holds-range ;` | typed variables in one line: `0 FLAG ready?` |

**The compiler is untrusted here too.** The compiler only fills in addresses. A wrong address puts the rule on the wrong memory, which gives a false error, never a false pass.

**A starting value is a claim, checked when the machine is at hand (2026-12-03, red-team issue #3).** `@addr:=v` says memory holds v when the program begins. When the checker is given the machine (a translated model, or `machine=` for a program view), it reads every declared start from memory and refuses one that isn't true: *memory at 0x10c is declared to start at 0, but it holds 413*. Before this, a declaration could claim a start on memory the compiler was using, and Value ranges trusted it. `VARIABLE`, `BUFFER:` and `starts` write the value and then declare it, so their claims are true by construction.

**The boot obligation (each port).** On hardware, start-up code or the image loader for a flashed image writes the declared starting values, and the image hash covers it. Where the checker can't read the machine's memory, the claim stays this loader's duty.

**Spans are checked as spans (2026-12-04, red-team issue #8).** A rule or starting value can cover billions of cells (`@$7ffc..$fff07fff:0..0`). The checker never lists them one by one; that ran it out of memory. It compares spans: two starting values clash only where spans with the same cell alignment overlap, a rule's span must be covered end to end by starting values that keep the rule, and the machine check reads memory only up to its end; the first claimed cell past it is reported as *holds nothing (outside memory)*.

**Merkle (to do when Value ranges joins `merkle.py`).** A word that reads a variable compiles only its address, so its content hash doesn't cover the rule it relied on. Each Value ranges certificate must therefore record the memory invariants it used, and a changed invariant invalidates exactly those certificates.

## 5. Results

**Soundness fuzz** (`fuzz_range_check.py`):
- Random words over every value-precondition op, with guards, contracts and a calling word.
- 1,056 programs accepted, 22,944 model runs on inputs meeting the contracts, boundary values included.
- **No value-rule violations.**

**`law1.hal` passes Value ranges.** It needed:
- two memory invariants with starts: `@9000:cell @9018:0..1 @9000:=0 @9018:=0`;
- one contract: `r ( addr ncells -- addr:cell )`.

That leaves Memory safety obligations at 8 store sites in 4 words. Those are its table stores, at addresses computed from a definition number.

Context matters a lot: checked word-by-word without it, the same file has 30 errors, all from calls like `#20 v @`.

**`law2.fs` passes Value ranges** with one invariant, written in Forthright as `0 VARIABLE log-addr ([ cell ])`. That leaves one Memory safety obligation. One real issue was found and fixed:
- `pre` re-read `tokst` after its caller had already tested it (`tokst @ 4 u<`). Value ranges can't assume a second read returns the same small value, and it's right: an interrupt or an aliased store could change it.
- **The fix passes the tested value on the stack:** `pre ( c t -- t:..3 )`.
- `law2.fs` still passes its own tests and still agrees with the Python Max stack depth checker.

## 6. Limits of draft 0

- **Intervals are unsigned.** A signed range such as −5..5 is the full range here. Signed contracts can come later if crypto or float code needs them.
- **No relations between values.** For example, `i < n` where n is another input isn't tracked. A test against a constant is.
- **`X` is rejected** (Typed execution tokens).
- **Byte stores into a ruled region aren't checked by value:** an error if they certainly land in one, a Memory safety obligation if they might.
- **Prompt lines aren't checked yet.** Until then, a store typed at the prompt can break an invariant.
