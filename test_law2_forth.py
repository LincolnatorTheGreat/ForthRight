"""law2.fs (the Law 2 checker written in Forthright) is itself checked by the
Python Laws 1-3, and spot-checked against depth_check.py."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from forth_harness import forth_on, forth, dictionary_names
from program import from_log
from stack_check import check as l1
from depth_check import peaks as l2
from term_check import check as l3
from hal_model import run
from law2_forth_harness import forth_law2

B = open(_HERE + '/forthright.fs').read(); L = open(_HERE + '/decl.fs').read() + open(_HERE + '/law2.fs').read()   # law2.fs builds on decl.fs
first = len(forth_on(B, "").defs)
h = forth_on(B, L)
prog = from_log(h)
by_key = {w['key']: w for w in prog}
names = dictionary_names(h)
need = {w['key'] for w in prog if names.get(w['num']) == 'law2'}; todo = list(need)   # law2 and all it reaches
while todo:
    for op in by_key[todo.pop()]['ops']:
        if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
mine = [w for w in prog if w['key'] in need]
for w in mine: w['name'] = names.get(w['num'])
eff = l1(mine); pk = l2(mine); info, obl = l3(mine)
assert all(i['finishes'] for i in info.values()) and not obl
named = [w for w in mine if w['num'] >= first and w['name']]
top = {w['name']: pk[w['key']] for w in named}
print('law2.fs: %d words (+ %d helpers) pass Laws 1-3 on themselves; every word finishes; '
      'running the checker needs at most %d data-stack and %d return-stack cells'
      % (len(named), len([w for w in mine if w['num'] >= first]) - len(named), top['law2'][0], top['law2'][1]))
# spot checks against Python
for src in [':ss " N* ; :qq $00000001 $00000002 ss _ _ ;', ':oo _ $00000001 ;  :ff ([ n -- n! | rec 13 ]) " Uoo " $00000001 - ff N* ;', ':tt { Sr } + ;']:
    hp = run(src); p = from_log(hp)
    fo, err = forth_law2(hp, l1(p))
    assert err == (0, None) and {k: fo[k] for k in l2(p)} == l2(p)
print('spot checks agree')
