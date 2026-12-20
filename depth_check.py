"""Law 2: maximum stack depth (draft 0).

Law: for every word we compute how far above its entry height each stack can
ever rise while the word (and everything it calls) runs. Together with the
stack sizes, this proves neither stack can overflow.

Builds on Law 1 (stack_check.py): it needs every word's ( in -- out ) effect.

Per word, two numbers:
    P  = peak parameter-stack height above the height at entry
    Rp = peak return-stack height above the height at entry
         (the caller's return-address cell is NOT included; the caller counts it)

Rules while scanning a word (d, r = current heights relative to entry):
    ordinary op       P >= d after the op
    {  }              r += 1 / r -= 1,  Rp >= r
    call c            P >= d + P(c)     Rp >= r + 1 + Rp(c)   (1 = return address)
    Jc / Uc jump      P >= d + P(c)     Rp >= Rp(c)           (r is 0 here, by Law 1's
                                                               translation-time check)
    self tail-jump    nothing extra: the next pass starts at the same heights
    self call         needs a recursion bound  rec N  in the declaration's tags:
                      P = B + (N-1) * max(S, 0),   Rp = RB + (N-1) * (Sr + 1)
                      where B/RB are the peaks with self-calls counted as zero
                      and S/Sr the highest heights at any self-call site.
Words can only reach earlier words or themselves (DAG + self-loops), so every
peak is finite except unbounded recursion, which needs rec N.
"""
from hal_model import run, PS0, PS_LO, RS0, RS_LO
from stack_check import check as check_effects, OP, DIVERGES, StackLawError

PS_CELLS = (PS0 - PS_LO) // 4
RS_CELLS = (RS0 - RS_LO) // 4


class DepthLawError(Exception):
    pass


def rec_bound(tags):
    """The tag  rec N, from the word's tags in the declaration table."""
    from decl_table import REC
    n = tags.get(REC)
    if n is not None and n < 1: raise DepthLawError('rec bound must be at least 1')
    return n


def peaks(h, tab=None):
    """Returns {entry: (P, Rp)} for every word; raises if a peak is unbounded."""
    from stack_check import program
    from program import label
    from decl_table import decls_for
    prog = program(h)
    tab = decls_for(tab if tab is not None else prog, DepthLawError)
    effects = check_effects(prog, tab)            # Law 1 first
    out = {}
    for w in prog:
        out[w['key']] = word_peaks(w['ops'], label(w), w['key'], tab.tags(w['key']), effects, out)
    return out


def word_peaks(ops, name, entry, tags, effects, known):
    def fail(msg): raise DepthLawError('%s: %s' % (name, msg))
    d = r = 0
    P = Rp = 0
    S = Sr = None                                  # heights at self-call sites
    switched, prev = [], None                      # arenas switched in: [(D, d before)]
    for op in ops:
        k = op[0]
        if k == 'xchg':                            # Stack effects has checked the pairing.
            D = prev[1]                            # While an arena is in, ops move the
            if switched and switched[-1][0] == D:  # arena, not this stack; the arena's
                d = switched.pop()[1]              # depth is checked by Value ranges.
            else:
                switched.append((D, d - 1)); P = max(P, d)   # the literal; the spill reuses its cell
            prev = op; continue
        prev = op
        if switched:
            if k == 'tor': r += 1; Rp = max(Rp, r)
            elif k == 'fromr': r -= 1
            elif k == 'call': Rp = max(Rp, r + 1 + known[op[1]][1])
            continue
        if k in OP:
            i, o = OP[k]
            d = d - i + o
            if k == 'tor': r += 1
            if k == 'fromr': r -= 1
            P = max(P, d); Rp = max(Rp, r)
        elif k == 'ret':
            break
        elif k in ('call', 'tj', 'tjz'):
            if k == 'tjz': d -= 1                 # the flag
            tgt = op[1]
            if tgt == entry:
                if k == 'call':                   # true recursion
                    S = d if S is None else max(S, d)
                    Sr = r if Sr is None else max(Sr, r)
                    if effects[entry] == DIVERGES: break   # never comes back
                    i, o = effects[entry]
                    d = d - i + o; P = max(P, d)
                    continue
                if k == 'tj': break               # loop: next pass starts afresh
                continue
            tp, tr = known[tgt]
            P = max(P, d + tp)
            Rp = max(Rp, r + 1 + tr if k == 'call' else tr)
            eff = effects[tgt]
            if k == 'call':
                if eff == DIVERGES: break
                i, o = eff; d = d - i + o
            elif k == 'tj':
                break
        elif k == 'exec':
            fail("'X' can't be bounded yet")
    if S is not None:
        try:
            n = rec_bound(tags)
        except DepthLawError as e:
            fail(str(e))                          # name the word, like every other error
        if n is None:
            fail('recursion depth is unbounded: add the tag  rec N  to the declaration')
        P = P + (n - 1) * max(S, 0)
        Rp = Rp + (n - 1) * (Sr + 1)
    return (P, Rp)


def fits(h, ch, entry_depth=0, entry_rdepth=1):
    """Can word ch run from a top-level call without overflowing?
    entry_rdepth counts cells already on the return stack (1 = the model's
    sentinel); the call itself adds 1 more."""
    P, Rp = peaks(h)[h.table[ch]]
    need_ps = entry_depth + P
    need_rs = entry_rdepth + 1 + Rp
    return need_ps <= PS_CELLS and need_rs <= RS_CELLS, need_ps, need_rs


def peaks_of(src, ch):
    h = run(src)
    return peaks(h)[h.table[ch]]
