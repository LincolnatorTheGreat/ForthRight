"""Memory safety (Law 5), the Python oracle for mem.fs. See
memory-safety-design.md.

M1 (2026-12-24): gather, from the emission log, the regions, their owners
and each module's imports. Nothing is refused yet but a full table or a log
whose module marks don't nest (codes 33-37, as mem.fs).

Modules are numbered by their module marks in the log, from 1; 0 is
everything outside every module. A region, @first..last:kind, is owned by
the innermost module open where the log has it, belongs to the definition
just before it, and is exported when that definition is.
"""
from decl_table import Table, is_range, LOG_DEF, LOG_NOTE, LOG_LIT, LOG_END, REGION, IMPORT, REEXPORT

MODULE, END_MODULE, EXPORT = 12, 13, 14
CAPS = dict(defs=1024, regions=256, imports=128, modules=255)
ERRORS = {33: 'more regions than the table holds', 34: 'more modules than the table holds',
          35: 'more imports than the table holds', 36: 'more definitions than the table holds',
          37: 'end-module with no module open, or more than 32 open'}


class MemError(Exception):
    def __init__(self, code, at):
        self.code, self.at = code, at
        Exception.__init__(self, '%s (log cell %d)' % (ERRORS[code], at))


class Layout:
    """mod: {def number: module}; regions: [[start, end, kind, owner, def, exported]];
    imports: [(module, imported, reexport)]; up: {module: the module it is inside}."""
    def __init__(self):
        self.mod, self.regions, self.imports, self.up = {}, [], [], {0: 0}

    @property
    def nmods(self): return len(self.up) - 1


def gather(cells, table=None, caps=CAPS):
    """-> Layout; raises MemError for the first error in log order."""
    t = table or Table(cells)
    L, opens, cur, last, k, i = Layout(), [], None, -1, 0, 0
    top = lambda: opens[-1] if opens else 0
    while i < len(cells):
        c = cells[i]; kind, pay = c >> 28, c & 0x0FFFFFFF
        if kind == LOG_DEF:
            cur = last = pay & 0xFFFFF
            if last >= caps['defs']: raise MemError(36, i)
            L.mod[last] = top()
        elif kind == LOG_END: cur = None
        elif kind == LOG_LIT: i += 1
        elif kind == LOG_NOTE:
            b = b''.join(x.to_bytes(4, 'little') for x in cells[i + 1:i + 1 + (pay + 3) // 4])
            text = b[:pay].decode('latin-1')
            if cur is None and not is_range(text) and k < len(t.pw):
                for tag in t.pw[k][3]:
                    key = tag[0]
                    if key == MODULE:
                        if len(opens) >= 32: raise MemError(37, i)
                        if L.nmods >= caps['modules']: raise MemError(34, i)
                        m = L.nmods + 1; L.up[m] = top(); opens.append(m)
                    elif key == END_MODULE:
                        if not opens: raise MemError(37, i)
                        opens.pop()
                    elif key == EXPORT:
                        for r in reversed(L.regions):
                            if r[4] != last: break
                            r[5] = 1
                    elif key == REGION:
                        if len(L.regions) >= caps['regions']: raise MemError(33, i)
                        L.regions.append([tag[1], tag[2], tag[3], top(), last, 0])
                    elif key in (IMPORT, REEXPORT):
                        if len(L.imports) >= caps['imports']: raise MemError(35, i)
                        L.imports.append((top(), tag[1], int(key == REEXPORT)))
                k += 1
            i += (pay + 3) // 4
        i += 1
    return L
