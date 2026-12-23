# What Forthright can take from functional languages (study, 2026-12-22)

Status: the `pure` tag is **approved** (2026-12-22). Exhaustive `CASE` is a **proposal**. The rest is analysis to come back to.

## Is Forthright functional?

No, by the usual definition. A functional language has functions as values built at run time (closures), data that doesn't change once made, and expressions without side effects. Forthright is concatenative, stack-based and imperative: words change a stack and memory.

The kinship: in a concatenative language every word is a function from one stack to another, and a program is the composition of those functions. Joy and Factor are called functional concatenative languages for that reason. Forthright's declared stack effects play the role types play elsewhere.

## What functional languages give in practice

1. **Immutable data:** no bugs from two pieces of code changing the same memory; safe to share between threads.
2. **Pure functions,** no side effects: easy to test, safe to cache, safe to reorder or run in parallel. A call can be replaced by its result when reasoning.
3. **Tagged unions with exhaustive matching:** the compiler refuses a `case` that forgets a variant, so impossible states can't be represented.
4. **Higher-order functions** (`map`, `fold`): fewer hand-written loops and off-by-one errors.
5. **Visible effects:** a signature tells which code touches I/O.

**Not worth taking:** garbage collection, closures and lazy evaluation. They are the price of functional languages, not the benefit, and they clash with predictable timing and a small verifiable core.

## What Forthright can take

### 1. The `pure` tag: approved

A word tagged `pure` in its declaration:
- performs no stores outside its own stack cells: no `!`, `c!`, `w!`, `!a`, `!a+`, `c!a+` to memory, and no `Sx`;
- does no I/O: no `Ik`, `Ie`, and no port operations;
- calls only words that are themselves pure.

**Checking it** is one pass over the log: each operation's row in module 0 says whether it stores or does I/O, and each callee's tag is already known, because the log only refers backwards. Loads are allowed: a pure word may read memory. Whether it may read memory that something else changes is a further question for Memory safety and threads; see below.

**What it gives:**
- safe sharing between threads, which is what "global words, provided they are pure" needed;
- caching: a pure word's result depends only on its inputs and the memory it reads;
- freedom for an optimizer, including the genetic search, to reorder and combine pure calls.

**Open details, for when it is built:**
- Whether `pure` also forbids reading memory that is ever stored to after start-up. That stronger form makes the result depend on the inputs alone. It needs read-only regions (item 3).
- Where the tag sits in the declaration grammar: as a tag after `|`, like `part` and `may-end`.

### 2. Exhaustive `CASE` over tags: proposal

TAG/RANGE (D6) and variants (§23) are decided. Value ranges knows the range of a tag, so a `CASE` on a tag can be refused when some value in that range has no `OF` arm and there's no default. That is the tagged-union benefit, nearly free, because the range is already computed.

### 3. Read-only regions: analysis

A buffer whose memory rule says it is never stored after start-up is immutable, so it is safe to share between threads, and reading it keeps a word pure in the strong sense. `RING:` already uses single-value rules for its descriptor constants; this generalises them to whole regions.

### 4. Effects in the interface: analysis

The checker can derive which regions a word reads and writes and which ports it uses, and record that summary in the interface hash. A library's effects would then be visible at a glance and checked when it changes.

### 5. `map` and `fold`: analysis

Generated inline at each use, the way the ring operations are, so there's no indirect call and each use is checked with its own arguments. A version that takes an execution token needs Typed execution tokens. Medium effort.
