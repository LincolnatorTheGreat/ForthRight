# Positioning: Forthright beside Bend and Rattle (2026-12-19)

What Forthright gives up for its small trusted surface and its portability, and which of those costs we plan to narrow. Sources: the Bend and HVM2 READMEs (HigherOrderCO), and the Rattle research preview, published by Anthropic on GitHub on 2026-12-17, with reporting on it from 2026-12-17 to 12-19.

## 1. What each language is for

| | Bend | Rattle | Forthright |
|---|---|---|---|
| Main promise | automatic parallelism, on GPUs and many cores | full functional correctness, proven down to x86 bytes | properties chosen by the user, checked automatically, on a base small enough to audit completely |
| Style | Python and Haskell-like; closures, unrestricted recursion | Rust-like, dependently typed; `requires` and `ensures` contracts | Forth on a minimal HAL |
| Proofs | none: it's about speed | written proofs (with agent help), checked by AnTT | none written: laws are automatic analyses |
| Targets | C and CUDA | x86-64 Linux without glibc only | any CPU with a HAL port, microcontrollers included |
| Trusted | runtime and compiler | front end (source to MIR), AnTT (unverified), the x86 and Linux model | per-port translator and HAL model, the checker (aiming at a verified, auditable whole) |
| Build cost | an ordinary Rust build | 4–6 hours and 32 GiB from scratch (reported) | small enough to rebuild on a microcontroller |

## 2. What Forthright gives up, most important first

1. **What can be proven.** Rattle can state and prove any mathematical claim, such as "this sort returns a sorted permutation of its input". Our laws are fixed automatic analyses: stack effects, depth, termination with simple measures, value ranges, and, planned, invariants and footprints. The upside is that nobody writes a proof. The cost is that a correct program the analyses can't see through is refused, and functional correctness is out of reach. **Narrowed by:** the proof kernel (plan step 6), where a user-supplied proof covers what the automatic laws can't.
2. **No function pointers in checked code.** Refusing `X` rules out callbacks, plug-ins and dispatch tables. **Narrowed by:** declared dispatch sets (§3).
3. **No mutual recursion,** by design: it is what keeps the call graph a DAG and the hashes well defined. A recursive-descent parser has to become one word with a state argument, or a loop over an explicit stack (an arena does this well). **Accepted.**
4. **Few abstractions:** untyped cells, no floating point, and data structures built by hand on arenas. **Mostly a library:** structs with typed fields are library words laid out as a structure of arrays, so every field rule is an ordinary memory rule, with no checker change (stack-arenas-study.md §12). The laws check what a library generates, never the library, so extensions can't weaken them. Not possible: new kinds of facts (sorted, balanced), generic code chosen at run time, and recursion over linked data.
5. **Speed:** a stack machine with no optimizer in the base. **Narrowed by:** per-architecture optimizer libraries (§4). Parallelism beyond cooperative threads stays out of scope.
6. **Ergonomics and ecosystem:** stack juggling, no libraries, unfamiliar to most programmers and to LLMs. **Accepted.**

## 3. Declared dispatch sets (planned)

The safe part of a function pointer: a choice between a **fixed, declared** list of words, made by an index at run time.

```
DISPATCH: handlers  on-key on-tick on-idle     builds a read-only table of three words
... i handlers DISPATCH                         runs word number i
```

- **The checker treats it like a CASE:** a run-time index, but every member known at check time.
- **Stack effects:** every member must have the same declared stack effect. The dispatch has that effect plus one input, the index.
- **Max stack depth:** the peak is the highest of the members' peaks.
- **Termination:** the dispatch finishes if every member does. If any member is `may-end` or `forever`, the dispatch takes that class.
- **Value ranges:** the index must be proven inside `0 .. n-1`. The output ranges are the union of the members'.
- **Memory safety:** the footprint is the union of the members' footprints. The table is a read-only region, so no store can change its members.
- **Hashes:** the table is part of the content of every word that uses it, so changing a member changes those words' identities, as any callee change does.
- **Native code:** a jump table, one indexed load and an indirect jump. Only the translator emits the indirect jump, and only for a declared table, so `X` stays refused.

**Not covered:** closures (code plus captured data, made at run time) and sets that grow at run time. Those stay out of checked code.

## 4. Optimizers as per-architecture libraries (planned)

A port gets faster through an optional library. Switching it in makes the words underneath speed up, and code written on top doesn't change.

**The identity stays portable.** A word's content hash is taken over its portable HAL definition, and the laws check that definition. An optimizer library supplies, for one architecture, a faster native implementation of an existing word, using whatever new instructions it likes. Merkle.md §5 already has the place for this: a per-port record tying a content hash to native code. So:

- **Hashes, certificates and laws don't change:** they're all about the portable definition. The library adds no rules to any law.
- **Code written on top doesn't change.** Callers call the same word; only its native body gets faster.
- **Without the library,** the port uses the plain translation. The result is identical, only slower.
- **Switching a library in or out is a one-time rebuild of the native layer:** the library's proofs are checked once, the per-port records are rewritten, and the native code is linked again. The Merkle tree of content hashes and certificates is untouched, so nothing is re-checked against the laws.

**The burden of proof is on the library's author.** Each optimized body has to be proven to do exactly what the portable HAL body does: the same stack effect, the same memory changes, and the same failure behaviour, on every input. It's the same kind of proof as a translator emitter's PRE/POST proof, extended to a whole word. A library ships with its proofs, and the loader refuses an optimized body whose proof doesn't check. **No new HAL operation enters the portable language this way.** So no portable program can depend on one architecture's instructions, and the laws never have to learn about them.

**Where it pays most:** the base words everything rests on, such as memory moves and fills, comparisons, the multiply and divide helpers, SHA-256, and the checker's own inner loops. It's also the natural home of the top-of-stack-in-registers speed-up (hal-underlayer-spec §9 item 7).

## 5. Conclusion: where Forthright fits

Forthright isn't meant to be a general-purpose language beside Rattle or Bend. It fits two places:

1. **The verified root.** Rattle's own trusted base includes an unverified proof checker (AnTT), built with the Rust toolchain. That is the "what checks the checker" problem this project exists for. A Forthright checker small enough to verify completely could re-check proofs produced by bigger systems.
2. **The controller language.** For embedded and real-time code, it offers user-declared laws that are enforced, a memory budget known at build time, proven stack depth and pause bounds, and deterministic behaviour on any CPU with a port.

The gaps worth narrowing are §2 items 1 (the proof kernel), 2 (dispatch sets) and 5 (optimizer libraries); the rest are the price of the design.
