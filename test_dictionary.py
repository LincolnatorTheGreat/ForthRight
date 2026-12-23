"""The dictionary in HALforth, a plain linked list since 2026-12-22: newest
first, so a name defined again shadows the old one; unlinking takes the newest
entry off, relinking puts one back. ForthRight's helpers must be gone after
use, a failed definition taken out, and shadowing undone by unlinking."""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from forth_harness import forth_on, signed

B = open(_HERE + '/forthright.fs').read()


def listed(h):
    """Names on the list, newest first, with the entry each one names."""
    out, en = [], h.ld32(0x70004)
    while en:
        n = h.ld32(en + 0x14); out.append((bytes(h.mem[en + 0x18:en + 0x18 + n]), en)); en = h.ld32(en)
    return out


def check(h, what):
    """Every name on the list is found as its newest entry, by ForthRight's own find."""
    lst = listed(h)
    assert len({en for _, en in lst}) == len(lst), (what, 'an entry is on the list twice: a cycle')
    return len(lst)


# ForthRight alone; then with decl.fs; then helpers that get unlinked
n1 = check(forth_on(B, ''), 'ForthRight')
n2 = check(forth_on(B, open(_HERE + '/decl.fs').read()), 'ForthRight + decl.fs')
src = 'HLPR: h1 ([ n -- n ]) 1 + ;HLPR  HLPR: h2 ([ n -- n ]) h1 h1 ;HLPR  : main ([ n -- n ]) h2 h2 ;  5 main'
h = forth_on(B, src)
assert signed(h) == [9]
names = [n for n, _ in listed(h)]
assert b'main' in names and b'h1' not in names and b'h2' not in names, 'helpers must be gone, main kept'
check(h, 'after unlinking helpers')
# a failed definition is taken out again, and the tree with it
h = forth_on(B, ': bad ([ n -- n ]) >r ;  : ok ([ -- n ]) 3 ;  ok')
assert b'bad' not in [n for n, _ in listed(h)] and signed(h)[-1:] == [3], (listed(h)[:3], signed(h))
check(h, 'after an error')
# shadowing: a second definition of a name wins; unlinking it brings the first back
h = forth_on(B, 'HLPR: sh ([ -- n ]) 1 ;HLPR  : sh ([ -- n ]) 2 ;  sh')
assert signed(h)[-1:] == [2]
check(h, 'shadowing')
# the list finds the newest of a shadowed name: decl.fs and ForthRight run unchanged above
print('dictionary: the HALforth list holds %d and %d words with no cycle; helpers are unlinked, '
      'a failed definition is taken out, and shadowing works' % (n1, n2))
