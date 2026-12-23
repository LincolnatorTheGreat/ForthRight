"""The emission log must describe exactly what is in code space:
  1. rebuilt words (ops, names, comments) are identical to code space;
  2. Laws 1-3 give identical results (or identical errors) from either view;
  3. seeHAL text of the log re-translates to the same log.
"""
import random
from hal_model import hx, run, TranslateError, SpecViolation
from program import from_code, from_log, seeHAL
from stack_check import check as l1, StackLawError
from depth_check import peaks as l2, DepthLawError
from term_check import check as l3, TermLawError

def normalize(h, prog, by_addr):
    out = []
    for w in prog:
        ops = []
        for op in w['ops']:
            if by_addr and op[0] in ('call', 'tj', 'tjz', 'addr'):
                op = (op[0], h.addr2def[op[1]])
            ops.append(op)
        out.append((w['num'], w['name'], w['comment'], ops))
    return out

def outcome(f, prog, key2num):
    try:
        r = f(prog)
    except (StackLawError, DepthLawError, TermLawError) as e:
        return ('error', str(e))
    if isinstance(r, tuple): r = r[0]                     # Law 3 returns (info, obligations)
    return {key2num[k]: v for k, v in r.items()}

from hal_model import NAME2CHAR
# every simple op's spelling (single character, or prefix + character), except
# the return stack, X and the compiler's translator access, which are generated apart
SIMPLE = [NAME2CHAR[o] for o in NAME2CHAR
          if o not in ('tor', 'fromr', 'rfetch', 'rpick', 'rewind', 'exec', 'defn', 'complit', 'compref', 'compchar', 'note')]
# names: a lowercase prefix with any printable second character, or one character
NAMES = ['gg', 'h!', 'i2', 'j#', 'k(', 'l)', 'm;', 'n:', 'o<', 'p@', 'qq', 'rZ', 's-', 't.',
         'u%', 'v"', 'w~', 'xx', 'y?', 'z/', '2', 'H', 'K', '&']

def gen(rng):
    parts, defined = [], []
    def body(nm):
        toks = []
        for _ in range(rng.randint(0, 8)):
            r = rng.random()
            if r < .45: toks.append(rng.choice(SIMPLE))
            elif r < .58: toks.append('%s' % hx(rng.randint(0, 300)))
            elif r < .68 and defined: toks.append(rng.choice(defined))
            elif r < .8: toks.append(rng.choice('JU') + rng.choice(defined + [nm]))
            elif r < .85: toks.append('{ %s }' % rng.choice(SIMPLE))
            elif r < .89 and defined: toks.append("'" + rng.choice(defined) + ' _')
            elif r < .93: toks.append('[ %s Tl ]' % hx(rng.randint(0, 99)))
            else: toks.append('$00000001 $00000002')
        return ' '.join(toks)
    for i in range(rng.randint(1, 6)):
        r = rng.random()
        if r < .15:                                       # a scope: helpers then one export
            inner = []
            for nm in rng.sample(NAMES, 2):
                inner.append(':%s %s ;' % (nm, body(nm))); defined.append(nm)
            parts.append('B ' + ' '.join(inner) + ' E')
        elif r < .25:                                     # code built at run time
            parts.append('Td %s Tl $00000022 Th $0000004N Th $0000002J Th $0000003K Th' % hx(rng.randint(0, 50)))
        else:
            nm = rng.choice(NAMES)
            note = rng.choice(['', '([ a -- b ])', '([ a b -- c | rec 5 ])', '([ -- | forever ])', '( a comment )',
                               '([ x:u32 sh:0..31 -- y:..9 ])', '([ a | -- b ])'])
            parts.append(':%s %s %s ;' % (nm, note, body(nm))); defined.append(nm)
    return '  '.join(parts)

rng = random.Random(42)
n = same_words = same_laws = roundtrips = skipped = 0
for t in range(3000):
    src = gen(rng)
    try:
        h = run(src)
    except (TranslateError, SpecViolation):
        skipped += 1; continue
    pc, pl = from_code(h), from_log(h)
    assert normalize(h, pc, True) == normalize(h, pl, False), ('log differs from code', src)
    same_words += 1
    for f in (l1, l2, l3):
        a = outcome(f, pc, {w['key']: w['num'] for w in pc})
        b = outcome(f, pl, {w['key']: w['num'] for w in pl})
        assert a == b, ('law result differs', f.__module__, src, a, b)
    same_laws += 1
    # seeHAL round trip: only for programs whose text can be re-read directly
    import re
    if 'B ' not in src and 'Td ' not in src and not re.search(r'(?<!\()\[', src):
        text = seeHAL(pl)
        import re
        if not any(re.fullmatch(r"[JU']?.+#\d+", x) for x in text.split()
                   if not x.startswith('#')):                        # no name#n labels
            h2 = run(text)
            assert normalize(h2, from_log(h2), False) == normalize(h, pl, False), \
                ('seeHAL round trip changed the program', src, text)
            roundtrips += 1
print('emission log: %d programs, words identical to code space in all; '
      'Laws 1-3 identical from both views in all; %d seeHAL round trips exact; %d skipped'
      % (same_words, roundtrips, skipped))
