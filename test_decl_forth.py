"""decl.fs and parts.fs, the declaration table and part grouping in Forthright:
they pass Laws 1-4 themselves, and agree with decl_table.py and parts.py on
spot checks (crosscheck_decl.py and crosscheck_parts.py do more)."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
from forth_harness import forth_on, dictionary_names
from program import from_log, Program
from stack_check import check as l1
from depth_check import peaks as l2
from term_check import check as l3
from range_check import check as l4
from hal_model import run
from crosscheck_decl import compare

B = open(_HERE + '/forthright.fs').read()
h = forth_on(B, open(_HERE + '/decl.fs').read() + open(_HERE + '/parts.fs').read())
prog = from_log(h); names = dictionary_names(h)
by = {w['key']: w for w in prog}
need = {w['key'] for w in prog if names.get(w['num']) in ('decl-table', 'part-table')}; todo = list(need)
while todo:                                   # decl-table and everything it can reach
    for op in by[todo.pop()]['ops']:
        if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need: need.add(op[1]); todo.append(op[1])
keep = Program([w for w in prog if w['key'] in need]); keep.decls = prog.decls
for w in keep: w['name'] = names.get(w['num']) or w['name']
eff = l1(keep); pk = l2(keep); info, obl3 = l3(keep)
assert not obl3, obl3
info4, obl4 = l4(keep, decls=prog)
assert obl4 and all('needs Law 5' in o for o in obl4), obl4[:3]
top = [w['key'] for w in keep if w['name'] == 'decl-table'][0]
ptop = [w['key'] for w in keep if w['name'] == 'part-table'][0]
for src, want in [(':aa ([ x:u8 n:0..31 -- y | rec 3 ]) ; ([ range u8 0..255 ]) ([ @$2000:..9 @$2000:=1 ])', 'ok'),
                  (':aa ([ -- | part ]) ; :bb ([ a:cell -- ]) ;', 'ok'),
                  ('([ range r -10..+10 5..$fffffffa ])', 'error 6'), (':aa ([ -- | rec ]) ;', 'error 8')]:
    assert compare(run(src), src) == want, src
import crosscheck_parts as CP
for src, want in [(':pp ([ | part ]) ; :aa pp ;', 'ok, 1 parts'), (':pp ([ | part ]) ; :aa pp ; :bb pp ;', 'error 2'),
                  (":pp ([ | part ]) ; :aa 'pp _ ;", 'error 3'), (':aa ; :pp ([ | part ]) ;', 'error 1')]:
    assert CP.compare(run(src), src) == want, src
print('decl.fs + parts.fs: %d words pass Laws 1-4 (decl-table needs %d data, %d return cells; '
      'part-table %d, %d; %d stores left for Law 5); spot checks agree'
      % (len(keep), pk[top][0], pk[top][1], pk[ptop][0], pk[ptop][1], len(obl4)))
