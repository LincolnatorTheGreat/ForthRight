# Design Review: Against "Minimal Base, Comfort Built On It"

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

**The principle** (design-decisions.md, 2026-11-24): each layer provides the smallest base the more convenient forms can be built from, and users can build their own. HAL tail jumps → Forthright IF is the model case.

**Answers so far (2026-11-24):**
- `[ ]` at both levels, with ranges inside declarations.
- No removals just for being unused. The HAL operation set gets its own review, by criteria.
- HALforth switches to the HAL's own allocator.
- The order in §5 is agreed.

**Bottom line.** Most of the system already fits. The misfits cluster in three places:
1. **Comments do double duty as declarations.** The checker reads text that looks like a comment.
2. **Dead or duplicated pieces in the HAL base:** `[ ]`, `,` and `$` are never used, and there are two heap pointers.
3. **Two places where the trusted or base part grew features that could live a layer up:** "checked at use" inference inside the trusted Value ranges checker, and control structures hard-wired into ForthRight.

Each item below is marked **keep**, **change** (recommended), or **decide** (your call).

---

## 1. Declarations vs comments (your proposal)

**Today.** In HAL, the `( … )` right after `:c` *is* the word's declaration. In Forthright, the stack comment is required and becomes the declaration. Annotations have piled up inside it as colon tokens: `rec:N` `dec:N` `a:keep` `u:..31` `a:cell`. Memory rules ride on fake unnamed words whose "declaration" is `-- @$addr+$len:rule`.

**Change: separate them.** `( … )` is only ever a comment. The translator skips it and nothing reads it. A distinct bracket holds what the checkers read.

**Is `[ ]` free in HAL?** Not formally. `[ … ]` is defined as "run once during translation", but **nothing uses it**: law1.hal, HALforth, the primitives and law2.fs have zero uses. ForthRight's `[']` is an unrelated Forth word.
- **Change:** drop the translation-time `[ ]` and reuse the characters for declarations. That's one translator mode fewer, so a simpler base, and it frees two kernel characters for a cleaner purpose.
- **"Not emitted" needs one correction.** A declaration produces no native code, but it **must still go into the emission log**, since that's how the checkers see it. So `[ … ]` is "logged, never emitted", exactly as declarations are today.

**Proposed HAL meaning:**

| Where | Form | Meaning |
|---|---|---|
| right after `:c` | `[ a b -- c ]` | the word's declaration |
| between definitions | `[ … ]` | a **program-wide declaration**, such as a memory rule. It's a new log record kind, so it no longer needs a fake word to carry it. |
| anywhere | `( … )` | a comment, never logged |

**Forthright spelling: decide.**
- **(a) Your `--( a b -- c )--`.** Visibly "stack effect". But it's heavy, and `--` appears three times in one declaration.
- **(b) The same `[ a b -- c ]` as HAL.** One notation at both levels, and short. It reuses `[ ]`, which standard Forth uses to switch out of compiling. Forthright has never defined those words, and its compiler reads the whole definition first anyway, so it doesn't need them.
- **My lean is (b).** Either way, the rest of the review doesn't depend on the choice.

**Ranges: decide, but I'd argue against pushed range literals.**
- **A range isn't a run-time value.** It's a fact for the checker. A range literal that pushes something would cost code or stack space at run time, unless every use consumes it at compile time. Then it's really declaration syntax wearing a literal's clothes.
- **Your bracket idea fits better.** A range is a declaration distinguished by its separator, `..` instead of `--`:
  - `[ 1..10 ]` after a VARIABLE or BUFFER: name: `5 VARIABLE d [ 1..10 ]`;
  - `[ x u -- y  u 0..31 ]` inside a stack effect. The per-name tokens become a name followed by a range, with no colons.
- **One grammar for everything inside `[ ]`.** That would be names, `--`, ranges `lo..hi`, and keyword tags (`cell`, `forever`, `rec 47`). That's the extensible part: each law claims its own keywords, and the compiler copies the text without reading it, as `holds` already does.

## 2. HAL base

| Item | Verdict | Why |
|---|---|---|
| `[ ]` translation-time run | **change: remove** | Never used. Frees the characters for declarations (§1). |
| `,` data comma and DHERE | **change: remove, or make HALforth use it** | Never used, because HALforth keeps its own heap pointer at `#7000c`. Two allocators for one job. Simplest: drop `,` and DHERE from the HAL, so allocation is a Forth-level matter. |
| `$` SYSVARS | **decide** | Never used. It's how a program could find CHERE, LOGHERE and the definition count, which `see` and the checkers will want. Keep if `see`/`seeHAL` will use it soon, otherwise remove. |
| `( … )` as declaration | **change** | §1 |
| `N` nip, `O` over | keep | Both can be built from the others (`% _`, `{ " } %`), but each is one instruction or two natively against four characters, and each costs only one small emitter proof per CPU. That's a fair trade, noted honestly. |
| `~` invert | decide | It's just `#ffffffff ^`. Used 7 times. Removing it is one emitter proof fewer, at the cost of one extra literal per use. A mild case either way. |
| `T` signed less-than | keep | It can be built from unsigned compare, but at about 7× the cost. Already decided for speed. |
| `M` um*, `K` um+ | keep | Not buildable efficiently. Needed for multi-word arithmetic: the quire and crypto. |
| `?` select | keep | The base for constant-time choice. |
| A register `A Y F Q` | keep, flagged | It adds machine state that every law must track, plus a discipline law. Justified by sequential-access speed. Revisit if the A law turns out costly. |
| `J U` tail jumps, DAG plus self-loops, write-once code | keep | The model case for the principle. |
| `B E` scopes, `D C Z \` W` | keep | The base the Forth compiler is built from. |

## 3. Forthright (stages A and B)

| Item | Verdict | Why |
|---|---|---|
| HALforth minimal, ForthRight in Forth | keep | Already the principle. |
| `unread` | keep | A base feature for any future syntax. |
| `holds`, `starts`, then `holds-range`, then VARIABLE sugar | keep, re-spelled | The right layering. With §1, the fake-word records become program-wide `[ ]` declarations. |
| `HAL:`, `hal0:` | keep | Small, built from inline words. |
| **Control structures hard-wired into ForthRight** | **decide: the biggest Forth-level misfit** | In classic Forth, `IF` is just an immediate word, and anyone can add a new control structure. In ForthRight, IF, loops and CASE are kinds 2–15 inside the compiler's own dispatch chains, so a user can't add one without editing ForthRight. **Fix:** make the base `:` a small engine: read items, find matching opener and closer, emit helpers bottom-up. Then let each control word register its own builder through a published API. IF, loops and CASE become the first users of that API. It's real work, but it's the extensibility Forth is known for. |
| Fixed-cell scratch in ForthRight | keep for now | A known bootstrap leftover. It goes away naturally if ForthRight is restructured as above. |
| Defining words top-level only; values from the stack | keep | Just decided, and Forth-native. |

## 4. Checkers (the trusted core)

| Item | Verdict | Why |
|---|---|---|
| Laws on the compiled HAL, compiler untrusted | keep | The core idea. Small trusted surface. |
| Obligations handed to later laws | keep | Nothing is silently assumed. |
| **Value ranges "checked at use" inference inside the trusted checker** | **decide: recommend moving it up a layer** | Re-running callees on actual arguments and inferring loop invariants works well: law1.hal went from 30 errors to 2. But it **grew the trusted checker**. The project already has a better pattern: **untrusted tools propose, a small trusted checker verifies.** An inference tool, untrusted and outside the trusted core, could *write* the contracts, including for ForthRight's generated helpers. The trusted Value ranges would then check only declared contracts, which is smaller and simpler. A wrong inference can only cause a rejection, never a false pass. It's the same split as compiler vs laws. |
| Contract grammar by accretion (`rec:` `dec:` `a:keep` `u:..31` `a:cell` `@A+N:`) | **change** | One grammar inside `[ ]` (§1). Each law claims its keywords. |
| Memory rules as fake words in the log | **change** | A program-wide declaration record (§1). This also helps Merkle: declarations get hashes of their own, and certificates can cite them. |
| Law checkers written in Python | keep for now | Prototypes. Rewritten in HAL or Forthright and cross-checked, as law1.hal and law2.fs show. |

## 5. Suggested order, if you agree

1. **Declarations (§1):** drop HAL `[ ]` translation-time code, `[ … ]` becomes the declaration, `( )` becomes only a comment, plus a program-wide declaration record in the log. Then update the translator, model, log format, all three declaration parsers (Python, law1.hal, law2.fs), stages A and B, and the sources. This is mostly mechanical, with cross-checks to confirm nothing changed.
2. **Remove `,` and DHERE,** and settle `$` and `~`. Small.
3. **Move Value ranges inference out of the trusted checker** into an untrusted contract-writing tool.
4. **Restructure ForthRight's control structures as registered builders.** Do this before porting more checkers to Forthright, since every new Forthright program benefits.

Items 1–2 change the HAL, so each port's proof list changes. Doing them now, before any real port exists, costs nothing in proofs. Later it would.
