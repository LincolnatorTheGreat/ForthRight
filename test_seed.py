"""seed-rv32.hex, the source of record, checked without our own assembler:

1. The seed's instructions against their comments: the comments, with their
   labels, assembled by llvm-mc give exactly the hex words.
2. The emitter table: for every HAL operation, the words equal rv_emit.py's
   template (what the model-side cross-emitter uses), with the right count,
   kind and call target.
3. The spelling tables equal the model's (hal_model.SIMPLE and friends).
4. The port block points at the seed's routines.
That the seed translates tr.hal into a translator equal to the one tr.hal
makes of itself is test_tr_native.py's fixed point."""
import os, re, shutil, subprocess, tempfile
import tr_native as T
from gen_tr import CALLED, EXTRA, lines_for, words, spelling_pairs
from hal_model import OPCODES, RETIRED

lines = open(T.SEED).read().splitlines()

# ---- 1. instructions == their comments, by llvm-mc ---------------------------------
code, asm, addr = [], [], None
for ln in lines:
    t = ln.split()
    if not t or t[0].startswith('#'): continue
    if t[0].startswith('@'):
        addr = int(t[0][1:], 16); continue
    if addr is None or addr >= 0x80100000: break          # the code section ends at the data
    word = int(t[0], 16)
    note = ln.split('#', 1)[1].split('#')[0].strip()
    while re.match(r'^[A-Za-z_][\w]*:', note):
        lab, note = note.split(':', 1); asm.append(lab + ':'); note = note.strip()
    asm.append(note); code.append(word); addr += 4
n_code = len(code)
if shutil.which('llvm-mc') and shutil.which('llvm-objcopy'):
    with tempfile.TemporaryDirectory() as d:
        open(d + '/s.s', 'w').write('\n'.join(asm) + '\n')
        subprocess.run(['llvm-mc', '-triple=riscv32', '-mattr=+m,-relax,-c', '-filetype=obj', '-o', d + '/s.o',
                        d + '/s.s'], check=True)
        subprocess.run(['llvm-objcopy', '-O', 'binary', '--only-section=.text', d + '/s.o', d + '/s.bin'], check=True)
        got = open(d + '/s.bin', 'rb').read()
    want = b''.join(w.to_bytes(4, 'little') for w in code)
    assert got == want, 'the hex differs from its comments at word %d' % next(
        i for i in range(len(code)) if got[4 * i:4 * i + 4] != want[4 * i:4 * i + 4])
    llvm = 'llvm-mc agrees with all %d instructions' % n_code
else:
    llvm = 'llvm-mc not installed: instructions not checked'

# ---- 2-4. the tables -------------------------------------------------------------
mem = {}
for a, b in T.load_hex():
    for i in range(0, len(b), 4): mem[a + i] = int.from_bytes(b[i:i + 4], 'little')
MEMB, ET, CT, PT, PORT = 0x80100000, 0x801CA400, 0x801C8000, 0x801C8400, 0x801CB800
labels = {}
for ln in lines:
    m = re.match(r'^([0-9a-f]{8})\s+#\s+(.*)$', ln)
labels_at, addr = {}, None
for ln in lines:
    t = ln.split()
    if not t or t[0].startswith('#'): continue
    if t[0].startswith('@'): addr = int(t[0][1:], 16); continue
    for lab in re.findall(r'([A-Za-z_]\w*):', ln.split('#', 1)[1] if '#' in ln else ''):
        labels_at[lab] = addr
    addr += 4

ops = [(k, op) for k, op in enumerate(OPCODES) if op not in RETIRED] + EXTRA
for k, op in ops:
    e = ET + 16 * k
    a, n, kind, target = (mem[e + 4 * i] for i in range(4))
    ws = words(lines_for(op))
    assert n == len(ws) and [mem[MEMB + a + 4 * i] for i in range(n)] == ws, ('template', op)
    assert kind == (2 if op in CALLED else 0), ('kind', op)
    assert target == (labels_at['p_emit'] if op == 'emitc' else 0), ('target', op)
ct, pt = spelling_pairs()
assert all(mem.get(CT + 4 * c) == v for c, v in ct)
assert sum(1 for a in mem if CT <= a < CT + 1024) == len(ct), 'an extra character class'
assert all(mem.get(PT + 1024 * p + 4 * d) == v for p, d, v, _ in pt)
assert sum(1 for a in mem if PT <= a < PT + 8 * 1024) == len(pt), 'an extra prefix entry'
assert [mem[PORT + 4 * i] for i in range(7)] == [MEMB, 0x80040000, 0x800F0000, labels_at['p_lit'],
                                                    labels_at['p_jump'], labels_at['p_stop'], labels_at['p_read']]
print('seed: %d instructions; %s; the emitter table (%d operations), spelling (%d classes, %d prefixed) and '
      'port block agree with the model' % (n_code, llvm, len(ops), len(ct), len(pt)))
