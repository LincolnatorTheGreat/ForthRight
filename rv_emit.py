"""RISC-V port, step 1: the emitter table and a cross-emitter that builds a
bare-metal image for QEMU's `virt` machine (RV32IM).

EMIT is the per-port table: for each HAL operation, the RISC-V instructions
that do it. It is the single source the on-target translator (written in
HAL) will also use; each template is what a per-port proof covers, against
the Sail model of RISC-V. Holes: {n} is a literal value, {t} a branch target.

Registers (DuskOS's RISC-V map): W = x4 (top of the data stack), PSP = x3
(points at the second item; the stack grows down), RSP = x2 (return stack:
return addresses and { } values), A = x5. x9 holds the base of HAL data
memory: HAL addresses are abstract (the spec leaves the memory map to each
port), so every memory access adds x9, and a HAL address means the same cell
here as in the model. x10..x15 are scratch.

Calls: a word's entry saves x1 (the return address) on the return stack, and
`;` reloads it and returns. A tail jump J undoes the entry first, so the
target saves it again: the return stack holds what the model's does.

Memory layout: code at CODE_AT; HAL memory (MEMSIZE bytes, the model's whole
address space, stacks included) at MEM_AT, preloaded with the model's memory
after translation, so data written at compile time is there at run time.
"""
import struct
from hal_model import (MEMSIZE, PS0, RS0, SYSVARS, CODEBASE, M32)
from rv32 import assemble, AsmError

CODE_AT = 0x80000000
MEM_AT = 0x80100000
UART = 0x10000000           # 16550: THR/RBR at +0, LSR at +5 (bit 5 empty, bit 0 ready)
FINISHER = 0x100000         # SiFive test device: 0x5555 = pass, (code << 16) | 0x3333 = fail

PUSH = ['addi x3, x3, -4', 'sw x4, 0(x3)']
POP = ['lw x4, 0(x3)', 'addi x3, x3, 4']
SECOND = ['lw x10, 0(x3)', 'addi x3, x3, 4']          # x10 = second item, dropped


def bin_op(ins): return SECOND + [ins]                 # ( a b -- a op b ): x10 = a, W = b

EMIT = {
    'lit':    PUSH + ['li x4, {n}'],
    'dup':    PUSH,
    'drop':   POP,
    'swap':   ['lw x10, 0(x3)', 'sw x4, 0(x3)', 'mv x4, x10'],
    'over':   ['lw x10, 0(x3)'] + PUSH + ['mv x4, x10'],
    'nip':    ['addi x3, x3, 4'],
    'tor':    ['addi x2, x2, -4', 'sw x4, 0(x2)'] + POP,
    'fromr':  PUSH + ['lw x4, 0(x2)', 'addi x2, x2, 4'],
    'rfetch': PUSH + ['lw x4, 0(x2)'],
    'add':    bin_op('add x4, x10, x4'),
    'sub':    bin_op('sub x4, x10, x4'),
    'mul':    bin_op('mul x4, x10, x4'),
    'and':    bin_op('and x4, x10, x4'),
    'or':     bin_op('or x4, x10, x4'),
    'xor':    bin_op('xor x4, x10, x4'),
    'eq':     bin_op('sub x4, x10, x4') + ['seqz x4, x4'],
    'ult':    bin_op('sltu x4, x10, x4'),
    'slt':    bin_op('slt x4, x10, x4'),
    'lsh':    bin_op('sll x4, x10, x4'),        # Value ranges proves the amount <= 31
    'rsh':    bin_op('srl x4, x10, x4'),
    'ash':    bin_op('sra x4, x10, x4'),
    'inv':    ['not x4, x4'],
    'umstar': ['lw x10, 0(x3)', 'mul x11, x10, x4', 'mulhu x4, x10, x4', 'sw x11, 0(x3)'],
    'umplus': ['lw x10, 0(x3)', 'add x11, x10, x4', 'sltu x4, x11, x10', 'sw x11, 0(x3)'],
    'umod':   ['lw x10, 0(x3)', 'remu x11, x10, x4', 'divu x4, x10, x4', 'sw x11, 0(x3)'],
    'umdivmod': ['jal x1, rt_umdivmod'],
    'rotl':   ['andi x11, x4, 31'] + SECOND + ['sll x12, x10, x11', 'neg x11, x11', 'andi x11, x11, 31',
                                               'srl x10, x10, x11', 'or x4, x12, x10'],
    'rotr':   ['andi x11, x4, 31'] + SECOND + ['srl x12, x10, x11', 'neg x11, x11', 'andi x11, x11, 31',
                                               'sll x10, x10, x11', 'or x4, x12, x10'],
    'clz':    ['jal x1, rt_clz'],
    'select': ['lw x10, 0(x3)', 'lw x11, 4(x3)', 'addi x3, x3, 8',    # x10 = b, x11 = a, W = f
               'neg x12, x4', 'xor x13, x11, x10', 'and x13, x13, x12', 'xor x4, x10, x13'],
    'fetch':  ['add x10, x4, x9', 'lw x4, 0(x10)'],
    'store':  ['add x10, x4, x9', 'lw x11, 0(x3)', 'sw x11, 0(x10)', 'lw x4, 4(x3)', 'addi x3, x3, 8'],
    'cfetch': ['add x10, x4, x9', 'lbu x4, 0(x10)'],
    'cstore': ['add x10, x4, x9', 'lw x11, 0(x3)', 'sb x11, 0(x10)', 'lw x4, 4(x3)', 'addi x3, x3, 8'],
    'wfetch': ['add x10, x4, x9', 'lhu x4, 0(x10)'],
    'wstore': ['add x10, x4, x9', 'lw x11, 0(x3)', 'sh x11, 0(x10)', 'lw x4, 4(x3)', 'addi x3, x3, 8'],
    'toa':    ['mv x5, x4'] + POP,
    'froma':  PUSH + ['mv x4, x5'],
    'fetcha': PUSH + ['add x10, x5, x9', 'lw x4, 0(x10)', 'addi x5, x5, 4'],
    'storea': ['add x10, x5, x9', 'sw x4, 0(x10)', 'addi x5, x5, 4'] + POP,
    'cfetcha': PUSH + ['add x10, x5, x9', 'lbu x4, 0(x10)', 'addi x5, x5, 1'],
    'cstorea': ['add x10, x5, x9', 'sb x4, 0(x10)', 'addi x5, x5, 1'] + POP,
    'fetchat': PUSH + ['add x10, x5, x9', 'lw x4, 0(x10)'],
    'storeat': ['add x10, x5, x9', 'sw x4, 0(x10)'] + POP,
    'adda':   ['add x5, x5, x4'] + POP,
    'key':    ['jal x1, rt_key'],
    'emitc':  ['jal x1, rt_emit'],
    'depth':  ['li x10, {ps0}', 'sub x10, x10, x3', 'srai x10, x10, 2'] + PUSH + ['mv x4, x10'],
    'sysvars': PUSH + ['li x4, %d' % SYSVARS],
    # Sx ( D -- ): spill W, swap PSP (as a HAL address) with the cell at D, reload W
    'xchg':   ['mv x10, x4'] + POP + PUSH + ['add x11, x10, x9', 'lw x12, 0(x11)', 'sub x13, x3, x9',
                                             'sw x13, 0(x11)', 'add x3, x12, x9'] + POP,
    # control
    'entry':  ['addi x2, x2, -4', 'sw x1, 0(x2)'],
    'ret':    ['lw x1, 0(x2)', 'addi x2, x2, 4', 'jalr x0, 0(x1)'],
    'call':   ['jal x1, {t}'],
    'tj':     ['lw x1, 0(x2)', 'addi x2, x2, 4', 'jal x0, {t}'],
    'tjz':    ['mv x10, x4'] + POP + ['bne x10, x0, 16', 'lw x1, 0(x2)', 'addi x2, x2, 4', 'jal x0, {t}'],
}

# Not on a target in step 1: X is refused by the laws; the translator operations
# (T prefix) and code addresses belong to the on-target translator (step 3).
UNSUPPORTED = {'exec', 'defn', 'complit', 'compref', 'compchar', 'note', 'comma', 'addr'}

RUNTIME = '''
rt_umdivmod:                # ( lo hi d -- rem quot ), hi < d (Value ranges proves it)
    lw x11, 0(x3)
    lw x12, 4(x3)
    addi x3, x3, 4
    addi x13, x0, 32
rt_udm_loop:
    srli x14, x11, 31
    slli x11, x11, 1
    srli x15, x12, 31
    or x11, x11, x15
    slli x12, x12, 1
    bne x14, x0, rt_udm_take
    bltu x11, x4, rt_udm_next
rt_udm_take:
    sub x11, x11, x4
    ori x12, x12, 1
rt_udm_next:
    addi x13, x13, -1
    bne x13, x0, rt_udm_loop
    sw x11, 0(x3)
    mv x4, x12
    ret
rt_clz:                     # ( a -- n )
    addi x10, x0, 32
    beq x4, x0, rt_clz_done
    addi x10, x0, 0
rt_clz_loop:
    blt x4, x0, rt_clz_done
    slli x4, x4, 1
    addi x10, x10, 1
    j rt_clz_loop
rt_clz_done:
    mv x4, x10
    ret
rt_emit:                    # ( c -- )
    lui x10, 0x10000
rt_emit_wait:
    lbu x11, 5(x10)
    andi x11, x11, 32
    beq x11, x0, rt_emit_wait
    sb x4, 0(x10)
    lw x4, 0(x3)
    addi x3, x3, 4
    ret
rt_key:                     # ( -- c )
    addi x3, x3, -4
    sw x4, 0(x3)
    lui x10, 0x10000
rt_key_wait:
    lbu x11, 5(x10)
    andi x11, x11, 1
    beq x11, x0, rt_key_wait
    lbu x4, 0(x10)
    ret
rt_hex:                     # ( n -- ) print 8 hex digits and a space
    mv x15, x1
    addi x13, x0, 8
rt_hex_loop:
    srli x10, x4, 28
    slli x4, x4, 4
    addi x10, x10, 48
    addi x11, x0, 58
    bltu x10, x11, rt_hex_out
    addi x10, x10, 39
rt_hex_out:
    lui x12, 0x10000
rt_hex_wait:
    lbu x11, 5(x12)
    andi x11, x11, 32
    beq x11, x0, rt_hex_wait
    sb x10, 0(x12)
    addi x13, x13, -1
    bne x13, x0, rt_hex_loop
    addi x10, x0, 32
    sb x10, 0(x12)
    lw x4, 0(x3)
    addi x3, x3, 4
    mv x1, x15
    ret
'''


def template(op, **holes):
    return [line.format(**holes) for line in EMIT[op]]


def code_text(h):
    """Assembly for the model's whole main code space, one label per word."""
    entries = set(h.entries)
    out = []
    for i, op in enumerate(h.code):
        addr = CODEBASE + i
        if addr in entries:
            out.append('w_%x:' % addr)
            out += template('entry')
        k = op[0]
        if k in UNSUPPORTED:
            out.append('  # %s: not supported on a target yet' % k)
            out += ['jal x1, rt_unsupported']
            continue
        if k == 'lit': out += template('lit', n=op[1] & M32)
        elif k in ('call', 'tj', 'tjz'): out += template(k, t='w_%x' % op[1])
        elif k == 'depth': out += template('depth', ps0=MEM_AT + PS0)
        else: out += template(k)
    return '\n'.join(out)


def driver_text(entry, inputs):
    """Boot: set up registers, push the inputs, call the word, print the stack
    top first, then stop QEMU through the test device."""
    out = ['_start:',
           'li x9, %d' % MEM_AT, 'li x3, %d' % (MEM_AT + PS0), 'li x2, %d' % (MEM_AT + RS0),
           'li x4, 0', 'li x5, 0']
    for v in inputs: out += template('lit', n=v & M32)
    out += ['jal x1, w_%x' % entry,
            'li x14, %d' % (MEM_AT + PS0),
            'd_loop:', 'beq x3, x14, d_done', 'jal x1, rt_hex', 'j d_loop',
            'd_done:', 'addi x10, x0, 10', 'lui x12, 0x10000', 'sb x10, 0(x12)',
            'li x10, %d' % FINISHER, 'li x11, 0x5555', 'sw x11, 0(x10)', 'd_hang:', 'j d_hang',
            'rt_unsupported:', 'li x10, %d' % FINISHER, 'li x11, 0x23333', 'sw x11, 0(x10)', 'j rt_unsupported']
    return '\n'.join(out)


def build(h, entry, inputs=()):
    """-> (code bytes, labels, memory bytes)."""
    text = driver_text(entry, inputs) + '\n' + code_text(h) + '\n' + RUNTIME
    code, labels = assemble(text, CODE_AT)
    return code, labels, bytes(h.mem)


def elf(code, mem):
    """A static ELF32 for RISC-V: code at CODE_AT (entry), HAL memory at MEM_AT."""
    ehsize, phsize = 52, 32
    off_code = ehsize + 2 * phsize
    off_mem = (off_code + len(code) + 0xFFF) & ~0xFFF
    hdr = b'\x7fELF' + bytes([1, 1, 1, 0]) + bytes(8)
    hdr += struct.pack('<HHIIIIIHHHHHH', 2, 243, 1, CODE_AT, ehsize, 0, 0, ehsize, phsize, 2, 40, 0, 0)
    ph = struct.pack('<IIIIIIII', 1, off_code, CODE_AT, CODE_AT, len(code), len(code), 5, 4)
    ph += struct.pack('<IIIIIIII', 1, off_mem, MEM_AT, MEM_AT, len(mem), len(mem), 6, 4)
    out = bytearray(hdr + ph + code)
    out += bytes(off_mem - len(out)) + mem
    return bytes(out)


def write_image(h, word_entry, inputs, path):
    code, labels, mem = build(h, word_entry, inputs)
    with open(path, 'wb') as f: f.write(elf(code, mem))
    return path
