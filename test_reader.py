"""The reader kit (forthright.fs, module reader) against the Python references.

Tokens are compared with decl_table.tokens on random texts, numbers with
decl_table.number on random tokens (value, sign, and which error), and
lookups with the dictionary itself."""
import os as _os, sys as _sys, random, copy
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from forth_harness import forth_on
import decl_table as dt

B = open(_HERE + '/forthright.fs').read()
TEXT, OUT = 0x30000, 0x38000
DRIVER = '''IMPORT reader
0 16 BUFFER: cx
: t-one   ([ a:cell -- a ]) cx rd-tok >r over ! 4 + r> over ! 4 + ;
0 VARIABLE tk
: t-all   ([ n -- k ]) $30000 swap cx rd-span  0 tk !  $38000
   1000 FOR ([ a -- a ]) cx rd-token WHILE t-one tk @ 1 + tk ! NEXT drop tk @ ;
: n-one   ([ a:cell -- a ]) >r r@ @ r@ 4 + @ rd-number r@ 16 + ! r@ 12 + ! r@ 8 + ! r> 20 + ;
: n-all   ([ k -- ]) $38000 swap FOR ([ a -- a ]) n-one NEXT drop ;
'''
base = forth_on(B, DRIVER)


def call(words, setup):
    g = copy.deepcopy(base); setup(g)
    g.st32(0x70014, 0); g.inp += ' halforth ' + words + ' '; g.translate_all()
    return g


r = random.Random(41)
ALPHA = 'ab$#+-0129xyz \t\n\r.'
ntok = 0
for case in range(60):
    text = ''.join(r.choice(ALPHA) for _ in range(r.randrange(0, 80)))
    def put(g, b=text.encode()): g.mem[TEXT:TEXT + len(b)] = b
    g = call('%d t-all' % len(text), put)
    k = g.pop()
    got = [bytes(g.mem[g.ld32(OUT + 8 * i):g.ld32(OUT + 8 * i) + g.ld32(OUT + 8 * i + 4)]).decode()
           for i in range(k)]
    assert got == dt.tokens(text), (text, got, dt.tokens(text))
    ntok += k

# numbers: 20-byte records at OUT: address, length, then value, sign and status written back
toks = ['0', '1', '42', '$ff', '$FF', '#10', '-5', '+$a', '-#7', '$', '#', '+', '-', 'abc', '4294967295',
        '4294967296', '$ffffffff', '$100000000', '12a', '$g', '--1', '+-1', '$-1', '#$1']
toks += [''.join(r.choice('0123456789abcdef$#+-') for _ in range(r.randrange(1, 12))) for _ in range(300)]
def put_nums(g):
    at = TEXT
    for i, t in enumerate(toks):
        b = t.encode(); g.mem[at:at + len(b)] = b
        g.st32(OUT + 20 * i, at); g.st32(OUT + 20 * i + 4, len(b)); at += len(b) + 1
g = call('%d n-all' % len(toks), put_nums)
for i, t in enumerate(toks):
    v, sign, st = (g.ld32(OUT + 20 * i + k) for k in (8, 12, 16))
    try:
        want = dt.number(t) + (0,)
    except dt.DeclError as e:
        want = None, None, e.code
    if want[2]: assert st == want[2], (t, st, want)
    else: assert (v, sign, st) == want, (t, (v, sign, st), want)

# lookups: rd-find in the system's tree and in module 0's
def find(name, root_words):
    g = copy.deepcopy(base); g.st32(0x70014, 0)
    b = name.encode(); g.mem[TEXT:TEXT + len(b)] = b
    g.inp += ' halforth $30000 %d cx rd-span cx rd-token drop cx %s rd-find ' % (len(b), root_words)
    g.translate_all(); return g.pop()
sys_root, hal_root = '$70058 @', 'HAL 4 + @'
assert find('dup', sys_root) != 0 and find('nosuchword', sys_root) == 0
assert find('L&', hal_root) != 0 and find('dup', hal_root) == 0 and find('L&', sys_root) == 0
# vocabularies: ROW: entries are found with rd-look and read with >row; the
# interpreter refuses to run one, and none of it reaches the log but the module notes
from hal_model import SYSVARS
VOC = 'MODULE vv ROW: alpha 11 , 22 , ROW: + 33 , 44 , ROW: longer-name 55 , END-MODULE vv 4 + @ CONSTANT vroot'
def voc(name):
    g = call('', lambda g: None); b = name.encode(); g.mem[TEXT:TEXT + len(b)] = b
    g.inp += ' halforth $30000 %d vroot rd-look ' % len(b); g.translate_all(); en = g.pop()
    if not en: return None
    g.inp += ' halforth %d >row dup @ swap 4 + @ ' % en; g.translate_all(); return g.pop(), g.pop()
base = forth_on(B, DRIVER + VOC)
assert voc('alpha') == (22, 11) and voc('+') == (44, 33) and voc('longer-name')[1] == 55, (voc('alpha'), voc('+'))
assert voc('alph') is None and voc('dup') is None
assert call('7', lambda g: None).ld32(0x70010) == 0          # HALforth's error flag
g = call('7 alpha', lambda g: None); assert g.pop() == 7 and g.ld32(0x70010), 'a row ran'
assert base.ld32(SYSVARS + 8) - forth_on(B, DRIVER + 'MODULE vv END-MODULE vv 4 + @ CONSTANT vroot').ld32(SYSVARS + 8) == 0, \
    'rows reached the log'
# the kit is trusted code: its words must pass Laws 1-4, lookups included (cb-look's loop has fuel as its witness)
from program import from_log
from merkle import check_incremental, Store
from forth_harness import dictionary_names
def laws(names):
    prog = from_log(base); nm = dictionary_names(base)
    by = {w['key']: w for w in prog}
    need = {w['key'] for w in prog if nm.get(w['num']) in names}
    todo = list(need)
    while todo:
        for op in by[todo.pop()]['ops']:
            if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
    try:
        hs, certs, n, obl = check_incremental([w for w in prog if w['key'] in need], Store(), decls=prog)
        return 'ok' if not obl else 'ok, %d stores left for Law 5' % len(obl) if all('needs Law 5' in o for o in obl) else str(obl)
    except Exception as e:
        return str(e)
KIT = ('rd-blank?', 'rd-span', 'rd-token', 'rd-tok', 'rd-number', 'rd-look', 'rd-find')
assert laws(KIT) == 'ok', laws(KIT)
LOGS = ('lg-start', 'lg-ok', 'lg-item', 'lg-def@', 'lg-index', '+!')     # the log reader, trusted too
LOGS_OK = laws(LOGS); assert LOGS_OK.startswith('ok'), LOGS_OK
print('reader: %d tokens in 60 random texts match the reference; %d numbers agree on value, sign and error; '
      'rd-find searches the tree it is given; ROW: vocabularies read back with >row; every word of the kit and of the log reader passes Laws 1-4 (log reader: %s)' % (ntok, len(toks), LOGS_OK))
