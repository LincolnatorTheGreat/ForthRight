"""Migrate declarations to the typed grammar (2026-11-24).

Before: rules and tags were colon tokens mixed in with the names, skipped
when counting:            ([ x u -- y  u:..31 rec:13 forever ])
After: a rule sits on the item it describes, and tags about the word go
after a lone |:           ([ x u:..31 -- y | rec 13 forever ])

Old meaning is kept exactly: name:rule tokens attach to that name (an input
if it is both), rec:N and dec:N become the tags `rec N` and `dec N`,
forever, a:keep and memory rules (@...) move to the tags, and any other
colon token, which used to be ignored, becomes a tag too."""
import re
import sys


def migrate(text):
    if '--' not in text or ' | ' in ' %s ' % text:
        return text                                   # not a stack effect, or already new
    left, right = text.split('--', 1)
    ins = [t for t in left.split() if ':' not in t]
    outs = [t for t in right.split() if ':' not in t]
    notes = [t for t in (left + ' ' + right).split() if ':' in t]
    if not notes and 'forever' not in ins + outs:
        return text                                   # nothing to move: unchanged
    tags = []
    if 'forever' in outs or 'forever' in ins:
        ins = [t for t in ins if t != 'forever']; outs = [t for t in outs if t != 'forever']
        tags.append('forever')
    for tok in notes:
        name, spec = tok.split(':', 1)
        if name in ('rec', 'dec'): tags.append('%s %s' % (name, spec))
        elif name.startswith('@') or tok == 'a:keep': tags.append(tok)
        elif name in ins or name in outs:
            side = ins if name in ins else outs
            k = len(side) - 1 - side[::-1].index(name)
            side[k] = tok if ':' not in side[k] else side[k] + ',' + spec
        else: tags.append(tok)
    out = ' %s -- %s ' % (' '.join(ins), ' '.join(outs))
    out = out.replace('  ', ' ')
    if tags: out += '| %s ' % ' '.join(tags)
    return out


def convert_text(src):
    return re.sub(r'\(\[([^)]*?)\]\)', lambda m: '([' + migrate(m.group(1)) + '])', src)


if __name__ == '__main__':
    for path in sys.argv[1:]:
        s = open(path).read()
        n = convert_text(s)
        open(path, 'w').write(n)
        print('%s: %d declarations changed' % (path, sum(
            a != b for a, b in zip(re.findall(r'\(\[[^)]*?\]\)', s), re.findall(r'\(\[[^)]*?\]\)', n)))))
