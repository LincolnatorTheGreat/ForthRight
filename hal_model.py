"""HAL underlayer -- executable reference model (draft 1).

The abstract-machine spec in runnable form. It translates HAL characters
into abstract ops and runs them, checking every precondition the spec
states. Each CPU's real translator must behave exactly like this model;
that is what its proof establishes.

Draft 1 control flow: there are NO forward branches and NO patching.
Code space is write-once. Every jump goes to the start of a word that
already exists:
    c    call word c
    ;    return
    Jc   tail-jump to word c   (c may be the word being defined: a loop)
    Uc   ( f -- ) tail-jump to c if f = 0, else fall through
    ?    ( a b f -- x ) branchless select: x = a if f = 1, b if f = 0
Scopes  B ... E  free every name defined inside except the last one.
"""

M32 = 0xFFFFFFFF


class SpecViolation(Exception):
    """A precondition of the HAL spec was broken (undefined behaviour)."""


class TranslateError(Exception):
    """The HAL source text itself is malformed."""


# ---- memory map (abstract; each port picks real addresses) -------------
SYSVARS = 0x0100          # +0 DHERE, +4 CHERE, +8 LOGHERE, +c definition count (read-only copies);
                          # +10 +14 where names are looked up and bound, writable (2026-12-23)
DATA_LO, DATA_HI = 0x1000, 0x80000
PS_LO, PS0 = 0xE0000, 0xF0000      # parameter stack grows down from PS0
RS_LO, RS0 = 0xF0000, 0x100000     # return stack grows down from RS0
LOG_LO, LOG_HI = 0x80000, 0xC0000  # emission log: readable, written only by the translator
MEMSIZE = 0x100000
CODEBASE, SCRBASE = 0x10000000, 0x20000000   # code-space address tags

HEX = '0123456789abcdef'
# Raw HAL literals (2026-12-19): $ and exactly 8 digits, where J..O are 10..15,
# so each digit's value is the low nybble of its character code. Since
# 2026-12-22, # and exactly 2 such digits is a one-byte literal, 0..255.
HEX_DIGITS = '0123456789JKLMNO'


def hexlit(v):
    """The raw HAL spelling of a 32-bit value: '$' and 8 digits."""
    v &= M32
    return '$' + ''.join(HEX_DIGITS[(v >> s) & 15] for s in range(28, -1, -4))


def hx(*args):
    """For '%s' formats of raw HAL: every int becomes its hexlit spelling.
    One argument gives one string; several give a tuple."""
    if len(args) == 1 and isinstance(args[0], tuple): args = args[0]
    out = tuple(hexlit(a) if isinstance(a, int) else a for a in args)
    return out[0] if len(out) == 1 else out


def shortlit(v):
    """The one-byte literal: '#' and 2 digits, for 0..255."""
    assert 0 <= v < 256, v
    return '#' + HEX_DIGITS[v >> 4] + HEX_DIGITS[v & 15]


def lit(v):
    """A value's canonical raw HAL spelling: the short form when it fits."""
    v &= M32
    return shortlit(v) if v < 256 else hexlit(v)
WS = ' \t\r\n'
TOPLEVEL_FORBIDDEN = ';JU'           # meaningless when each char runs alone
TOPLEVEL_FORBIDDEN_OPS = ('tor', 'fromr', 'rfetch')   # ... and so are these ops
NAME_PREFIXES = 'abcdefghijklmnopqrstuvwxyz'          # a user name: this, then any char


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
        # The current data stack's bounds: the main stack, or an arena switched
        # in by Sx. arena_limits maps a descriptor cell to its arena's (lo, top);
        # it is filled by a test harness from the declarations (arena.py). An
        # arena with no known limits is bounded only by data space.
        self.slo, self.stop = PS_LO, PS0
        self.switched = []           # descriptors of the arenas switched in, innermost last
        self.arena_limits = {}
        self.peak = self.rpeak = 0   # deepest each stack has been (for Law 2 tests)
        self.steps, self.step_limit = 0, None   # for Law 3 tests
        self.code = []               # main code space (append-only)
        self.scr = []                # scratch code space (immediate execution)
        self.target = 'main'
        self.defining = False        # source text is inside :c ... ;
        self.rtdef = False           # a D ... ; definition is being built at run time
        self.rbal = 0                # { } balance in the source definition
        self.rtbal = 0               # { } balance in the run-time definition
        self.bracket = False         # inside [ ... ]
        self.table = {}              # user chars -> entry address
        self.entries = set()         # every valid call / jump target
        self.defs = []               # [{'entry', 'name', 'comment'}] for the checker
        self.decls = []              # program-wide declarations, in order
        self.decl_at = None          # input position of the declaration after :c
        self.addr2def = {}           # entry address -> definition number
        self.loghere = LOG_LO
        self.st32(SYSVARS, DATA_LO)
        self.st32(SYSVARS + 8, LOG_LO)

    # ---- data memory ---------------------------------------------------
    def chk(self, a, n, write=False):
        lo = DATA_LO if write else SYSVARS
        if lo <= a and a + n <= DATA_HI: return
        if write and SYSVARS + 16 <= a and a + n <= SYSVARS + 24: return   # the lookup and bind cells
        if not write and LOG_LO <= a and a + n <= LOG_HI: return     # the log is readable
        raise SpecViolation('memory access out of data space: %#x' % a)

    def ld32(self, a):
        if a % 4: raise SpecViolation('misaligned cell access %#x' % a)
        return int.from_bytes(self.mem[a:a + 4], 'little')

    def st32(self, a, v):
        if a % 4: raise SpecViolation('misaligned cell access %#x' % a)
        self.mem[a:a + 4] = (v & M32).to_bytes(4, 'little')

    # ---- stacks: W is top, PSP points at second item -----------------
    def depth(self): return (self.stop - self.PSP) // 4       # of the current stack
    def rdepth(self): return (RS0 - self.RSP) // 4

    def need(self, k):
        if self.depth() < k:
            raise SpecViolation('arena underflow' if self.switched else 'stack underflow')

    def push(self, v):
        if self.PSP - 4 < self.slo:
            raise SpecViolation('arena overflow' if self.switched else 'stack overflow')
        self.PSP -= 4; self.st32(self.PSP, self.W); self.W = v & M32
        if not self.switched: self.peak = max(self.peak, self.depth())

    def pop(self):
        self.need(1)
        v = self.W; self.W = self.ld32(self.PSP); self.PSP += 4
        return v

    def rpush(self, v):
        if self.RSP - 4 < RS_LO: raise SpecViolation('return stack overflow')
        self.RSP -= 4; self.st32(self.RSP, v)
        self.rpeak = max(self.rpeak, self.rdepth())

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
        which = which or self.target
        self.area(which).append(op)
        if which == 'main': self.log_op(op)

    # ---- emission log: append-only, one record per definition -----------
    def log_cell(self, v):
        if self.loghere + 4 > LOG_HI: raise SpecViolation('emission log full')
        self.st32(self.loghere, v); self.loghere += 4
        self.st32(SYSVARS + 8, self.loghere)

    def log_op(self, op):
        k = op[0]
        if k == 'lit': self.log_cell(LOG_LIT); self.log_cell(op[1])
        elif k == 'addr': self.log_cell(LOG_ADDR | self.addr2def[op[1]])
        elif k in LOG_REF: self.log_cell(LOG_REF[k] | self.addr2def[op[1]])
        elif k == 'ret': self.log_cell(LOG_END)
        else: self.log_cell(LOG_OP | OPCODE[k])

    def log_note(self, text):
        b = text.encode()
        self.log_cell(LOG_NOTE | len(b))
        for i in range(0, len(b), 4):
            self.log_cell(int.from_bytes(b[i:i + 4].ljust(4, b'\0'), 'little'))

    def fetch_op(self, pc):
        base, a = (CODEBASE, self.code) if pc < SCRBASE else (SCRBASE, self.scr)
        return a[pc - base]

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
        if self.defining or self.rtdef: raise TranslateError('input ended inside a definition')

    def translate(self, c):
        """Translate one HAL character. At top level, the char is emitted to
        scratch and run immediately; inside a definition, emitted to code."""
        if c in WS: return
        if c == '(':              # ( comment )  or  ([ declaration ])
            start = self.ip - 1
            is_decl = self.ip < len(self.inp) and self.inp[self.ip] == '['
            text = []
            while True:
                d = self.getc()
                if d in (')', None): break
                text.append(d)
            if not is_decl: return                 # a comment: dropped, never logged
            if start == self.decl_at: return       # the word's own, logged at :c
            if self.defining or self.rtdef:
                raise TranslateError('a declaration ([ ... ]) inside a definition must come '
                                     'right after its name')
            self.declare(self.decl_text(''.join(text)))
            return
        if not self.defining:
            if c == ':': return self.t_colon()
            if c in TOPLEVEL_FORBIDDEN:
                raise TranslateError("'%s' only valid inside a definition" % c)
            self.target = 'scratch'; start = self.here()
            self.translate_one(c, toplevel=True)
            self.emit(('ret',)); self.target = 'main'
            self.run(start); self.scr.clear()
            return
        if c == ':': raise TranslateError("'%s' not allowed inside a definition" % c)
        self.translate_one(c)

    def translate_one(self, c, toplevel=False, nxt=None):
        """One HAL item: a single-character op, a prefixed op (prefix + one
        character from its table), a translation character, or a user word
        (one character, or a lowercase prefix + any character)."""
        nxt = nxt or self.getc
        if self.bracket and c in TOPLEVEL_FORBIDDEN:
            raise TranslateError("'%s' not allowed inside [ ]" % c)
        op = SIMPLE.get(c)
        if op is None and c in op_prefixes():
            d = nxt()
            op = SIMPLE.get(c + (d or ''))
            if op is None:
                raise TranslateError('undefined HAL operation %r' % (c + (d or '')))
            c = c + d
        if op is not None:
            if op in TOPLEVEL_FORBIDDEN_OPS:
                if toplevel: raise TranslateError("'%s' only valid inside a definition" % c)
                if self.bracket: raise TranslateError("'%s' not allowed inside [ ]" % c)
                b = self.bal(); n = getattr(self, b)
                if op != 'tor' and n < 1:
                    raise TranslateError("'%s' with nothing stashed by {" % c)
                setattr(self, b, n + (op == 'tor') - (op == 'fromr'))
            return self.emit((op,))
        h = TRANSLATION.get(c)
        if h: return h(self)
        a = self.lookup(c, nxt)
        if a: return self.emit(('call', a))
        raise TranslateError('undefined HAL word %r' % c)

    # Where names are looked up and bound (2026-12-23): SYSVARS +10 and +14,
    # the two SYSVARS cells a program may write. 0 means the table here;
    # otherwise a routine, called with the name's first character, that reads
    # the rest itself.
    LOOKUP_CELL, BIND_CELL = SYSVARS + 16, SYSVARS + 20

    def call_cell(self, cell, *args):
        for x in args: self.push(x)
        self.run(cell)

    def lookup(self, c, nxt=None):
        cell = self.ld32(self.LOOKUP_CELL)
        if cell:
            self.call_cell(cell, ord(c)); return self.pop()
        name = self.read_name(c, nxt)
        return self.table.get(name, 0)

    def read_name(self, c, nxt=None):
        """A user word's name: one character, or a lowercase letter and any one
        character after it (lowercase letters are only ever name prefixes)."""
        if c is None or c in WS: raise TranslateError('a name is missing')
        if c in NAME_PREFIXES:
            d = (nxt or self.getc)()
            if d is None or d in WS:
                raise TranslateError('the name %r needs a second character' % c)
            return c + d
        return c

    # ---- translation-time characters -----------------------------------
    def literal(self, digits, count):
        """A literal: exactly `count` characters, each one a digit of the base
        (len(digits)). The seed takes each character's low nybble without
        checking; the model refuses any character outside the digit set, so a
        mistake is caught here rather than silently read."""
        text = self.inp[self.ip:self.ip + count]
        if len(text) < count or any(c not in digits for c in text):
            raise TranslateError("%s needs exactly %d digits from %s, got %r"
                                 % (self.inp[self.ip - 1], count, digits, text))
        self.ip += count
        n = 0
        for c in text: n = n * len(digits) + digits.index(c)
        self.emit(('lit', n))

    def t_literal(self): self.literal(HEX_DIGITS, 8)           # $00001JOO
    def t_short(self):   self.literal(HEX_DIGITS, 2)           # #1O is 31

    def begin_def(self, rt=False):
        if self.defining or self.rtdef:
            raise TranslateError('a definition is already open')
        a = self.here('main'); self.entries.add(a)
        n = len(self.defs); self.addr2def[a] = n
        self.defs.append({'entry': a, 'name': None, 'comment': None})
        self.log_cell(LOG_DEF | n)
        self.st32(SYSVARS + 12, n + 1)
        if rt: self.rtdef = True; self.rtbal = 0
        else: self.defining = True; self.rbal = 0
        return a

    # the { } counter that applies to what is being emitted right now
    def bal(self): return 'rtbal' if self.rt_emitting else 'rbal'
    rt_emitting = False

    def t_colon(self):
        c = self.getc()
        if c is None or c in WS or c in SIMPLE or c in op_prefixes() or c in TRANSLATION \
                or c in '():':
            raise TranslateError('cannot bind %r' % c)
        cell = self.ld32(self.BIND_CELL)
        if cell:
            a = self.begin_def()
            self.call_cell(cell, ord(c), a)   # the program's own binding reads the name
        else:
            c = self.read_name(c)
            a = self.begin_def()
            self.table[c] = a                 # bound now, so Jc / Uc can loop
            self.defs[-1]['name'] = c         # names stay in the dictionary: the log has numbers only
        j = self.ip                                  # peek: a declaration right after :c
        while j < len(self.inp) and self.inp[j] in WS: j += 1
        if self.inp.startswith('([', j):
            k = self.inp.find(')', j)
            if k > 0:
                text = self.decl_text(self.inp[j + 1:k])
                self.decl_at = j
                self.defs[-1]['comment'] = text
                self.log_note(text)

    def decl_text(self, t):
        """'[ a b -- c ]' -> ' a b -- c ': the text between the brackets."""
        t = t[1:]
        if not t.rstrip().endswith(']'):
            raise TranslateError('a declaration must end with ])')
        return t[:t.rstrip().rfind(']')]

    def declare(self, text):
        """A program-wide declaration: a NOTE record outside any definition."""
        self.decls.append(text)
        self.log_note(text)

    def check_rbal(self, what):
        if getattr(self, self.bal()) != 0:
            raise TranslateError('{ } unbalanced at %s' % what)

    def t_semi(self):
        self.check_rbal(';')
        self.emit(('ret',), 'main')
        if self.rt_emitting: self.rtdef = False
        else: self.defining = False

    def target_char(self, what):
        c = self.getc()
        a = self.lookup(c) if c is not None and c not in WS else 0
        if not a:
            raise TranslateError('%s needs an existing word, got %r' % (what, c))
        return a

    def t_jump(self):
        a = self.target_char('J'); self.check_rbal('J'); self.emit(('tj', a))

    def t_cjump(self):
        a = self.target_char('U'); self.check_rbal('U'); self.emit(('tjz', a))

    def t_inline(self):
        # ^: the next definition is emitted inline (D9). A code form only: the log,
        # data and meaning are the same, so the model does nothing but check its place.
        if self.defining or self.rtdef:
            raise TranslateError('^ only outside a definition')

    def t_tick(self):
        self.emit(('addr', self.target_char("'")))

    def t_lbrack(self):
        if self.bracket or self.target != 'main':
            raise TranslateError('[ outside definition or nested')
        self.target = 'scratch'; self.bracket = True; self._scr_start = self.here()

    def t_rbrack(self):
        if not self.bracket: raise TranslateError('] without [')
        self.emit(('ret',)); self.target = 'main'; self.bracket = False
        self.run(self._scr_start); self.scr.clear()

    # ---- execution of abstract ops --------------------------------------
    def run(self, entry):
        self.rpush(0)                    # sentinel return address
        pc = entry
        while True:
            self.steps += 1
            if self.step_limit and self.steps > self.step_limit:
                raise SpecViolation('step limit exceeded')
            op = self.fetch_op(pc); pc += 1
            name = op[0]
            if name == 'ret':
                pc = self.rpop()
                if pc == 0: return
            elif name in ('lit', 'addr'): self.push(op[1])
            elif name == 'call': self.rpush(pc); pc = op[1]
            elif name == 'tj': pc = op[1]
            elif name == 'tjz':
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
    def x_rpick(self):
        # Sp ( k -- x ): the return-stack cell k below the top, left in place
        k = self.pop()
        if k >= self.rdepth(): raise SpecViolation('Sp below the return stack')
        self.push(self.ld32(self.RSP + 4 * k))

    def bin(self, f):
        b = self.pop(); a = self.pop(); self.push(f(a, b))
    # Exact arithmetic's second witness (stage D): with `exact` set, + - * raise
    # when the true result fits neither reading, unsigned nor signed. Tags are
    # erased from the code, so set it only for a program whose + - * are all on
    # tagged numbers; there, a wrap in both readings is a checker bug.
    exact = False
    def xbin(self, f, sym):
        b = self.pop(); a = self.pop(); r = f(a, b)
        if self.exact:
            sa, sb = a - ((a >> 31) << 32), b - ((b >> 31) << 32)
            if not (0 <= r <= M32 or -(1 << 31) <= f(sa, sb) < (1 << 31)):
                raise SpecViolation('exact %s wrapped: %#x %s %#x' % (sym, a, sym, b))
        self.push(r)
    def x_add(self): self.xbin(lambda a, b: a + b, '+')
    def x_sub(self): self.xbin(lambda a, b: a - b, '-')
    def x_mul(self): self.xbin(lambda a, b: a * b, '*')
    def x_and(self): self.bin(lambda a, b: a & b)
    def x_or(self):  self.bin(lambda a, b: a | b)
    def x_xor(self): self.bin(lambda a, b: a ^ b)
    def x_eq(self):  self.bin(lambda a, b: int(a == b))
    def x_ult(self): self.bin(lambda a, b: int(a < b))
    def x_slt(self): self.bin(lambda a, b: int(sx32(a) < sx32(b)))   # signed

    def x_select(self):              # ( a b f -- x )  x = a if f=1, b if f=0
        f = self.pop(); b = self.pop(); a = self.pop()
        if f not in (0, 1): raise SpecViolation('select flag must be 0 or 1, got %#x' % f)
        m = (-f) & M32               # all-ones or zero: same work either way
        self.push(b ^ ((a ^ b) & m))

    def shift(self, f):
        u = self.pop(); a = self.pop()
        if u > 31: raise SpecViolation('shift amount > 31')
        self.push(f(a, u))
    def x_lsh(self): self.shift(lambda a, u: a << u)
    def x_rsh(self): self.shift(lambda a, u: a >> u)
    def x_ash(self): self.shift(lambda a, u: sx32(a) >> u)
    def x_inv(self): self.need(1); self.W = ~self.W & M32

    # um* and um+ give two cells, the low one on top (2026-12-22; the earlier
    # high-on-top forms, opcodes 11 and 12, are retired)
    def x_umul(self):
        b = self.pop(); a = self.pop(); p = a * b
        self.push(p >> 32); self.push(p & M32)
    def x_uadd(self):
        b = self.pop(); a = self.pop(); s = a + b
        self.push(s >> 32); self.push(s & M32)
    def x_umod(self):
        b = self.pop(); a = self.pop()
        if b == 0: raise SpecViolation('division by zero')
        self.push(a % b); self.push(a // b)

    def x_xchg(self):
        """( D -- ) exchange the data-stack pointer with the cell at D.
        The current stack is put entirely into memory first (W spilled below
        it), so a stack that isn't current is just a pointer to its top item's
        cell. Then PSP and the cell trade places, and W is reloaded from the
        stack now current. The same operation switches into an arena and back."""
        D = self.pop()
        if self.PSP - 4 < self.slo:
            raise SpecViolation('arena overflow' if self.switched else 'stack overflow')
        self.PSP -= 4; self.st32(self.PSP, self.W)            # spill W
        self.chk(D, 4, True)
        q = self.ld32(D); self.st32(D, self.PSP); self.PSP = q
        if self.switched and self.switched[-1] == D:         # back to the stack before it
            self.switched.pop()
        else:
            self.switched.append(D)
        if self.switched:
            self.slo, self.stop = self.arena_limits.get(self.switched[-1], (DATA_LO, DATA_HI))
        else:
            self.slo, self.stop = PS_LO, PS0
        if not (self.slo <= self.PSP and self.PSP + 4 <= self.stop):
            raise SpecViolation('Sx loads a stack pointer outside its stack: %#x' % self.PSP)
        self.W = self.ld32(self.PSP); self.PSP += 4           # reload W
    def x_rotl(self):                # ( a u -- n )  the amount is taken mod 32
        u = self.pop() & 31; a = self.pop(); self.push(a << u | a >> (32 - u))
    def x_rotr(self):
        u = self.pop() & 31; a = self.pop(); self.push(a >> u | a << (32 - u))

    # memory
    def x_wfetch(self):              # ( a -- n )  16 bits, little-endian
        a = self.pop(); self.chk(a, 2)
        if a % 2: raise SpecViolation('misaligned 16-bit access %#x' % a)
        self.push(self.mem[a] | self.mem[a + 1] << 8)
    def x_wstore(self):              # ( n a -- )
        a = self.pop(); n = self.pop(); self.chk(a, 2, True)
        if a % 2: raise SpecViolation('misaligned 16-bit access %#x' % a)
        self.mem[a] = n & 0xFF; self.mem[a + 1] = n >> 8 & 0xFF
    def x_cfetcha(self):             # ( -- c )  byte at A, A += 1
        self.chk(self.A, 1); v = self.mem[self.A]; self.A = (self.A + 1) & M32; self.push(v)
    def x_cstorea(self):             # ( c -- )  byte at A, A += 1
        n = self.pop(); self.chk(self.A, 1, True); self.mem[self.A] = n & 0xFF
        self.A = (self.A + 1) & M32
    def x_fetchat(self):             # ( -- n )  cell at A; A doesn't move
        self.chk(self.A, 4); self.push(self.ld32(self.A))
    def x_storeat(self):             # ( n -- )  cell at A; A doesn't move
        n = self.pop(); self.chk(self.A, 4, True); self.st32(self.A, n)
    def x_adda(self):                # ( n -- )  A += n
        self.A = (self.A + self.pop()) & M32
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

    # data space and runtime access to the translator (for the Forth compiler)
    def x_comma(self):
        n = self.pop(); dh = self.ld32(SYSVARS); self.chk(dh, 4, True)
        self.st32(dh, n); self.st32(SYSVARS, dh + 4)
    def x_sysvars(self):
        self.st32(SYSVARS + 4, self.here('main') & M32); self.push(SYSVARS)
    def x_rewind(self):                  # Tu ( a -- ) main code space back to a (2026-12-23)
        """For unloading the newest module: code from a on is given back. Only
        outside every definition, and a must lie between the start of main code
        and where it now ends. The log keeps everything: it is the record."""
        a = self.pop()
        if self.defining or self.rtdef: raise SpecViolation('Tu with a definition open')
        if not (CODEBASE <= a <= self.here('main')): raise SpecViolation('Tu outside the code: %#x' % a)
        del self.code[a - CODEBASE:]
        self.entries = {e for e in self.entries if e < a}
        self.addr2def = {e: n for e, n in self.addr2def.items() if e < a}

    def x_note(self):                    # W ( addr len -- ) a declaration
        """Right after D: the new definition's declaration. With no definition
        open: a program-wide declaration."""
        n = self.pop(); a = self.pop()
        self.chk(a, max(n, 1))
        text = bytes(self.mem[a:a + n]).decode('latin-1')
        if not self.rtdef:
            if self.defining: raise SpecViolation('W inside a source definition')
            return self.declare(text)
        if self.ld32(self.loghere - 4) & 0xF0000000 != LOG_DEF:
            raise SpecViolation('W must come right after D, before any code')
        self.defs[-1]['comment'] = text
        self.log_note(text)

    def x_defn(self):                    # D ( -- addr ) start an unnamed definition
        try:
            self.push(self.begin_def(rt=True))
        except TranslateError as e:
            raise SpecViolation(str(e))
    def x_complit(self):                 # C ( n -- ) compile literal
        if not (self.rtdef or self.defining): raise SpecViolation('C with no definition open')
        self.emit(('lit', self.pop()), 'main')
    def x_compref(self):                 # Tr ( addr k -- ) compile a call, jump, or address of addr
        k = self.pop(); a = self.pop()
        if a not in self.entries: raise SpecViolation('Z on non-entry %#x' % a)
        if k not in (0, 1, 2, 3): raise SpecViolation('Z kind must be 0, 1, 2 or 3')
        if not (self.rtdef or self.defining): raise SpecViolation('Z with no definition open')
        if k in (1, 2) and getattr(self, 'rtbal' if self.rtdef else 'rbal') != 0:
            raise SpecViolation('{ } unbalanced at a compiled jump')
        self.emit((('call', 'tj', 'tjz', 'addr')[k], a), 'main')
    cc_pending = None
    def x_compchar(self):                # Th ( c -- ) compile one HAL character
        """Fed one character at a time, as from source text: a prefix (an op
        prefix, or a lowercase name prefix) waits for the next character."""
        c = chr(self.pop() & 0x7F)
        if not (self.rtdef or self.defining): raise SpecViolation('` with no definition open')
        first = self.cc_pending
        if first is None:
            if c in ":'$#([]BEJU^": raise SpecViolation('` cannot compile %r' % c)
            # characters only (2026-12-23): a name's end can't be known here; use Tr
            if c not in SIMPLE and c not in op_prefixes() and c != ';':
                raise SpecViolation('` cannot compile %r: a name goes through Tr' % c)
            if c in op_prefixes():
                self.cc_pending = c; return
        self.cc_pending = None
        saved, br = self.target, self.bracket
        self.target, self.bracket, self.rt_emitting = 'main', False, self.rtdef
        try:
            if first is not None: self.translate_one(first, nxt=lambda: c)
            elif c == ';': self.t_semi()
            else: self.translate_one(c)
        except TranslateError as e:
            raise SpecViolation(str(e))
        finally:
            self.target, self.bracket, self.rt_emitting = saved, br, False


# Every HAL operation and its spelling. Thirteen frequent ones are single
# characters; the rest are a PREFIX character followed by one character from
# that prefix's own table. A prefix is only ever a prefix: one level, never an
# operation by itself. Lowercase letters are reserved as user-name prefixes.
SIMPLE = {
    '"': 'dup', '_': 'drop', '%': 'swap', 'O': 'over', '{': 'tor', '}': 'fromr',
    '+': 'add', '-': 'sub', '@': 'fetch', '!': 'store', '=': 'eq', '<': 'ult',
    'X': 'exec',
    # S stack
    'Sn': 'nip', 'Sr': 'rfetch', 'Sx': 'xchg', 'Sp': 'rpick',
    # N numbers
    'N*': 'mul', 'Nm': 'umul', 'Nc': 'uadd', 'N/': 'umod',
    # L logic and bits
    'L&': 'and', 'L|': 'or', 'L^': 'xor', 'L~': 'inv', 'L<': 'lsh', 'L>': 'rsh',
    'Ls': 'ash', 'Ll': 'rotl', 'Lr': 'rotr',
    # C compare and select
    'Cs': 'slt', 'C?': 'select',
    # M memory: lowercase fetches, uppercase stores
    'Mb': 'cfetch', 'MB': 'cstore', 'Mw': 'wfetch', 'MW': 'wstore',
    # A the A register
    'A>': 'toa', 'A<': 'froma', 'A@': 'fetcha', 'A!': 'storea', 'Ab': 'cfetcha', 'AB': 'cstorea',
    'Ac': 'fetchat', 'AC': 'storeat', 'A+': 'adda',
    # I input and output
    'Ik': 'key', 'Ie': 'emitc',
    # T the translator, for the Forth compiler
    'Td': 'defn', 'Tl': 'complit', 'Tr': 'compref', 'Th': 'compchar', 'Tw': 'note', 'Tu': 'rewind',
    'T,': 'comma', 'T$': 'sysvars',
}


def op_prefixes():
    """The prefix characters: the first character of every two-character op."""
    return {k[0] for k in SIMPLE if len(k) == 2}


TRANSLATION = {
    '$': HAL.t_literal, '#': HAL.t_short, ';': HAL.t_semi, "'": HAL.t_tick,
    'J': HAL.t_jump, 'U': HAL.t_cjump,
    '[': HAL.t_lbrack, ']': HAL.t_rbrack, '^': HAL.t_inline,
}
NAME2CHAR = {v: k for k, v in SIMPLE.items()}      # op -> its spelling

# Fixed opcode numbers. The emission log and content hashes use these, never
# the characters, so characters can be reassigned without changing any hash.
# APPEND ONLY: never reorder or reuse a number.
OPCODES = ['dup', 'drop', 'swap', 'over', 'nip', 'tor', 'fromr', 'rfetch',
           'add', 'sub', 'mul', 'umstar', 'umplus', 'umod', 'and', 'or', 'xor', 'inv',
           'lsh', 'rsh', 'ash', 'eq', 'ult', 'slt', 'select',
           'fetch', 'store', 'cfetch', 'cstore', 'toa', 'froma', 'fetcha', 'storea',
           'key', 'emitc', 'exec', 'comma', 'sysvars', 'defn', 'complit', 'compref',
           'compchar', 'note',
           'depth', 'umdivmod', 'rotl', 'rotr', 'clz', 'wfetch', 'wstore', 'cfetcha', 'cstorea',
           'fetchat', 'storeat', 'adda', 'xchg',
           'rpick', 'umul', 'uadd', 'rewind']
OPCODE = {n: i for i, n in enumerate(OPCODES)}
# Retired operations keep their numbers, which are never reused. Sd, Nd and Lz
# left the instruction set on 2026-12-19: clz and um/mod are Forthright words
# in arith.fs, and depth was a debugging aid that arenas made meaningless.
# umstar and umplus (opcodes 11, 12) were retired on 2026-12-22 for umul and uadd,
# which leave the low cell on top.
RETIRED = {'depth', 'umdivmod', 'clz', 'umstar', 'umplus'}
assert set(OPCODES) - RETIRED == set(SIMPLE.values())

# emission-log cell kinds (top 4 bits); payload in the low 28 bits
LOG_DEF, LOG_NOTE, LOG_OP, LOG_LIT = 0x10000000, 0x20000000, 0x30000000, 0x40000000
LOG_CALL, LOG_TJ, LOG_TJZ, LOG_END, LOG_ADDR = 0x50000000, 0x60000000, 0x70000000, 0x80000000, 0x90000000
LOG_REF = {'call': LOG_CALL, 'tj': LOG_TJ, 'tjz': LOG_TJZ}

KERNEL_CHARS = {k for k in SIMPLE if len(k) == 1} | op_prefixes() | set(TRANSLATION) | set(':(')


def run(text):
    h = HAL(text); h.translate_all(); return h

def stack(h):
    d = h.depth()
    if d == 0: return []
    return [h.ld32(h.PSP + 4 * i) for i in range(d - 2, -1, -1)] + [h.W]
