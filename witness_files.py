"""Run witness.py on the project's own Forthright programs and write the
witnesses it proposes into their source files (untrusted tooling)."""
import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))
import sys
from forth_harness import forth_on, dictionary_names
from program import from_log, Program
from witness import witnesses_for

B = open(_HERE + '/forthright.fs').read()
SEP = '\n( ==== file boundary ==== )\n'


def view_from(roots):
    def view(h):
        prog = from_log(h); names = dictionary_names(h)
        for w in prog: w['name'] = names.get(w['num']) or w['name']
        by = {w['key']: w for w in prog}
        need = {w['key'] for w in prog if w['name'] in roots}; todo = list(need)
        while todo:
            for op in by[todo.pop()]['ops']:
                if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need:
                    need.add(op[1]); todo.append(op[1])
        keep = Program([w for w in prog if w['key'] in need]); keep.decls = prog.decls
        return keep, prog
    return view


def names_of(h):
    prog = from_log(h); names = dictionary_names(h)
    return {w['key']: names[w['num']] for w in prog if w['num'] in names}


def run_on(files, roots):
    texts = [open(f).read() for f in files]
    src = SEP.join(texts)
    new, edits, _ = witnesses_for(src, lambda s: forth_on(B, s), names_of, forth=True,
                                  view=view_from(roots), log=True)
    parts = new.split(SEP)
    assert len(parts) == len(files)
    # program-wide RANGE declarations land at the top: they belong to the first file
    for f, t in zip(files, parts):
        open(f, 'w').write(t)
    return edits


if __name__ == '__main__':
    for files, roots in [(['decl.fs', 'parts.fs'], {'decl-table', 'part-table'}),
                         (['decl.fs', 'law2.fs'], {'law2'})]:
        edits = run_on([_HERE + '/' + f for f in files], roots)
        print(files, len(edits), 'witnesses')
        for e in edits: print('  ', e)
