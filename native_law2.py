"""Native cross-check: law2.fs compiled to RISC-V and run under QEMU, one
batch per shard, against the Python prototype (depth_check.py), on the same
random programs as crosscheck_law2.py but many more of them.

    python3 native_law2.py [seed count]        (default 11 20000)

It needs qemu-system-riscv32; without it the suite says so and passes, since
the quick suite already checks the batch driver in the emulator. The first
cases of shard 0 are also run in the model, so native == model is checked
on every run, not only native == prototype."""
import collections, os, sys, time
from shard import mine, first
import native
from crosscheck_law2 import prototype, compare
from law2_forth_harness import forth_law2

if __name__ == '__main__':
    if not native.have_native() and os.environ.get('NATIVE_EMU') != '1':   # NATIVE_EMU=1: rv_emu, slowly
        print('skipped: qemu-system-riscv32 is not installed'); sys.exit(0)
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (11, 20000)
    st = collections.Counter()
    h, entry = (native.law2_built() if native.use_native_build() else native.law2_system())
    todo = []
    for t in range(count):
        if not mine(t): continue
        c = prototype(seed, t)
        if c is None:
            st['skipped (translator or Law 1)'] += 1; continue
        todo.append(c)
    t0 = time.time()
    raws = native.run_batch(h, entry, [native.law2_case(c[1], c[3]) for c in todo], timeout=900)
    dt = time.time() - t0
    for i, ((src, pm, prog, eff, py, perr), raw) in enumerate(zip(todo, raws)):
        fo, ferr = native.law2_result(raw)
        if first and i < 3:
            assert (fo, ferr) == forth_law2(pm, eff), ('native differs from the model', src)
            st['  native == model'] += 1
        compare(st, src, prog, py, perr, {k: fo[k] for k in fo}, ferr)
    print('seed %d: %d cases natively in %.1fs;' % (seed, len(todo), dt), dict(sorted(st.items())))
