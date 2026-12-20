"""Convert memory regions from @addr+len to @first..last (2026-12-19).

    python3 region_convert.py FILE...      rewrites the files in place

The region covers the same cells: @$2000+$10 is @$2000..$200f. A region that
ran past $ffffffff can't be written the new way, and is reported, not changed."""
import re, sys

PAT = re.compile(r'@(\$[0-9a-fA-F]+|#\d+|\d+)\+(\$[0-9a-fA-F]+|#\d+|\d+)')


def num(t): return int(t[1:], 16) if t[0] == '$' else int(t.lstrip('#'))


def convert(text, where=''):
    def one(m):
        a, n = num(m.group(1)), num(m.group(2))
        last = a + n - 1
        if n < 1 or last > 0xFFFFFFFF:
            print('%s: left as is (empty, or past $ffffffff): %s' % (where, m.group(0)))
            return m.group(0)
        return '@$%x..$%x' % (a, last)
    return PAT.sub(one, text)


if __name__ == '__main__':
    for p in sys.argv[1:]:
        s = open(p).read(); t = convert(s, p)
        if t != s: open(p, 'w').write(t); print('converted', p)
