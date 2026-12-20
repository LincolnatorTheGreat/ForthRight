"""Native cross-check: law3.fs compiled to RISC-V and run under QEMU, one
batch per shard, against the Python prototype (term_check.py), on the same
random programs as crosscheck_law3.py but many more of them.

    python3 native_law3.py [seed count]        (default 3 20000)

It needs qemu-system-riscv32; without it the suite says so and passes
(NATIVE_EMU=1 runs it in rv_emu instead, slowly). The first cases of shard 0
are also run in the model, so native == model is checked on every run."""
import collections, os, sys, time
from shard import mine, first
import native
from crosscheck_law3 import prototype, tally
import law3_forth_harness as T

if __name__ == '__main__':
    if not native.have_native() and os.environ.get('NATIVE_EMU') != '1':
        print('skipped: qemu-system-riscv32 is not installed'); sys.exit(0)
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (3, 20000)
    st = collections.Counter()
    h, entry = (native.law3_built() if native.use_native_build() else native.law3_system())
    todo = []
    for t in range(count):
        if not mine(t): continue
        c = prototype(seed, t)
        if c is None:
            st['skipped (translator or Law 1)'] += 1; continue
        todo.append(c)
    t0 = time.time()
    raws = native.run_batch(h, entry, [native.law3_case(c[1], c[2]) for c in todo], timeout=900)
    dt = time.time() - t0
    for i, ((src, pm, eff, py), raw) in enumerate(zip(todo, raws)):
        fo = native.law3_result(raw)
        if first and i < 3:
            assert fo == T.forth_law3(pm, eff), ('native differs from the model', src)
            st['  native == model'] += 1
        assert T.agree(py, fo), ('law3.fs natively and term_check.py differ', src, py, fo)
        tally(st, py)
    print('seed %d: %d cases natively in %.1fs;' % (seed, len(todo), dt), dict(sorted(st.items())))
