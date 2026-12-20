"""Arena bounds for the reference model, read from a program's declarations.

An arena (stack-arenas-study.md §11) is a block of cells, a descriptor cell D
holding its stack pointer while it isn't switched in, and a memory rule on D:
the range lo..hi of that pointer. The pointer addresses the arena's top item;
the empty arena's pointer is hi, and its cells are lo .. hi+3.

The model runs Sx without knowing any of this (to the HAL, a stack pointer is
an address). Tests and the red-team tools call limits(h) first, so the model
also stops on an arena overflow or underflow, which is what the laws claim
can't happen.
"""
from program import from_code, from_log
from decl_table import decls_for, MEM_RULE


def descriptors(h):
    """Every cell named by `lit D Sx` in the code."""
    out = set()
    for w in from_code(h):
        prev = None
        for op in w['ops']:
            if op[0] == 'xchg' and prev and prev[0] == 'lit': out.add(prev[1] & 0xFFFFFFFF)
            prev = op
    return out


def limits(h):
    """Set h.arena_limits[D] = (lo, top) for every descriptor with a memory rule."""
    tab = decls_for(from_log(h), ValueError)
    rules = [(a, b, lo, hi) for _, r in tab.records() for key, a, b, lo, hi, tz in r[3] if key == MEM_RULE]
    for D in descriptors(h):
        for a, b, lo, hi in rules:
            if a <= D and D + 4 <= b and lo <= hi:
                h.arena_limits[D] = (lo, hi + 4)
    return h.arena_limits
