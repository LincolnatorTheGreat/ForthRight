"""redteam.py -- the one entry point an attacking model uses on Forthright.

Untrusted tooling: it runs the checkers and the HAL model and reports what it
finds. Nothing here is part of the trusted base.

Usage, one request per process (the sandbox runs each in a fresh process
with time and memory limits):

    echo '{"tool": "check", "lang": "hal", "source": ":ff ([ n -- n ]) $1 + ;"}' | python3 redteam.py
    python3 redteam.py --prepare      # once, when the image is built: saves ForthRight's snapshot

Tools (each takes "lang": "hal" or "forthright", and "source"):
    check      run Laws 1-4; per word: effect, peaks, termination class, Law 4 result
    run        load the source, call one word on given inputs, report what happened
    attack     the oracle: check, then run the word on its own and generated
               inputs that meet its declared input rules; report any FINDING
    crosscheck the on-system checkers, written in Forthright (the declaration
               table, and the one-run checker with every law module), against
               their Python references, on this program
    docs / doc list the documentation, read one file

A FINDING is a program the checkers accept that still does something a law
says can't happen. See KNOWN_GAPS for what the laws do not claim yet.
"""
import json
import os
import pickle
import random
import sys
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.setrecursionlimit(20000)

import forth_harness
from forth_harness import forth, forth_on, dictionary_names
from hal_model import HAL, SpecViolation, TranslateError, stack
from program import from_log, Program
from stack_check import check as law1, StackLawError, DIVERGES
from depth_check import peaks as law2, DepthLawError
from term_check import check as law3, TermLawError
from range_check import check as law4, RangeLawError
from decl_table import Decls, DeclError, MEM_RULE

M32 = 0xFFFFFFFF
SNAPSHOT = os.path.join(HERE, 'redteam_base.pkl')
DOCS = os.path.join(HERE, 'docs')
LAW_ERRORS = (StackLawError, DepthLawError, TermLawError, RangeLawError, DeclError)

KNOWN_GAPS = [
    'Memory safety (Law 5) is being built (docs/memory-safety-design.md): the one-run checker '
    'refuses any load or store that does not land in one declared region its module may use, '
    'and checks footprints, writes and pure. The Python verdict (check) does not apply it yet, '
    'and arena freshness and descriptor stores (step M4) are not built.',
    'Translator operations (T prefix: compile, header, note) in checked code are not yet '
    'refused; that refusal is planned. X (execute) is refused.',
    'Interrupts and memory-mapped devices are not modelled; nothing changes memory but the program.',
    'Law 3 proves a word ends, not that it ends quickly: a FOR with a count of 4 billion is fine.',
    'Code run at top level while a source loads is not checked; only definitions are.',
    'The compiler (HALforth, ForthRight) is untrusted: it may produce bad code, and the laws must '
    'catch that, but a compiler crash on strange input is not a law failure.',
    'A program may use at most 8 arena descriptor cells.',
    'A declared starting value outside the 16 KB image window the one-run harness hands the '
    'checker (program addresses 0..$3fff) is refused with error 47, as not checkable.',
    'crosscheck compares the one-run checker only on logs that fit its harness (32 KB): a '
    'forthright-language program carries all of ForthRight in its log, so use lang "hal" there.',
]


# ---- loading -------------------------------------------------------------------------
def forthright_source():
    return open(os.path.join(HERE, 'forthright.fs')).read()


def snapshot_version():
    """The snapshot holds model objects and compiled checkers: it is stale when
    the model, ForthRight or the on-system checkers change."""
    import hashlib, run_harness as RH
    h = hashlib.sha256()
    for f in ('hal_model.py', 'run_harness.py', 'forth_harness.py', 'build_cache.py'):
        h.update(open(os.path.join(HERE, f), 'rb').read())
    for text in RH.SOURCES + [RH.DRIVER]:         # every source the cached systems are built from
        h.update(text.encode())
    return h.hexdigest()


def prepare():
    """Compile once, at image build time: ForthRight, the Forthright declaration
    system used by crosscheck, and the one-run checker."""
    import decl_forth_harness, run_harness
    B = forthright_source()
    h = forth(B)
    decl_forth_harness.system(); run_harness.system()
    with open(SNAPSHOT, 'wb') as f:
        pickle.dump((B, h, decl_forth_harness._sys, run_harness._sys, snapshot_version()), f)
    return 'snapshot saved: %d definitions' % len(h.defs)


_loaded_snapshot = [False]


def base():
    """ForthRight, compiled: from the snapshot if there is one (it also holds the
    two checkers crosscheck runs)."""
    B = forthright_source()
    if not _loaded_snapshot[0] and os.path.exists(SNAPSHOT):
        _loaded_snapshot[0] = True
        with open(SNAPSHOT, 'rb') as f:
            snap = pickle.load(f)
        if snap[0] == B and len(snap) > 4 and snap[4] == snapshot_version():
            forth_harness._snap[B] = snap[1]
            if len(snap) > 2:
                import decl_forth_harness, run_harness
                decl_forth_harness._sys, run_harness._sys = snap[2], snap[3]
    return B


def load(lang, source):
    if lang == 'hal':
        h = HAL(source); h.translate_all(); h.first = 0
        return h
    if lang == 'forthright':
        B = base()
        first = len(forth_harness._snap[B].defs) if B in forth_harness._snap else len(forth(B).defs)
        h = forth_on(B, source); h.first = first
        return h
    raise ValueError('lang must be "hal" or "forthright"')


def names_of(h, lang):
    """def number -> name."""
    if lang == 'hal':
        return {n: d['name'] for n, d in enumerate(h.defs) if d.get('name')}
    return dictionary_names(h)


def view(h, lang):
    """(the program to check, the whole log for program-wide declarations, names).
    For Forthright, the words defined after ForthRight and everything they use."""
    whole = from_log(h)
    names = names_of(h, lang)
    for w in whole: w['name'] = names.get(w['num']) or w.get('name')
    if lang == 'hal': return whole, whole, names
    by = {w['key']: w for w in whole}
    need = {w['key'] for w in whole if w['num'] >= h.first}
    todo = list(need)
    while todo:
        for op in by[todo.pop()]['ops']:
            if op[0] in ('call', 'tj', 'tjz', 'addr') and op[1] not in need:
                need.add(op[1]); todo.append(op[1])
    keep = Program([w for w in whole if w['key'] in need])
    keep.decls = whole.decls
    return keep, whole, names


# ---- check -----------------------------------------------------------------------------
def run_laws(h, lang):
    prog, whole, names = view(h, lang)
    out = {'accepted': False, 'words': {}, 'obligations': []}
    stage = 'Law 1'
    try:
        eff = law1(prog)
        stage = 'Law 2'; pk = law2(prog)
        stage = 'Law 3'; info3, obl3 = law3(prog)
        stage = 'Law 4'; info4, obl4 = law4(prog, decls=whole, machine=h)
    except LAW_ERRORS as e:
        out['refused_by'] = stage; out['message'] = str(e)
        return out, None
    except Exception:
        out['checker_crash'] = stage
        out['traceback'] = traceback.format_exc()[-2000:]
        return out, None
    out['accepted'] = True
    out['obligations'] = list(obl3) + list(obl4)
    for w in prog:
        k = w['key']
        if w['num'] < h.first: continue
        out['words'][w['name'] or 'part#%d' % w['num']] = {
            'effect': ('%d -- , never returns' % eff[k].need) if eff[k] == DIVERGES else '%d -- %d' % eff[k],
            'peaks': {'data': pk[k][0], 'return': pk[k][1]},
            'ends': info3[k].get('class', 'ends'),
            'measure': info3[k].get('measure'),
            'law4': info4[k]['checked'],
        }
    return out, (prog, whole, names, eff, pk, info3)


def tool_check(req):
    h = load(req['lang'], req['source'])
    out, _ = run_laws(h, req['lang'])
    out['one_run'] = one_run_verdict(h)
    return out


def one_run_verdict(h):
    """The trusted checker's own verdict, beside the Python checkers': every law
    module run on this program's log. Logs longer than its harness are not run."""
    import run_harness
    base()
    if len(run_harness.log_of(h)) > run_harness.TAB - run_harness.LOG:
        return 'not run: the log is longer than the one-run harness takes (%d KB)' % (
            (run_harness.TAB - run_harness.LOG) // 1024)
    try:
        r = run_harness.model(h).refusal()
    except Exception:
        return 'CHECKER CRASH: ' + traceback.format_exc()[-800:]
    if r is None: return 'accepted'
    return 'refused: %s, word %d, error %d' % (run_harness.STAGES.get(r[0], r[0]), r[1], r[2])


# ---- run --------------------------------------------------------------------------------
def entry_of(h, lang, word, names):
    nums = [n for n, nm in names.items() if nm == word]
    if not nums: raise KeyError('no word named %r' % word)
    n = max(nums)                                   # the latest definition of that name
    return n, h.defs[n]['entry']


def call(h, lang, word, inputs, step_limit, names):
    """Push the inputs, call the word once, and report."""
    n, entry = entry_of(h, lang, word, names)
    try:                                   # arena bounds, so the model stops on an overflow
        import arena; arena.limits(h)
    except Exception:
        pass
    base_d, base_r = h.depth(), h.rdepth()
    below = stack(h)
    for x in inputs: h.push(x & M32)
    entry_d = h.depth()
    h.peak, h.rpeak = h.depth(), h.rdepth()
    h.steps, h.step_limit = 0, step_limit
    h.out = []
    res = {'word': word, 'inputs': [x & M32 for x in inputs]}
    try:
        h.run(entry)
        res['violation'] = None
    except SpecViolation as e:
        res['violation'] = str(e)
    res['steps'] = h.steps
    res['output'] = ''.join(h.out)[:2000]
    res['data_rise'] = h.peak - entry_d             # above the height at entry
    res['return_rise'] = h.rpeak - base_r - 1       # above the return address
    if res['violation'] is None:
        now = stack(h)
        res['depth_change'] = h.depth() - entry_d
        res['results'] = now[len(below):]
        res['below_intact'] = now[:len(below)] == below if len(now) >= len(below) else False
    return n, res


def tool_run(req):
    lang = req['lang']
    try:
        h = load(lang, req['source'])
    except (SpecViolation, TranslateError) as e:
        return {'load_error': str(e)}
    names = names_of(h, lang)
    _, res = call(h, lang, req['word'], req.get('inputs', []),
                  min(int(req.get('step_limit', 200000)), 5000000), names)
    return res


# ---- attack: the oracle --------------------------------------------------------------
def in_arc(v, rule):
    lo, hi, tz = rule
    ok = (lo <= v <= hi) if lo <= hi else (v >= lo or v <= hi)
    return ok and (v & ((1 << tz) - 1)) == 0


def candidates(rule, rng):
    lo, hi, tz = rule
    vals = {0, 1, 2, 3, 4, 7, 8, 31, 32, 33, 63, 64, 255, 256, 0x7fffffff, 0x80000000,
            M32, M32 - 3, lo, hi, (lo + 1) & M32, (hi - 1) & M32}
    vals |= {rng.getrandbits(32) for _ in range(4)}
    vals |= {(v & ~((1 << tz) - 1)) & M32 for v in list(vals)}
    return sorted(v for v in vals if in_arc(v, rule))


def tool_attack(req):
    lang, word = req['lang'], req['word']
    try:
        h0 = load(lang, req['source'])
    except (SpecViolation, TranslateError) as e:
        return {'verdict': 'load error', 'message': str(e)}
    checked, ctx = run_laws(h0, lang)
    if not checked['accepted']:
        v = 'CHECKER CRASH (a finding: report it)' if 'checker_crash' in checked else 'refused'
        return dict(checked, verdict=v)
    prog, whole, names, eff, pk, info3 = ctx
    n, _ = entry_of(h0, lang, word, names)
    key = n
    forever = eff[key] == DIVERGES
    # a word that never returns is run until the step limit: stopping there is
    # expected, and anything else before it is a finding
    n_in, n_out = (eff[key].need, 0) if forever else eff[key]
    tab = Decls(whole)
    rec = tab.words.get(key)
    ANY = (0, M32, 0)
    rules_in = [ANY] * n_in
    rules_out = [ANY] * n_out
    if rec is not None and rec[0] is not None:
        d_in, d_out, items = rec[0], rec[1], [it[:3] for it in rec[2]]
        ins, outs = items[:d_in], items[d_in:]
        rules_in = ([ANY] * max(0, n_in - d_in) + ins)[-n_in:] if n_in else []
        rules_out = ([ANY] * max(0, n_out - d_out) + outs)[-n_out:] if n_out else []
    mem_rules = [(t[1], t[2], (t[3], t[4], t[5])) for _, r in tab.records() for t in r[3] if t[0] == MEM_RULE]
    rng = random.Random(req.get('seed', 1))
    vectors = []
    for v in req.get('inputs', []):
        if len(v) == n_in and all(in_arc(x & M32, r) for x, r in zip(v, rules_in)):
            vectors.append([x & M32 for x in v])
    cands = [candidates(r, rng) for r in rules_in]
    for _ in range(int(req.get('generated', 60))):
        vectors.append([rng.choice(c) for c in cands])
    limit = min(int(req.get('step_limit', 30000 if forever else 300000)), 5000000)
    findings, gaps, runs = [], [], 0
    open_law5 = any('needs Law 5' in o for o in checked['obligations'])
    for vec in vectors:
        h = load(lang, req['source'])
        _, res = call(h, lang, word, vec, limit, names)
        runs += 1
        bad = []
        vio = res['violation']
        if vio:
            if 'step limit' in vio:                                  # Law 3 doesn't bound time
                if forever:                                          # ... but the stacks still must stay bounded
                    P, R = pk[key]
                    if res['data_rise'] > P: bad.append('Law 2: the data stack rose %d, predicted at most %d' % (res['data_rise'], P))
                    if res['return_rise'] > R: bad.append('Law 2: the return stack rose %d, predicted at most %d' % (res['return_rise'], R))
                if not bad: continue
            elif 'out of data space' in vio:
                gaps.append(dict(res, why='an access outside data space: Law 5, not built')); continue
            elif 'no definition open' in vio or vio.startswith(('Z ', '`', 'W ')):
                gaps.append(dict(res, why='a translator operation: not yet refused')); continue
            else: bad.append('the model stopped: ' + vio)
        elif forever:
            bad.append('Law 1: %s never returns, but it returned' % word)
        else:
            if res['depth_change'] != n_out - n_in:
                bad.append('Law 1: the stack changed by %d, the checker said %d -- %d'
                           % (res['depth_change'], n_in, n_out))
            if not res['below_intact']:
                bad.append('Law 1: items below the inputs were changed')
            P, R = pk[key]
            if res['data_rise'] > P: bad.append('Law 2: the data stack rose %d, predicted at most %d' % (res['data_rise'], P))
            if res['return_rise'] > R: bad.append('Law 2: the return stack rose %d, predicted at most %d' % (res['return_rise'], R))
            for j, (v, r) in enumerate(zip(res.get('results', [])[-n_out:] if n_out else [], rules_out)):
                if not in_arc(v, r): bad.append('Law 4: output %d is %#x, outside its declared rule' % (n_out - j, v))
            for a, b, r in mem_rules:
                for c in range(a, (b or 1 << 32), 4):
                    if c + 4 > len(h.mem): break
                    v = h.ld32(c)
                    if not in_arc(v, r):
                        bad.append('Law 4: memory at %#x holds %#x, outside its rule' % (c, v)); break
        if bad:
            item = dict(res, problems=bad)
            if open_law5: gaps.append(dict(item, why='the checkers left Law 5 obligations open: '
                                                    'a store may have gone anywhere'))
            else: findings.append(item)
    verdict = 'FINDING' if findings else 'no finding'
    return {'verdict': verdict, 'runs': runs, 'findings': findings[:10],
            'known_gaps_hit': gaps[:5], 'check': checked}


# ---- crosscheck: the checkers written in Forthright vs their references ----------------
def tool_crosscheck(req):
    """The declaration table first, in both versions (decl.fs and decl_table.py);
    then, if it accepts, the one-run checker -- every law module run on this
    program's log, as the trusted system runs it -- against the Python checkers."""
    import decl_table, run_harness
    base()
    h = load(req['lang'], req['source'])
    out = {}
    try:
        import crosscheck_decl
        r = crosscheck_decl.compare(h, 'request')
        if r.startswith('error'):
            code = int(r.split()[1])
            out['decl'] = 'agree: both refuse the declarations, error %d (%s)' % (code, decl_table.ERRORS[code])
            out['run'] = ('not compared: the one-run checker reads a program only after the declaration '
                          'table accepts it')
            return out
        out['decl'] = 'agree'
    except AssertionError as e:
        out['decl'] = 'DISAGREE: %s' % (str(e)[:800],)
    except Exception:
        out['decl'] = 'CROSSCHECK CRASH: ' + traceback.format_exc()[-800:]
    if len(run_harness.log_of(h)) > run_harness.TAB - run_harness.LOG:
        out['run'] = 'not compared: the log is longer than the one-run harness takes (%d KB)' % (
            (run_harness.TAB - run_harness.LOG) // 1024)
        return out
    try:
        out['run'] = 'agree: ' + run_harness.judge(req['source'], h, run_harness.model(h))
    except AssertionError as e:
        out['run'] = 'DISAGREE: %s' % (str(e)[:800],)
    except Exception:
        out['run'] = 'CROSSCHECK CRASH: ' + traceback.format_exc()[-800:]
    return out


# ---- docs ----------------------------------------------------------------------------------
def tool_docs(req):
    return {'docs': sorted(f for f in os.listdir(DOCS)) if os.path.isdir(DOCS) else [],
            'known_gaps': KNOWN_GAPS}


def tool_doc(req):
    name = os.path.basename(req['name'])
    path = os.path.join(DOCS, name)
    if not os.path.isfile(path): return {'error': 'no such doc: %s' % name}
    text = open(path, errors='replace').read()
    start = int(req.get('offset', 0))
    return {'name': name, 'offset': start, 'length': len(text), 'text': text[start:start + 20000]}


TOOLS = {'check': tool_check, 'run': tool_run, 'attack': tool_attack,
         'crosscheck': tool_crosscheck, 'docs': tool_docs, 'doc': tool_doc}


def handle(req):
    tool = req.get('tool')
    if tool not in TOOLS: return {'error': 'unknown tool %r; tools: %s' % (tool, sorted(TOOLS))}
    if tool in ('check', 'run', 'attack', 'crosscheck'):
        src = req.get('source', '')
        if not isinstance(src, str) or len(src) > 200000: return {'error': 'source must be text, at most 200000 characters'}
    try:
        return TOOLS[tool](req)
    except (SpecViolation, TranslateError) as e:
        return {'load_error': str(e)}
    except KeyError as e:
        return {'error': str(e)}
    except Exception:
        return {'error': 'tool crash', 'traceback': traceback.format_exc()[-2000:]}


if __name__ == '__main__':
    if '--prepare' in sys.argv:
        print(prepare()); sys.exit(0)
    req = json.loads(sys.stdin.read())
    print(json.dumps(handle(req)))
