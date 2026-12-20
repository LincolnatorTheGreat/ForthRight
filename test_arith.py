"""arith.fs: clz and um/mod, written in Forthright in place of the retired HAL
operations Lz and Nd. They must give the same answers the operations gave,
and pass Laws 1-4."""
import os as _os, sys as _sys, random
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from forth_harness import forth_on, signed, dictionary_names
from program import from_log
from merkle import check_incremental, Store

B = open(_HERE + '/forthright.fs').read()
A = open(_HERE + '/arith.fs').read()
M32 = 0xFFFFFFFF
r = random.Random(5)

vals = [0, 1, 2, 3, 0xffff, 0x10000, 0x7fffffff, 0x80000000, M32] + \
       [r.getrandbits(r.randint(1, 32)) for _ in range(40)]
h = forth_on(B, A + ' ' + ' '.join('$%x clz' % v for v in vals))
assert [x & M32 for x in signed(h)] == [32 - v.bit_length() for v in vals]

cases = [(5, 0, 3), (M32, 2, 3), (0, 0, 1), (M32, M32 - 1, M32)]
for _ in range(40):
    d = r.getrandbits(r.randint(1, 32)) or 1
    cases.append((r.getrandbits(32), r.randrange(d), d))
h = forth_on(B, A + ' ' + ' '.join('$%x $%x $%x um/mod' % c for c in cases))
want = []
for lo, hi, d in cases: n = hi << 32 | lo; want += [n % d, n // d]
assert [x & M32 for x in signed(h)] == want

# Laws 1-4 on the library words and everything they use
h = forth_on(B, A)
prog = from_log(h); names = dictionary_names(h)
by = {w['key']: w for w in prog}
need = {w['key'] for w in prog if names.get(w['num']) in ('clz', 'um/mod')}
todo = list(need)
while todo:
    for op in by[todo.pop()]['ops']:
        if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
hs, certs, n, obl = check_incremental([w for w in prog if w['key'] in need], Store(), decls=prog)
assert not obl, obl
print('arith: clz on %d values and um/mod on %d cases match; both pass Laws 1-4 (%d words)'
      % (len(vals), len(cases), len(need)))
