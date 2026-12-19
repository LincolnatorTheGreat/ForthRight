# Word Hashes and Certificates (Merkle Prototype, Draft 0)

> **Spelling note (2026-11-24):** raw-HAL examples in this document use the original single-character spelling, from before the prefix tables. For example `*` is now `N*`, `&` is `L&`, `R` is `Sr`, `?` is `C?`, and single lowercase names are now two characters (`f` → `ff`). The meanings are unchanged. `hal_prefix_convert.py` converts old text exactly, and hal-underlayer-spec §5 has the full table.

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

## 3. Certificate

```
{ hash, checker, effect, peaks, term, obligations }
```

| Field | Contents |
|---|---|
| `hash` | the content hash it's about |
| `checker` | the hash of the checker that produced it |
| `effect` | Law 1: `( in -- out )`, or "never returns" |
| `peaks` | Law 2: stack peaks |
| `term` | Law 3: finishes or `forever`, the measure, and the recursion bound |
| `obligations` | this word's open obligations for later laws |

**The checker field closes the loop on "who checks the checker".** A certificate names the exact checker build that produced it. In the real system that checker is itself a set of words in the same hash tree, with certificates of its own. In this prototype the checker hash stands in as a hash of the Python checker sources.

**A hash proves integrity, not that a check happened.** Code loaded onto the target is **re-checked on load**; certificates are never accepted on trust. Re-checking is cheap, because checking one word needs only its own body plus its callees' results.

## 4. Incremental checking

`check_incremental` walks the words in definition order. For each word it:
1. computes the content hash, using the callees' hashes already worked out;
2. looks for a certificate with that hash *and* the current checker hash;
3. reuses it if found, and otherwise checks the word against Laws 1–3, using its callees' results, then stores a new certificate.

**Test results:**

| Scenario | Words re-checked |
|---|---|
| build the same program twice | 5, then **0** |
| change one word's body | **2**: that word and its one dependent |
| add an unrelated word | **1** |
| new checker | **all 5**: certificates from an old checker are never reused |

**Equivalence with full checking:** 150 random programs, each put through 6 rounds of edits (a changed body, an added word, a renamed word), giving 900 checks in all. Incremental checking gave **exactly** the same Law 1, 2 and 3 results as checking from scratch every time. After the first build of each program, **5,846 of 6,412 word checks (91%) were reused** from certificates.

**What the incremental test found.** Words checked one at a time reach cases a full run can skip. A word that **calls itself and never returns** crashed the Law 2 and Law 3 prototypes, because both tried to read an `( in -- out )` pair from "never returns". It's fixed: such a self-call ends the path, the same rule as calling any other word that never returns.

## 5. Where hashes and certificates live

| Place | What |
|---|---|
| **Emission log** | unchanged. The trusted translator doesn't hash anything. |
| **Running system** | a metadata table, indexed by definition number: content hash (8 cells) plus certificate. The loader fills it in when it re-checks. It's in data space, so **until Law 5 exists nothing stops a program overwriting it.** Law 5 will be able to prove only the loader writes it. Meanwhile, re-checking on load means a corrupted table gets rebuilt, not trusted. |
| **Host** | a content-addressed store of hash → canonical record + certificates, like git objects. Incremental builds use it as their cache, and it's shipped alongside a flashed image. |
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
