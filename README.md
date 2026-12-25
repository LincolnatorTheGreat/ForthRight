# Forthright

A small Forth built to be checked: a minimal hardware layer (the **HAL**, a one-character-per-operation translator per CPU), a Forth compiler written on top of it, and **law checkers** that prove properties of every compiled word before it runs.

The goal is Bend's promise with a trusted surface small enough to verify exhaustively: you write **laws**, statements about program state far simpler than the program, and code that could break one is refused. The trusted part is only the HAL spec, each CPU's emitters, and the checkers. The compiler is untrusted: the laws are checked on what it emits.

## Status

Everything runs on an executable Python model of the HAL, and natively on RV32 through the code emitter (`rv_emit.py`, `tr.hal`, `seed-rv32.hex`); the one-run checker runs on both.

| Law | Proves | Status |
|---|---|---|
| 1 | every word has one stack effect; no stack underflow | built |
| 2 | each stack's peak is bounded | built |
| 3 | every word ends (or says `may-end` / `forever`); recursion depth bounded | built |
| 4 | value preconditions hold (shifts, divisors, select flags, alignment); declared rules and memory rules hold | built |
| 5 | memory safety: every access inside one region its module may use; per-word footprints, `writes`, `pure` | being built: M1–M3 of 5 (docs/memory-safety-design.md) |
| — | interference (interrupts, devices), user `law` words, proof kernel | planned |

The checkers only verify witnesses written in the source and never search; `witness.py` (untrusted) proposes witnesses.

## Layout

- `hal_model.py`: the HAL as an executable model, and its translator.
- `halforth.hal`, `prims.fs`, `forthright.fs`: the Forth compiler, bootstrapped in HAL.
- `stack_check.py`, `depth_check.py`, `term_check.py`, `range_check.py`: Laws 1–4 (reference checkers, Python).
- The one-run checker, written in Forthright: `decl.fs` (the declaration table), `parts.fs` (groups of parts), `formula.fs` (the formula reader), `ivals.fs` (intervals), the law modules `effects.fs`, `depth.fs`, `term.fs`, `mem.fs` (Memory safety), `nodes.fs` (the run's nodes), and `run.fs` (Value ranges, one pass per word). `run_harness.py` runs it in the model or natively, against the Python references (stack_check, depth_check, term_check, range_check, mem_check). law1.hal, law2.fs, law3.fs, walker.fs and arcs.fs were retired on 2026-12-24.
- `merkle.py`: content hashes (SHA-256) and certificates.
- `witness.py`, `witness_ranges.py`: the untrusted witness tool.
- `redteam.py`: the entry point for adversarial testing (see `docs/redteam-sandbox-brief.md`).
- `docs/`: design documents and decision log (`docs/design-decisions.md`).

## Running the tests

Python 3.12 or newer, standard library only.

```
python3 run_tests.py          # quick, about 10 minutes
python3 run_tests.py full     # also cross-checks and soundness fuzzers
```

## Reporting a soundness bug

Open an issue with the **soundness** label. Include the `redteam.py` request (the JSON, with `lang`, `source` and `word`), the response, and which law's claim it breaks. The smallest program that shows it is best.
