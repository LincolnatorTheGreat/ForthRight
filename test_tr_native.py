"""The native translator, tr.hal on RISC-V, against the model's translator:
hand cases (results and errors), then whole systems built from source.
Needs a C compiler for rvemu.c; QEMU isn't used here."""
import rvc, tr_native as T
from forth_harness import HALFORTH, PRIMS
import walker_harness as W

if not rvc.available():
    print('tr_native: skipped (no C compiler for rvemu)'); raise SystemExit

OK = ['', '$00000005 $00000007 +', ':aa ([ a -- b ]) $00000001 + ; $00000002 aa', ':aa ;  ( c ) :bb ([ x -- ]) _ ;',
      '#0L #1N N*', ':aa ([ n -- n ]) " Uaa $00000001 - Jaa ;', ':aa $00000001 ; :bb aa ; :aa $00000002 ; bb aa', ':B $00000003 ; :E B B + ; E', ':aa { " } _ ;', '([ range xx 0..5 ]) :aa ;', ':ab [ $00000001 Tl ] ;',
      'Td $00000005 Tl $0000003K Th X', '$0000000J $00000001 L<',
      ":aa ; :bb [ 'aa $00000003 Tr ] ;", ':aa Sn Sx Lr C? ;', ':bb #01 Sp ; :cc #09 { bb } _ ; cc',
      '^:aa ([ a -- b ]) $00000001 + #05 % _ ; $00000002 aa', '^ ^ :aa ; :bb ; aa bb', "^:aa ; :bb [ 'aa $00000000 Tr $00000003 Tl ] ; bb",
      # the lookup cell: a program's own routine, given the name's first character
      ":aa #07 ; :lk ([ c -- a ]) _ 'aa ; 'lk $00000110 ! bb",
      # Tu: code given back and reused
      ':aa #05 ; T$ #04 + @ :bb #06 ; Tu :cc #07 ; cc aa']
ERR = [':aa', ':aa ; :bb [ Td _ ] ;', 'B :aa ;', ':aa ( x ) ([ a ]) ;', ';', ':aa : ;', ':aa [ ; ] ;', 'Sq', '}', ':aa } ;', 'zz', 'a',
       '$0000001', '$0000001x', '#9x', '#9', ':aa :bb', ':( ;', ':aa ([ x ) ;', ':aa { ;', ':aa Jzq ;', '[', ']',
       'E', ':aa { Jaa ;', ':aa ^ ;', ':^ ;', ':aa [ $0000005N Th ] ;', '$00000001 Tl', ':aa [ $0000003J Th ] ;', ':aa [ Sr ] ;', 'Sr', ':a', 'aa ;',
       ':aa ; :bb [ $00000061 Th $00000061 Th ] ;', ':aa ; :bb [ $00000042 Th ] ;',
       # a bind routine that reads none of the name leaves its second character behind: error 13 both ways
       ":bd ([ c a -- ]) _ _ ; 'bd $00000114 ! :qq #05 ;",
       ':aa [ T$ #04 + @ Tu ] ;', '$OOOOOOOO Tu']                  # Tu: error 40 both ways

for t in OK + ERR:
    r = T.compare(t)
    assert r is None, (t, r)
    assert (T.model(t).err != 0) == (t in ERR), (t, 'the model changed?')

# the code forms (D9): the same word, a call per operation, or inline with no calls
def main_code(t):
    n = T.translate(t)
    rd = lambda a: int.from_bytes(n.mem[a:a + 4], 'little')
    return [int.from_bytes(n.code[i - 0x80000000:i - 0x80000000 + 4], 'little') for i in range(rd(0xC0078), rd(0xC0008), 4)]
word = ':aa ([ a -- b ]) $00000001 + #05 % _ ;'
sub, inl = main_code(word), main_code('^' + word)
calls = lambda ws: sum((w & 0x7F) == 0x6F for w in ws)
assert calls(sub) == 6 and calls(inl) == 0, (calls(sub), calls(inl))

sizes = []
from build_cache import layered
sizes = []
for name, parts in [('HALforth', [HALFORTH + PRIMS]), ('ForthRight', [HALFORTH + PRIMS, W.B]),
                    ('the walker system', [HALFORTH + PRIMS, W.B, W.D, W.A, W.W + W.DRIVER])]:
    h = layered(*parts)
    r, n, h, dt = T.compare_system(''.join(parts), h)
    assert r is None, (name, r)
    sizes.append('%s %d words in %.1fs' % (name, len(h.defs), dt))
# the same system sent over the UART, nothing but the seed and tr.hal in the image
r, n2, h, dt = T.compare_system(''.join(parts), h, stdin=''.join(parts).encode('latin-1') + T.EOT)
assert r is None, ('over the UART', r)
assert n2.log == n.log
sizes.append('the walker system over the UART in %.1fs' % dt)

# the fixed point: the translator the seed built, translating its own source, gives
# the same code, moved to where it was put
wa, wb, delta, bad = T.fixed_point()
assert len(wa) == len(wb) and not bad, ('the translator does not reproduce itself', len(wa), len(wb), bad[:5])
sizes.append('seed-built translator == self-built (%d words)' % len(wa))

print('tr_native: %d hand cases and %d errors agree with the model; %s' % (len(OK), len(ERR), '; '.join(sizes)))
