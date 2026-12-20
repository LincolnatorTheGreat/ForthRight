"""law3.fs, the Law 3 checker in Forthright: its own words pass Laws 1-4,
and it agrees with term_check.py on hand-written cases covering every rule,
guard and error it can reach (crosscheck_law3.py does random programs)."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from forth_harness import forth_on, dictionary_names
from program import from_log, Program
from stack_check import check as l1
from depth_check import peaks as l2
from term_check import check as l3
from range_check import check as l4
from hal_model import run
import law3_forth_harness as T

# ---- 1. law3.fs passes Laws 1-4 itself ---------------------------------------------
B = open(_HERE + '/forthright.fs').read()
h = forth_on(B, open(_HERE + '/decl.fs').read() + open(_HERE + '/law3.fs').read())
prog = from_log(h); names = dictionary_names(h)
by = {w['key']: w for w in prog}
need = {w['key'] for w in prog if names.get(w['num']) == 'law3'}; todo = list(need)
while todo:                                   # law3 and everything it can reach
    for op in by[todo.pop()]['ops']:
        if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
keep = Program([w for w in prog if w['key'] in need]); keep.decls = prog.decls
for w in keep: w['name'] = names.get(w['num']) or w['name']
eff = l1(keep); pk = l2(keep); info, obl3 = l3(keep)
assert not obl3, obl3
info4, obl4 = l4(keep, decls=prog)
assert all('needs Law 5' in o for o in obl4), [o for o in obl4 if 'needs Law 5' not in o][:3]
top = [w['key'] for w in keep if w['name'] == 'law3'][0]

# ---- 2. hand cases against the prototype ----------------------------------------------
CASES = [':zz $00000000 + ;',
         ':zz ;  :ll ([ n -- n | dec 1 ]) " Uzz $00000001 - Jll ;',
         ':zz ;  :ll ([ n -- n ]) " Uzz $00000001 - Jll ;',
         ':zz ;  :ll ([ n -- n | may-end ]) " Uzz $00000001 - Jll ;',
         ':zz ;  :ff ([ n -- n | dec 1 rec 5 ]) " Uzz $00000001 - ff ;  :gg $00000003 ff ;  :hh $00000009 ff ;',
         ':zz ;  :ff ([ n -- n | dec 1 rec 5 ]) " Uzz $00000001 - ff ;  :gg " + ff ;',
         ':zz ;  :ff ([ n -- n | dec 1 rec 5 ]) " Uzz $00000001 L> ff ;',
         ':zz ;  :ff ([ n -- n | dec 1 rec 40 ]) " Uzz $00000001 L> ff ;',
         ':ee ([ -- | forever ]) Jee ;  :gg ee ;',
         ':ee ([ -- | forever ]) Jee ;  :gg ([ -- | may-end ]) ee ;',
         ':zz ;  :ll ([ n -- n | dec 1 ]) " Uzz " $00000001 - L& Jll ;',
         ':zz ;  :ll ([ n -- n | dec 1 ]) $00000002 O < Uzz $00000002 - Jll ;',
         ':zz ;  :ll ([ n -- n | dec 1 ]) " $00000002 < $00000000 = Uzz $00000002 - Jll ;',
         ':zz ;  :ll ([ n -- n | dec 1 ]) $00000005 Sx $00000005 Sx " Uzz $00000001 - Jll ;',
         ':zz ;  :ll ([ n -- n ]) $00000004 Sx $00000004 Sx " Uzz $00000001 - Jll ;',
         ':aa ([ n -- n | dec 1 ]) Jaa ;',
         ':aa _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ ;',
         ':zz ;  :ff ([ n -- n | rec 5 ]) " Uzz $00000001 - ff ;',
         ':zz ;  :ff ([ n -- n | dec 1 rec 0 ]) " Uzz $00000001 - ff ;',
         ':zz ;  :ff ([ n -- n | dec 1 rec 5 ]) " Uzz $00000001 - ff ;  :gg $00000005 ff ;  :hh $00000004 ff ;',
         ':ee ([ n -- n | forever ]) " Uee ;',
         ':zz ;  :ff ([ n -- n | may-end ]) " Uzz $00000001 - ff ;',
         ':zz ;  :ll ([ n -- n | dec [ n 1 - ] ]) " Uzz $00000001 - Jll ;']
seen = set()
for s in CASES:
    p = run(s); prog = from_log(p); e = l1(prog)
    py, fo = T.python_law3(p, prog), T.forth_law3(p, e)
    assert T.agree(py, fo), (s, py, fo)
    seen.add(py[2][0])
print('law3.fs: %d words pass Laws 1-4 (law3 needs %d data, %d return cells; %d stores left for '
      'Law 5); %d hand cases agree with term_check.py, errors %s'
      % (len(keep), pk[top][0], pk[top][1], len(obl4), len(CASES), sorted(seen - {0})))
