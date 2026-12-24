"""Run the project's tests.

    python3 run_tests.py            quick: unit tests, HALforth/B, the checkers on
                                    themselves. For every change.
    python3 run_tests.py full       also the cross-checks and soundness fuzzers.
                                    For changes to a checker's analysis, and at
                                    milestones.
                                    native_law2 and native_law3 run those checkers
                                    natively under QEMU, if qemu-system-riscv32
                                    is there.
    python3 run_tests.py NAME...    just these (e.g. fuzz_range_check)
    -j N                            run N processes at a time (e.g. full -j 24).
                                    The fuzzers and cross-checks are split into
                                    shards (shard.py), so the longest suite no
                                    longer sets the wall time.

Each line shows the suite, its time, and its last line of output.
"""
import subprocess
import sys
import time

QUICK = ['test_hal_model', 'test_stack_check', 'test_depth_check', 'test_term_check',
         'test_range_check', 'test_emission_log', 'test_merkle', 'test_halforth',
         'test_forthright', 'test_law2_forth', 'test_decl_table', 'test_decl_forth', 'test_parts', 'test_redteam', 'test_arena', 'test_rv', 'test_arith', 'test_ring', 'test_modules', 'test_ops', 'test_reader', 'test_dictionary', 'test_rv_batch', 'test_law3_forth', 'test_arcs', 'test_ivals', 'test_run', 'test_formula', 'test_walker']
FULL = ['test_build_cache', 'crosscheck_law1', 'crosscheck_law2', 'crosscheck_decl', 'crosscheck_parts', 'crosscheck_logs', 'crosscheck_run', 'fuzz_stack_check', 'fuzz_depth_check',
        'fuzz_term_check', 'fuzz_range_check', 'native_law2', 'crosscheck_law3', 'native_law3', 'crosscheck_walker', 'crosscheck_walker3', 'native_walker', 'native_run',
        'test_seed', 'test_tr_native']


# Suites that run independent random cases: these can be split into shards.
# The number is each one's relative cost, which sets how many shards it gets.
SHARDABLE = {'test_run': 3, 'test_formula': 2, 'fuzz_range_check': 4, 'crosscheck_parts': 3, 'crosscheck_logs': 2, 'crosscheck_run': 4, 'native_run': 4, 'crosscheck_decl': 3, 'crosscheck_law2': 3,
             'fuzz_term_check': 1, 'crosscheck_law1': 1, 'native_law2': 4, 'native_law3': 4, 'crosscheck_law3': 2, 'crosscheck_walker': 3, 'crosscheck_walker3': 2, 'native_walker': 4, 'fuzz_stack_check': 1, 'fuzz_depth_check': 1}


# Suites with once-per-suite work big enough to deserve its own shard.
EXTRAS = {'test_run', 'crosscheck_decl', 'crosscheck_parts', 'crosscheck_logs'}


def one(job):
    n, shard, shards = job
    import os
    env = dict(os.environ, SHARD=str(shard), SHARDS=str(shards), SHARD_EXTRAS='1' if n in EXTRAS else '0')
    t = time.time()
    p = subprocess.run([sys.executable, n + '.py'], capture_output=True, text=True, env=env)
    label = n if shards == 1 else '%s[%d/%d]' % (n, shard + 1, shards)
    return label, p.returncode == 0, (p.stdout + p.stderr).strip().splitlines(), time.time() - t


def jobs_for(names, jobs):
    """Suites in order, the shardable ones split by cost: with -j 24 the
    costliest fuzzer gets up to 16 shards."""
    out = []
    for n in names:
        k = 1
        if jobs > 1 and n in SHARDABLE:
            k = max(1, min(16, SHARDABLE[n] * jobs // 6))
            if n in EXTRAS: k += 1
        out += [(n, i, k) for i in range(k)]
    return out


def run(names, jobs=1):
    """Each suite is its own single-threaded process, so with -j they run side
    by side; results print as each finishes."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    bad, start = [], time.time()
    work = jobs_for(names, jobs)
    if jobs > 1:                                   # longest first: the slow tests, then the shards
        slow = ['test_law2_forth', 'test_decl_forth', 'test_redteam', 'test_range_check', 'test_decl_table']
        work.sort(key=lambda j: (j[0] not in slow, j[0].startswith('test_')))
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futs = [pool.submit(one, j) for j in work]
        for f in (as_completed(futs) if jobs > 1 else futs):
            n, ok, out, dt = f.result()
            last = out[-1] if out else ''
            print('%-26s %6.1fs  %s%s' % (n, dt, '' if ok else 'FAIL  ', last[:110]), flush=True)
            if not ok:
                bad.append(n)
                print('\n'.join('    ' + l for l in out[-8:]))
    print(('all passed' if not bad else 'FAILED: ' + ' '.join(bad)) + '  (%.0fs)' % (time.time() - start))
    return not bad


if __name__ == '__main__':
    args, jobs = sys.argv[1:], 1
    if '-j' in args:
        i = args.index('-j'); jobs = int(args[i + 1]); del args[i:i + 2]
    names = QUICK + FULL if args == ['full'] else args or QUICK
    sys.exit(0 if run(names, jobs) else 1)
