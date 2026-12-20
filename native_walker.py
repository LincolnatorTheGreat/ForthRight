"""Native cross-check: walker.fs compiled to RISC-V and run under QEMU, one
batch per shard, against the frozen Python Law 4 (range_check.py) on the same
random programs as crosscheck_walker.py, many more of them.

    python3 native_walker.py [seed count]        (default 5 20000)

Regression and precision are checked on every case (whatever the old Law 4
accepts, the walker accepts, with ranges no wider); soundness is checked by
running the accepted words in the model, on a sample. Needs
qemu-system-riscv32; NATIVE_EMU=1 runs it in rv_emu instead, slowly. The
first cases of shard 0 are also run in the model: native == model."""
import collections, os, random, sys, time
from shard import mine, first
import native
import walker_harness as W
from crosscheck_walker import case, within, inputs, member, VALUE_RULES
from hal_model import hx, HAL, SpecViolation

if __name__ == '__main__':
    if not native.have_native() and os.environ.get('NATIVE_EMU') != '1':
        print('skipped: qemu-system-riscv32 is not installed'); sys.exit(0)
    seed, count = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (5, 20000)
    st = collections.Counter()
    h, entry = (native.walker_built() if native.use_native_build() else native.walker_system())
    todo = []
    for t in range(count):
        if not mine(t): continue
        c = case(seed, t)
        if c is None: st['skipped (translator or Law 1)'] += 1; continue
        todo.append(c)
    t0 = time.time()
    raws = native.run_batch(h, entry, [native.walker_case(c[3], c[5]) for c in todo], timeout=1800)
    dt = time.time() - t0
    for i, ((src, lo, hi, hm, prog, eff, py, rng), raw) in enumerate(zip(todo, raws)):
        (err, ew), sums = native.walker_result(raw, eff)
        if first and i < 3:
            assert ((err, ew), sums) == W.walk(hm, eff), ('native differs from the model', src)
            st['  native == model'] += 1
        if py is not None: assert err == 0, ('the old Law 4 accepts, the walker refuses', src, err, ew)
        if err: st['both refuse' if py is None else '?'] += 1; continue
        st['walker accepts' + ('' if py is not None else ', old refuses')] += 1
        names = {w['name']: w for w in prog}
        for word, top in (('ff', hi), ('gg', None)):
            out = sums[names[word]['num']][0][0]
            if py is not None and py[word]['outs'] and out[0] <= out[1]:
                assert within(out, py[word]['outs'][0]), ('wider than the old range', src, word)
            if i % 10: continue                               # soundness on a sample: the model is slow
            for x in inputs(rng, lo if word == 'ff' else 0, top)[:4]:
                m = HAL(src + ' %s %s' % (hx(x), word)); m.step_limit = 200000
                try: m.translate_all()
                except SpecViolation as e:
                    assert 'step limit' in str(e) or not any(r in str(e) for r in VALUE_RULES), (src, word, x, str(e))
                    continue
                assert member(m.pop(), out), ('result outside the walker range', src, word, x)
                st['  runs in range'] += 1
    print('seed %d: %d cases natively in %.1fs;' % (seed, len(todo), dt), dict(sorted(st.items())))
