"""Native cross-check (stage F6): the one-run checker built on the target by
the native translator and run under QEMU (or rvemu), one batch per shard, on
crosscheck_run's programs, many more of them, judged against the Python
oracles exactly as in the model. The first cases of shard 0 are also run in
the model: native == model.

    python3 native_run.py [seed count]        (default 24 2000)"""
import collections, os, sys, time
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from shard import first
from hal_model import run, TranslateError
import native
import run_harness as RH
from crosscheck_run import sources

if __name__ == '__main__':
    if not native.have_native() and os.environ.get('NATIVE_EMU') != '1':
        print('skipped: neither qemu-system-riscv32 nor rvemu is available'); sys.exit(0)
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 24
    count = int(sys.argv[2]) if len(sys.argv) > 2 else 2000
    st = collections.Counter()
    b, entry = RH.built() if native.use_native_build() else (RH.system(), native.entry_of(RH.system(), 'one-run'))
    todo = []
    for _, src in sources(seed, count):
        try: todo.append((src, run(src)))
        except TranslateError: st['not HAL'] += 1
    t0 = time.time()
    raws = native.run_batch(b, entry, [RH.native_case(h) for _, h in todo], timeout=3600)
    dt = time.time() - t0
    for i, ((src, h), raw) in enumerate(zip(todo, raws)):
        res = RH.native_result(raw, h)
        if first and i < 3:
            m = RH.model(h)
            got = (res.d, res.s, res.p, res.t, res.q, res.k, res.e)
            assert got == (m.d, m.s, m.p, m.t, m.q, m.k, m.e), ('native differs from the model', src, got)
            st['  native == model'] += 1
        st[RH.judge(src, h, res)] += 1
    print('seed %d: %d programs natively in %.1fs;' % (seed, len(todo), dt), dict(sorted(st.items())))
