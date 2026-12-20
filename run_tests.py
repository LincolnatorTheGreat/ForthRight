"""Run the project's tests.

    python3 run_tests.py            quick: unit tests, stage A/B, the checkers on
                                    themselves. For every change.
    python3 run_tests.py full       also the cross-checks and soundness fuzzers.
                                    For changes to a checker's analysis, and at
                                    milestones.
    python3 run_tests.py NAME...    just these (e.g. fuzz_range_check)
    -j N                            run N suites at a time (e.g. full -j 24)

Each line shows the suite, its time, and its last line of output.
"""
import subprocess
import sys
import time

QUICK = ['test_hal_model', 'test_stack_check', 'test_depth_check', 'test_term_check',
         'test_range_check', 'test_emission_log', 'test_merkle', 'test_stageA',
         'test_stageB', 'test_law2_forth', 'test_decl_table', 'test_decl_forth', 'test_parts', 'test_redteam', 'test_arena', 'test_rv', 'test_arith']
FULL = ['crosscheck_law1', 'crosscheck_law2', 'crosscheck_decl', 'crosscheck_parts', 'fuzz_stack_check', 'fuzz_depth_check',
        'fuzz_term_check', 'fuzz_range_check']


def one(n):
    t = time.time()
    p = subprocess.run([sys.executable, n + '.py'], capture_output=True, text=True)
    return n, p.returncode == 0, (p.stdout + p.stderr).strip().splitlines(), time.time() - t


def run(names, jobs=1):
    """Each suite is its own single-threaded process, so with -j they run side
    by side; results print as each finishes."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    bad, start = [], time.time()
    longest_first = sorted(names, key=lambda n: n.startswith('test_'))   # cross-checks and fuzzers take longest
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futs = [pool.submit(one, n) for n in (longest_first if jobs > 1 else names)]
        for f in (as_completed(futs) if jobs > 1 else futs):
            n, ok, out, dt = f.result()
            last = out[-1] if out else ''
            print('%-20s %6.1fs  %s%s' % (n, dt, '' if ok else 'FAIL  ', last[:110]), flush=True)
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
