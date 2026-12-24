"""The native bootstrap, run: the seed (seed-rv32.hex) translates tr.hal, then
that translator translates the input, and its results are compared with the
model's translator.

    translate(text)         -> Native: what the native chain made of text
    translate(None, stdin)  -> the same, the input read from the UART instead
    model(text)             -> Native: what hal_model made of it
    compare(text)           -> None if they agree, else a description
    compare_system(text, h) -> the same for a whole system, code addresses allowed to differ
    fixed_point()           -> the translator translating its own source equals itself

Both results hold: the error code (0 if none), the data stack after
translation, the emission log, and data memory below the log. On an error,
only the code is compared. The model's errors are mapped to the native codes
by their messages (CODES).

The image is the seed's hex, tr.hal's text at $80300000 ending with EOT, and
the input at $80200000 (HAL $100000) ending with EOT; with no input there,
the translator reads the UART. Run in rvemu.c here; QEMU runs the same image.
"""
import os, re, tempfile
from collections import namedtuple
import rv_batch, rvc
from hal_model import HAL, TranslateError, SpecViolation, LOG_LO, SYSVARS, stack

HERE = os.path.dirname(os.path.abspath(__file__))
SEED = os.path.join(HERE, 'seed-rv32.hex')
TR = os.path.join(HERE, 'tr.hal')
TR_AT = 0x80300000
INPUT_AT = 0x80200000
TR_CODE = 0x80040000          # where the seed puts the translator
from gen_seed import seed_code as _seed_code
R_LIT_AT = _seed_code()[1]['r_lit']   # the seed's literal routine
CODE_END = 0x800F0000         # where the scratch area starts
EOT = b'\x04'

Native = namedtuple('Native', 'err stack log data out code mem')

# the model's messages -> the native error codes (tr.hal's header)
CODES = [
    (r'input ended inside a definition', 1),
    (r'a declaration .* inside a definition', 3), (r'only valid inside a definition', 4),
    (r"'[:BE]' not allowed inside a definition", 5), (r'not allowed inside \[ \]', 6),
    (r'undefined HAL operation', 7), (r'with nothing stashed', 10), (r'undefined HAL word', 11),
    (r'needs a second character', 13), (r'needs exactly .* digits', 14), (r'does not fit 32 bits', 15),
    (r'a definition is already open', 16), (r'cannot bind', 17), (r'must end with \]\)', 18),
    (r'\{ \} unbalanced at a compiled jump', 34), (r'\{ \} unbalanced', 19),
    (r'needs an existing word', 20), (r'\[ outside definition or nested', 21),
    (r'\] without \[', 22), (r'emission log full', 24),
    (r'W inside a source definition', 30), (r'W must come right after D', 31),
    (r'with no definition open', 32), (r'Z kind must be', 33), (r'cannot compile', 35), (r'Tu with a definition open|Tu outside the code', 40),
    (r'\^ only outside a definition', 39),
]


def code_of(msg):
    for pat, n in CODES:
        if re.search(pat, msg): return n
    return -1


def load_hex(path=SEED):
    """The seed's hex -> [(address, bytes)]: '@address' moves; each 8-digit word is a cell."""
    segs, addr, cur = [], None, None
    for line in open(path):
        t = line.split('#', 1)[0].split()
        if not t: continue
        if t[0].startswith('@'):
            addr = int(t[0][1:], 16); cur = None; continue
        for w in t:
            assert len(w) == 8, ('not a word', line)
            if cur is None or cur[0] + len(cur[1]) != addr:
                cur = [addr, bytearray()]; segs.append(cur)
            cur[1] += int(w, 16).to_bytes(4, 'little'); addr += 4
    return [(a, bytes(b)) for a, b in segs]


def image(data):
    """An ELF: the seed, tr.hal, and the input `data` (bytes, or None to read the UART)."""
    segs = load_hex() + [(TR_AT, open(TR, 'rb').read() + EOT)]
    if data is not None: segs.append((INPUT_AT, data + EOT))
    return rv_batch.elf(segs)


def run(img, stdin=b'', limit=0):
    """-> (output text, the first 2 MB of memory: code, then HAL memory)."""
    fd, path = tempfile.mkstemp(suffix='.elf'); os.close(fd)
    dump = path + '.mem'
    try:
        open(path, 'wb').write(img)
        os.environ['RVEMU_DUMP'] = dump
        out, status = rvc.run_elf(path, stdin=stdin, limit=limit)
        whole = open(dump, 'rb').read()
    finally:
        os.environ.pop('RVEMU_DUMP', None)
        for p in (path, dump):
            if os.path.exists(p): os.unlink(p)
    return out, whole, status


def translate(text, stdin=b'', limit=0):
    out, whole, status = run(image(None if text is None else text.encode('latin-1')), stdin, limit)
    code, mem = whole[:0x100000], whole[0x100000:]
    rd = lambda a: int.from_bytes(mem[a:a + 4], 'little')
    log = mem[LOG_LO:rd(SYSVARS + 8)]
    # The exit status says whether it failed: 0 is a clean end. The translator
    # also prints Ecode; the seed's own stops (99, 38) print nothing. Output
    # that only begins with a hex E is not an error (review 2026-12-23).
    if status != 0:
        err = int(out.split()[0][1:], 16) if out.startswith('E') else status
        return Native(err, None, log, mem[:LOG_LO], out, code, mem)
    items = [int(t, 16) for t in out.split()]
    return Native(0, items[::-1], log, mem[:LOG_LO], out, code, mem)


def model(text):
    h = HAL(text)
    try:
        h.translate_all()
    except (TranslateError, SpecViolation) as e:
        return Native(code_of(str(e)), None, None, None, str(e), None, None)
    log = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])
    return Native(0, stack(h), log, bytes(h.mem[:LOG_LO]), '', None, bytes(h.mem))


def _diff(h, n):
    """Model h against native n: None, or where they differ. Cells holding code
    addresses may differ, if each model address always maps to one native one in code space."""
    mlog = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])
    if mlog != n.log:
        k = min(len(mlog), len(n.log))
        i = next((i for i in range(k) if mlog[i] != n.log[i]), k)
        return 'logs differ at byte %#x (model %d bytes, native %d)' % (i, len(mlog), len(n.log))
    seen, back = {}, {}
    code_addr = lambda nv: TR_CODE <= nv < CODE_END
    # A module descriptor's code marks, +8 and +32, are "code here" at the
    # module's start and end: code addresses, but not where a definition
    # starts, since natively Td starts one after its header. They need only
    # lie in the code area. Descriptors are linked from $7008c through +44.
    marks, d = set(), h.ld32(0x7008C) if 0x7008C < LOG_LO else 0
    while d and len(marks) < 4096:
        marks |= {d + 8, d + 32}; d = h.ld32(d + 44)
    for a in range(0, LOG_LO, 4):
        if a == SYSVARS + 4: continue
        mv, nv = h.ld32(a), int.from_bytes(n.data[a:a + 4], 'little')
        if mv == nv: continue
        if a in marks and code_addr(nv): continue
        if mv in h.addr2def and code_addr(nv) and seen.setdefault(mv, nv) == nv and back.setdefault(nv, mv) == mv:
            continue
        return 'data differs at %#x: model %#x, native %#x' % (a, mv, nv)
    ms = stack(h)
    if len(ms) != len(n.stack) or any(a != b and not (a in h.addr2def and code_addr(b)) for a, b in zip(ms, n.stack)):
        return 'stacks differ: model %s, native %s' % (ms, n.stack)
    return None


def compare(text):
    m, n = model(text), translate(text)
    if m.err or n.err:
        if m.err != n.err: return 'error %d in the model (%s), %d natively (%s)' % (m.err, m.out, n.err, n.out.strip())
        return None
    h = HAL(text); h.translate_all()
    return _diff(h, n)


def compare_system(text, h=None, stdin=None):
    """A whole system, from memory or (stdin given) over the UART. `h`: the model built
    from the same text, if already at hand. -> (None or a description, native, model, seconds)."""
    import time
    if h is None: h = HAL(text); h.translate_all()
    t = time.time()
    n = translate(None, stdin) if stdin is not None else translate(text)
    dt = time.time() - t
    if n.err: return 'native error %s' % n.out.strip(), n, h, dt
    return _diff(h, n), n, h, dt


def fixed_point():
    """The seed builds the translator at TR_CODE; that translator translates its own
    source to the next free address. -> (seed-built words, self-built words, the offset
    between them, the indexes where they differ other than by that offset in a literal
    or in a call to the port's routines, whose target doesn't move)."""
    n = translate(open(TR).read())
    assert n.err == 0, n.out
    rd = lambda a: int.from_bytes(n.mem[a:a + 4], 'little')
    base, end = rd(0xC0078), rd(0xC0008)
    a = n.code[TR_CODE - 0x80000000:base - 0x80000000]
    b = n.code[base - 0x80000000:end - 0x80000000]
    wa = [int.from_bytes(a[i:i + 4], 'little') for i in range(0, len(a), 4)]
    wb = [int.from_bytes(b[i:i + 4], 'little') for i in range(0, len(b), 4)]
    delta = base - TR_CODE
    bad = []
    i = 0
    while i < min(len(wa), len(wb)):
        if wa[i] == wb[i]: i += 1; continue
        # a lui/addi pair loading a code address: the same address, moved by delta
        if i + 1 < len(wa) and (wa[i] & 0x7F) == 0x37 and (wa[i + 1] & 0x7F) == 0x13:
            va = ((wa[i] & 0xFFFFF000) + ((wa[i + 1] >> 20) - ((wa[i + 1] >> 31) << 12))) & 0xFFFFFFFF
            vb = ((wb[i] & 0xFFFFF000) + ((wb[i + 1] >> 20) - ((wb[i + 1] >> 31) << 12))) & 0xFFFFFFFF
            if TR_CODE <= va < base and (vb - va) & 0xFFFFFFFF == delta: i += 2; continue
        # a literal's value after its call to r_lit: a code address, moved by delta
        if i > 0 and (wa[i - 1] & 0x7F) == 0x6F and _jal(wa[i - 1], TR_CODE + 4 * i - 4) == R_LIT_AT \
                and TR_CODE <= wa[i] < base and (wb[i] - wa[i]) & 0xFFFFFFFF == delta:
            i += 1; continue
        # a jal to a routine outside the moved code (the port's): the same target
        if (wa[i] & 0x7F) == 0x6F and (wb[i] & 0x7F) == 0x6F and _jal(wa[i], TR_CODE + 4 * i) == _jal(wb[i], base + 4 * i) \
                and not TR_CODE <= _jal(wa[i], TR_CODE + 4 * i) < base:
            i += 1; continue
        bad.append(i); i += 1
    return wa, wb, delta, bad


def _jal(w, pc):
    """The target of the jal w at pc."""
    off = ((w >> 31) << 20) | (((w >> 12) & 0xFF) << 12) | (((w >> 20) & 1) << 11) | (((w >> 21) & 0x3FF) << 1)
    if off >> 20: off -= 1 << 21
    return (pc + off) & 0xFFFFFFFF


if __name__ == '__main__':
    # python3 tr_native.py out.elf [input-file]
    #   an image of the seed and tr.hal; with an input file, its text is placed in memory,
    #   otherwise the translator reads the UART until an EOT (Ctrl-D, byte 4). Run it with
    #   qemu-system-riscv32 -machine virt -bios none -nographic -kernel out.elf < input
    import sys
    data = open(sys.argv[2], 'rb').read() if len(sys.argv) > 2 else None
    open(sys.argv[1], 'wb').write(image(data))
    print('%s: the seed, tr.hal%s' % (sys.argv[1], ', and %s' % sys.argv[2] if data else '; input from the UART'))
