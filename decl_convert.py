"""Convert sources from the old declaration form to ([ ... ]).

Before 2026-11-24 the comment right after a definition's name was its
declaration:   :f ( a b -- c ) + ;      : f ( a b -- c ) + ;
Now a declaration has its own bracket, and ( ... ) is only ever a comment:
               :f ([ a b -- c ]) + ;    : f ([ a b -- c ]) + ;
Only the comment directly after a name is converted; every other comment is
left alone. HAL text is scanned the way the translator reads it, Forth text
token by token."""
import re
import sys

FORTH_DEFINERS = {':', ':0', 'hal0:', 'hal0-inline:', 'HAL:', 'VARIABLE', 'BUFFER:'}


def hal(src):
    out, i, n = [], 0, len(src)
    while i < n:
        c = src[i]
        if c == '(':                                   # an ordinary comment: copy as is
            k = src.find(')', i); k = n - 1 if k < 0 else k
            out.append(src[i:k + 1]); i = k + 1; continue
        if c == ':' and i + 1 < n:
            out.append(src[i:i + 2]); i += 2           # :c
            j = i
            while j < n and src[j] in ' \t\r\n': j += 1
            if j < n and src[j] == '(' and not src.startswith('([', j):
                k = src.find(')', j)
                out.append(src[i:j] + '([' + src[j + 1:k] + '])'); i = k + 1
            continue
        out.append(c); i += 1
    return ''.join(out)


def forth(src):
    out, i, n, prev, want = [], 0, len(src), None, 0
    while i < n:
        if src[i] in ' \t\r\n':
            out.append(src[i]); i += 1; continue
        j = i
        while j < n and src[j] not in ' \t\r\n': j += 1
        tok = src[i:j]
        if tok == '(':
            k = src.find(')', j); k = n - 1 if k < 0 else k
            if want == 1:                              # right after a defined name
                out.append('([' + src[j:k] + '])')
            else:
                out.append(src[i:k + 1])
            i = k + 1; want = 0; continue
        out.append(tok); i = j
        if want == 2: want = 1                         # this token was the name
        elif tok in FORTH_DEFINERS: want = 2
        else: want = 0
    return ''.join(out)


def python_strings(src):
    """Test files: HAL and Forth programs inside string literals."""
    src = re.sub(r"(:[^\s'\"(])(\s*)\((?!\[)([^)']*)\)", r"\1\2([\3])", src)          # :c ( ... )
    src = re.sub(r"((?:^|[\s'\"])(?::|:0|hal0:|hal0-inline:|HAL:|VARIABLE|BUFFER:) +[^\s'\"()]+ +)"
                 r"\((?!\[)([^)']*)\)", r"\1([\2])", src)
    return src


if __name__ == '__main__':
    kind, path = sys.argv[1], sys.argv[2]
    s = open(path).read()
    s2 = {'hal': hal, 'forth': forth, 'py': python_strings}[kind](s)
    open(path, 'w').write(s2)
    print('%s: %d declarations converted' % (path, s2.count('([') - s.count('([')))
