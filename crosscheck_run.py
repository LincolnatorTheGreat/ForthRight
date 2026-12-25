"""Cross-check (stage F6): the one-run checker as a whole -- the declaration
table and formulas, Stack effects, Max stack depth, Termination, the
program-wide part of Value ranges with the groups of parts, and every word's
run -- against stack_check, depth_check, term_check and range_check, on one
log at a time (run_harness.judge). The programs are test_run's straight-line
words and groups, and gen_programs' programs of many words.

    python3 crosscheck_run.py [seed count]       (default 24 100)"""
import os, random, sys
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from shard import mine, case_seed
from hal_model import run, TranslateError
import run_harness as RH


def generators():
    import test_run as t, gen_programs as ce
    return [('word', lambda r: t.word(r)[0], 0), ('group', t.group, 500009), ('program', ce.program_src, 900007), ('arena', ce.arena_src, 700001), ('memory', ce.memory_src, 600011)]


def prepared(src):
    """The program, booted with its declared starts four times in five (the
    rest test the image check): -> h, or None if it isn't HAL."""
    try: h = run(src)
    except TranslateError: return None
    if sum(src.encode()) % 5: RH.boot(h)
    return h


def sources(seed, n):
    """(case, src) for this shard's cases, three programs each."""
    r = random.Random()
    for case in range(n):
        if not mine(case): continue
        for _, gen, off in generators():
            r.seed(case_seed(seed, case) + off); yield case, gen(r)


if __name__ == '__main__':
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    n = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 100
    tally = {}
    for _, src in sources(seed, n):
        h = prepared(src)
        if h is None: tally['not HAL'] = tally.get('not HAL', 0) + 1; continue
        k = RH.judge(src, h, RH.model(h)); tally[k] = tally.get(k, 0) + 1
    print('seed %d: %s' % (seed, dict(sorted(tally.items()))))
