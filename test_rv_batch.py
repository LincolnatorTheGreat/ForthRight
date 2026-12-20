"""The QEMU batch driver (rv_batch.py), run in rv_emu:
1. loads, inputs and outputs land where they should, and every case starts
   from the translated state again (a store in one case is gone in the next);
2. law2.fs compiled to RISC-V, run natively in one batch, agrees with law2.fs
   in the model on real cross-check programs."""
from hal_model import run
from rv_batch import Case, run_emu, parse
import native
from crosscheck_law2 import prototype
from law2_forth_harness import forth_law2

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

# ---- 2. law2.fs natively ----------------------------------------------------------------
sys_h, entry = native.law2_system()
cases = [c for c in (prototype(11, t) for t in range(10)) if c][:4]
raws = parse(run_emu(sys_h, entry, [native.law2_case(c[1], c[3]) for c in cases]), len(cases))
for (src, pm, prog, eff, py, perr), raw in zip(cases, raws):
    assert native.law2_result(raw) == forth_law2(pm, eff), src

print('rv_batch: loads, inputs, outputs and the per-case reset work; law2.fs natively agrees '
      'with the model on %d programs in one batch' % len(cases))
