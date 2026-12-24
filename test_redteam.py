"""Tests for redteam.py: each tool answers, and the oracle really reports a
soundness bug when a checker is made to accept something it shouldn't."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import redteam as rt

def q(**r): return rt.handle(r)

assert q(tool='check', lang='hal', source=':ff ([ n -- n ]) $00000001 + ;')['accepted']
assert q(tool='check', lang='hal', source=':ss ([ x u -- y ]) L< ;')['refused_by'] == 'Law 4'
assert q(tool='run', lang='forthright', word='sq', source=': sq ([ n -- n ]) dup * ;', inputs=[7])['results'] == [49]
assert q(tool='attack', lang='hal', word='ss', source=':ss ([ x u:..31 -- y ]) L< ;')['verdict'] == 'no finding'
a = q(tool='attack', lang='hal', word='pp', source=':pp ([ x a:cell -- ]) ! ;')
assert a['verdict'] == 'no finding' and a['known_gaps_hit'], a        # Law 5's gap, not a finding
assert q(tool='crosscheck', lang='hal', source=':ff ([ n -- n ]) $00000001 + ;  :gg ff ff ;') ['run'].startswith('agree')
assert q(tool='nope')['error'].startswith('unknown tool')

# plant a bug: Law 4 accepts every word. The oracle must then report the bad shift.
real = rt.law4
rt.law4 = lambda prog, decls=None, machine=None: ({w['key']: {'checked': 'any input'} for w in prog}, [])
try:
    a = q(tool='attack', lang='hal', word='ss', source=':ss ([ x u -- y ]) L< ;')
    assert a['verdict'] == 'FINDING' and 'shift amount' in a['findings'][0]['problems'][0], a
finally:
    rt.law4 = real
# plant another: Law 2 predicts no stack use at all
real2 = rt.law2
rt.law2 = lambda prog: {w['key']: (0, 0) for w in prog}
try:
    a = q(tool='attack', lang='hal', word='ff', source=':ff ([ n -- n n ]) " ;')
    assert a['verdict'] == 'FINDING' and 'Law 2' in a['findings'][0]['problems'][0], a
finally:
    rt.law2 = real2
# the issues from red-team run 1
r = q(tool='check', lang='hal', source=':fg ([ -- | forever ]) _ " Jfg ;')                  # 2
assert r['refused_by'] == 'Law 1' and 'body needs 2' in r['message'], r
r = q(tool='check', lang='forthright', source='([ @$10c..$10f:cell @$10c:=0 ]) : g ([ -- n ]) $10c @ @ ;')  # 3
assert r['refused_by'] == 'Law 4' and 'declared to start at 0' in r['message'], r
r = q(tool='crosscheck', lang='hal', source=':a3 ([ a - - b ]) _ _ ;')                          # 4
assert r['decl'].startswith('agree: both refuse') and 'unknown tag' in r['decl'] and r['run'].startswith('not compared'), r
r = q(tool='crosscheck', lang='hal', source=':fg ([ a -- | forever ]) " _ Jfg ;  :cc ([ x -- | forever ]) fg ;')
assert r['decl'] == 'agree' and r['run'].startswith('agree'), r
# a word that never returns is attacked too: run up to the step limit
a = q(tool='attack', lang='hal', word='fg', source=':fg ([ a b -- | forever ]) % % Jfg ;')
assert a['verdict'] == 'no finding' and a['runs'] > 0, a
real = rt.law4                                    # plant a bug: Law 4 accepts the bad shift in a forever loop
rt.law4 = lambda prog, decls=None, machine=None: ({w['key']: {'checked': 'any input'} for w in prog}, [])
try:
    a = q(tool='attack', lang='hal', word='fg', source=':fg ([ x u -- | forever ]) O O L< _ Jfg ;')
    assert a['verdict'] == 'FINDING' and 'shift amount' in a['findings'][0]['problems'][0], a
finally:
    rt.law4 = real
# issue #5: rec N's bound must be on the input, so attack can't reach past it
src5 = ':oo ([ a -- a ]) _ #01 ;\n:aa ([ n -- n! | rec 5 dec 1 ]) " Uoo " #01 - aa N* ;\n'
r = q(tool='check', lang='hal', source=src5)
assert r['refused_by'] == 'Law 4' and 'rec 5 holds only if input 1 is at most 4' in r['message'], r
a = q(tool='attack', lang='hal', word='aa', source=src5.replace('n -- n!', 'n:..4 -- n!'), inputs=[[4], [0]])
assert a['verdict'] == 'no finding', a
# issue #6: control bytes are not spaces, in any of the three parsers
r = q(tool='crosscheck', lang='hal', source=':aa ([ a\x0bb -- c ]) + ;')
assert r['decl'] == 'agree' and r['run'].startswith('agree: Stack effects both refuse'), r
r = q(tool='crosscheck', lang='hal', source=':aa ([ a\x0bb -- c ]) _ $00000001 ;')
assert r['decl'] == 'agree' and r['run'] == 'agree: agree', r
r = q(tool='crosscheck', lang='hal', source=':aa ([ a\x0b-- b ]) + ;')          # issue #6, shape 2
assert r['decl'].startswith('agree: both refuse') and 'error 14' in r['decl'], r
r = q(tool='crosscheck', lang='hal', source=':aa ([ x\x0by -- ]) _ ;')   # shape 3
assert r['decl'] == 'agree' and r['run'] == 'agree: agree', r
assert q(tool='check', lang='hal', source=':aa ([ x\x0by -- ]) _ ;')['accepted']
assert 'declared ( 1 -- 1 ) but body does ( 2 -- 1 )' in q(tool='check', lang='hal', source=':aa ([ a\x0bb -- c ]) + ;')['message']
# issue #7: may-end and forever excuse loops, not recursion; rec N is proven for every class
for src7 in [':ff ([ -- | forever rec 2 ]) ff ff Jff ;\n',
             ':ff ([ n -- | forever rec 3 ]) " ff $00000001 - Jff ;\n',
             ':ex ([ n -- ]) _ ; :mn ([ n -- | may-end rec 3 ]) " Uex #01 - mn ;',
             ':mn ([ n -- | may-end rec 1 ]) " mn #01 - mn ;']:
    r = q(tool='check', lang='hal', source=src7)
    assert r['refused_by'] == 'Law 3' and 'recursion' in r['message'], (src7, r)
ok7 = ':ex ([ n -- ]) _ ; :mn ([ n:..2 -- | may-end rec 3 dec 1 ]) " Uex #01 - mn ;'
assert q(tool='check', lang='hal', source=ok7)['accepted']
assert q(tool='attack', lang='hal', word='mn', source=ok7, generated=10, step_limit=20000)['verdict'] == 'no finding'
assert q(tool='check', lang='hal', source=':lp ([ -- | forever ]) Jlp ;')['accepted']   # a plain loop still may run forever
# issue #8: a span of billions of cells is checked as a span, never cell by cell
for src8, want in [('([ @$7ffc..$fff07fff:0..0 @$7ffc..$fff07fff:=0 ])\n:s ([ -- ]) 1 $7ffc ! ;\n', 'declared to start at 0'),
                   ('([ @$7ffc..$fff07fff:0..0 ])\n:s ([ -- ]) ;\n', 'no starting value'),
                   ('([ @$7ffc..$fff07fff:=0 @$7ffc..$8003:=1 ])\n:s ([ -- ]) ;\n', 'two starting values')]:
    r = q(tool='check', lang='forthright', source=src8)
    assert r['refused_by'] == 'Law 4' and want in r['message'], (src8, r)
print('redteam: every tool answers; planted checker bugs are reported as findings')
