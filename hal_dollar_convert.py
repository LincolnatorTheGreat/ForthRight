"""Respell HAL hex literals from #hex to $hex, and memory-rule addresses from
bare hex to $hex, so that one number syntax holds everywhere:
    $1f   hex          #31   decimal          31   decimal (no prefix)
A sign goes before the base marker: -$80, +#127.

    python3 hal_dollar_convert.py FILE...     (rewrites each file in place)

Hex literal: a # followed by a hex digit, or by %x in Python format strings.
Memory rule: @A:  @A+N:  with A and N bare hex  ->  @$A:  @$A+$N:
"""
import re
import sys

LIT = re.compile(r'#(?=[0-9a-f]|%x|%0)')
MEM = re.compile(r'@([0-9a-f]+)(?:\+([0-9a-f]+))?:')


def mem(m):
    a, n = m.group(1), m.group(2)
    return '@$' + a + ('+$' + n if n else '') + ':'


def convert(text):
    return MEM.sub(mem, LIT.sub('$', text))


if __name__ == '__main__':
    for p in sys.argv[1:]:
        old = open(p).read()
        new = convert(old)
        if new != old:
            open(p, 'w').write(new)
            print('%-28s %d lines changed' % (p, sum(a != b for a, b in
                                                    zip(old.splitlines(), new.splitlines()))))
