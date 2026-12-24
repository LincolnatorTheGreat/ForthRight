"""Tests for merkle.py: identity properties of content hashes, and that
incremental checking gives exactly the results of checking from scratch."""
from hal_model import hx
import random
from hal_model import run, TranslateError, SpecViolation
from program import from_log, label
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
c, _ = hashes(':xx $00000001 ;  :ss " N* ;  :qq ss ss ;')          # an unrelated word inserted first
assert c[1] == a[0] and c[2] == a[1], 'moving a word must not change identity'
d, _ = hashes(':ss " + ;  :qq ss ss ;')                  # callee body changed
assert d[0] != a[0] and d[1] != a[1], 'a changed callee must change its dependents'
e, _ = hashes(':ss " N* ;  :rr $00000002 ;  :qq ss ss ;')
assert e[0] == a[0] and e[2] == a[1], 'an unrelated change must not touch other hashes'
f, _ = hashes(':ss ([ n -- n2 ]) " N* ;  :qq ss ss ;')
assert f[0] != a[0], 'a declaration is part of the content'
g, _ = hashes(':ss " N* ;  :tt " N* ;')
assert g[0] == g[1], 'identical words share one hash'
s1, _ = hashes(':dd _ ;  :gg ([ | dec 1 ]) " Udd $00000001 - Jgg ;')
s2, _ = hashes(':dd _ ;  :hh ([ | dec 1 ]) " Udd $00000001 - Jhh ;')
assert s1 == s2, 'self-references use the SELF marker, not a name'
t1, _ = hashes(':ss " N* ;  :qq ss ;')
t2, _ = hashes(':ss " N* ;  :qq Jss ;')
assert t1[1] != t2[1], 'call and tail-jump are different content'
u1, _ = hashes(':rr $00000064 + ; :ww rr ;  :rr $00000007 ;  :zz ww ;')
u2, _ = hashes(':kk $00000064 + ;  :ww kk ;  :rr $00000007 ;  :zz ww ;')
assert u1 == u2, 'shadowing is invisible to identity'

# ---- reassigning HAL characters changes no hash (hashes use opcode numbers) --
import hal_model
src = ':dd _ ;  :gg ([ | dec 1 ]) " Udd " { N* } $00000001 - Jgg ;  :ff $00000001 % Jgg ;  :pp % Sn ;'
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
prog = ':dd _ ;  :gg ([ | dec 1 ]) " Udd " { N* } $00000001 - Jgg ;  :ff $00000001 % Jgg ;  :ss " N* ;  :qq ss ss ;'
_, _, n1, _ = check_model(run(prog), st)
_, _, n2, _ = check_model(run(prog), st)
assert (n1, n2) == (5, 0), (n1, n2)                   # second time: nothing re-checked
_, _, n3, _ = check_model(run(prog.replace(':ss " N* ;', ':ss " " N* N* ;')), st)
assert n3 == 2, n3                                    # s and its dependent q only
_, _, n4, _ = check_model(run(':xx $00000009 ; ' + prog), st)
assert n4 == 1, n4                                    # only the new word
_, _, n5, _ = check_model(run(prog), st, chash=b'a different checker')
assert n5 == 5, n5                                    # a new checker re-checks everything

# ---- incremental results == from-scratch results, over random edit histories ---
# Programs are built from words that pass all three laws (each is ( n -- n )),
# so most edits are re-checkable; each history makes small edits to one program.
rng = random.Random(3)
NAMES = [c + c for c in 'ghijklmnopqrstuvwxyz']
LOOP = '  :dd _ ;  :ww ([ a n -- a | dec 1 ]) " Udd " { N* } $00000001 - Jww ;'

def body(defined):
    """A random body with effect ( n -- n ), so every program passes all laws."""
    choices = [lambda: '" N*', lambda: '%s +' % hx(rng.randint(0, 255)),
               lambda: '%s L^ %s L&' % hx(rng.randint(0, 255), rng.randint(0, 255)),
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
# ---- Law 4 in certificates: citations, memory, the store file ----------------
import os, tempfile
from merkle import witnesses
from range_check import check as l4, RangeLawError
MEMSRC = '$00000003 $00002000 ! ([ @$2000:..9 @$2000:=3 ])  :pp ([ x -- y ]) " + ;  :rd ([ -- v ]) $00002000 @ ;' \
         '  :dd _ ;  :lp ([ n -- | dec 1 ]) " Udd $00000001 - Jlp ;  :uu ([ -- w ]) rd pp ;'
st = Store()
hs, certs, n, obl = check_model(run(MEMSRC), st)
byname = {label: certs[w['key']] for w in from_log(run(MEMSRC)) for label in [w['name']]}
assert byname['rd']['cites']['memory'] is not None, 'reading a memory cell cites the memory rules'
assert byname['pp']['cites']['memory'] is None, 'a word that touches no memory cites none'
assert byname['uu']['cites']['memory'] is not None, 'a caller of a memory reader rests on memory too'
assert ('Law 3: measure', 'dec 1') in byname['lp']['cites']['witnesses']
assert byname['uu']['cites']['callees'] == sorted([byname['rd']['hash'], byname['pp']['hash']])
assert byname['rd']['range']['outs'] == [(0, 9, 0)], byname['rd']['range']
assert witnesses(' n:..4 a:cell -- y:1..2 | rec 5 dec 1 A:cell a:keep ') == [
    ('Law 4: input rule', 'n:..4'), ('Law 4: input rule', 'a:cell'), ('Law 4: output rule', 'y:1..2'),
    ('Law 2 and Law 3: recursion bound', 'rec 5'), ('Law 3: measure', 'dec 1'),
    ('Law 4: rule on A', 'A:cell'), ('Law 4: leaves A unchanged', 'a:keep')]
# the same build twice: nothing re-checked, and the saved stores are byte-identical
d = tempfile.mkdtemp()
st.save(d + '/a.store')
_, _, n2, _ = check_model(run(MEMSRC), st)
st.save(d + '/b.store')
assert n2 == 0 and open(d + '/a.store').read() == open(d + '/b.store').read()
# a store loaded from its file gives the same certificates and needs no checks
st2 = Store.load(d + '/a.store')
hs3, certs3, n3, _ = check_model(run(MEMSRC), st2)
assert n3 == 0 and certs3 == certs, 'a loaded store must reproduce every certificate'
# changing a memory rule re-checks only the words that rest on memory: rd and its caller uu
_, certs4, n4, _ = check_model(run(MEMSRC.replace('@$2000:..9', '@$2000:..7')), st)
assert n4 == 2, n4
assert [c for c in certs4.values() if c['range'].get('outs') == [(0, 7, 0)]], 'rd now reads ..7'
# a memory change that breaks a reused word's check is still caught: pp + rd stays a cell,
# but a word storing into $2000 must keep its rule
bad = MEMSRC + '  :ww ([ -- ]) rd $00000004 + $00002000 ! ;'
try: check_model(run(bad), st); raise AssertionError('store out of the rule accepted')
except RangeLawError as ex: assert 'invariant' in str(ex), ex
# a starting value that memory does not hold is refused, as in the full check
try: check_model(run(MEMSRC.replace('$00000003 $00002000 !', '$00000004 $00002000 !')), Store()); raise AssertionError
except RangeLawError as ex: assert 'declared to start at 3' in str(ex), ex

# ---- Law 4: incremental == from scratch over random programs with memory --------
def body4(defined):
    choices = [lambda: '" N* $000000OO L&', lambda: '%s +' % hx(rng.randint(0, 9)), lambda: '_ $00002000 @',
               lambda: '%s L&' % hx(rng.randint(0, 255)), lambda: '" $00000009 L& $00002000 ! $00002000 @ +']
    if defined:
        choices += [lambda: rng.choice(defined), lambda: '%s %s' % (rng.choice(defined), rng.choice(defined))]
    return rng.choice(choices)()
law4_runs = 0
for trial in range(60):
    store = Store()
    words, defined, bound = [], [], 9
    for i in range(rng.randint(3, 7)):
        n = NAMES[i]; words.append((n, body4(defined))); defined.append(n)
    for step in range(5):
        if step:
            r = rng.random()
            if r < .5:
                k = rng.randrange(len(words)); words[k] = (words[k][0], body4([x for x, _ in words[:k]]))
            elif r < .75: bound = rng.choice([9, 15, 255])          # change the memory rule
            elif len(words) < len(NAMES) - 1:
                n = NAMES[len(words)]; words.append((n, body4([x for x, _ in words])))
        src = '$00000003 $00002000 ! ([ @$2000:..%d @$2000:=3 ])  ' % bound + \
              '  '.join(':%s ([ n -- m ]) %s ;' % (n, b) for n, b in words)
        h = run(src)
        try: f4 = ('ok', l4(h)[0])
        except (StackLawError, DepthLawError, TermLawError, RangeLawError) as ex: f4 = ('err', type(ex).__name__)
        try:
            hs, certs, n, obl = check_model(h, store); i4 = ('ok', certs)
        except (StackLawError, DepthLawError, TermLawError, RangeLawError) as ex: i4 = ('err', type(ex).__name__)
        assert f4[0] == i4[0], (src, f4, i4[0])
        if f4[0] == 'ok':
            by_label = {label(w): certs[w['key']] for w in from_log(h)}
            for k, v in f4[1].items():
                got = by_label[v['name']]['range']
                want = None if v['outs'] is None else [(x.lo, x.hi, x.tz) for x in v['outs']]
                assert got['checked'] == v['checked'] and got.get('outs') == want, (src, k, got, v)
            law4_runs += 1
        else:
            assert f4 == i4, (src, f4, i4)
print('merkle: Law 4 certificates match from-scratch checks on %d builds; '
      'citations, memory re-checks and the store file behave' % law4_runs)
# a certificate rests on the declaration as the table reads it: redefining a
# RANGE the word uses makes it checked again, though its text is the same (review 2026-12-23)
_st = Store()
_src = ':aa ([ x:sh -- y ]) $00000001 + ;'
_, _, n1, _ = check_model(run('([ range sh 0..31 ]) ' + _src), _st)
_, _, n2, _ = check_model(run('([ range sh 0..31 ]) ' + _src), _st)
_, _, n3, _ = check_model(run('([ range sh 0..15 ]) ' + _src), _st)
assert n1 == 1 and n2 == 0 and n3 == 1, (n1, n2, n3)
print('merkle: identity properties hold; incremental == from-scratch on %d programs; '
      'after the first build, %d of %d word checks were reused from certificates'
      % (agree, saved, total))
