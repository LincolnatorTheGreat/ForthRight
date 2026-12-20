"""Build a bare-metal RISC-V image of a HAL program, for QEMU's virt machine.

    python3 rv_image.py prog.hal WORD [inputs...] [-o out.elf]
    qemu-system-riscv32 -machine virt -bios none -nographic -kernel out.elf

The image runs WORD once with the given inputs (decimal, or $hex) on the data
stack, prints the resulting stack top first, in hex, and exits QEMU (status 0).
Everything the program's text does at load time already ran in the model, and
data memory is preloaded from it, so variables and tables are in place.
Exit status 2 means the program used an operation a target doesn't have yet
(X, or the T operations of the on-target translator).
"""
import sys, os
_HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, _HERE)
from hal_model import run
from rv_emit import write_image


def main(argv):
    if len(argv) < 2 or argv[0] in ('-h', '--help'):
        print(__doc__); return 1
    out = 'out.elf'
    if '-o' in argv:
        i = argv.index('-o'); out = argv[i + 1]; del argv[i:i + 2]
    path, word, *ins = argv
    src = open(path).read()
    h = run(src)
    if word not in h.table:
        print('no word %r in %s' % (word, path)); return 1
    vals = [int(x[1:], 16) if x.startswith('$') else int(x) for x in ins]
    write_image(h, h.table[word], vals, out)
    print('wrote %s: run it with\n  qemu-system-riscv32 -machine virt -bios none -nographic -kernel %s'
          % (out, out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
