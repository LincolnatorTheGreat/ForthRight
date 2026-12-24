"""The QEMU batch driver (rv_batch.py), run in rv_emu:
1. loads, inputs and outputs land where they should, and every case starts
   from the translated state again (a store in one case is gone in the next);
2. the one-run checker compiled to RISC-V, run natively in one batch, agrees
   with the model and the oracles on crosscheck_run's programs."""
from hal_model import run
from rv_batch import Case, run_emu, parse
import native

# ---- 1. the driver -------------------------------------------------------------------
h = run(':aa $00002000 @ + " $00002004 ! ;  :bb aa aa ;')
cs = [Case([1], [(0x2000, (5).to_bytes(4, 'little'))], [(0x2000, 2)]),
      Case([7], [], [(0x2004, 1)]),                      # 0x2000 and 0x2004 are fresh again
      Case([2, 3], [(0x2000, bytes([9]))], []),          # a short load is padded; inputs deepest first
      Case([4], [(0x2000, b'\x01\x00\x00\x00\x02\x00\x00\x00')], [(0x2000, 1), (0x2004, 1)])]
got = parse(run_emu(h, h.table['aa'], cs), len(cs))
assert got == [([6], [[5, 6]]), ([7], [[7]]), ([12, 2], []), ([5], [[1], [5]])], got
got = parse(run_emu(h, h.table['bb'], [Case([1], [(0x2000, b'\x03\x00\x00\x00')], [(0x2004, 1)])]), 1)
assert got == [([7], [[7]])], got

# ---- 2. the one-run checker natively, in one batch ----------------------------------------
import run_harness as RH
from crosscheck_run import sources
from hal_model import TranslateError
g = RH.system(); entry = native.entry_of(g, 'one-run')
progs = []
for _, src in sources(11, 3):
    try: progs.append((src, run(src)))
    except TranslateError: pass
raws = parse(run_emu(g, entry, [RH.native_case(h) for _, h in progs]), len(progs))
for (src, h), raw in zip(progs, raws):
    nat, mod = RH.native_result(raw, h), RH.model(h)
    assert (nat.d, nat.s, nat.p, nat.t, nat.q, nat.k, nat.e) == (mod.d, mod.s, mod.p, mod.t, mod.q, mod.k, mod.e), src
    RH.judge(src, h, nat)

print('rv_batch: loads, inputs, outputs and the per-case reset work; the one-run checker natively agrees '
      'with the model and the oracles on %d programs in one batch' % len(progs))
