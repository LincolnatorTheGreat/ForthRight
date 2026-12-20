"""witness.py -- the untrusted witness tool (witnesses.md §6).

The trusted checkers only verify witnesses they're given, in one pass, and
never search. Everything that searches lives here instead: this tool proposes
witnesses, and the checkers then verify them like any declaration. A wrong
proposal can only make a check fail, never make a bad program pass.

Law 3: for each word with a loop or a recursive call and no `dec N`, it tries
every input slot and proposes the first that gets smaller on every pass.

Proposals are given as source edits: the declaration of the named word, old
and new, so the programmer can review them and paste them in. `apply` makes
the edits in HAL or Forthright source text.
"""
import re
from term_check import measure_rules, K


# ---- Law 3: the measure ------------------------------------------------------------
def search_measure(passes):
    """The first input slot (0 = top at entry) that gets provably smaller on
    every pass, or None."""
    for p in range(K):
        if measure_rules(p, passes) is not None:
            return p
    return None


def propose_measures(h, tab=None):
    """{word key: N} for every word that needs `dec N` and doesn't declare it.
    A word that fails Law 3 for another reason gets no proposal, and the
    search goes on with the rest."""
    from stack_check import program, check as law1
    from program import label
    from term_check import check_word, TermLawError, TermLawError as E
    from decl_table import decls_for
    prog = program(h)
    try:
        tab = decls_for(tab if tab is not None else prog, E)
        effects = law1(prog, tab)
    except Exception:
        return {}           # nothing to propose: the checkers will report the error
    info, props = {}, {}
    for w in prog:
        try:
            i = check_word(w['ops'], label(w), w['key'], tab.tags(w['key']), effects, info, [],
                           propose=search_measure)
        except TermLawError:
            i = {'finishes': False, 'name': label(w)}
        info[w['key']] = i
        if i.get('proposed'): props[w['key']] = i['proposed']
    return props


# ---- declarations as text --------------------------------------------------------
def add_tag(text, tag):
    """A declaration's text with one more tag. Tags go after a lone |; a
    declaration with no -- is all tags already."""
    from decl_table import tokens
    toks = tokens(text)
    if '|' in toks or '--' not in toks:
        return text.rstrip() + ' ' + tag + ' '
    return text.rstrip() + ' | ' + tag + ' '


HAL_DEF = re.compile(r':([a-z]\S|[^a-z\s])')
FORTH_DEF = re.compile(r'(?:^|\s)(:|HAL:)\s+(\S+)')
DECL = re.compile(r'\s*\(\[(.*?)\]\)', re.S)


def _edit_at(src, end, tag):
    """Add a tag to the declaration starting right after position `end`, or
    insert a declaration holding only it."""
    m = DECL.match(src, end)
    if m:
        new = add_tag(m.group(1), tag)
        return src[:m.start(1)] + new + src[m.end(1):], (m.group(1), new)
    new = ' | %s ' % tag
    return src[:end] + ' ([%s])' % new + src[end:], (None, new)


def apply(src, tags_by_name, forth=False):
    """Add tags to named words' declarations: {name: [tag, ...]}. Returns the
    new source and the edits made, [(name, old declaration, new)]."""
    edits = []
    for name, tags in tags_by_name.items():
        for tag in tags:
            pat = FORTH_DEF if forth else HAL_DEF
            for m in pat.finditer(src):
                if (m.group(2) if forth else m.group(1)) == name:
                    src, (old, new) = _edit_at(src, m.end(), tag)
                    edits.append((name, old, new))
                    break
            else:
                raise KeyError('no definition of %s in the source' % name)
    return src, edits


def hal_names(h):
    """{word key: name} for a HAL program."""
    return {v: k for k, v in h.table.items()}


def measures_for_source(src, run, names_of, forth=False):
    """Run the source, propose every missing `dec N`, and return the edited
    source with the edits. `run` turns source into a machine; `names_of`
    gives {key: name} for it."""
    h = run(src)
    props = propose_measures(h)
    names = names_of(h)
    want = {}
    for key, n in props.items():
        if key not in names:
            raise ValueError('word %r has no name to edit: its loop needs a declaration' % (key,))
        want.setdefault(names[key], []).append('dec %d' % n)
    return apply(src, want, forth)


# ---- Law 4: contracts and loop invariants ------------------------------------------
M32 = 0xFFFFFFFF
A_OPS = ('froma', 'fetcha', 'fetchat', 'storea', 'storeat', 'cstorea', 'cfetcha', 'adda')


def rule_text(v, ranges):
    """A value range as a rule a declaration can hold, or None if any value
    will do. A range that must also be cell-aligned needs a RANGE name: it is
    added to `ranges`, {name: text}."""
    aligned = v.tz >= 2 and v.lo != v.hi        # a constant carries its own alignment
    if v.lo == 0 and v.hi == M32:
        return 'cell' if aligned else None
    lo = '' if v.lo == 0 else '$%x' % v.lo
    hi = '' if v.hi == M32 else '$%x' % v.hi
    if not aligned: return '%s..%s' % (lo, hi)
    name = 'cl-%x-%x' % (v.lo, v.hi)
    ranges[name] = 'range %s %s..%s cell' % (name, lo, hi)
    return name


def self_ref(w):
    return any(op[0] in ('call', 'tj', 'tjz') and op[1] == w['key'] for op in w['ops'])


def is_for_part(tags):
    from decl_table import DEC, PART, FOREVER, MAY_END
    return PART in tags and DEC in tags and FOREVER not in tags and MAY_END not in tags


def propose_ranges(h, decls=None):
    """Run the old inference engine and propose, for each word that needs one:
    rules on its inputs, and A:rule. Returns (proposals, {RANGE name: text}).
    A proposal: {'key', 'loop', 'for', 'parent', 'ins': {slot from top: rule},
    'A': rule or None, 'effect': (n_in, n_out), 'comment'}."""
    import witness_ranges as old
    from stack_check import program, DIVERGES
    from decl_table import decls_for
    prog = program(h)
    info, _ = old.check(h, decls=decls)            # an error here is a real one: not ours to fix
    c = old.check.last
    tab = decls_for(decls if decls is not None else prog, old.RangeLawError)
    parts = old.group_parts(prog, tab, c)
    props, ranges = [], {}
    for w in prog:
        k = w['key']
        loop = self_ref(w)
        if k in parts and not loop: continue        # IF and CASE parts are checked inline
        if loop: entry = c.heads.get(k)
        elif info[k]['checked'] == 'at use': entry = c.seen.get(k)
        else: continue
        if entry is None or c.effects[k] == DIVERGES and not w.get('comment'): continue
        S, A = entry
        tags = tab.tags(k)
        fr = loop and is_for_part(tags)
        vals = {}
        for i in range(len(S)):
            if fr and i == 0: continue               # a FOR's count: written by ForthRight
            if ('in', i) in c.con[k]: continue        # already has a rule
            if rule_text(S[-1 - i], {}): vals[i] = S[-1 - i]
        Aval = None
        if tab.a_rule(k) is None and any(op[0] in A_OPS for op in w['ops']) and rule_text(A, {}):
            Aval = A
        if vals or Aval:
            eff = c.effects[k] if c.effects[k] != DIVERGES else (len(S), 0)
            props.append({'key': k, 'loop': loop and k in parts, 'for': fr,
                          'parent': parts.get(k), 'vals': vals, 'Aval': Aval,
                          'effect_h': eff, 'effect': (eff[0] - 1, eff[1] - 1) if fr else eff,
                          'comment': w.get('comment')})
    return props, ranges


def at_level(p, level, ranges):
    """A proposal's rules at one strength: 'align' writes only `cell`, on
    inputs known to be cell-aligned; 'full' writes the whole range seen.
    Sets p['ins'] (as the source writes it: a FOR's count left out),
    p['ins_h'] (as the helper's declaration has it) and p['A']."""
    def text(v):
        if level == 'align': return 'cell' if v.tz >= 2 else None
        return rule_text(v, ranges)
    p['ins_h'] = {i: t for i, t in ((i, text(v)) for i, v in p['vals'].items()) if t}
    p['ins'] = {(i - 1 if p['for'] else i): t for i, t in p['ins_h'].items()}
    p['A'] = text(p['Aval']) if p['Aval'] is not None else None
    return p['ins_h'] or p['A']


def with_rules(text, effect, ins, a_rule):
    """A declaration's text with rules added to plain input items, and A:rule.
    With no -- in it, items are written from the stack effect."""
    from decl_table import tokens
    toks = tokens(text) if text else []
    bar = toks.index('|') if '|' in toks else len(toks)
    left, tags = toks[:bar], toks[bar + 1:]
    if '--' in left:
        k = left.index('--'); I, O = left[:k], left[k + 1:]
    else:
        tags = left + tags
        I = ['x%d' % (j + 1) for j in range(effect[0])]
        O = ['y%d' % (j + 1) for j in range(effect[1])]
    for pos, r in sorted(ins.items()):
        idx = len(I) - 1 - pos
        if idx < 0 or ':' in I[idx] or '..' in I[idx]: continue
        I[idx] = I[idx] + ':' + r
    if a_rule: tags = tags + ['A:' + a_rule]
    return ' ' + ' '.join(I + ['--'] + O + (['|'] + tags if tags else [])) + ' '


# ---- finding places in Forthright source --------------------------------------------
def forth_tokens(src):
    """(token, start, end) for every token, skipping ( comments ); a
    declaration ([ ... ]) is one token, '([', whose end is after its ])."""
    out, i, n = [], 0, len(src)
    while i < n:
        while i < n and src[i].isspace(): i += 1
        if i >= n: break
        j = i
        while j < n and not src[j].isspace(): j += 1
        t = src[i:j]
        if t == '(':
            e = src.find(')', j); i = n if e < 0 else e + 1; continue
        if t == '([':
            e = src.find('])', j); e = n if e < 0 else e + 2
            out.append(('([', i, e)); i = e; continue
        out.append((t, i, j)); i = j
    return out


def forth_definitions(src):
    """Every : or HAL: definition: (name, index of the name token, tokens of the body)."""
    toks = forth_tokens(src)
    defs, i = [], 0
    while i < len(toks):
        t = toks[i][0]
        if t in (':', 'HAL:') and i + 1 < len(toks):
            end = ';' if t == ':' else ';HAL'
            j = i + 2
            while j < len(toks) and toks[j][0] != end: j += 1
            defs.append((toks[i + 1][0], i + 1, toks[i + 2:j]))
            i = j
        i += 1
    return defs, toks


def loop_openers(body):
    """The loops of a definition in the order ForthRight emits their helpers:
    the order their NEXT or AGAIN comes. -> [(opener token, declaration token or None)]"""
    stack, order = [], []
    for n, (t, s, e) in enumerate(body):
        if t in ('FOR', 'BEGIN'):
            d = body[n + 1] if n + 1 < len(body) and body[n + 1][0] == '([' else None
            stack.append(((t, s, e), d))
        elif t in ('NEXT', 'AGAIN') and stack:
            order.append(stack.pop())
    return order


def _decl_text(src, dtok):
    return src[dtok[1] + 2:dtok[2] - 2]


def pick_def(defs, p):
    """The definition, among those with this name in the source, that is the
    proposal's word: the program's i-th of n with that name is the source's
    (i - n + len(defs))-th, since the program may define the name before the source."""
    o = p.get('occ')
    if not o: return defs[-1]
    i, n = o
    j = i - n + len(defs)
    return defs[j] if 0 <= j < len(defs) else defs[-1]


def apply_ranges(src, props, ranges, names, forth=False):
    """Write proposals into the source. `names`: {word key: name}. Returns
    (new source, edits, unplaced proposals)."""
    edits, unplaced = [], []
    places = []                       # (start, end, new text, what)
    if forth:
        defs, _ = forth_definitions(src)
        by_name = {}
        for d in defs: by_name.setdefault(d[0], []).append(d)
        loops_of = {}                 # parent key -> its loop parts, in log order
        for p in props:
            if p['loop']: loops_of.setdefault(p['parent'], [])
    for p in props:
        new_tags = p['A']
        if p['loop'] and forth:
            parent = names.get(p['parent'])
            ds = by_name.get(parent)
            if not ds: unplaced.append(p); continue
            k = p['nth']
            order = loop_openers(pick_def(ds, p)[2])
            if k >= len(order): unplaced.append(p); continue
            (opener, dtok) = order[k]
            old = _decl_text(src, dtok) if dtok else None
            new = with_rules(old, p['effect'], p['ins'], new_tags)
            if dtok: places.append((dtok[1] + 2, dtok[2] - 2, new, (parent, old, new)))
            else: places.append((opener[2], opener[2], ' ([%s])' % new, (parent, None, new)))
            continue
        name = names.get(p['key'])
        if name is None: unplaced.append(p); continue
        if forth:
            ds = by_name.get(name)
            if not ds: unplaced.append(p); continue
            _, ni, _ = pick_def(ds, p)
            toks = forth_tokens(src)
            nt = toks[ni]
            dtok = toks[ni + 1] if ni + 1 < len(toks) and toks[ni + 1][0] == '([' else None
        else:
            ms = [m2 for m2 in HAL_DEF.finditer(src) if m2.group(1) == name]
            if not ms: unplaced.append(p); continue
            m = pick_def(ms, p)
            nt = (name, m.start(), m.end())
            dm = DECL.match(src, m.end())
            dtok = ('([', dm.start(1) - 2, dm.end(1) + 2) if dm else None
        old = _decl_text(src, dtok) if dtok else None
        new = with_rules(old, p['effect'], p['ins'], new_tags)
        if dtok: places.append((dtok[1] + 2, dtok[2] - 2, new, (name, old, new)))
        else: places.append((nt[2], nt[2], ' ([%s])' % new, (name, None, new)))
    for s, e, text, what in sorted(places, key=lambda x: -x[0]):
        src = src[:s] + text + src[e:]
        edits.append(what)
    if ranges:
        head = ''.join('([ %s ])\n' % t for t in sorted(ranges.values()))
        src = head + src
        edits += [('program-wide', None, t) for t in sorted(ranges.values())]
    return src, edits[::-1], unplaced


def number_loops(props, prog):
    """Each loop part's place among its parent's loop parts, in log order."""
    count = {}
    order = {w['key']: n for n, w in enumerate(prog)}
    for p in sorted((p for p in props if p['loop']), key=lambda p: order[p['key']]):
        p['nth'] = count.get(p['parent'], 0)
        count[p['parent']] = p['nth'] + 1


def witnesses_for(src, run, names_of, forth=False, view=None, limit=300, log=False):
    """Every witness the source needs, written in: Law 3's measures, then
    Law 4's contracts and loop invariants. -> (source, edits, unplaced).

    Lazy and weakest-first: the trusted Law 4 is run, and only a witness for
    the word it refuses (or, failing that, a word that word uses) is added:
    first just `cell` on aligned inputs, then the full ranges seen, keeping
    the first that moves the refusal elsewhere. Witnesses are tried in the
    program's declarations in memory; the source is edited once at the end.
    `view(h)` gives (program, declarations) to check."""
    import witness_ranges as old
    from range_check import check as law4, RangeLawError
    from stack_check import program
    from program import label
    from decl_table import decls_for
    view = view or (lambda h: (program(h), None))
    src, e1 = measures_for_source(src, run, names_of, forth)
    h = run(src)
    prog, decls = view(h)
    props, ranges = propose_ranges(prog, decls)
    c = old.check.last
    parts = old.group_parts(prog, decls_for(decls if decls is not None else prog, RangeLawError), c)
    allloops = {}
    for w in prog:
        if w['key'] in parts and self_ref(w):
            allloops.setdefault(parts[w['key']], []).append(w['key'])
    for p in props:
        if p['loop']: p['nth'] = allloops[p['parent']].index(p['key'])
    names = names_of(h)
    by_key = {p['key']: p for p in props}
    words = {w['key']: w for w in prog}
    occ, seen_n = {}, {}                  # which definition of a repeated name each word is
    for w in prog:
        n = names.get(w['key'])
        if n is not None:
            occ[w['key']] = seen_n.get(n, 0); seen_n[n] = seen_n.get(n, 0) + 1
    for p in props:
        k = p['parent'] if p['loop'] else p['key']
        p['occ'] = (occ[k], seen_n[names[k]]) if k in occ else None

    def attempt():
        try: law4(prog, decls=decls); return None
        except RangeLawError as e: return e
    def blamed(e):
        who = str(e).split(':')[0].split(' -> ')[0]
        return next((w['key'] for w in prog if label(w) == who), None)

    chosen = []
    e = attempt()
    while e is not None:
        if len(chosen) >= limit: raise RangeLawError('gave up after %d witnesses' % limit)
        k = blamed(e)
        cands = [k] + [op[1] for op in words[k]['ops'] if op[0] in ('call', 'tj', 'tjz', 'addr')] if k else []
        done = False
        for x in cands:
            p = by_key.get(x)
            if p is None or p in chosen: continue
            w = words[x]; old_comment = w.get('comment')
            for level in ('align', 'full'):
                if not at_level(p, level, ranges): continue
                w['comment'] = with_rules(old_comment, p['effect_h'], p['ins_h'], p['A'])
                e2 = attempt()
                if e2 is None or str(e2) != str(e) and blamed(e2) != x:
                    chosen.append(p); done = True; e = e2
                    if log:
                        import sys as _s
                        print('witness %d: %s %s' % (len(chosen), c.label[x], w['comment']),
                              file=_s.stderr, flush=True)
                    break
                w['comment'] = old_comment
            if done: break
        if not done:
            raise RangeLawError('no witness the tool can propose fixes this: %s' % e)
    used = {n: t for n, t in ranges.items()
            if any(n in p['ins'].values() or n == p['A'] for p in chosen)}
    out, e2, unplaced = apply_ranges(src, chosen, used, names, forth)
    if unplaced:
        raise RangeLawError('a witness for %s has no place in the source' % c.label[unplaced[0]['key']])
    return out, e1 + e2, []
