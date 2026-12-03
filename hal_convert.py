"""Convert HAL text from the draft-1 alphabet to the current one, following the
translator's own grammar (comments, literals and name positions are respected).
Changes: over V -> O, emit O -> ., rshift \\ -> > ; user names that collide
with the new kernel characters ( . and > ) are renamed to 3 and 4."""
KERNEL = {'V': 'O', 'O': '.', '\\': '>'}
USER = {'.': '3', '>': '4'}
OLD_KERNEL = set('"_%VN{}R+-*MK/&|^~L\\S=<T?@!GPAYFQIOX,$DCZ`;:#\'JU[]BE(')
HEX = '0123456789abcdef'

def convert(t):
    out, i = [], 0
    while i < len(t):
        c = t[i]
        if c == '(':
            j = t.find(')', i); j = len(t) if j < 0 else j + 1
            out.append(t[i:j]); i = j; continue
        if c == '#':
            j = i + 1
            while j < len(t) and t[j] in HEX: j += 1
            out.append(t[i:j]); i = j; continue
        if c in ":JU'":
            out.append(c)
            if i + 1 < len(t):
                n = t[i + 1]; out.append(USER.get(n, n))
            i += 2; continue
        if c in OLD_KERNEL: out.append(KERNEL.get(c, c))
        else: out.append(USER.get(c, c))
        i += 1
    return ''.join(out)
