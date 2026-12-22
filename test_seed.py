"""seed-rv32.hex, the source of record, checked without our own assembler:

1. The seed's instructions against their comments: the comments, with their
   labels, assembled by llvm-mc give exactly the hex words.
2. The character table: every spelling in the model (hal_model.SIMPLE),
   looked up through it, reaches an entry with that operation's opcode, and
   words equal to rv_emit.py's template, with the right kind and call target.
   No other cell is set.
3. The structural entries the port block points at: literal, call, the
   jumps, return, entry.
4. The port block points at the seed's routines.
That the seed translates tr.hal into a translator equal to the one tr.hal
makes of itself is test_tr_native.py's fixed point."""
import os, re, shutil, subprocess, tempfile
import tr_native as T
from gen_tr import CALLED, EXTRA, ROUTINED, inline_lines, lines_for, routine_lines, words
from hal_model import OPCODES, RETIRED, SIMPLE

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
MEMB, D, PT, PORT = 0x80100000, 0x801C8000, 0x801C8400, 0x801CB800
labels_at, addr = {}, None
for ln in lines:
    t = ln.split()
    if not t or t[0].startswith('#'): continue
    if t[0].startswith('@'): addr = int(t[0][1:], 16); continue
    for lab in re.findall(r'([A-Za-z_]\w*):', ln.split('#', 1)[1] if '#' in ln else ''):
        labels_at[lab] = addr
    addr += 4


def check_entry(e, op):
    """The entry at HAL address e is operation op's: opcode, kind, target, its words."""
    a = MEMB + e
    code, kind, target, n = (mem[a + 4 * i] for i in range(4))
    ws = words(lines_for(op))
    assert n == len(ws) and [mem[a + 16 + 4 * i] for i in range(n)] == ws, ('template', op)
    assert kind == (2 if op in CALLED or op in ROUTINED or op == 'ret' else 0), ('kind', op)
    assert target == (labels_at['p_emit'] if op == 'emitc' else
                      labels_at['r_' + op] if op in ROUTINED or op == 'ret' else 0), ('target', op)
    iw = words(inline_lines(op))                  # the inline form, after the words
    assert [mem[a + 16 + 4 * n + 4 * i] for i in range(len(iw) + 1)] == [len(iw)] + iw, ('inline', op)
    if op in ROUTINED:                            # the routine: its template, then a return
        rw = words(routine_lines(op))
        assert [mem[target + 4 * i] for i in range(len(rw))] == rw, ('routine', op)
    if op in OPCODES: assert code == OPCODES.index(op), ('opcode', op)


# every spelling in the model leads, through the character table, to its operation's entry
ids = sorted({k[0] for k in SIMPLE if len(k) == 2})
for k, op in SIMPLE.items():
    cell = mem[D + 4 * ord(k[0])]
    if len(k) == 1:
        assert cell & 3 == 0, k; check_entry(cell, op)
    else:
        assert cell & 3 == 1, k; check_entry(mem[MEMB + cell - 1 + 4 * ord(k[1])], op)
assert sum(1 for a in mem if D <= a < D + 1024) == len({k[0] for k in SIMPLE}), 'an extra character cell'
assert sum(1 for a in mem if PT <= a < PT + 8 * 1024) == sum(len(k) == 2 for k in SIMPLE), 'an extra prefix cell'
# the port block, and the structural entries it points at
assert [mem[PORT + 4 * i] for i in range(7)] == [MEMB, 0x80040000, 0x800F0000, labels_at['p_lit'],
                                                    labels_at['p_jump'], labels_at['p_stop'], labels_at['p_read']]
for i, op in enumerate(['lit', 'call', 'tj', 'tjz', 'ret', 'entry']): check_entry(mem[PORT + 28 + 4 * i], op)
print('seed: %d instructions; %s; the character table (%d spellings), every entry and the port block agree '
      'with the model' % (n_code, llvm, len(SIMPLE)))
