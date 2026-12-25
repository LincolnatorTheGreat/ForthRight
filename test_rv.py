"""Tests for the RISC-V port, step 1 (rv32.py, rv_emit.py, rv_emu.py).

1. The assembler against llvm-mc: every emitter template and the runtime,
   assembled by both, must give the same bytes.
2. Every HAL operation, native against the model, on random values.
3. Random programs (calls, loops, the return stack, memory, A, arenas):
   native against the model, comparing the stack and all of data memory.
4. The one-run checker (run_harness.py) run natively on small programs: the
   same results as in the model, and as the Python oracles.
"""
from hal_model import hx
import os as _os, sys as _sys, random, subprocess, tempfile, shutil
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from hal_model import run, stack, HAL, DATA_LO, DATA_HI, SpecViolation, OPCODES
from rv32 import assemble, lines_of
from rv_emit import EMIT, RUNTIME, UNSUPPORTED, build, elf, CODE_AT, MEM_AT
from rv_emu import run_image, RV

# ---- 1. our assembler == llvm-mc -------------------------------------------
def llvm_bytes(text):
    """Assemble our expanded instructions with llvm-mc; -> .text bytes."""
    d = tempfile.mkdtemp()
    try:
        src = '\n'.join(lab + ':' if lab else ins for lab, ins in lines_of(text))
        open(d + '/a.s', 'w').write(src + '\n')
        subprocess.run(['llvm-mc', '-triple=riscv32', '-mattr=+m,-relax,-c', '-filetype=obj',
                        '-o', d + '/a.o', d + '/a.s'], check=True, capture_output=True)
        subprocess.run(['llvm-objcopy', '-O', 'binary', '--only-section=.text', d + '/a.o', d + '/a.bin'],
                       check=True, capture_output=True)
        return open(d + '/a.bin', 'rb').read()
    finally:
        shutil.rmtree(d)

have_llvm = shutil.which('llvm-mc') and shutil.which('llvm-objcopy')
if have_llvm:
    holes = {'n': 0x12345fff, 't': 'there', 'ps0': MEM_AT + 0xF0000}
    text = 'there:\n' + '\n'.join(l.format(**holes) for op in EMIT for l in EMIT[op]) + '\n' + RUNTIME
    ours, _ = assemble(text, 0)
    theirs = llvm_bytes(text)
    assert ours == theirs, 'our encodings differ from llvm-mc'
    for v in (0, 1, -1, 0x7ff, 0x800, -2048, 0x12345678, 0xfffff800, 0x80000000):  # li edge cases
        t = 'li x4, %d' % v
        assert assemble(t)[0] == llvm_bytes(t), t
    checked_llvm = len(ours) // 4
else:
    checked_llvm = 0

# ---- helpers: run a word both ways --------------------------------------------
def native(h, name, inputs, limit=20_000_000):
    code, labels, mem = build(h, h.table[name], inputs)
    items, status, text, m = run_image(code, mem, limit)
    assert status == (0x5555, 0), (status, text)
    return list(reversed(items)), m

def model(src, name, inputs):
    h = run(src)
    for v in inputs: h.push(v)
    h.run(h.table[name])
    return stack(h), h

def same(src, name, inputs):
    h0 = run(src)
    n, m = native(h0, name, inputs)
    s, h = model(src, name, inputs)
    assert n == s, (src, inputs, n, s)
    assert m.mem[DATA_LO:DATA_HI] == h.mem[DATA_LO:DATA_HI], (src, 'data memory differs')
    return n

rng = random.Random(7)
M32 = 0xFFFFFFFF
def val(): return rng.choice([0, 1, 2, 31, 32, 0x7fffffff, 0x80000000, M32, rng.getrandbits(32), rng.getrandbits(8)])

# ---- 2. every operation, on random values --------------------------------------
OPS = {  # spelling, inputs, how to make the inputs legal
    '"': 1, '_': 1, '%': 2, 'O': 2, 'Sn': 2, '+': 2, '-': 2, 'N*': 2, 'L&': 2, 'L|': 2, 'L^': 2,
    '=': 2, '<': 2, 'Cs': 2, 'L~': 1, 'Nm': 2, 'Nc': 2, 'Ll': 2, 'Lr': 2,
}
n_ops = 0
for sp, k in OPS.items():
    for _ in range(12):
        same(':tt %s ;' % sp, 'tt', [val() for _ in range(k)]); n_ops += 1
for _ in range(12):
    a, u = val(), rng.randrange(32)
    for sp in ('L<', 'L>', 'Ls'): same(':tt %s ;' % sp, 'tt', [a, u]); n_ops += 1
    same(':tt N/ ;', 'tt', [val(), val() | 1]); n_ops += 1
    same(':tt C? ;', 'tt', [val(), val(), rng.randrange(2)]); n_ops += 1
    a = 0x2000 + 4 * rng.randrange(64); v = val()
    same(':tt ! ;', 'tt', [v, a]); same(':tt %s %s ! %s @ ;' % hx(v & 0xfff, a, a), 'tt', [])
    same(':tt MB ;', 'tt', [v, a + rng.randrange(4)]); same(':tt Mb ;', 'tt', [a + 1])
    same(':tt MW ;', 'tt', [v, a + 2]); same(':tt Mw ;', 'tt', [a + 2])
    same(':tt A> A@ A@ A< ;', 'tt', [a]); same(':tt A> A! A! A< ;', 'tt', [v, v ^ 5, a])
    same(':tt A> Ab AB A< ;', 'tt', [a]); same(':tt A> Ac AC A< ;', 'tt', [a]); same(':tt A> A+ A< ;', 'tt', [v, a])
    same(':tt { Sr } ;', 'tt', [v])
    n_ops += 14

# ---- 3. random programs ---------------------------------------------------------
PURE = ['" N*', '%s +', '%s L^', '%s L&', '" Ll', '%% -', 'O +', '" Nm +', '$00000003 Lr', '$00000001 L| N/ +',
        '%s $00002000 ! $00002000 @ +', '{ $00000005 Sr + } +']
def body(defined):
    out = []
    for _ in range(rng.randint(1, 5)):
        p = rng.choice(PURE + (defined * 2 if defined else []))
        out.append(p % hx(rng.getrandbits(12)) if '%s' in p else p.replace('%%', '%'))
    return ' '.join(out)

progs = 0
for trial in range(120):
    words, defined = [], []
    for i in range(rng.randint(1, 6)):
        nm = 'g%c' % (97 + i)
        b = body(defined)
        words.append(':%s ([ a b -- a c ]) %s ;' % (nm, b) if False else ':%s %s ;' % (nm, b))
        defined.append(nm)
    loop = ':dd _ ;  :lp ([ x n -- x | dec 1 ]) " Udd { %s } $00000001 - Jlp ;' % rng.choice(defined).replace('g', 'g')
    src = '  '.join(words)
    ins = [val(), rng.randrange(6)]
    try:
        s, _ = model(src + '  ' + loop, 'lp', ins)
    except SpecViolation:
        continue                                # e.g. a stack the random body underflows
    same(src + '  ' + loop, 'lp', ins)
    progs += 1

# arenas natively: push three items through Sx, move them, pop them
ARENA = ('$00002040 $00003000 !  $00002140 $00003004 !  :pp { $00003000 Sx } $00003000 Sx ;  :oy $00003004 Sx { $00003004 Sx } ;'
         '  :mv $00003000 Sx { { { $00003000 Sx $00003004 Sx } } } $00003004 Sx ;  :go $00000001 pp $00000002 pp $00000003 pp mv oy oy oy ;')
assert same(ARENA, 'go', []) == [3, 2, 1]

# ---- 4. the one-run checker, natively ------------------------------------------------
import native, run_harness as RH
samples = [':sq ([ x -- y ]) " N* ;  :qq ([ x -- y ]) sq sq ;', ':dd ([ x -- ]) _ ;  :lp ([ x n -- x | dec 1 ]) " Udd { " N* } $00000001 - Jlp ;',
           ':aa ([ a b -- c ]) + ;  :bb ([ a b c -- d ]) aa aa ;', ':xx ([ x -- x x ]) " ;  :yy ([ x -- x ]) Uxx ;',
           ':ff ([ -- | forever ]) Jff ;', ':ww ([ x:0..100 -- y ]) $0000000J + ;']
g = RH.system(); entry = native.entry_of(g, 'one-run')
hs = [run(s_) for s_ in samples]
raws = native.run_batch(g, entry, [RH.native_case(h) for h in hs])
for s_, h, raw in zip(samples, hs, raws):
    nat, mod = RH.native_result(raw, h), RH.model(h)
    assert nat.refusal() == mod.refusal(), (s_, nat.refusal(), mod.refusal())
    for k in range(nat.n):
        assert nat.effect(k) == mod.effect(k) and nat.term(k) == mod.term(k), (s_, k)
    RH.judge(s_, h, nat)

llvm_note = ('%d instructions match llvm-mc' % checked_llvm if have_llvm else
             'llvm-mc NOT INSTALLED: the encodings were not compared')
print('rv: %s; %d operation runs, %d random programs, arenas, and the one-run checker on '
      '%d programs gives the model\'s results natively' % (llvm_note, n_ops, progs, len(samples)))
