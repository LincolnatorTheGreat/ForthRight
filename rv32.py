"""A small RV32IM assembler: the instructions the HAL emitters and the runtime use.

Self-contained, so building an image needs no external toolchain. The tests
assemble the same text with llvm-mc and compare every encoding, so this
assembler is checked against an independent one.

Input: lines of assembly, `name:` labels, `#` comments. Registers are x0..x31.
Branch and jal targets are labels or numeric byte offsets. `li rd, v` is
always lui + addi (two instructions), so a literal's code has a fixed size
and fixed holes, as the on-target translator needs.
"""
M32 = 0xFFFFFFFF

R = {  # name: (funct7, funct3)
    'add': (0, 0), 'sub': (0x20, 0), 'sll': (0, 1), 'slt': (0, 2), 'sltu': (0, 3),
    'xor': (0, 4), 'srl': (0, 5), 'sra': (0x20, 5), 'or': (0, 6), 'and': (0, 7),
    'mul': (1, 0), 'mulhu': (1, 3), 'divu': (1, 5), 'remu': (1, 7),
}
I_ARITH = {'addi': 0, 'slti': 2, 'sltiu': 3, 'xori': 4, 'ori': 6, 'andi': 7}
SHIFT_I = {'slli': (0, 1), 'srli': (0, 5), 'srai': (0x20, 5)}
LOAD = {'lb': 0, 'lh': 1, 'lw': 2, 'lbu': 4, 'lhu': 5}
STORE = {'sb': 0, 'sh': 1, 'sw': 2}
BRANCH = {'beq': 0, 'bne': 1, 'blt': 4, 'bge': 5, 'bltu': 6, 'bgeu': 7}


class AsmError(Exception):
    pass


def reg(t):
    t = t.strip()
    if t[:1] != 'x' or not t[1:].isdigit() or not 0 <= int(t[1:]) < 32:
        raise AsmError('not a register: %r' % t)
    return int(t[1:])


def num(t):
    t = t.strip()
    return int(t, 0)


def mem(t):
    """'12(x3)' -> (12, 3)"""
    off, r = t.strip().rstrip(')').split('(')
    return num(off or '0'), reg(r)


def fits(v, bits):
    return -(1 << (bits - 1)) <= v < (1 << (bits - 1))


def r_type(f7, rs2, rs1, f3, rd, op=0x33):
    return f7 << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | rd << 7 | op


def i_type(imm, rs1, f3, rd, op):
    if not fits(imm, 12): raise AsmError('immediate %d does not fit 12 bits' % imm)
    return (imm & 0xFFF) << 20 | rs1 << 15 | f3 << 12 | rd << 7 | op


def s_type(imm, rs2, rs1, f3):
    if not fits(imm, 12): raise AsmError('offset %d does not fit 12 bits' % imm)
    imm &= 0xFFF
    return (imm >> 5) << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | (imm & 31) << 7 | 0x23


def b_type(off, rs2, rs1, f3):
    if off % 2 or not fits(off, 13): raise AsmError('branch offset %d out of range' % off)
    o = off & 0x1FFF
    return ((o >> 12) & 1) << 31 | ((o >> 5) & 63) << 25 | rs2 << 20 | rs1 << 15 | f3 << 12 | \
           ((o >> 1) & 15) << 8 | ((o >> 11) & 1) << 7 | 0x63


def u_type(imm20, rd, op):
    return (imm20 & 0xFFFFF) << 12 | rd << 7 | op


def j_type(off, rd):
    if off % 2 or not fits(off, 21): raise AsmError('jump offset %d out of range' % off)
    o = off & 0x1FFFFF
    return ((o >> 20) & 1) << 31 | ((o >> 1) & 0x3FF) << 21 | ((o >> 11) & 1) << 20 | \
           ((o >> 12) & 0xFF) << 12 | rd << 7 | 0x6F


def hi_lo(v):
    """lui/addi parts of a 32-bit value: lui hi, addi lo (sign-extended)."""
    v &= M32
    lo = v & 0xFFF
    if lo >= 0x800: lo -= 0x1000
    hi = ((v - lo) >> 12) & 0xFFFFF
    return hi, lo


def expand(line):
    """Pseudo-instructions -> real ones (text)."""
    parts = line.split(None, 1)
    op, args = parts[0], (parts[1] if len(parts) > 1 else '')
    a = [x.strip() for x in args.split(',')] if args else []
    if op == 'li':
        try: hi, lo = hi_lo(num(a[1]))
        except ValueError:                       # a label: resolved in pass 2
            return ['lui %s, %%hi(%s)' % (a[0], a[1]), 'addi %s, %s, %%lo(%s)' % (a[0], a[0], a[1])]
        return ['lui %s, %d' % (a[0], hi), 'addi %s, %s, %d' % (a[0], a[0], lo)]
    if op == 'mv': return ['addi %s, %s, 0' % (a[0], a[1])]
    if op == 'neg': return ['sub %s, x0, %s' % (a[0], a[1])]
    if op == 'seqz': return ['sltiu %s, %s, 1' % (a[0], a[1])]
    if op == 'not': return ['xori %s, %s, -1' % (a[0], a[1])]
    if op == 'j': return ['jal x0, %s' % a[0]]
    if op == 'ret': return ['jalr x0, 0(x1)']
    if op == 'nop': return ['addi x0, x0, 0']
    return [line]


def lines_of(text):
    out = []
    for raw in text.splitlines():
        line = raw.split('#', 1)[0].strip()
        if not line: continue
        while ':' in line.split()[0] and line.split()[0].endswith(':'):
            lab = line.split()[0][:-1]; out.append((lab, None))
            line = line[len(lab) + 1:].strip()
            if not line: break
        if line: out += [(None, x) for x in expand(line)]
    return out


def assemble(text, base=0, symbols=None):
    """-> (bytes, labels). `symbols` adds labels defined elsewhere (absolute)."""
    items = lines_of(text)
    labels, pc = dict(symbols or {}), base
    for lab, ins in items:                       # pass 1: label addresses
        if lab is not None:
            if lab in labels and lab not in (symbols or {}): raise AsmError('label %s twice' % lab)
            labels[lab] = pc
        else:
            pc += 4
    out, pc = bytearray(), base
    for lab, ins in items:                       # pass 2: encode
        if ins is None: continue
        w = encode(ins, pc, labels)
        out += w.to_bytes(4, 'little'); pc += 4
    return bytes(out), labels


def target(t, pc, labels):
    t = t.strip()
    if t in labels: return labels[t] - pc
    try: return num(t)
    except ValueError: raise AsmError('unknown label %r' % t)


def value(t, labels):
    """A number, or %hi(label) / %lo(label): the lui and addi parts of a label's address."""
    t = t.strip()
    for k, part in (('%hi(', 0), ('%lo(', 1)):
        if t.startswith(k) and t.endswith(')'):
            lab = t[4:-1]
            if lab not in labels: raise AsmError('unknown label %r' % lab)
            return hi_lo(labels[lab])[part]
    return num(t)


def encode(ins, pc, labels):
    parts = ins.split(None, 1)
    op, args = parts[0], (parts[1] if len(parts) > 1 else '')
    a = [x.strip() for x in args.split(',')] if args else []
    try:
        if op in R:
            f7, f3 = R[op]; return r_type(f7, reg(a[2]), reg(a[1]), f3, reg(a[0]))
        if op == '.word': return num(a[0]) & M32
        if op == 'fence.i': return 0x0000100F
        if op in I_ARITH: return i_type(value(a[2], labels), reg(a[1]), I_ARITH[op], reg(a[0]), 0x13)
        if op in SHIFT_I:
            f7, f3 = SHIFT_I[op]; sh = num(a[2])
            if not 0 <= sh < 32: raise AsmError('shift %d' % sh)
            return r_type(f7, sh, reg(a[1]), f3, reg(a[0]), 0x13)
        if op in LOAD:
            off, rs1 = mem(a[1]); return i_type(off, rs1, LOAD[op], reg(a[0]), 0x03)
        if op in STORE:
            off, rs1 = mem(a[1]); return s_type(off, reg(a[0]), rs1, STORE[op])
        if op in BRANCH:
            return b_type(target(a[2], pc, labels), reg(a[1]), reg(a[0]), BRANCH[op])
        if op == 'lui': return u_type(value(a[1], labels), reg(a[0]), 0x37)
        if op == 'auipc': return u_type(num(a[1]), reg(a[0]), 0x17)
        if op == 'jal': return j_type(target(a[1], pc, labels), reg(a[0]))
        if op == 'jalr':
            off, rs1 = mem(a[1]); return i_type(off, rs1, 0, reg(a[0]), 0x67)
    except (IndexError, ValueError) as e:
        raise AsmError('bad operands in %r: %s' % (ins, e))
    raise AsmError('unknown instruction %r' % op)
