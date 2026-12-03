"""Tests for merkle.py: identity properties of content hashes, and that
incremental checking gives exactly the results of checking from scratch."""
import random
from hal_model import run, TranslateError, SpecViolation
from program import from_log
from merkle import check_model, content_hash, Store, checker_hash
from stack_check import check as l1, StackLawError
from depth_check import peaks as l2, DepthLawError
from term_check import check as l3, TermLawError

def hashes(src):
    h = run(src); hs, certs, n, obl = check_model(h, Store())
    by_num = {w['num']: hs[w['key']] for w in from_log(h)}
    return by_num, h

# ---- identity --------------------------------------------------------------
a, _ = hashes(':ss " N* ;  :qq ss ss ;')
b, _ = hashes(':tt " N* ;  :qq tt tt ;')                  # renamed callee
assert a == b, 'renaming must not change identity'
c, _ = hashes(':xx $1 ;  :ss " N* ;  :qq ss ss ;')          # an unrelated word inserted first
assert c[1] == a[0] and c[2] == a[1], 'moving a word must not change identity'
d, _ = hashes(':ss " + ;  :qq ss ss ;')                  # callee body changed
assert d[0] != a[0] and d[1] != a[1], 'a changed callee must change its dependents'
e, _ = hashes(':ss " N* ;  :rr $2 ;  :qq ss ss ;')
assert e[0] == a[0] and e[2] == a[1], 'an unrelated change must not touch other hashes'
f, _ = hashes(':ss ([ n -- n2 ]) " N* ;  :qq ss ss ;')
assert f[0] != a[0], 'a declaration is part of the content'
g, _ = hashes(':ss " N* ;  :tt " N* ;')
assert g[0] == g[1], 'identical words share one hash'
s1, _ = hashes(':dd _ ;  :gg ([ | dec 1 ]) " Udd $1 - Jgg ;')
s2, _ = hashes(':dd _ ;  :hh ([ | dec 1 ]) " Udd $1 - Jhh ;')
assert s1 == s2, 'self-references use the SELF marker, not a name'
t1, _ = hashes(':ss " N* ;  :qq ss ;')
t2, _ = hashes(':ss " N* ;  :qq Jss ;')
assert t1[1] != t2[1], 'call and tail-jump are different content'
u1, _ = hashes('B :rr $64 + ; :ww rr ; E  :rr $7 ;  :zz ww ;')
u2, _ = hashes(':kk $64 + ;  :ww kk ;  :rr $7 ;  :zz ww ;')
assert u1 == u2, 'scopes and shadowing are invisible to identity'

# ---- reassigning HAL characters changes no hash (hashes use opcode numbers) --
import hal_model
src = ':dd _ ;  :gg ([ | dec 1 ]) " Udd " { N* } $1 - Jgg ;  :ff $1 % Jgg ;  :pp % Sn ;'
before, _ = hashes(src)
saved = dict(hal_model.SIMPLE)
try:
    # swap and drop trade characters, and so do nip and multiply (two prefixed ops)
    hal_model.SIMPLE['_'], hal_model.SIMPLE['%'] = saved['%'], saved['_']
    hal_model.SIMPLE['Sn'], hal_model.SIMPLE['N*'] = saved['N*'], saved['Sn']
    t = src.translate(str.maketrans('%_', '_%')).replace('Sn', '\0').replace('N*', 'Sn').replace('\0', 'N*')
    after, _ = hashes(t)
finally:
    hal_model.SIMPLE.clear(); hal_model.SIMPLE.update(saved)
assert before == after, 'reassigning characters must not change hashes'

# ---- incremental checking ----------------------------------------------------
st = Store()
prog = ':dd _ ;  :gg ([ | dec 1 ]) " Udd " { N* } $1 - Jgg ;  :ff $1 % Jgg ;  :ss " N* ;  :qq ss ss ;'
_, _, n1, _ = check_model(run(prog), st)
_, _, n2, _ = check_model(run(prog), st)
assert (n1, n2) == (5, 0), (n1, n2)                   # second time: nothing re-checked
_, _, n3, _ = check_model(run(prog.replace(':ss " N* ;', ':ss " " N* N* ;')), st)
assert n3 == 2, n3                                    # s and its dependent q only
_, _, n4, _ = check_model(run(':xx $9 ; ' + prog), st)
assert n4 == 1, n4                                    # only the new word
_, _, n5, _ = check_model(run(prog), st, chash=b'a different checker')
assert n5 == 5, n5                                    # a new checker re-checks everything

# ---- incremental results == from-scratch results, over random edit histories ---
# Programs are built from words that pass all three laws (each is ( n -- n )),
# so most edits are re-checkable; each history makes small edits to one program.
rng = random.Random(3)
NAMES = [c + c for c in 'ghijklmnopqrstuvwxyz']
LOOP = '  :dd _ ;  :ww ([ a n -- a | dec 1 ]) " Udd " { N* } $1 - Jww ;'

def body(defined):
    """A random body with effect ( n -- n ), so every program passes all laws."""
    choices = [lambda: '" N*', lambda: '$%x +' % rng.randint(0, 255),
               lambda: '$%x L^ $%x L&' % (rng.randint(0, 255), rng.randint(0, 255)),
               lambda: '" _']
    if defined:
        choices += [lambda: rng.choice(defined),
                    lambda: '%s %s' % (rng.choice(defined), rng.choice(defined)),
                    lambda: '" %s +' % rng.choice(defined)]
    return rng.choice(choices)()

def make(words):
    return '  '.join(':%s %s ;' % (n, b) for n, b in words) + LOOP

def full(h):
    try: return ('ok', l1(h), l2(h), l3(h)[0])
    except (StackLawError, DepthLawError, TermLawError) as ex: return ('err', str(ex))
agree = saved = total = 0
for trial in range(150):
    store = Store()
    words, defined = [], []
    for i in range(rng.randint(3, 8)):
        n = NAMES[i]; words.append((n, body(defined))); defined.append(n)
    for step in range(6):
        if step:
            r = rng.random()
            if r < .5:                                    # edit one word's body
                k = rng.randrange(len(words)); words[k] = (words[k][0], body([x for x, _ in words[:k]]))
            elif r < .8 and len(words) < len(NAMES) - 1:  # append a word
                n = NAMES[len(words)]; words.append((n, body([x for x, _ in words])))
            else:                                         # rename the last word (no callers)
                n0, b0 = words[-1]; words[-1] = ('zz' if n0 != 'zz' else 'yy', b0)
        src = make(words)
        h = run(src)
        f = full(h)
        try:
            hs, certs, n, obl = check_model(h, store); i_ok = True
        except (StackLawError, DepthLawError, TermLawError):
            i_ok = False
        assert (f[0] == 'ok') == i_ok, (src, f)
        if i_ok:
            keys = {w['key']: w['num'] for w in from_log(h)}
            fk = {w['entry']: k for k, w in enumerate(sorted(h.defs, key=lambda x: x['entry']))}
            assert {fk[k]: v for k, v in f[1].items()} == {keys[k]: c['effect'] for k, c in certs.items()}
            assert {fk[k]: v for k, v in f[2].items()} == {keys[k]: c['peaks'] for k, c in certs.items()}
            assert {fk[k]: dict(v, name=None) for k, v in f[3].items()} == \
                   {keys[k]: dict(c['term'], name=None) for k, c in certs.items()}
            if step: total += len(keys); saved += len(keys) - n
        agree += 1
print('merkle: identity properties hold; incremental == from-scratch on %d programs; '
      'after the first build, %d of %d word checks were reused from certificates'
      % (agree, saved, total))
