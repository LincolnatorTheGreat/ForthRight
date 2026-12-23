# Merging HALforth into tr.hal (study, 2026-12-22)

> **Revised 2026-12-23: the staged reader.** The merge is not a fixed word-based reader inside tr.hal. tr.hal stays a minimal character reader with cells it calls through for looking up and binding names. halforth.hal's raw-HAL prelude installs a word tokenizer and the list there and takes over the input, so the rest of the file is read word by word, as sectorforth builds its own parser. After the switch, tr.hal's table is replaced by the list; names end at a blank; `Th` compiles characters only; the log carries no names, only module and definition numbers. §2's "names first" rule is superseded. See design-decisions 2026-12-23.

Status: study. Decided 2026-12-22: numbers in the merged translator follow Forthright's rules only (§4.1, 4.2); vocabulary entries are a name plus a row (see design-decisions). Also decided: HALforth's dictionary becomes a plain linked list (the slower first compile of Forthright is accepted); after Forthright is compiled, dictionaries are crit-bit trees, one per module. Modules use import-local slots and export numbers, 12 bits of slot and 20 of number.

## 1. What each layer does today

**tr.hal** (16.7 KB file) reads HAL as a stream of characters:
- each character's cell in the character table says what it is: an operation, a prefix, a translation character (`$ # ; ' J U [ ]`), or a name;
- names are one or two characters, kept in a fixed table indexed by the characters themselves;
- `:c ([ … ])` defines a name, and its declaration goes to the log as a note;
- `Td Tl Tr Th Tw` are run-time operations that let a running program compile: start a definition, compile a literal, a reference or a character, and write a declaration.

**HALforth** (14 KB file, about 7.1 KB of code) is a program that runs on top of tr.hal. It reads Forth source through `Ik` and compiles it by calling tr.hal's `T` operations:

| Part | Code | What it duplicates |
|---|---|---|
| tokenizer | 0.35 KB | tr.hal's character reading |
| find and the crit-bit tree | 2.2 KB | tr.hal's name table |
| unlink and relink | 0.5 KB | nothing; used only by ForthRight |
| number | 0.9 KB | tr.hal's `$` and `#` |
| headers and declarations | 0.55 KB | tr.hal's `:c ([ … ])` |
| raw HAL replay, `hal0:`, `hal0-inline:` | 1.2 KB | tr.hal itself: it feeds the stored HAL back one character at a time through `Th` |
| the `:0` compiler | 0.12 KB | tr.hal's `:` and `;` |
| interpreter loop | 0.44 KB | tr.hal's loop |

**Finding:** almost nothing in HALforth is new capability. What it adds is long names, decimal and standard-hex numbers, words that run at compile time (`immediate`), and replaying a stored body inline. Everything else re-implements tr.hal at the level of words instead of characters.

## 2. The merged translator

One translator, reading **blank-separated words**:
- **Tokens:** split at blanks, once. HAL source is already written this way: tr.hal's 1,859 tokens and HALforth's 1,588 contain no two HAL items packed without a blank, so nothing existing changes. Only the seed keeps reading characters, for its own small subset, to translate tr.hal.
- **Names:** any length, in a linked list, newest first. The 1–2-character table goes.
- **Module 0 names are the HAL spellings.** `+`, `L&` and `"` are entries of module 0, so a HAL operation is found exactly like any other word. Forth names such as `dup` and `swap` are aliases: entries that point at the same module 0 entry, at no cost. prims.fs becomes a list of aliases.
- **Prefixed tokens:** `:name` defines, `'name` is an address, `Jname` and `Uname` jump. A prefix applies only when more characters follow it. A token that is the prefix alone is a name, so Forthright can still define `'` and `:` (written `:'` and `::`).
- **No `immediate` flag.** HALforth's only compile-time words are `[']`, `J0` and `U0`, which become the native forms `'name`, `Jname` and `Uname`. Forthright's own compile-time words (`IF`, `ELSE`, …) belong to Forthright's compiler, not the translator.
- **Inline definitions:** an entry can record the span of its body, and using it replays the span. This replaces HALforth's replay, and later the multi-operation `hal0-inline:` words such as the ring operations.

**What disappears:** all of halforth.hal: its tokenizer, number, find, crit-bit code, headers, declarations, replay and loop. tr.hal loses its character dispatch for names and its 1–2-character name table. **What tr.hal gains:** the word tokenizer (about 0.3 KB), list lookup (about 0.3 KB), the number rules (about 0.4 KB) and span replay (about 0.4 KB). Net: roughly 5–6 KB less code, and one front end to verify instead of two.

**How it fits the seed redesign:** the merged translator is exactly the front end. A word found in module 0 is sent to the seed as its ASCII spelling; any other word goes through the `&` mailbox; literals go through `#` or `'&`.

## 3. Declarations before the full checker

The translator needs only:
1. **Presence:** every definition has a declaration in the declaration brackets, right after its name. This is cheap and keeps the rule that nothing is undeclared.
2. **Bounds:** the text runs from the open bracket to the last close bracket before the close paren. tr.hal already checks this (error 18).
3. **Copying:** the text goes into the log verbatim, as the definition's note. A declaration outside any definition goes in as a program-wide note.

It never parses ranges, numbers, tags or rule kinds. That is the checker's job, so a mistake there can't be hidden by the translator. The tags Forthright adds for its helper parts (`| part`, `dec 1`, `may-end`, `forever`) are written by Forthright, not the translator.

**One gap to close:** HALforth's `\` reads an inline-only word's declaration and drops it, so `>r`, `r>`, `r@` and the ring operations have no declaration in the log. In the merged translator, an inline-only word's declaration should go to the log as a note attached to its entry, so the checker can check each use against it.

## 4. Open questions

1. **Numbers.** HAL text read by the seed uses `$` with 8 digits and `#` with 2, in digits 0–9 and J–O. Forthright uses bare decimal and standard hex. The merged translator could accept Forthright's rules only, since the seed reads only tr.hal itself, so J–O digits would stay in the seed. HAL code elsewhere (prims, hal0 bodies) would then be written with standard numbers. The alternative is to accept both, distinguished by digit count, which is a second rule.
2. **`#`** is a one-byte literal in HAL and decimal in Forthright's raw HAL bodies. With Forthright numbers everywhere, `#` could mean "decimal, one byte", which matches both uses.
3. **The bootstrap order.** The translator would read halforth.hal's replacement, which is nothing: forthright.fs would be read directly. forthright.fs's `:0 name … ;0` lines would become `:name … ;`. That's a mechanical rewrite, checked by comparing logs.
4. **The model.** hal_model.py would follow the same change, so the translator and its oracle stay identical.

## 5. Order, if adopted

1. The linked-list dictionary in HALforth (decided), checked by unchanged logs.
2. Word tokens and long names in tr.hal and the model, with HAL source unchanged.
3. Module 0 names and aliases; prims.fs as aliases.
4. Declarations and span replay; forthright.fs rewritten from `:0` to `:`; halforth.hal removed. Logs compared at each step.

## 6. Step 3 deferred (2026-12-23)

Splitting halforth.hal into a raw-HAL prelude and a rest written in its own word syntax turns out to move almost nothing. To read `:0` words at all, the prelude already needs the tokenizer, the list, entries, numbers, declarations, the `:0` compiler and the `hal0:` replay (the operations only become words through prims.fs, which is itself `hal0:`). That is nearly all of HALforth. What's left after the switch is the publishing lines. The split becomes worthwhile once module 0's names exist: with the HAL spellings in the dictionary as words, the prelude no longer needs `hal0:` or prims.fs to have operations, and everything past the tokenizer, list and `:0` could move after the switch. So step 3 goes with the module 0 names step.
