"""Convert raw HAL from the single-character spelling (before 2026-11-24) to
the prefix spelling: 13 single-character ops, the rest as prefix + character,
and lowercase letters reserved as user-name prefixes.

The old text is read exactly as the old translator read it:
  ( ... )             copied as is (comments and declarations)
  #hex                copied as is
  :c  Jc  Uc  'c      the name after it is converted
  an old op char      becomes its new spelling, e.g. * -> N*, R -> Sr, ` -> Th
  a user word         lowercase c becomes cc; any other name is kept
Forth files: only the raw-HAL bodies of hal0: and hal0-inline: words change."""
import re
import sys

OLD = {
    '"': 'dup', '_': 'drop', '%': 'swap', 'O': 'over', 'N': 'nip',
    '{': 'tor', '}': 'fromr', 'R': 'rfetch',
    '+': 'add', '-': 'sub', '*': 'mul', 'M': 'umstar', 'K': 'umplus', '/': 'umod',
    '&': 'and', '|': 'or', '^': 'xor', '~': 'inv',
    'L': 'lsh', '>': 'rsh', 'S': 'ash', '=': 'eq', '<': 'ult', 'T': 'slt', '?': 'select',
    '@': 'fetch', '!': 'store', 'G': 'cfetch', 'P': 'cstore',
    'A': 'toa', 'Y': 'froma', 'F': 'fetcha', 'Q': 'storea',
    'I': 'key', '.': 'emitc', 'X': 'exec',
    ',': 'comma', '$': 'sysvars', 'D': 'defn', 'C': 'complit', 'Z': 'compref',
    '`': 'compchar', 'W': 'note',
}
HEX = '0123456789abcdef'
WS = ' \t\r\n'


def new_spelling():
    from hal_model import NAME2CHAR
    return NAME2CHAR


def name(c):
    return c + c if 'a' <= c <= 'z' else c


def hal(src):
    sp = new_spelling()
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c == '(':
            k = src.find(')', i); k = n - 1 if k < 0 else k
            out.append(src[i:k + 1]); i = k + 1
        elif c == '#':
            j = i + 1
            while j < n and src[j] in HEX: j += 1
            out.append(src[i:j]); i = j
        elif c in ":JU'" and i + 1 < n and src[i + 1] not in WS:
            out.append(c + name(src[i + 1])); i += 2
        elif c in OLD:
            out.append(sp[OLD[c]]); i += 1
        elif c in WS or c in '[];BE':
            out.append(c); i += 1
        else:
            out.append(name(c)); i += 1
    return ''.join(out)


def forth(src):
    """Convert the raw HAL inside  hal0: name ([ ... ]) raw ;hal0  bodies."""
    def body(m):
        return m.group(1) + hal(m.group(2)) + m.group(3)
    return re.sub(r'((?:hal0:|hal0-inline:)\s+\S+\s+\(\[[^)]*\]\))(.*?)(;hal0)', body, src, flags=re.S)


if __name__ == '__main__':
    kind, path = sys.argv[1], sys.argv[2]
    s = open(path).read()
    open(path, 'w').write({'hal': hal, 'forth': forth}[kind](s))
    print('%s converted' % path)
