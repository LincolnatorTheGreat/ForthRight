"""Run the project's tests.

    python3 run_tests.py            quick: unit tests, stage A/B, the checkers on
                                    themselves. For every change.
    python3 run_tests.py full       also the cross-checks and soundness fuzzers.
                                    For changes to a checker's analysis, and at
                                    milestones.
    python3 run_tests.py NAME...    just these (e.g. fuzz_range_check)

Each line shows the suite, its time, and its last line of output.
"""
import subprocess
import sys
import time

QUICK = ['test_hal_model', 'test_stack_check', 'test_depth_check', 'test_term_check',
         'test_range_check', 'test_emission_log', 'test_merkle', 'test_stageA',
         'test_stageB', 'test_law2_forth', 'test_decl_table', 'test_decl_forth', 'test_parts', 'test_redteam']
FULL = ['crosscheck_law1', 'crosscheck_law2', 'crosscheck_decl', 'crosscheck_parts', 'fuzz_stack_check', 'fuzz_depth_check',
        'fuzz_term_check', 'fuzz_range_check']


def run(names):
    bad = []
    for n in names:
        t = time.time()
        p = subprocess.run([sys.executable, n + '.py'], capture_output=True, text=True)
        out = (p.stdout + p.stderr).strip().splitlines()
        last = out[-1] if out else ''
        ok = p.returncode == 0
        print('%-20s %6.1fs  %s%s' % (n, time.time() - t, '' if ok else 'FAIL  ', last[:110]),
              flush=True)
        if not ok:
            bad.append(n)
            print('\n'.join('    ' + l for l in out[-8:]))
    print('all passed' if not bad else 'FAILED: ' + ' '.join(bad))
    return not bad


if __name__ == '__main__':
    args = sys.argv[1:]
    names = QUICK + FULL if args == ['full'] else args or QUICK
    sys.exit(0 if run(names) else 1)
