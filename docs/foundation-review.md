# Foundation Review (2026-11-24)

**Why this review.** Recent work keeps hitting the same kind of conflict. The latest: moving Value ranges's inference out of the trusted checker turned out to clash with ForthRight's IF helpers, and with the "safe as used" label. This review goes back over the early decisions, made before the guiding principle (*a minimal base, with comfort built on it, at every level*), to find the root causes and see whether a better foundation removes them.

**Summary.** The early foundation is mostly sound. Almost every recent conflict traces to four roots:
1. **R1, checkers that search** inside the trusted core.
2. **R2, the HAL word doing two jobs.**
3. **R3, declarations parsed separately by every checker.**
4. **R4, program-wide facts that per-word certificates don't cover.**

Each has a fix that fits the principle.

---

## 1. Early decisions that hold up

These need no change. They are the parts everything else stands on.

| Decision | Why it still fits |
|---|---|
| Goal: program verification by stated laws, not mathematics | unchanged |
| Only the HAL is proven per CPU; everything above is proven once | the base the whole design rests on |
| The HAL is a Quarter-style translator: each item emits its own native code, with no optimization across items | makes the per-CPU proof compositional |
| Code is write-once, and every jump goes back to an existing word; the call graph is a DAG plus self-loops | simple emitters, simple laws, and Merkle hashes are well-defined |
| Laws are checked on the compiled HAL, and the compiler is untrusted | the trust boundary |
| Checkers read the emission log, which is the same on every CPU | portable checker input |
| Opcodes are identity, and spellings are only spelling | proven useful twice already |
| Merkle hashes and certificates, re-checked on load | sound |
| A law that can't decide passes an obligation to a later law | keeps every gap visible |
| No local variables; stacks plus A | minimal |
| Laws written as small checkers first, Python prototypes cross-checked | a pragmatic path |

## 2. The four roots of the recent conflicts

### R1. Checkers that search, inside the trusted core

**Symptoms:**
- Termination tries every stack slot to find a measure.
- Value ranges infers ranges, finds loop invariants by repeating until they stop changing (with widening), and re-runs callees on their actual arguments.
- Each time real code needed more precision (alignment through variables, IF helpers, flags across calls), the *trusted* checker grew.

**Why it conflicts with the principle.** Search and inference are comfort. They're useful, but they belong in a layer above the base, not in it. In a checker, the base is *verifying a given answer*, which is always simpler than finding one.

**Better foundation: witness checking.** Each law's trusted part only checks a **witness**: the answer, supplied from outside.

| Law | Witness, produced by an untrusted tool | What the trusted checker does |
|---|---|---|
| Stack effects | none needed: effects are computed in one pass | unchanged |
| Max stack depth | none needed | unchanged |
| Termination | the measure slot and the decrease rule for each loop (today's `dec N`, filled in automatically) | checks that one rule on each path |
| Value ranges | each word's contracts and each loop's invariant | checks each in one pass: holds on entry, holds again at every loop-back, every op's precondition met |

The tools that find witnesses can be as clever as we like, and they cost no trust. A wrong witness can only cause a rejection. Witnesses go into a contract file keyed by content hash, and certificates record which ones they used.

### R2. The HAL word does two jobs

A HAL word is both:
- **the unit of control flow.** There are no forward branches, so every IF arm, join point and loop is its own word;
- **the unit of contracts and certificates.** Each word is checked and certified separately.

ForthRight splits one Forth definition into several HAL words. The helpers have no declarations, and they lose the context their parent established. That's exactly the IF-helper problem: the flag was computed in the parent and tested in the helper, so the link between them is gone. Every fix so far (re-running callees, keeping value identities across calls, "checked at use") has added trusted code to patch over the split.

**Two ways to fix the foundation:**

**(a) Mark helpers as parts of their parent.** *(smaller change)*
- When ForthRight emits a helper, it also records in the log that it's **part of definition N**: one extra record, a tag the translator copies without reading.
- Checkers then treat a part as **inlined into its parent, by rule.** A part has exactly one caller, its parent. It's checked only there, and its certificate is the parent's certificate.
- No search, no cache keyed on argument shapes, and no relational contracts.
- Loop parts still need an invariant, and that's a witness (R1).
- The HAL, the translator and every per-CPU proof stay exactly as they are.

**(b) Structured control in the HAL.** *(bigger change)*
- Add WebAssembly-style blocks to the translator: `if … else … end` and `loop … end`, each with a declared stack effect, and forward branches patched *inside the open definition*. Code is still write-once once `;` seals the word.
- WebAssembly shows that structured control stays one-pass checkable.
- It removes the helpers entirely: one Forth word is one HAL word and one certificate, and ForthRight gets much simpler.
- **Cost:** every port's emitters must patch forward offsets within the open definition, which is a new, bounded proof per CPU. The laws must handle join points, where the arms meet. That partly reverses the 2026-11-22 "tail calls only" decision.

**Recommendation: (a).** It keeps the proven, minimal HAL, which is the model case for the principle. It turns today's heuristic ("checked at use") into a simple rule ("parts are inlined"). (b) remains available if helpers keep causing trouble.

**Effect on the recent conflict.** With (a) plus R1:
- **IF helpers** are parts, checked inside their parent, so the flag stays tied to `t`.
- **Loop invariants** are witnesses.
- **Named words** are checked once from their declared contracts, which a tool can propose.
- **"Safe as used"** is needed only for named words without contracts. It could even be dropped: the tool writes their contracts, and every named word becomes "safe anywhere". Then the REPL check (C) needs no labels (D).

### R3. Declarations are parsed separately by every checker

**Symptoms:**
- Python Stack effects, law1.hal and law2.fs each tokenize declaration text in their own way, and Termination and Value ranges have their own readers.
- Their disagreements on odd text (`--|`) needed cross-checking to find.
- Every grammar change meant four coordinated edits, one in raw HAL.

**Better foundation: one declaration parser,** written once in Forthright as a library word. It turns declaration text into a small fixed table: item count, each item's rule, and the tags. Every checker on the system reads the table, never the text. The Python version stays only as the cross-check prototype. The translator still copies the text unparsed, so the trusted translator doesn't grow.

### R4. Program-wide facts aren't covered by per-word certificates

These are outside a word's hash, but can change what its check means:
- memory rules;
- RANGE names;
- the uses that "safe as used" relies on.

**Better foundation:** a certificate lists, by hash, every program-wide declaration and witness its check used. Change one, and exactly the certificates that cite it are invalidated. With R2(a), most of the "uses" dependency disappears, since parts belong to their parent.

## 3. A long-term direction, not a decision now

Witness checking (R1) is a step toward the proof kernel (Functional correctness). A witness is a small proof, and each law's checker is a fixed set of proof rules. Later, the kernel could check each law's rules once, as theorems about the HAL semantics. Then the per-law checkers would no longer need trusting separately: only the kernel would.

**Design witnesses now so they can become proofs later.** That means plain data with a small local rule per step.

## 4. Decisions for you

1. **R1:** move every law to witness checking, with inference in untrusted tools?
2. **R2:** mark helpers as parts (a), or structured blocks in the HAL (b)?
3. **R2 follow-on:** drop "safe as used", so every named word gets a contract (proposed by a tool) and the REPL check needs no labels?
4. **R3:** one declaration parser library on the system, shared by every checker?
5. **R4:** certificates cite the program-wide declarations and witnesses they used?

## 5. The documentation rewrite (after these decisions)

The docs grew as a log, and many files describe something and then supersede it further down. The plan is to rewrite them as **current-state reference**, with the history kept separately:

| New doc | Replaces |
|---|---|
| `overview.md`: goal, layers, trust chain, principle | parts of design-decisions, forth-design §1–3 |
| `hal-spec.md`: the HAL as it is now | hal-underlayer-spec, kernel-specs |
| `emission-log.md`: the log format | (rewritten) |
| `forthright.md`: the language reference (stages A and B, declarations, VARIABLE, RANGE, control structures) | forth-design, halforth.md, forthright.md |
| `laws.md`: each law as it is now, with its witness and its obligations | stack-effect-law, depth-law, termination-law, range-law, law-roadmap |
| `checkers-on-system.md`: law1.hal, law2.fs and the declaration parser | law1-hal-checker, law2-forth-checker |
| `merkle.md`: hashes and certificates | (rewritten) |
| `tools.md`: converters, harnesses, cross-checks | scattered notes |
| `design-decisions.md`: **history only**, dated, unchanged in spirit | itself, marked as history |

Superseded text, spelling notes and declaration notes go away. Examples use the current syntax and are checked by running them.
