"""The crit-bit dictionary, built by ForthRight's first section over HALforth's
plain list (2026-12-22): the tree in memory must be
exactly the crit-bit tree of the names on its list, node for node. A crit-bit
tree's shape depends only on its set of names, so a Python reference built
from the list must match whatever order the words arrived in, and after
helpers are unlinked, whatever was taken out."""
import os as _os, sys as _sys
_HERE = _os.path.dirname(_os.path.abspath(__file__)); _sys.path.insert(0, _HERE)
from forth_harness import forth_on, signed

B = open(_HERE + '/forthright.fs').read()
ROOT = 0x70058   # ForthRight's tree, built by cb-build over HALforth's list


def bit(name, p):
    i = p >> 3
    c = name[i] if i < len(name) else 0
    return c >> (7 - (p & 7)) & 1


def reference(names):
    """The crit-bit tree of a set of names: (bit, child0, child1), or a name."""
    names = sorted(set(names))
    if len(names) == 1: return names[0]
    longest = max(len(n) for n in names) * 8
    p = next(p for p in range(longest) if len({bit(n, p) for n in names}) > 1)
    return (p, reference([n for n in names if not bit(n, p)]), reference([n for n in names if bit(n, p)]))


def from_memory(h, link, depth=0):
    assert depth < 4096, 'a cycle in the tree'
    if link & 1:
        en = link & ~1
        n = h.ld32(en + 0x14)
        return bytes(h.mem[en + 0x18:en + 0x18 + n])
    p, c0, c1 = h.ld32(link), h.ld32(link + 4), h.ld32(link + 8)
    return (p, from_memory(h, c0, depth + 1), from_memory(h, c1, depth + 1))


def listed(h):
    """Names on the list, newest first, with the entry each one names."""
    out, en = [], h.ld32(0x70004)
    while en:
        n = h.ld32(en + 0x14); out.append((bytes(h.mem[en + 0x18:en + 0x18 + n]), en)); en = h.ld32(en)
    return out


def leaves(t):
    return [t] if isinstance(t, bytes) else leaves(t[1]) + leaves(t[2])


def leaf_entries(h, link):
    if link & 1: return {link & ~1}
    return leaf_entries(h, h.ld32(link + 4)) | leaf_entries(h, h.ld32(link + 8))


def desc_of(h, name):
    """A module's descriptor: its name's value, asked of ForthRight."""
    import copy
    g = copy.deepcopy(h); g.st32(0x70014, 0); g.inp += ' halforth %s ' % name; g.translate_all()
    return g.pop()


def segment(h, d):
    """A module's own entries: from where its list ended down to its name's entry,
    which belongs to the module it was made in."""
    out, en, mark = set(), h.ld32(d + 28), h.ld32(d + 40)
    while en != mark: out.add(en); en = h.ld32(en)
    return out


def check_tree(h, root, lst, what):
    newest = {}
    for name, en in lst: newest.setdefault(name, en)          # newest first: shadowing
    names = list(newest)
    tree = from_memory(h, root)
    assert sorted(leaves(tree)) == sorted(names), (what, 'tree and list hold different names')
    assert tree == reference(names), (what, 'the tree is not the crit-bit tree of its names')
    assert leaf_entries(h, root) == set(newest.values()), (what, 'a leaf is not the newest entry of its name')


def check(h, what):
    """Each module's tree holds exactly its exported entries; the system's tree
    holds every entry that belongs to no module (2026-12-23). Modules are on
    the list from $7008c, newest first, linked at +44."""
    lst, inmods, d = listed(h), set(), h.ld32(0x7008c)
    while d:
        own = segment(h, d); inmods |= own
        exported = [(n, en) for n, en in lst if en in own and h.ld32(en + 8) & 16]
        check_tree(h, h.ld32(d + 4), exported, what + ', a module')
        d = h.ld32(d + 44)
    lst = [(n, en) for n, en in lst if en not in inmods]
    newest = {}
    for name, en in lst: newest.setdefault(name, en)          # newest first: shadowing
    names = list(newest)
    tree = from_memory(h, h.ld32(ROOT))
    assert sorted(leaves(tree)) == sorted(names), (what, 'tree and list hold different names')
    assert tree == reference(names), (what, 'the tree is not the crit-bit tree of its names')
    assert leaf_entries(h, h.ld32(ROOT)) == set(newest.values()), (what, 'a leaf is not the newest entry of its name')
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
# shadowing: a second entry of a name wins; unlinking it brings the first back. A
# second : of a name in the same module is abandoned now (2026-12-23), but other
# defining words still make the entry after reporting it, so the tree must cope
h = forth_on(B, 'HLPR: sh ([ -- n ]) 1 ;HLPR  2 CONSTANT sh  sh')
assert signed(h)[-1:] == [2]
check(h, 'shadowing')
print('dictionary: ForthRight\'s crit-bit tree, built over HALforth\'s list, is the reference tree of its names (%d and %d words), '
      'also after helpers are unlinked and after a failed definition' % (n1, n2))
