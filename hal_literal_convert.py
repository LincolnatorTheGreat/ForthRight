"""Convert raw HAL text from the old literals ($ and any number of hex
digits, # and any number of decimal digits) to the fixed-width ones
($ and 8 digits 0-9 J-O, # and 10 decimal digits).

It reads the text the way the translator does: `( ... )` comments and
declarations are copied unchanged, names (a lowercase letter and any
character), prefixed operations, and the name after : J U ' are read as
units, so a `#` or `$` that is part of a name is never touched.

    python3 hal_literal_convert.py file.hal ...   converts the files in place
"""
import sys
from hal_model import hexlit, declit, SIMPLE, NAME_PREFIXES, M32

OLD_HEX = '0123456789abcdefABCDEF'
OP_PREFIXES = {k[0] for k in SIMPLE if len(k) == 2}


def convert(text):
    out, i, n = [], 0, len(text)
    def name_at(j):
        """End of the name starting at j."""
        if j >= n: return j
        return j + 2 if text[j] in NAME_PREFIXES else j + 1
    while i < n:
        c = text[i]
        if c == '(':                                   # comment or declaration
            j = text.find(')', i)
            j = n if j < 0 else j + 1
            out.append(text[i:j]); i = j
        elif c in ':JU\'':
            j = name_at(i + 1); out.append(text[i:j]); i = j
        elif c in OP_PREFIXES and c not in NAME_PREFIXES:
            out.append(text[i:i + 2]); i += 2
        elif c in NAME_PREFIXES:
            out.append(text[i:i + 2]); i += 2
        elif c == '$':
            j = i + 1
            while j < n and text[j] in OLD_HEX: j += 1
            if j > i + 1 and int(text[i + 1:j], 16) <= M32:
                out.append(hexlit(int(text[i + 1:j], 16)))
            else:
                out.append(text[i:j])                   # leave anything odd as it was
            i = j
        elif c == '#':
            j = i + 1
            while j < n and text[j].isdigit(): j += 1
            if j > i + 1 and int(text[i + 1:j]) <= M32:
                out.append(declit(int(text[i + 1:j])))
            else:
                out.append(text[i:j])
            i = j
        else:
            out.append(c); i += 1
    return ''.join(out)


def convert_python_strings(src, keep=lambda s: False):
    """Convert raw HAL inside a Python file's plain string literals. Strings
    with a % format are left alone (they need hexlit), and so is any string
    `keep` selects."""
    import io, tokenize
    toks = list(tokenize.generate_tokens(io.StringIO(src).readline))
    lines = src.splitlines(keepends=True)
    offs = [0]
    for l in lines: offs.append(offs[-1] + len(l))
    edits = []
    for t in toks:
        if t.type != tokenize.STRING: continue
        s = t.string
        prefix = s[:len(s) - len(s.lstrip('rRbBuUfF'))]
        if any(ch in prefix.lower() for ch in 'bf'): continue
        body = s[len(prefix):]
        q = 3 if body[:3] in ('"""', "'''") else 1
        inner = body[q:-q]
        if ('$' not in inner and '#' not in inner) or keep(inner): continue
        new = convert(inner)
        if new != inner:
            a = offs[t.start[0] - 1] + t.start[1]
            b = offs[t.end[0] - 1] + t.end[1]
            edits.append((a, b, prefix + body[:q] + new + body[-q:]))
    for a, b, rep in reversed(edits):
        src = src[:a] + rep + src[b:]
    return src, len(edits)


if __name__ == '__main__':
    for path in sys.argv[1:]:
        t = open(path).read()
        new = convert(t)
        open(path, 'w').write(new)
        print('%s: %s' % (path, 'converted' if new != t else 'unchanged'))
