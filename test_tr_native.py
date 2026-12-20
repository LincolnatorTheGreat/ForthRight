"""The native translator, tr.hal on RISC-V, against the model's translator:
hand cases (results and errors), then whole systems built from source.
Needs a C compiler for rvemu.c; QEMU isn't used here."""
import rvc, tr_native as T
from forth_harness import HALFORTH, PRIMS
import walker_harness as W

if not rvc.available():
    print('tr_native: skipped (no C compiler for rvemu)'); raise SystemExit

OK = ['', '$00000005 $00000007 +', ':aa ([ a -- b ]) $00000001 + ; $00000002 aa', ':aa ;  ( c ) :bb ([ x -- ]) _ ;',
      '#0000000012 #0000000030 N*', ':aa ([ n -- n ]) " Uaa $00000001 - Jaa ;', 'B :aa ; :bb aa ; E bb',
      'B :aa ; B :cc ; E :bb aa cc ; E bb', ':aa { " } _ ;', '([ range xx 0..5 ]) :aa ;', ':ab [ $00000001 Tl ] ;',
      'Td $00000005 Tl $0000003K Th X', '$0000000J $00000001 L<',
      ":aa ; :bb [ 'aa $00000003 Tr ] ;", ':aa ; :bb [ $00000061 Th $00000061 Th ] ;', ':aa Sn Sx Lr C? ;']
ERR = [':aa', ':aa ; :bb [ Td _ ] ;', 'B :aa ;', ':aa ( x ) ([ a ]) ;', ';', ':aa : ;', ':aa [ ; ] ;', 'Sq', '}', ':aa } ;', 'zz', 'a',
       '$0000001', '$0000001x', '#9999999999', ':aa :bb', ':( ;', ':aa ([ x ) ;', ':aa { ;', ':aa Jzq ;', '[', ']',
       'E', ':aa { Jaa ;', '$00000001 Tl', ':aa [ $0000003J Th ] ;', ':aa [ Sr ] ;', 'Sr', ':a', 'aa ;']

for t in OK + ERR:
    r = T.compare(t)
    assert r is None, (t, r)
    assert (T.model(t).err != 0) == (t in ERR), (t, 'the model changed?')

sizes = []
from build_cache import layered
for name, parts in [('HALforth', [HALFORTH + PRIMS]), ('ForthRight', [HALFORTH + PRIMS, W.B]),
                    ('the walker system', [HALFORTH + PRIMS, W.B, W.D, W.A, W.W + W.DRIVER])]:
    r, n, h, dt = T.compare_system(''.join(parts), layered(*parts))
    assert r is None, (name, r)
    sizes.append('%s %d words in %.1fs' % (name, len(h.defs), dt))
# the fixed point: translating its own source natively gives exactly the cross-emitter's code;
# then that self-built translator, alone in code space, builds itself again and the walker system
code, ref, tm = T.self_built()
assert code == ref, 'the native translator does not reproduce its own code'
import rv_emit
from rv32 import assemble
src = ''.join(open(f).read() for f in T.SRC)
n2, emitted = T.translate_gen2(src, (code, ref, tm))
assert n2.err == 0 and emitted == assemble(rv_emit.code_text(T.build()[0]), T.GEN2_CODE)[0], 'generation 2 differs'
n2, _ = T.translate_gen2(''.join([HALFORTH + PRIMS, W.B, W.D, W.A, W.W + W.DRIVER]), (code, ref, tm))
assert n2.err == 0 and n2.log == n.log, 'the self-built translator builds the walker system differently'
sizes.append('self-built translator reproduces itself (%d bytes) and builds the walker system' % len(code))

print('tr_native: %d hand cases and %d errors agree with the model; built natively from source, same log and '
      'memory: %s' % (len(OK), len(ERR), '; '.join(sizes)))
