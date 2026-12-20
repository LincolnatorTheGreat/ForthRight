"""The native translator (tr-rv32.hal + tr.hal) run on bare metal, against
the model's translator.

    build()                  -> the translator image's code, and its size
    translate(text, limit)   -> Native: what the native translator made of text
    model(text)              -> Native: what hal_model made of it
    compare(text)            -> None if they agree, else a description

Both results hold: the error code (0 if none), the data stack after
translation, the emission log, and data memory below the log. On an error,
only the code is compared. The model's errors are mapped to the native codes
by their messages (CODES). Data memory is compared outside SYSVARS+4 (the
code here, a machine address natively) and outside cells listed by the
caller as holding code addresses.

The image: the cross-emitter's code for the translator at $80000000, a
driver that calls `tm` with the input's length, HAL memory (empty) at
$80100000, and the input at $80200000. Run in rvemu.c (QEMU works too).
"""
import os, re, subprocess, tempfile
from collections import namedtuple
import rv_emit, rv_batch, rvc
from rv32 import assemble
from hal_model import HAL, TranslateError, SpecViolation, LOG_LO, SYSVARS, MEMSIZE, PS0, stack

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = [os.path.join(HERE, f) for f in ('tr-rv32.hal', 'tr.hal')]
INPUT_AT = 0x80200000
MAIN_CODE = 0x80040000

Native = namedtuple('Native', 'err stack log data out code mem')

# the model's messages -> the native error codes (tr.hal's header)
CODES = [
    (r'input ended inside a definition', 1), (r'input ended inside a B', 2),
    (r'a declaration .* inside a definition', 3), (r'only valid inside a definition', 4),
    (r"'[:BE]' not allowed inside a definition", 5), (r'not allowed inside \[ \]', 6),
    (r'undefined HAL operation', 7), (r'with nothing stashed', 10), (r'undefined HAL word', 11),
    (r'needs a second character', 13), (r'needs exactly .* digits', 14), (r'does not fit 32 bits', 15),
    (r'a definition is already open', 16), (r'cannot bind', 17), (r'must end with \]\)', 18),
    (r'\{ \} unbalanced at a compiled jump', 34), (r'\{ \} unbalanced', 19),
    (r'needs an existing word', 20), (r'\[ outside definition or nested', 21),
    (r'\] without \[', 22), (r'E without B', 23), (r'emission log full', 24),
    (r'W inside a source definition', 30), (r'W must come right after D', 31),
    (r'with no definition open', 32), (r'Z kind must be', 33), (r'cannot compile', 35),
]


def code_of(msg):
    for pat, n in CODES:
        if re.search(pat, msg): return n
    return -1


_img = None


def build():
    """The translator, translated by the model; -> (model, code text after the driver)."""
    global _img
    if _img is None:
        from build_cache import layered
        h = layered(''.join(open(f).read() for f in SRC))
        _img = (h, rv_emit.code_text(h) + '\n' + rv_emit.RUNTIME)
    return _img


def image(data):
    """An ELF whose driver calls `tm` on `data` (bytes) at INPUT_AT."""
    h, body = build()
    code, _ = assemble(rv_emit.driver_text(h.table['tm'], [MAIN_CODE, len(data)]) + '\n' + body, rv_emit.CODE_AT)
    assert rv_emit.CODE_AT + len(code) <= MAIN_CODE, 'the translator has grown into main code'
    return rv_batch.elf([(rv_emit.CODE_AT, code), (rv_emit.MEM_AT, bytes(MEMSIZE)), (INPUT_AT, data or b'\0')])


def translate(text, limit=0):
    data = text.encode('latin-1')
    fd, path = tempfile.mkstemp(suffix='.elf'); os.close(fd)
    dump = path + '.mem'
    try:
        open(path, 'wb').write(image(data))
        os.environ['RVEMU_DUMP'] = dump
        out, status = rvc.run_elf(path, limit=limit)
        whole = open(dump, 'rb').read()
        code, mem = whole[:0x100000], whole[0x100000:]
    finally:
        os.environ.pop('RVEMU_DUMP', None)
        for p in (path, dump):
            if os.path.exists(p): os.unlink(p)
    rd = lambda a: int.from_bytes(mem[a:a + 4], 'little')
    log = mem[LOG_LO:rd(SYSVARS + 8)]
    if out.startswith('E'):
        return Native(int(out.split()[0][1:], 16), None, log, mem[:LOG_LO], out, code, mem)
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


def compare(text, code_cells=()):
    m, n = model(text), translate(text)
    if m.err or n.err:
        if m.err != n.err: return 'error %d in the model (%s), %d natively (%s)' % (m.err, m.out, n.err, n.out.strip())
        return None
    if m.log != n.log:
        i = next(i for i in range(min(len(m.log), len(n.log)) + 1)
                 if i >= min(len(m.log), len(n.log)) or m.log[i] != n.log[i])
        return 'logs differ at byte %#x (model %d bytes, native %d)' % (i, len(m.log), len(n.log))
    skip = {SYSVARS + 4} | set(code_cells)
    for a in range(0, LOG_LO, 4):
        if a in skip: continue
        if m.data[a:a + 4] != n.data[a:a + 4]:
            return 'data differs at %#x: model %s, native %s' % (a, m.data[a:a + 4].hex(), n.data[a:a + 4].hex())
    if m.stack != n.stack: return 'stacks differ: model %s, native %s' % (m.stack, n.stack)
    return None


def compare_system(text, h=None):
    """Like compare, for a whole system such as HALforth and ForthRight: data cells
    that hold code addresses may differ, provided each model address always maps to
    the same native one and the native one lies in main code. -> (None or a
    description, native result, model)."""
    import time
    if h is None: h = HAL(text); h.translate_all()
    t = time.time(); n = translate(text); dt = time.time() - t
    if n.err: return 'native error %s' % n.out.strip(), n, h, dt
    mlog = bytes(h.mem[LOG_LO:h.ld32(SYSVARS + 8)])
    if mlog != n.log:
        i = next(i for i in range(min(len(mlog), len(n.log))) if mlog[i] != n.log[i]) if mlog[:len(n.log)] != n.log[:len(mlog)] else min(len(mlog), len(n.log))
        return 'logs differ at byte %#x (model %d bytes, native %d)' % (i, len(mlog), len(n.log)), n, h, dt
    seen, back = {}, {}
    for a in range(0, LOG_LO, 4):
        if a == SYSVARS + 4: continue
        mv, nv = h.ld32(a), int.from_bytes(n.data[a:a + 4], 'little')
        if mv == nv: continue
        if mv in h.addr2def and MAIN_CODE <= nv < 0x800f0000 and seen.setdefault(mv, nv) == nv \
                and back.setdefault(nv, mv) == mv:
            continue
        return 'data differs at %#x: model %#x, native %#x' % (a, mv, nv), n, h, dt
    if stack(h) != n.stack: return 'stacks differ: model %s, native %s' % (stack(h), n.stack), n, h, dt
    return None, n, h, dt


GEN2_DRIVER = 0x800E0000
GEN2_CODE = 0x80080000


def self_built():
    """The translator translating its own source natively -> (its code at MAIN_CODE,
    the cross-emitter's code for the same source at MAIN_CODE, entry of tm there)."""
    h, _ = build()
    n = translate(''.join(open(f).read() for f in SRC))
    assert n.err == 0, n.out
    ref, labels = assemble(rv_emit.code_text(h), MAIN_CODE)
    return n.code[MAIN_CODE - rv_emit.CODE_AT:MAIN_CODE - rv_emit.CODE_AT + len(ref)], ref, labels['w_%x' % h.table['tm']]


def translate_gen2(text, gen2=None):
    """`text` translated by the self-built translator, running where it was built
    (MAIN_CODE), with nothing else in code space, its own main code at GEN2_CODE.
    -> (Native, code it emitted)."""
    code, ref, tm = gen2 or self_built()
    data = text.encode('latin-1')
    drv, _ = assemble(rv_emit.driver_text(tm, [GEN2_CODE, len(data)]) + '\n' + rv_emit.RUNTIME, GEN2_DRIVER,
                      symbols={'w_%x' % tm: tm})
    jump = assemble('jal x0, %d' % (GEN2_DRIVER - rv_emit.CODE_AT), rv_emit.CODE_AT)[0]   # QEMU starts at RAM's base
    img = rv_batch.elf([(GEN2_DRIVER, drv), (rv_emit.CODE_AT, jump), (MAIN_CODE, code), (rv_emit.MEM_AT, bytes(MEMSIZE)),
                        (INPUT_AT, data or b'\0')])
    fd, path = tempfile.mkstemp(suffix='.elf'); os.close(fd)
    dump = path + '.mem'
    try:
        open(path, 'wb').write(img)
        os.environ['RVEMU_DUMP'] = dump
        out, status = rvc.run_elf(path)
        whole = open(dump, 'rb').read()
    finally:
        os.environ.pop('RVEMU_DUMP', None)
        for p in (path, dump):
            if os.path.exists(p): os.unlink(p)
    mem = whole[0x100000:]
    rd = lambda a: int.from_bytes(mem[a:a + 4], 'little')
    log = mem[LOG_LO:rd(SYSVARS + 8)]
    emitted = whole[GEN2_CODE - rv_emit.CODE_AT:rd(0xC0008) - rv_emit.CODE_AT]
    err = int(out.split()[0][1:], 16) if out.startswith('E') else 0
    return Native(err, None, log, mem[:LOG_LO], out, whole[:0x100000], mem), emitted
