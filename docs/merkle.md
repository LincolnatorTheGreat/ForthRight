# Word Hashes and Certificates (Merkle Prototype, Draft 0)

> **Superseded in part (2026-12-21, architecture-review.md D2):** callers will reference their callees' **interface** hash (the hash of the callee's canonical summary), not its content hash, and certificates are keyed by the resulting code hash. §2 below describes the prototype as built. See abstract-machine-study §18.

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. hal-underlayer-spec §5 has the full table. (The converter, `hal_prefix_convert.py`, was removed on 2026-12-21; it is in git history.)

Every word gets a **content hash** that covers everything it depends on. A **certificate** records what the laws proved about that exact content, and which checker proved it. Checking is **incremental**: a word whose hash and checker are both unchanged isn't re-checked.

The executable version is `merkle.py`, with tests in `test_merkle.py`. It works from the emission log, through `program.py`.

---

## 1. Why the hashes are well-defined

A word can only refer to earlier words or to itself. So the references form a DAG plus self-loops: there's no cycle, and every hash can be computed in definition order. That's a direct payoff of the draft-1 HAL design, which made mutual recursion impossible.

## 2. Content hash

`SHA-256` of the word's **canonical record**:

| Part | How it's written |
|---|---|
| format tag | `HALW1` |
| stack comment | `n` if there's none, otherwise `N` + its byte length + the text. **Included, because declarations change what gets checked.** |
| each simple op | `O` + its **opcode number**, never the character, so reassigning HAL characters changes no hash (tested) |
| each literal | `L` + the 4-byte value |
| each reference (call `C`, `J`, `U`, tick `A`) | tag + `H` + **the callee's content hash, at this position**, or tag + `S` (the SELF marker) when the word refers to itself |
| `;` | `E` |

**Left out:** the display name and the definition number. As a result, every one of these is checked in `test_merkle.py`:
- **Renaming or moving** a word, or inserting unrelated words, keeps its identity.
- **Changing a callee** changes the hash of every word that depends on it, and nothing else.
- **A declaration change** is a content change.
- **Identical words** share one hash.
- **Self-loops** hash the same whatever the word is called.
- **Call and tail-jump** to the same word are different content.
- **Scopes and shadowing** are invisible to identity.

**The hash is the same on every CPU**, because it's taken over the HAL form. Native code differs per port, so each port adds its own record tying the content hash to the hash of its native code (see §5).

## 3. Certificate (format CERT1, step 4, 2026-12-19)

```
{ format, hash, checker, effect, peaks, term, obligations, range, cites }
```

| Field | Contents |
|---|---|
| `format` | `CERT1`. A later law adds fields, and a reader that needs a field the certificate lacks re-checks the word. |
| `hash` | the content hash it's about |
| `checker` | the hash of the checker that produced it (in the prototype: the checker sources, the declaration parser and the model) |
| `effect` | Stack effects: `( in -- out )`, or "never returns" with the inputs it needs |
| `peaks` | Max stack depth: stack peaks |
| `term` | Termination: finishes, `may-end` or `forever`; the measure; the recursion bound |
| `range` | Value ranges: how it was checked (contract, any input, invariant, or part of a word), its output ranges, A after it, whether it keeps A, and the store obligations left for Memory safety |
| `cites` | what the results rest on (below) |

**What a certificate cites.** A word's results rest on four things, and the certificate names each one:
1. **Its own declaration:** the text, inside the content hash already.
2. **Its callees:** their content hashes, inside its own, also listed.
3. **The program-wide memory declarations** (memory rules and starting values), cited by their hash. A certificate cites them if Value ranges used memory while checking the word, if an inline part it uses did, or if any callee cites them. The last case matters: a callee's result can change with a memory rule while its content hash stays the same. The first version missed it, and the random comparison caught it (a caller kept a stale output range).
4. **The checker,** by hash.

It also lists its **witnesses**: every claim in its declaration with the law that checked it. For example, `('Termination: measure', 'dec 1')`, `('Value ranges: input rule', 'n:..4')`, `('Max stack depth and Termination: recursion bound', 'rec 5')`. A reader, or an auditor working to a standard, can trace each result to exactly what it relied on.

**Room for what's coming.** Arena effects, footprints (Memory safety) and pause-step counts become new fields. The early-cutoff key (callees' results, not their hashes) is planned with incremental compilation. It would also tighten point 3: a memory change would re-check only the words whose results actually change.

**The checker field closes the loop on "who checks the checker".** A certificate names the exact checker build that produced it. In the real system that checker is itself a set of words in the same hash tree, with certificates of its own. In this prototype the checker hash stands in as a hash of the Python checker sources.

**A hash proves integrity, not that a check happened.** Code loaded onto the target is **re-checked on load**; certificates are never accepted on trust. Re-checking is cheap, because checking one word needs only its own body plus its callees' results.

## 4. Incremental checking

`check_incremental` checks Stack effects, Max stack depth, Termination and Value ranges. For each word, in definition order:
1. it computes the content hash, using the callees' hashes already worked out;
2. it looks for a certificate with that hash *and* the current checker hash;
3. for Stack effects, Max stack depth and Termination, it reuses the certificate if found, and otherwise checks the word against its callees' results;
4. for Value ranges, it reuses the certificate's result if the memory declarations it cites are unchanged, and otherwise checks the word against its callees' summaries.

**Program-wide parts of Value ranges run on every build,** since they're cheap: every rule covered by starting values, starting values true in memory when the machine is at hand, and `rec N` bounds on inputs. Programs written before Value ranges can be checked with `upto=3`. Their certificates carry no Value ranges result, and a later full check adds one.

**Test results:**

| Scenario | Words re-checked |
|---|---|
| build the same program twice | 5, then **0** |
| change one word's body | **2**: that word and its one dependent |
| add an unrelated word | **1** |
| new checker | **all 5**: certificates from an old checker are never reused |

**Equivalence with full checking:** 150 random programs, each put through 6 rounds of edits (a changed body, an added word, a renamed word), giving 900 checks in all. Incremental checking gave **exactly** the same Stack effects, Max stack depth and Termination results as checking from scratch every time. After the first build of each program, **5,846 of 6,412 word checks (91%) were reused** from certificates.

**Value ranges (2026-12-19):**
- **300 random builds** of programs with a memory rule, with fetches and stores, changing the rule between builds: incremental Value ranges results matched from-scratch checking exactly, on every word.
- **Changing a memory rule** re-checks only the words that rest on memory: the word reading it, and its callers.
- **On law1.hal,** 55 of 61 words rest on the memory declarations, mostly through callees. So any memory-rule change re-checks most of it. That's coarse but sound; early cutoff will narrow it.

**What the incremental test found.** Words checked one at a time reach cases a full run can skip. A word that **calls itself and never returns** crashed the Max stack depth and Termination prototypes, because both tried to read an `( in -- out )` pair from "never returns". It's fixed: such a self-call ends the path, the same rule as calling any other word that never returns.

## 5. Where hashes and certificates live

| Place | What |
|---|---|
| **Emission log** | unchanged. The trusted translator doesn't hash anything. |
| **Running system** | a metadata table, indexed by definition number: content hash (8 cells) plus certificate. The loader fills it in when it re-checks. It's in data space, so **until Memory safety exists nothing stops a program overwriting it.** Memory safety will be able to prove only the loader writes it. Meanwhile, re-checking on load means a corrupted table gets rebuilt, not trusted. |
| **Host** | the **store file** (`Store.save`/`Store.load`): a text file, `FRSTORE1` on the first line, then one certificate per line as sorted JSON, keyed by content hash and checker hash. Lines are sorted, so the same program always gives a byte-identical file, and stores can be compared or put under version control. It's the incremental build's cache and is shipped alongside a flashed image. **It's a cache, not evidence:** the target re-checks every word on load, and a release build starts from an empty store, so a stale or tampered store can slow a build but can't make a release accept anything. |
| **Per port** | a record tying content hash → native-code hash, so the target can check its flash against the HAL it came from. |

## 6. Next

- **SHA-256 written in Forth,** once the Forth layer exists. Then hashing and load-time re-checking run on the real system, not in Python.
- **Signed certificates** for code arriving from another machine, if re-checking it isn't enough for some use case. Re-checking alone already gives the safety guarantee; a signature would add proof of who produced the code.

---

## Planned: incremental compilation and parallel checking (noted 2026-12-19)

To come after hashing, certificates and the Merkle store are final. The hash tree already gives a cache key and a dependency graph; three points decide how much of it is usable.

1. **Parallelism follows the depth of the call graph, not the number of words.** A word can be checked only once its callees' results (effect, peaks, range summary, footprint) exist. So checking runs in waves: every word whose callees are all done is checked at once. The wall time is set by the longest chain of calls, not the word count. Forth call graphs are usually wide and shallow, so this is still a large gain.
2. **Reading the source is a sequential interpreter.** Forth text is run, not parsed: an `IMMEDIATE` word or a defining word runs at compile time and can change how the text after it is read. To translate words in parallel, the compiler must find where each definition starts without running the ones before it. That needs either a fixed reading rule for checked code (no user words that change parsing), or a cache keyed on a word's text *plus* the hash of the compiler state it was read in. Translation from text to HAL is the step this affects; hashing and checking from HAL onward are free of it.
3. **Early cutoff.** The hash changes whenever a callee's hash changes, so editing one low word would re-check everything above it. A caller only needs its callees' *results*, though. If the edited word's results come out the same, its callers' checks can be reused (build systems call this early cutoff). The cost is that the cache key for checking becomes (own content + callees' results), separate from the identity hash. The certificate still names the identity hash; the reuse is purely a speed-up and is re-checked on load like everything else.

Native code needs one more step. Calls compile to absolute addresses, so when a word moves, its callers' native code changes. Caching native code per word means keeping it position-independent with a relocation list, and linking afterwards. Linking is a single fast pass over the words.
