# Decision audit (2026-12-24)

Status: items 1a–1e fixed and built 2026-12-24 (see design-decisions.md, "The audit's fixes built").

Why this exists: in the Memory safety discussion on 2026-12-24 I told you that reading an arena means loading its top pointer first, and I asked you questions the record had already answered. Both came from answering from my working summary of the project instead of from the decision log. This audit checks every entry in design-decisions.md, and the studies they point to, against what the code does now. Each item names the decision by its date in design-decisions.md.

It has five parts:

1. built differently from what was decided;
2. what I told you this session that conflicts with the record;
3. decided but not built yet;
4. built as decided;
5. superseded.

Part 1 needs your decisions. Part 3 is the backlog, which is expected. Parts 4 and 5 are there for completeness.

## 1. Built differently from what was decided

These are the real lapses in the code. Each was my choice during stages F and G. Some are recorded in the log, but none was put to you as a question.

**1a. The laws are separate passes, not modules over one run.**
- **Decided:** D1 and "the checker as producer and verifier" (2026-12-21); run-design.md §1, approved 2026-12-24. One run per word serves every law, and each law's words are compiled-in calls at fixed events (word start, each operation, a call, a loop-back, an exit, word end).
- **Built (F4a–F4c):** Stack effects (effects.fs), Max stack depth (depth.fs) and Termination (term.fs) are each their own linear pass over the log. Only Value ranges is the path-based run. The log entry for F4a gives a reason: Stack effects isn't path-based, and the run needs every callee's effect first. But it records my decision as if it were settled.
- **Effect:** four passes over each word instead of one. Termination has its own interned term arena beside the run's nodes, which is two interning mechanisms where the design had one. All four agree with their oracles, so this is a structural deviation, not a soundness hole.
- **Needs your decision:** accept the separate passes, or fold them into the run as hooks, as approved.

**1b. The one-run checker refuses arenas (`Sx`) entirely.**
- **Decided:**
  - Arenas built "across the model, Stack effects, Max stack depth, Termination and Value ranges" (2026-12-19).
  - run-design.md lists `Sx` among the run's special operations, leaving out only "`Sx` beyond today's checks".
  - The F3d entry (2026-12-24) says arenas "come with F4".
- **Built:** effects.fs (error 6), depth.fs (error 3) and term.fs (error 12) refuse `Sx`, and run.fs has no case for it (error 1). F4 never brought it.
- **Not caught by the tests:** the Python oracles accept `Sx`, but none of the generators make it. The cross-checks never saw the difference, and no test fails.
- **Effect:**
  - Arena code, ring.fs included, can't be checked by the trusted checker.
  - Stage G retired law1.hal, which refused `Sx` too, so nothing on the system checks arenas today.
- **Needs your decision:** whether `Sx`, at the checks range_check already makes, comes before Memory safety. My view is that it should, since the generalized-arena work you raised builds on it.

**1c. Starting values are not checked against memory.**
- **Decided:** red-team run 1, issue #3 (2026-12-03): "With the machine at hand, every declared start is read from memory and must be true." It was a real soundness hole: a declaration could claim a start, and Value ranges believed it.
- **Built:** range_check does this only when it's given the machine. The one-run checker's `rn-prog` checks that starts are consistent with each other and with their rules, but never reads memory. `run_harness.judge` calls range_check without the machine, so the comparison can't see the gap.
- **Effect:** the red-team fix lives only in the Python oracle, not in the trusted checker.
- **Needs your decision:** where the image comes from in the on-system pipeline. In a self-check, the checker can read the program's own memory.

**1d. Interning tables are fixed and cleared, not sized and forgotten by counter.**
- **Decided (2026-12-21):**
  - "Interning sizes its table from the word's length, so it never fills."
  - "Slots pointing at or above the node arena's counter read as empty, so newest-first forgetting needs no undo."
  - run-design §2 repeats it: "sized from the word's length… no generation stamps".
- **Built:** run.fs uses a fixed table of 2^10 cells, chosen by the caller, with chained buckets, and `rn-start` zeroes the whole table before every word. term.fs does the same with a 1024-cell table.
- **Effect:** sound, but each word pays a 1024-cell clear, and the decided mechanism isn't the one built.
- **Proposal:** build it as decided. It's small: a node arena counter, and bucket heads at or above it read as empty.

**1e. Narrowing back through ±c, c−x and invert is still missing.**
- **Decided:** P5, revised 2026-12-22. Narrowing back through these stays in the trusted verifier.
- **Built:** only range_check's facts. F3a deferred the rest "as a named difference" after F3, and it was never done.
- **Proposal:** build it next to 1d, as a named difference from range_check, with its own test.

**1f. Smaller choices I made without asking.**
- F5 reads formula inputs untyped, so a formula's nodes don't yet equal the run's nodes for the word. Law 8 will need that.
- F5 has no program words in formulas, though P1 includes them. Both are recorded in the F5 entry.
- F6 left out the direct comparison with the old checkers. I flagged this, and stage G then retired those checkers.
- F1 built a group reader (`gr-span`), but the run doesn't use it: it runs parts inline from calls.
- The red-team `crosscheck` tool compares the one-run checker only on logs up to 32 KB, so a `lang: forthright` program isn't compared.

## 2. What I told you this session that conflicts with the record

1. **"Arena access means loading P, then adding an offset."**
   - Wrong. 2026-12-12 decided that constant-offset reads come with the arenas.
   - The record's index-from-P rule (Memory model, item 3, 2026-12-19) is about stack-like access and computed indexes. It doesn't rule out a fixed offset from the fixed end.
   - Your proposal is what was decided.
2. **"Buffers and variables should stay fixed addresses outside arenas."**
   - This went against 2026-12-20: every word is in a module, and a module owns its regions and lives in its own arenas.
   - It also went against abstract-machine-study.md §20, where a `VARIABLE` is a region owned by its module (decided as "module variables as designed", 2026-12-22).
3. **"Can a module be loaded twice?", asked as an open question.**
   - 2026-12-22 decided `TVARIABLE`: one copy per thread in its context block, addressed as the context base plus an offset.
   - Several live copies of a module's state was the case it was decided for. What's still open is only whether a module's ordinary variables can have more than one copy.
4. **Footprints, inferred or declared, asked as open.**
   - abstract-machine-study.md §15 (proposed, 2026-12-20) already has footprints as part of each summary: the write set from its stores and the read set from its loads.
   - §18 (2026-12-20) has `writes R` as the declaration word.
   - §19 (2026-12-20) makes the footprint check what enforces a module's ownership of its regions.
   - So inference with optional declarations was in the studies. Only §15 is marked "proposed", so asking you to confirm it was right, but I should have presented it as the studies' proposal, not as a fresh question.
5. **"Memory safety is about a third designed."**
   - This left out module ownership of regions (2026-12-20) and `TVARIABLE` (2026-12-22).
   - It also left out tables as regions for `X` (D5, 2026-12-21), and the layered memory models with region-plus-handle addressing proposed in abstract-machine-study.md §16.
   - The design is further along than I said. Those pieces are scattered across the studies and haven't been gathered into one document.
6. **"Law 6 isn't started."**
   - D5 (2026-12-21) decided how `X` is checked: by its operand's node, accepted only for a load from a table region or a `defer:` cell.
   - The design exists; what's missing is the build.

## 3. Decided but not built yet

This is the backlog, expected at this stage. The dates are the log entries.

- **Memory safety and the memory map:**
  - modules owning regions and living in their own arenas, with footprints (2026-12-20);
  - module variables and `TVARIABLE` (2026-12-22);
  - buffer sizes visible to the checker (open since the `BUFFER:` entry);
  - obligations as structured RPN terms (2026-12-19);
  - the interference law (2026-12-02).
- **Arenas:** constant-offset reads (2026-12-12), and the freshness tag for P-relative indexes (2026-12-19). In the trusted checker, the arenas' existing checks too (see 1b).
- **`Sp`** (2026-12-22): it's in the model and the op rows. ForthRight doesn't yet compile `r@` in arms to it, and the checkers refuse it.
- **The `pure` tag** (approved 2026-12-22).
- **Hashes and the log:**
  - D2, interface and code hashes: merkle.py still uses callee content hashes;
  - D3, the log kept or streamed;
  - the log stored as 1-byte opcodes (2026-12-22, C).
- **Execution tokens and the instruction set:**
  - D5, `X` by its operand's node;
  - dispatch sets (2026-12-19);
  - the `T` operations, `'`, `X` and `D … ;` leaving the instruction set for kernel words (2026-12-19).
- **The proof side:**
  - refusals carrying structured context for the debug library (2026-12-19);
  - each HAL operation's meaning as an equation (2026-12-19).
- **Scheduling and concurrency:**
  - threads, rings with ownership, interrupts as threads, hot swap at loop boundaries (2026-12-20/21);
  - paced and free threads, failure handling (2026-12-21).
- **The rest:**
  - families and variants (2026-12-21);
  - user laws (2026-12-02);
  - token threading (2026-12-22);
  - the seed redesign (2026-12-22);
  - a producer in Forth (2026-12-23);
  - frozen modules keeping only their exports' summaries (2026-12-21).

## 4. Built as decided

Checked in the code during this audit:

- **Declarations:** declarations as `([ … ])`; typed items `name:tag:range`; the built-in tags `u32 s32 addr flag char` (D6 as narrowed by stage D's decision B); RANGE names resolved by the checker.
- **Memory rules:** memory rules with starting values (`holds`, `starts`, `holds-range`, `holds-cell`); span-based memory rules (red-team run 3).
- **Arithmetic:** exact arithmetic where tags decide, with `+% -% *%` built from `um+`/`um*`; plain intervals (ivals.fs).
- **Loops and control:**
  - FOR … NEXT with a read-only count;
  - BEGIN … UNTIL and WHILE … REPEAT removed;
  - `HLPR:`, `JUMP`, `0JUMP`, and the `?rstack` rule;
  - CASE as a chain.
- **Termination:**
  - classes `may-end` and `forever`, spreading to callers;
  - recursion never excused (red-team run 3);
  - `rec N`'s limit within the word's own input rule (red-team run 2).
- **Value ranges and the run:**
  - `a:keep` checked;
  - formulas refused as Law 8, and read by a formula module over the reader kit (P1 as refined, reader only);
  - one operation table driving the run and the formula reader;
  - exact agreement with range_check, and the s32 rule (both 2026-12-24).
- **Readers and modules:**
  - the reader kit and vocabularies as modules of rows;
  - modules with `export`, `IMPORT`, `UNLOAD`, shadowing and module 0;
  - module marks in the log.
- **Hashes and the build:**
  - the full SHA-256 for content hashes;
  - certificates citing their declarations, witnesses, callees and memory;
  - the one-byte `#` literal and the fixed-width `$` literal;
  - subroutine threading by default (D9);
  - the native translator and the hand-written seed, with Python only packing the image and testing.
- **Retired as decided:** the old checkers (stage G).

## 5. Superseded

These entries were replaced by later decisions, and the later ones are what's built:

- `B … E` scopes;
- the "checked at use" and "safe as used" labels;
- wrapping arcs;
- signed ranges by bound markers, now tags;
- the walker and law3.fs plans;
- per-module numbering in the log;
- the GALS and Kahn levels, now one dataflow model;
- the pause-step law (D4);
- the version 1 log converter.

## Process change

Before answering a design question, I'll search the decision log and the studies for it, and cite the entries the answer rests on. Before building, I'll list every place where the build would differ from an approved design, and ask about each one first. Recording a deviation in the log isn't the same as having it approved.
