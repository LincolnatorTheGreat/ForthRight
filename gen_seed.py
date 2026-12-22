"""Writes seed-rv32.hex, the RISC-V seed, from the assembly below.

An authoring aid only. The hex file is the source of record: it is what gets
loaded, read and checked, and test_seed.py checks it against llvm's
disassembler and rv_emit.py's templates. Nothing in the build chain runs
this script.

    python3 gen_seed.py
"""
from rv32 import assemble
from rv_emit import EMIT
from hal_model import OPCODES, RETIRED, SIMPLE
from gen_tr import CALLED, EXTRA, ROUTINED, inline_lines, lines_for, routine_lines, words

CODE = 0x80000000
MEMB = 0x80100000            # HAL memory: HAL address a is machine MEMB + a
PORT = MEMB + 0xCB800        # the port block
ENT = MEMB + 0xCA400         # the entries: opcode, kind, target, count, words
D = MEMB + 0xC8000           # the character table, one cell per character code
PT = MEMB + 0xC8400          # per prefix, its table of 256 cells
NT = MEMB + 0xC0400          # the name table
SRC = 0x80300000             # tr.hal's text, ending with EOT
MAIN = 0x80040000            # where the seed puts the translator's code
SCRATCH = 0x800F0000
PS0, RS0 = MEMB + 0xF0000, MEMB + 0x100000

# Registers. HAL's: x4 W (top of stack), x3 PSP, x2 RSP, x5 A, x9 HAL memory's base.
# The seed's own: x18 input pointer, x20 here, x21 the next definition's number,
# x22 the last definition's entry, x24 the character table, x26 the port block,
# x27 NT; x28 x29 hold
# return addresses one and two calls deep; x10..x17, x23, x30 scratch.
SEED = r'''
_start:                         # set up HAL's registers and the seed's own
    li x9, %(MEMB)d
    li x3, %(PS0)d
    li x2, %(RS0)d
    li x4, 0
    li x5, 0
    li x18, %(SRC)d
    li x20, %(MAIN)d
    li x21, 0
    li x24, %(D)d
    li x26, %(PORT)d
    li x27, %(NT)d
loop:                           # one item of tr.hal
    jal x1, getc
    blt x10, x0, done
    addi x12, x0, 32            # blanks
    beq x10, x12, loop
    addi x12, x0, 9
    beq x10, x12, loop
    addi x12, x0, 10
    beq x10, x12, loop
    addi x12, x0, 13
    beq x10, x12, loop
    addi x12, x0, 40
    beq x10, x12, comment       # ( a comment or a declaration )
    addi x12, x0, 58
    beq x10, x12, colon
    addi x12, x0, 36
    beq x10, x12, t_lit
    addi x12, x0, 59
    beq x10, x12, t_semi
    addi x12, x0, 39
    beq x10, x12, t_tick
    addi x12, x0, 74
    beq x10, x12, t_jump
    addi x12, x0, 85
    beq x10, x12, t_cjump
    slli x11, x10, 2            # the character's cell
    add x11, x11, x24
    lw x11, 0(x11)
    beq x11, x0, call_name      # 0: a name
    andi x12, x11, 3
    beq x12, x0, is_op          # an entry
    addi x23, x11, -1           # a prefix: its table, then the next character
    jal x1, getc
    andi x10, x10, 255
    slli x10, x10, 2
    add x11, x23, x10
    add x11, x11, x9
    lw x11, 0(x11)
    beq x11, x0, bad
is_op:
    jal x1, op
    j loop
call_name:                      # a word: call it
    jal x1, name
    mv x12, x10
    lw x11, 32(x26)
    jal x1, tmpl_jump
    j loop
comment:
    jal x1, getc
    blt x10, x0, done
    addi x12, x0, 41
    bne x10, x12, comment
    j loop
colon:                          # :name -- the header word, then the entry
    jal x1, getc
    jal x1, name_idx
    mv x23, x10
    mv x10, x21
    jal x1, emit_word
    addi x21, x21, 1
    mv x22, x20
    slli x11, x23, 2
    add x11, x11, x27
    sw x20, 0(x11)
    lw x11, 48(x26)
    jal x1, tmpl
    j loop
t_lit:
    jal x1, read_hex
    jal x1, emit_lit
    j loop
t_semi:                         # the return entry: a jump to its routine, through op
    lw x11, 44(x26)
    jal x1, op
    j loop
t_tick:
    jal x1, getc
    jal x1, name
    mv x12, x10
    jal x1, emit_lit
    j loop
t_jump:
    jal x1, getc
    jal x1, name
    mv x12, x10
    lw x11, 36(x26)
    jal x1, tmpl_jump
    j loop
t_cjump:
    jal x1, getc
    jal x1, name
    mv x12, x10
    lw x11, 40(x26)
    jal x1, tmpl_jump
    j loop
done:                           # call the translator's last word, tm, with here as its base
    addi x3, x3, -4
    sw x4, 0(x3)
    mv x4, x20
    jalr x1, 0(x22)
    li x14, %(PS0)d             # then print the stack, top first, and stop
d_stack:
    beq x3, x14, d_done
    jal x1, hexout
    j d_stack
d_done:
    addi x10, x0, 10
    jal x1, putc
    li x10, 0x100000
    li x11, 0x5555
    sw x11, 0(x10)
d_hang:
    j d_hang
bad:                            # what the seed can't read: stop with code 99
    li x4, 99
    jal x1, p_stop

# -- one level deep: x28 holds the return address --
op:                             # the entry at HAL x11: its words; a call gets its target
    mv x28, x1
    mv x30, x11
    jal x1, tmpl
    add x11, x30, x9
    lw x13, 4(x11)
    addi x14, x0, 2
    bne x13, x14, op_done
    lw x12, 8(x11)
    jal x1, fill_jump_here
op_done:
    jalr x0, 0(x28)
tmpl_jump:                      # the entry x11's words, then their jal at here - 4 aimed at x12
    mv x28, x1
    jal x1, tmpl
    jal x1, fill_jump_here
    jalr x0, 0(x28)
emit_lit:                       # the literal x12
    mv x28, x1
    lw x11, 28(x26)
    jal x1, tmpl
    jal x1, fill_lit_here
    jalr x0, 0(x28)
name:                           # the name starting with character x10 -> its entry address
    mv x28, x1
    jal x1, name_idx
    slli x10, x10, 2
    add x10, x10, x27
    lw x10, 0(x10)
    beq x10, x0, bad
    jalr x0, 0(x28)
read_hex:                       # 8 digits, 0-9 and J-O -> x12
    mv x28, x1
    li x12, 0
    addi x16, x0, 8
rh_digit:
    jal x1, getc
    addi x13, x10, -48
    addi x14, x0, 10
    bltu x13, x14, rh_ok
    addi x13, x10, -64
    addi x14, x0, 16
    bltu x13, x14, rh_hi
    j bad
rh_hi:
    addi x14, x0, 10
    bltu x13, x14, bad
rh_ok:
    slli x12, x12, 4
    or x12, x12, x13
    addi x16, x16, -1
    bne x16, x0, rh_digit
    jalr x0, 0(x28)

# -- two levels deep: x29 holds the return address --
name_idx:                       # x10 = the first character -> its index in the name table
    addi x12, x10, -97
    addi x13, x0, 26
    bgeu x12, x13, ni_one
    mv x29, x1
    slli x30, x12, 8
    addi x30, x30, 256
    jal x1, getc
    add x10, x30, x10
    jalr x0, 0(x29)
ni_one:
    ret
fill_jump_here:                 # the jal at here - 4 aimed at x12, through p_jump
    mv x29, x1
    addi x3, x3, -4
    sw x4, 0(x3)
    mv x4, x12
    addi x3, x3, -4
    sw x4, 0(x3)
    addi x4, x20, -4
    jal x1, p_jump
    bne x4, x0, bad
    lw x4, 0(x3)
    addi x3, x3, 4
    jalr x0, 0(x29)
fill_lit_here:                  # the lui and addi at here - 8 get x12, through p_lit
    mv x29, x1
    addi x3, x3, -4
    sw x4, 0(x3)
    mv x4, x12
    addi x3, x3, -4
    sw x4, 0(x3)
    addi x4, x20, -8
    jal x1, p_lit
    jalr x0, 0(x29)

# -- leaves --
getc:                           # the next character of tr.hal -> x10, or -1 at its EOT
    lbu x10, 0(x18)
    addi x11, x0, 4
    beq x10, x11, getc_end
    addi x18, x18, 1
    ret
getc_end:
    addi x10, x0, -1
    ret
emit_word:                      # x10 at here
    sw x10, 0(x20)
    addi x20, x20, 4
    ret
tmpl:                           # the words of the entry at HAL x11, copied to here
    add x13, x11, x9
    lw x14, 12(x13)
    addi x13, x13, 16
tm_word:
    beq x14, x0, tm_done
    lw x15, 0(x13)
    sw x15, 0(x20)
    addi x20, x20, 4
    addi x13, x13, 4
    addi x14, x14, -1
    j tm_word
tm_done:
    ret
putc:                           # x10 to the UART
    lui x12, 0x10000
putc_wait:
    lbu x11, 5(x12)
    andi x11, x11, 32
    beq x11, x0, putc_wait
    sb x10, 0(x12)
    ret
hexout:                         # pop W, print it as 8 hex digits and a space
    mv x15, x1
    addi x13, x0, 8
hx_digit:
    srli x10, x4, 28
    slli x4, x4, 4
    addi x10, x10, 48
    addi x11, x0, 58
    bltu x10, x11, hx_out
    addi x10, x10, 39
hx_out:
    jal x1, putc
    addi x13, x13, -1
    bne x13, x0, hx_digit
    addi x10, x0, 32
    jal x1, putc
    lw x4, 0(x3)
    addi x3, x3, 4
    jalr x0, 0(x15)

# -- the port's routines, called by HAL code like any word: ( W in x4, PSP x3 ) --
r_ret:                          # a word's return: pop x1, go there
    lw x1, 0(x2)
    addi x2, x2, 4
    jalr x0, 0(x1)
r_lit:                          # a literal: push the cell after the call, return past it
    addi x3, x3, -4
    sw x4, 0(x3)
    lw x4, 0(x1)
    addi x1, x1, 4
    jalr x0, 0(x1)
p_lit:                          # ( n a -- ) at machine a, a call to r_lit and its cell, or (inline) a lui and addi
    lw x14, 0(x4)
    andi x14, x14, 127
    addi x15, x0, 55
    beq x14, x15, p_lit_lui
    lw x11, 0(x3)
    sw x11, 4(x4)
    auipc x12, 0                # r_lit: 11 instructions back
    addi x12, x12, -44
    sw x12, 0(x3)
    mv x31, x1
    jal x1, p_jump
    bne x4, x0, p_lit_far
    lw x4, 0(x3)
    addi x3, x3, 4
    jalr x0, 0(x31)
p_lit_far:                      # out of the call's reach: stop, code 38
    li x4, 38
    jal x1, p_stop
p_lit_lui:                      # the inline form: n into the lui and the addi after it
    lw x11, 0(x3)
    lui x13, 1
    addi x13, x13, -2048
    add x12, x11, x13
    lui x13, 0xfffff
    and x12, x12, x13
    lw x14, 0(x4)
    or x14, x14, x12
    sw x14, 0(x4)
    slli x12, x11, 20
    lw x14, 4(x4)
    or x14, x14, x12
    sw x14, 4(x4)
    lw x4, 4(x3)
    addi x3, x3, 8
    ret
p_jump:                         # ( t a -- f ) fill the offset t - a into the jal at a; f = 1 if out of reach
    mv x10, x4
    lw x11, 0(x3)
    addi x3, x3, 4
    sub x11, x11, x10
    lui x12, 0x100
    add x13, x11, x12
    lui x12, 0x200
    sltu x14, x13, x12
    xori x4, x14, 1
    srli x12, x11, 20
    andi x12, x12, 1
    slli x12, x12, 31
    srli x13, x11, 1
    andi x13, x13, 1023
    slli x13, x13, 21
    or x12, x12, x13
    srli x13, x11, 11
    andi x13, x13, 1
    slli x13, x13, 20
    or x12, x12, x13
    lui x13, 0xff
    and x13, x11, x13
    or x12, x12, x13
    lw x13, 0(x10)
    or x13, x13, x12
    sw x13, 0(x10)
    ret
p_stop:                         # ( code -- ) stop, through the test device: code << 16 | $3333
    slli x10, x4, 16
    lui x11, 3
    addi x11, x11, 819
    or x10, x10, x11
    lui x11, 0x100
    sw x10, 0(x11)
p_hang:
    j p_hang
p_emit:                         # ( c -- ) one character to the UART
    lui x10, 0x10000
pe_wait:
    lbu x11, 5(x10)
    andi x11, x11, 32
    beq x11, x0, pe_wait
    sb x4, 0(x10)
    lw x4, 0(x3)
    addi x3, x3, 4
    ret
p_read:                         # ( -- c ) one character from the UART, waiting for it
    addi x3, x3, -4
    sw x4, 0(x3)
    lui x10, 0x10000
pr_wait:
    lbu x11, 5(x10)
    andi x11, x11, 1
    beq x11, x0, pr_wait
    lbu x4, 0(x10)
    ret
''' % dict(MEMB=MEMB, PS0=PS0, RS0=RS0, SRC=SRC, MAIN=MAIN, D=D, PORT=PORT, NT=NT)


def lines_with_labels(text):
    """(label or None, instruction or None, comment) per source line, in order."""
    out = []
    for raw in text.splitlines():
        code, _, com = raw.partition('#')
        code = code.strip()
        lab = None
        if code.endswith(':'): lab, code = code[:-1], ''
        out.append((lab, code or None, com.strip()))
    return out


def seed_code():
    """-> list of (word, text for its comment) and the labels."""
    src = SEED + '\n# -- the operations as routines: subroutine threading (D9) --\n' + '\n'.join(
        'r_%s:\n    ' % op + '\n    '.join(routine_lines(op)) for op in ROUTINED) + '\n'
    code, labels = assemble(src, CODE)
    words_ = [int.from_bytes(code[i:i + 4], 'little') for i in range(0, len(code), 4)]
    notes, pending = [], []
    from rv32 import expand
    for lab, ins, com in lines_with_labels(src):
        if lab: pending.append(lab + ':')
        if ins:
            for k, sub in enumerate(expand(ins)):
                notes.append(' '.join(pending + [sub] + (['# ' + com] if com and k == 0 else [])))
                pending = []
        elif com and not lab:
            pass
    assert len(notes) == len(words_), (len(notes), len(words_))
    return list(zip(words_, notes)), labels


def hexfile():
    code, labels = seed_code()
    out = ['# seed-rv32.hex -- the RISC-V seed of Forthright: the source of record.',
           '#',
           '# Loaded as it is: "@address" sets where the next words go; each word is',
           '# 8 hex digits, a 32-bit little-endian cell; "#" starts a comment. The',
           '# comments give each instruction in assembly, and the labels; they are',
           '# checked against the words by test_seed.py, never used to make them.',
           '#',
           '# What it holds:',
           '#   at $80000000  the seed: a minimal translator, enough HAL for tr.hal',
           '#                 (operations, :name ; $literals \' J U, comments), which',
           '#                 translates tr.hal from $80300000 (ending with an EOT',
           '#                 byte) to $80040000, then calls its last word, tm, with',
           '#                 the next free address; then prints the stack and stops.',
           '#                 After it, the port\'s routines, called by HAL code.',
           '#   at $801C8000  the character table: each character code\'s cell holds',
           '#                 its operation\'s entry, or its prefix\'s table (from',
           '#                 $801C8400) + 1. tr.hal adds its own routines for the',
           '#                 translation characters.',
           '#   at $801CA400  the entries: each HAL operation\'s RISC-V words, with its',
           '#                 opcode, kind and call target.',
           '#   at $801CB800  the port block: where things are, and the port\'s routines.',
           '', '@%08x' % CODE]
    for w, note in code:
        out.append('%08x  # %s' % (w, note))
    # the entries: every operation's, then the structural ones
    ops = [(k, op) for k, op in enumerate(OPCODES) if op not in RETIRED] + EXTRA
    from rv32 import expand
    at, entry = ENT, {}
    ent_lines = ['', '# the entries: opcode, kind (0 plain, 2 a call), the call\'s target, word count, words,',
                 '# then the inline form: its word count (0 none: the same words), its words']
    for k, op in ops:
        ls = lines_for(op)
        ws = words(ls)
        ins = [x for l in ls for x in expand(l)]
        assert len(ins) == len(ws), (op, ins)
        kind = 2 if op in CALLED or op in ROUTINED or op == 'ret' else 0
        target = labels['p_emit'] if op == 'emitc' else labels['r_' + op] if op in ROUTINED or op == 'ret' else 0
        entry[op] = at - MEMB
        ent_lines += ['@%08x  # %s' % (at, op), '%08x  # opcode' % k, '%08x  # kind' % kind,
                      '%08x  # target' % target, '%08x  # words' % len(ws)]
        ent_lines += ['%08x  # %s' % (w, x) for w, x in zip(ws, ins)]
        il = inline_lines(op)
        iw, ii = words(il), [x for l in il for x in expand(l)]
        ent_lines += ['%08x  # inline: words' % len(iw)] + ['%08x  # inline: %s' % (w, x) for w, x in zip(iw, ii)]
        at += 20 + 4 * len(ws) + 4 * len(iw)
    assert at <= PORT, 'the entries run into the port block'
    # the character table and the prefix tables: HAL's spelling, here, per CPU
    ids = sorted({k[0] for k in SIMPLE if len(k) == 2})
    out += ['', '# the character table: per character code, its entry, or its prefix\'s table + 1']
    for c in sorted({k[0] for k in SIMPLE}):
        if len(c) and c in ids: v = (PT - MEMB) + 1024 * ids.index(c) + 1
        else: v = entry[SIMPLE[c]]
        out += ['@%08x' % (D + 4 * ord(c)), '%08x  # %s' % (v, c if c not in '()' else 'char %d' % ord(c))]
    out += ['', '# per prefix, 256 cells: the entry of each two-character operation']
    for k, op in sorted(SIMPLE.items()):
        if len(k) == 2:
            out += ['@%08x' % (PT + 1024 * ids.index(k[0]) + 4 * ord(k[1])), '%08x  # %s %s' % (entry[op], k, op)]
    # the port block
    out += ['', '# the port block',
            '@%08x' % PORT,
            '%08x  # machine base of HAL memory' % MEMB,
            '%08x  # where main code usually starts' % MAIN,
            '%08x  # the scratch code area' % SCRATCH,
            '%08x  # routine: fill a literal ( n a -- )' % labels['p_lit'],
            '%08x  # routine: fill a branch ( t a -- f )' % labels['p_jump'],
            '%08x  # routine: stop ( code -- )' % labels['p_stop'],
            '%08x  # routine: read a character ( -- c )' % labels['p_read']]
    for op in ['lit', 'call', 'tj', 'tjz', 'ret', 'entry']:
        out.append('%08x  # the entry for %s' % (entry[op], op))
    out += ent_lines
    return '\n'.join(out) + '\n'


if __name__ == '__main__':
    open('seed-rv32.hex', 'w').write(hexfile())
    print('seed-rv32.hex written')
