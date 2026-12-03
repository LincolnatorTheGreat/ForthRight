"""HAL underlayer -- executable reference model (draft 0).

This is the *abstract-machine spec* in runnable form. It does not generate
machine code; it translates HAL characters into abstract ops and runs them,
checking every precondition the spec states. Each CPU's real translator must
behave exactly like this model (that is what its proof establishes).

State: W A PSP RSP, byte memory (little-endian 32-bit cells), input stream,
output stream, and translator state (code space, table, label stack).
Code space is separate from data memory: only emitters write code.
"""

M32 = 0xFFFFFFFF


class SpecViolation(Exception):
    """A precondition of the HAL spec was broken (undefined behaviour)."""


class TranslateError(Exception):
    """The HAL source text itself is malformed."""


# ---- memory map (abstract; each port picks real addresses) -------------
SYSVARS = 0x0100          # +0 DHERE (data here), +4 CHERE (read-only copy)
DATA_LO, DATA_HI = 0x1000, 0x80000
PS_LO, PS0 = 0xE0000, 0xF0000      # parameter stack grows down from PS0
RS_LO, RS0 = 0xF0000, 0x100000     # return stack grows down from RS0
MEMSIZE = 0x100000
CODEBASE, SCRBASE = 0x10000000, 0x20000000   # code-space address tags

HEX = '0123456789abcdef'
WS = ' \t\r\n'


def sx32(v):
    v &= M32
    return v - (1 << 32) if v >> 31 else v


class HAL:
    def __init__(self, text):
        self.inp = text
        self.ip = 0                  # input position (shared by translator and I)
        self.out = []
        self.mem = bytearray(MEMSIZE)
        self.W = self.A = 0
        self.PSP, self.RSP = PS0, RS0
        self.code = []               # main code space
        self.scr = []                # scratch code space (immediate execution)
        self.target = 'main'
        self.defining = False
        self.labels = []             # (kind, addr) kind in {'fwd','back'}
        self.table = {}              # user chars -> code address (CALL kind only)
        self.entries = set()         # every valid call/execute target
        self.st32(SYSVARS, DATA_LO)

    # ---- data memory ---------------------------------------------------
    def chk(self, a, n, write=False):
        lo = DATA_LO if write else SYSVARS
        if not (lo <= a and a + n <= DATA_HI):
            raise SpecViolation('memory access out of data space: %#x' % a)

    def ld32(self, a):
        if a % 4: raise SpecViolation('misaligned cell access %#x' % a)
        return int.from_bytes(self.mem[a:a + 4], 'little')

    def st32(self, a, v):
        if a % 4: raise SpecViolation('misaligned cell access %#x' % a)
        self.mem[a:a + 4] = (v & M32).to_bytes(4, 'little')

    # ---- stacks: W is top, PSP points at second item -----------------
    def depth(self): return (PS0 - self.PSP) // 4
    def rdepth(self): return (RS0 - self.RSP) // 4

    def need(self, k):
        if self.depth() < k: raise SpecViolation('stack underflow')

    def push(self, v):
        if self.PSP - 4 < PS_LO: raise SpecViolation('stack overflow')
        self.PSP -= 4; self.st32(self.PSP, self.W); self.W = v & M32

    def pop(self):
        self.need(1)
        v = self.W; self.W = self.ld32(self.PSP); self.PSP += 4
        return v

    def rpush(self, v):
        if self.RSP - 4 < RS_LO: raise SpecViolation('return stack overflow')
        self.RSP -= 4; self.st32(self.RSP, v)

    def rpop(self):
        if self.rdepth() < 1: raise SpecViolation('return stack underflow')
        v = self.ld32(self.RSP); self.RSP += 4
        return v

    # ---- code space ------------------------------------------------------
    def area(self, which): return self.code if which == 'main' else self.scr
    def here(self, which=None):
        which = which or self.target
        return (CODEBASE if which == 'main' else SCRBASE) + len(self.area(which))

    def emit(self, op, which=None):
        self.area(which or self.target).append(op)

    def fetch_op(self, pc):
        base, a = (CODEBASE, self.code) if pc < SCRBASE else (SCRBASE, self.scr)
        return a[pc - base]

    def patch(self, addr, target):
        base, a = (CODEBASE, self.code) if addr < SCRBASE else (SCRBASE, self.scr)
        op = a[addr - base]
        a[addr - base] = (op[0], target)

    # ---- the translator: one character at a time ----------------------
    def getc(self):
        if self.ip >= len(self.inp): return None
        c = self.inp[self.ip]; self.ip += 1
        return c

    def translate_all(self):
        while True:
            c = self.getc()
            if c is None: break
            self.translate(c)
        if self.defining: raise TranslateError('input ended inside a definition')

    def translate(self, c, which=None):
        """Translate one HAL character. At top level, the char is emitted to
        scratch and run immediately; inside a definition, emitted to code."""
        if c in WS: return
        if c == '(':                               # comment
            while self.getc() not in (')', None): pass
            return
        if not self.defining and self.target == 'main' and which is None:
            if c == ':': return self.t_colon()
            if c in ';?ETBUJH': raise TranslateError("'%s' only valid inside a definition" % c)
            self.target = 'scratch'; start = self.here()
            self.translate_one(c)
            self.emit(('ret',)); self.target = 'main'
            self.run(start); self.scr.clear()
            return
        self.translate_one(c, which)

    def translate_one(self, c, which=None):
        if c in SIMPLE: return self.emit((SIMPLE[c],), which)
        h = TRANSLATION.get(c)
        if h: return h(self)
        if c in self.table: return self.emit(('call', self.table[c]), which)
        raise TranslateError('undefined HAL character %r' % c)

    # translation-time characters
    def t_literal(self):
        n = 0; digits = 0
        while self.ip < len(self.inp) and self.inp[self.ip] in HEX:
            n = (n << 4 | HEX.index(self.inp[self.ip])) & M32
            self.ip += 1; digits += 1
        if not digits: raise TranslateError("'#' with no hex digits")
        self.emit(('lit', n))

    def t_colon(self):
        if self.defining: raise TranslateError('nested definition')
        c = self.getc()
        if c is None or c in WS or c in SIMPLE or c in TRANSLATION:
            raise TranslateError('cannot bind %r' % c)
        a = self.here('main'); self.table[c] = a; self.entries.add(a); self.defining = True

    def t_semi(self):
        if self.target != 'main': raise TranslateError("';' inside [ ]")
        if self.labels: raise TranslateError('unbalanced control flow at ;')
        self.emit(('ret',)); self.defining = False

    def t_tick(self):
        c = self.getc()
        if c not in self.table: raise TranslateError("tick of non-word %r" % c)
        self.emit(('lit', self.table[c]))

    def t_if(self):    self.labels.append(('fwd', self.here())); self.emit(('bz', None))
    def t_then(self):
        k, a = self.labels.pop() if self.labels else (None, None)
        if k != 'fwd': raise TranslateError('THEN without IF')
        self.patch(a, self.here())
    def t_else(self):
        k, a = self.labels.pop() if self.labels else (None, None)
        if k != 'fwd': raise TranslateError('ELSE without IF')
        self.labels.append(('fwd', self.here())); self.emit(('br', None))
        self.patch(a, self.here())
    def t_begin(self): self.labels.append(('back', self.here()))
    def t_until(self):
        k, a = self.labels.pop() if self.labels else (None, None)
        if k != 'back': raise TranslateError('UNTIL without BEGIN')
        self.emit(('bz', a))
    def t_again(self):
        k, a = self.labels.pop() if self.labels else (None, None)
        if k != 'back': raise TranslateError('AGAIN without BEGIN')
        self.emit(('br', a))
    def t_while(self):
        if not self.labels or self.labels[-1][0] != 'back':
            raise TranslateError('WHILE without BEGIN')
        self.t_if(); self.labels[-1], self.labels[-2] = self.labels[-2], self.labels[-1]

    def t_lbrack(self):
        if not self.defining or self.target != 'main': raise TranslateError('[ outside definition')
        self.target = 'scratch'; self._scr_start = self.here()
    def t_rbrack(self):
        if self.target != 'scratch': raise TranslateError('] without [')
        self.emit(('ret',)); self.target = 'main'
        self.run(self._scr_start); self.scr.clear()

    # ---- execution of abstract ops --------------------------------------
    def run(self, entry):
        self.rpush(0)                    # sentinel return address
        pc = entry
        while True:
            op = self.fetch_op(pc); pc += 1
            name = op[0]
            if name == 'ret':
                pc = self.rpop()
                if pc == 0: return
            elif name == 'lit': self.push(op[1])
            elif name == 'call': self.rpush(pc); pc = op[1]
            elif name == 'br': pc = op[1]
            elif name == 'bz':
                if self.pop() == 0: pc = op[1]
            elif name == 'exec':
                a = self.pop()
                if a not in self.entries: raise SpecViolation('X on non-entry %#x' % a)
                self.rpush(pc); pc = a
            else:
                getattr(self, 'x_' + name)()

    # stack
    def x_dup(self): self.need(1); self.push(self.W)
    def x_drop(self): self.pop()
    def x_swap(self):
        self.need(2); s = self.ld32(self.PSP); self.st32(self.PSP, self.W); self.W = s
    def x_over(self): self.need(2); self.push(self.ld32(self.PSP))
    def x_nip(self): self.need(2); self.PSP += 4
    def x_tor(self): self.rpush(self.pop())
    def x_fromr(self): self.push(self.rpop())
    def x_rfetch(self):
        if self.rdepth() < 1: raise SpecViolation('return stack underflow')
        self.push(self.ld32(self.RSP))

    def bin(self, f):
        b = self.pop(); a = self.pop(); self.push(f(a, b))
    def x_add(self): self.bin(lambda a, b: a + b)
    def x_sub(self): self.bin(lambda a, b: a - b)
    def x_mul(self): self.bin(lambda a, b: a * b)
    def x_and(self): self.bin(lambda a, b: a & b)
    def x_or(self):  self.bin(lambda a, b: a | b)
    def x_xor(self): self.bin(lambda a, b: a ^ b)
    def x_eq(self):  self.bin(lambda a, b: int(a == b))
    def x_ult(self): self.bin(lambda a, b: int(a < b))

    def shift(self, f):
        u = self.pop(); a = self.pop()
        if u > 31: raise SpecViolation('shift amount > 31')
        self.push(f(a, u))
    def x_lsh(self): self.shift(lambda a, u: a << u)
    def x_rsh(self): self.shift(lambda a, u: a >> u)
    def x_ash(self): self.shift(lambda a, u: sx32(a) >> u)
    def x_inv(self): self.need(1); self.W = ~self.W & M32

    def x_umstar(self):
        b = self.pop(); a = self.pop(); p = a * b
        self.push(p & M32); self.push(p >> 32)
    def x_umplus(self):
        b = self.pop(); a = self.pop(); s = a + b
        self.push(s & M32); self.push(s >> 32)
    def x_umod(self):
        b = self.pop(); a = self.pop()
        if b == 0: raise SpecViolation('division by zero')
        self.push(a % b); self.push(a // b)

    # memory
    def x_fetch(self):
        a = self.pop(); self.chk(a, 4); self.push(self.ld32(a))
    def x_store(self):
        a = self.pop(); n = self.pop(); self.chk(a, 4, True); self.st32(a, n)
    def x_cfetch(self):
        a = self.pop(); self.chk(a, 1); self.push(self.mem[a])
    def x_cstore(self):
        a = self.pop(); n = self.pop(); self.chk(a, 1, True); self.mem[a] = n & 0xFF
    def x_toa(self): self.A = self.pop()
    def x_froma(self): self.push(self.A)
    def x_fetcha(self):
        self.chk(self.A, 4); v = self.ld32(self.A); self.A = (self.A + 4) & M32; self.push(v)
    def x_storea(self):
        n = self.pop(); self.chk(self.A, 4, True); self.st32(self.A, n)
        self.A = (self.A + 4) & M32

    # I/O
    def x_key(self):
        c = self.getc(); self.push(M32 if c is None else ord(c))
    def x_emitc(self): self.out.append(chr(self.pop() & 0xFF))

    # data space and translator access (runtime)
    def x_comma(self):
        n = self.pop(); dh = self.ld32(SYSVARS); self.chk(dh, 4, True)
        self.st32(dh, n); self.st32(SYSVARS, dh + 4)
    def x_sysvars(self):
        self.st32(SYSVARS + 4, self.here('main') & M32); self.push(SYSVARS)
    def x_defn(self):                    # D ( -- addr ) start an unnamed definition
        a = self.here('main'); self.entries.add(a); self.push(a)
    def x_complit(self):                 # C ( n -- ) compile literal
        self.emit(('lit', self.pop()), 'main')
    def x_compcall(self):                # Z ( addr -- ) compile call
        a = self.pop()
        if a not in self.entries:
            raise SpecViolation('Z on non-entry %#x' % a)
        self.emit(('call', a), 'main')
    def x_compchar(self):                # ` ( c -- ) compile one HAL character
        c = chr(self.pop() & 0x7F)
        if c in ':\'#([]': raise SpecViolation('` cannot compile %r' % c)
        saved = self.target; self.target = 'main'
        try:
            self.translate_one(c)
        finally:
            self.target = saved


# Characters that translate to exactly one abstract op.
SIMPLE = {
    '"': 'dup', '_': 'drop', '%': 'swap', 'V': 'over', 'N': 'nip',
    '{': 'tor', '}': 'fromr', 'R': 'rfetch',
    '+': 'add', '-': 'sub', '*': 'mul', 'M': 'umstar', 'K': 'umplus', '/': 'umod',
    '&': 'and', '|': 'or', '^': 'xor', '~': 'inv',
    'L': 'lsh', '\\': 'rsh', 'S': 'ash', '=': 'eq', '<': 'ult',
    '@': 'fetch', '!': 'store', 'G': 'cfetch', 'P': 'cstore',
    'A': 'toa', 'Y': 'froma', 'F': 'fetcha', 'Q': 'storea',
    'I': 'key', 'O': 'emitc', 'X': 'exec',
    ',': 'comma', '$': 'sysvars', 'D': 'defn', 'C': 'complit', 'Z': 'compcall',
    '`': 'compchar',
}
TRANSLATION = {
    '#': HAL.t_literal, ';': HAL.t_semi, "'": HAL.t_tick,
    '?': HAL.t_if, 'E': HAL.t_else, 'T': HAL.t_then,
    'B': HAL.t_begin, 'U': HAL.t_until, 'J': HAL.t_again, 'H': HAL.t_while,
    '[': HAL.t_lbrack, ']': HAL.t_rbrack,
}

def run(text):
    h = HAL(text); h.translate_all(); return h

def stack(h):
    d = h.depth()
    if d == 0: return []
    return [h.ld32(h.PSP + 4 * i) for i in range(d - 2, -1, -1)] + [h.W]
