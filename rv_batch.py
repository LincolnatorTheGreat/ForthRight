"""The QEMU batch driver: one native image runs a word over many cases.

A case is: data to place in HAL memory, inputs for the data stack, and the
memory cells to print afterwards. Before every case the driver restores
HAL data memory from a pristine copy and resets the stacks, so each case
starts from exactly the state the model had after translation, as if the
image had been booted fresh, but without a reboot.

    image = batch_image(h, entry, cases)      # ELF bytes for qemu-system-riscv32
    text  = run_qemu(path)                    # or run_emu(...) in this workspace
    results = parse(text, len(cases))         # [(stack top first, [cells, ...]), ...]

Memory: code at CODE_AT; HAL memory at MEM_AT (as in rv_emit); the pristine
copy of HAL memory at PRISTINE_AT; the cases at BATCH_AT. QEMU's virt
machine has 128 MB of RAM from 0x80000000 by default, so the cases may take
up to about 120 MB (pass -m for more).

Batch format, little-endian cells:
    count
    per case:  nloads,  then per load: HAL address, cell count, the cells
               ninputs, then the inputs, deepest first
               nouts,   then per output: HAL address, cell count
Output, one line per case: the data stack top first, then for each output
'|' and its cells, all in hex. The image ends with a line 'end' and exits
QEMU with status 0; an operation a target doesn't have exits with status 2.

The driver keeps its own state in x18..x22, which the emitter table and the
runtime never use.
"""
import os, shutil, struct, subprocess
from hal_model import DATA_LO, DATA_HI, MEMSIZE, PS0, RS0, M32
from rv_emit import CODE_AT, MEM_AT, FINISHER, code_text, RUNTIME, template
from rv32 import assemble

PRISTINE_AT = 0x80200000
BATCH_AT = 0x80400000
RAM_END = 0x88000000            # virt's default 128 MB


class Case:
    def __init__(self, inputs=(), loads=(), outs=()):
        self.inputs = list(inputs)            # deepest first
        self.loads = list(loads)              # (HAL address, bytes)
        self.outs = list(outs)                # (HAL address, cell count)


def blob(cases):
    w = [len(cases)]
    for c in cases:
        w.append(len(c.loads))
        for a, data in c.loads:
            data = bytes(data) + bytes(-len(data) % 4)
            w += [a, len(data) // 4] + list(struct.unpack('<%dI' % (len(data) // 4), data))
        w.append(len(c.inputs)); w += [v & M32 for v in c.inputs]
        w.append(len(c.outs))
        for a, n in c.outs: w += [a, n]
    return struct.pack('<%dI' % len(w), *w)


def driver_text(entry, reset):
    lo, hi = reset
    push = ['addi x3, x3, -4', 'sw x4, 0(x3)']
    return '\n'.join([
        '_start:',
        'li x9, %d' % MEM_AT,
        'li x18, %d' % BATCH_AT, 'lw x19, 0(x18)', 'addi x18, x18, 4',
        'b_case:', 'beq x19, x0, b_end',
        # restore HAL data memory from the pristine copy
        'li x10, %d' % (PRISTINE_AT + lo), 'li x11, %d' % (MEM_AT + lo), 'li x12, %d' % (MEM_AT + hi),
        'b_reset:', 'lw x13, 0(x10)', 'sw x13, 0(x11)', 'addi x10, x10, 4', 'addi x11, x11, 4',
        'bltu x11, x12, b_reset',
        'li x3, %d' % (MEM_AT + PS0), 'li x2, %d' % (MEM_AT + RS0), 'li x4, 0', 'li x5, 0',
        # loads
        'lw x20, 0(x18)', 'addi x18, x18, 4',
        'b_load:', 'beq x20, x0, b_inputs',
        'lw x21, 0(x18)', 'lw x22, 4(x18)', 'addi x18, x18, 8', 'add x21, x21, x9',
        'b_copy:', 'beq x22, x0, b_copied',
        'lw x13, 0(x18)', 'sw x13, 0(x21)', 'addi x18, x18, 4', 'addi x21, x21, 4', 'addi x22, x22, -1',
        'j b_copy',
        'b_copied:', 'addi x20, x20, -1', 'j b_load',
        # inputs
        'b_inputs:', 'lw x20, 0(x18)', 'addi x18, x18, 4',
        'b_in:', 'beq x20, x0, b_call',
        *push, 'lw x4, 0(x18)', 'addi x18, x18, 4', 'addi x20, x20, -1', 'j b_in',
        'b_call:', 'jal x1, w_%x' % entry,
        # print the stack, top first
        'li x20, %d' % (MEM_AT + PS0),
        'b_stack:', 'beq x3, x20, b_outs', 'jal x1, rt_hex', 'j b_stack',
        # print each output region
        'b_outs:', 'lw x20, 0(x18)', 'addi x18, x18, 4',
        'b_out:', 'beq x20, x0, b_next',
        'addi x10, x0, 124', 'jal x1, b_putc', 'addi x10, x0, 32', 'jal x1, b_putc',
        'lw x21, 0(x18)', 'lw x22, 4(x18)', 'addi x18, x18, 8', 'add x21, x21, x9',
        'b_cell:', 'beq x22, x0, b_cells_done',
        *push, 'lw x4, 0(x21)', 'jal x1, rt_hex', 'addi x21, x21, 4', 'addi x22, x22, -1', 'j b_cell',
        'b_cells_done:', 'addi x20, x20, -1', 'j b_out',
        'b_next:', 'addi x10, x0, 10', 'jal x1, b_putc', 'addi x19, x19, -1', 'j b_case',
        'b_end:',
        'addi x10, x0, 101', 'jal x1, b_putc', 'addi x10, x0, 110', 'jal x1, b_putc',
        'addi x10, x0, 100', 'jal x1, b_putc', 'addi x10, x0, 10', 'jal x1, b_putc',
        'li x10, %d' % FINISHER, 'li x11, 0x5555', 'sw x11, 0(x10)', 'b_hang:', 'j b_hang',
        'rt_unsupported:', 'li x10, %d' % FINISHER, 'li x11, 0x23333', 'sw x11, 0(x10)', 'j rt_unsupported',
        # one character from x10; uses x11, x12
        'b_putc:', 'lui x12, 0x10000',
        'b_putc_wait:', 'lbu x11, 5(x12)', 'andi x11, x11, 32', 'beq x11, x0, b_putc_wait',
        'sb x10, 0(x12)', 'ret',
    ])


def segments(h, entry, cases, reset=(DATA_LO, DATA_HI)):
    """-> [(address, bytes)]: code, HAL memory, its pristine copy, the cases."""
    text = driver_text(entry, reset) + '\n' + code_text(h) + '\n' + RUNTIME
    code, labels = assemble(text, CODE_AT)
    mem = bytes(h.mem)
    b = blob(cases)
    assert CODE_AT + len(code) <= MEM_AT, 'code overlaps HAL memory'
    assert BATCH_AT + len(b) <= RAM_END, 'the cases need more than the default 128 MB'
    return [(CODE_AT, code), (MEM_AT, mem), (PRISTINE_AT, mem), (BATCH_AT, b)]


def elf(segs):
    """A static ELF32 for RISC-V, entry at the first segment."""
    ehsize, phsize = 52, 32
    off = ehsize + phsize * len(segs)
    hdr = b'\x7fELF' + bytes([1, 1, 1, 0]) + bytes(8)
    hdr += struct.pack('<HHIIIIIHHHHHH', 2, 243, 1, segs[0][0], ehsize, 0, 0, ehsize, phsize,
                       len(segs), 40, 0, 0)
    ph, body = b'', b''
    for i, (addr, data) in enumerate(segs):
        off_i = (off + len(body) + 0xFFF) & ~0xFFF
        body += bytes(off_i - off - len(body)) + data
        ph += struct.pack('<IIIIIIII', 1, off_i, addr, addr, len(data), len(data), 5 if i == 0 else 6, 4)
    return hdr + ph + body


DRIVER_AT = 0x800F0000          # a natively built system's scratch region: free once built


def segments_built(b, cases, reset=(DATA_LO, DATA_HI)):
    """The same, for a system the native translator built (native.Built): its code
    and memory as they are, the driver in the scratch region, where a jal reaches
    the entry word."""
    text = driver_text(b.entry, reset) + '\n' + RUNTIME
    drv, _ = assemble(text, DRIVER_AT, symbols={'w_%x' % b.entry: b.entry})
    blob_ = blob(cases)
    assert DRIVER_AT + len(drv) <= MEM_AT and len(b.code) <= DRIVER_AT - CODE_AT
    assert BATCH_AT + len(blob_) <= RAM_END, 'the cases need more than the default 128 MB'
    # QEMU starts at the base of RAM: the first word jumps to the driver
    code = assemble('jal x0, %d' % (DRIVER_AT - CODE_AT), CODE_AT)[0] + b.code[4:]
    return [(DRIVER_AT, drv), (CODE_AT, code), (MEM_AT, b.mem), (PRISTINE_AT, b.mem), (BATCH_AT, blob_)]


def batch_image(h, entry, cases, reset=(DATA_LO, DATA_HI)):
    if hasattr(h, 'code') and hasattr(h, 'entry') and not hasattr(h, 'translate_all'):
        return elf(segments_built(h, cases, reset))
    return elf(segments(h, entry, cases, reset))


def parse(text, count):
    lines = text.splitlines()
    assert 'end' in lines, 'the batch did not finish:\n' + text[-500:]
    lines = lines[:lines.index('end')]
    assert len(lines) == count, (len(lines), count)
    out = []
    for ln in lines:
        parts = ln.split('|')
        out.append(([int(t, 16) for t in parts[0].split()],
                    [[int(t, 16) for t in p.split()] for p in parts[1:]]))
    return out


def qemu():
    return shutil.which('qemu-system-riscv32')


def run_qemu(path, timeout=None):
    """Run an image under QEMU; -> its output text. Raises on a bad exit."""
    r = subprocess.run([qemu(), '-machine', 'virt', '-bios', 'none', '-nographic',
                        '-kernel', path], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    text = r.stdout.decode('latin-1').replace('\r', '')
    if r.returncode != 0:
        raise RuntimeError('QEMU exit status %d: %s' % (r.returncode, text[-500:]))
    return text


def run_emu(h, entry, cases, reset=(DATA_LO, DATA_HI), limit=500_000_000):
    """The same image in rv_emu, for workspaces without QEMU; -> output text."""
    from rv_emu import RV
    segs = segments(h, entry, cases, reset)
    m = RV(segs[0][1], segs[1][1], extra=segs[2:])
    m.run(limit)
    assert m.status == (0x5555, 0), (m.status, ''.join(m.out)[-300:])
    return ''.join(m.out)
