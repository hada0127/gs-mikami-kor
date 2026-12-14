#!/usr/bin/env python3
"""Minimal 2-pass HuC6280 assembler built on the hudis opcode table.

Syntax (one statement per line, ';' comments):
  label:            define label at current pc
  name = expr       constant
  .org expr         set pc (no padding)
  .db e, e, "str"   bytes      .dw e, e   little-endian words
  mn operand        instruction; operand forms:
    #e  e  e,x  e,y  (e)  (e,x)  (e),y  #e,e  #e,e,x  e,e,e (blk)  zp,label (bbr/bbs)
  Expressions are Python: $hex -> 0x, labels as names, lo(x)/hi(x) helpers.
  zp form is chosen when the value is known and < 0x100 (prefix '!' to force absolute).
asm(src, org) -> (bytes, labels)
"""
import re
from hudis import T, SIZE

OPS = {}
for code, (mn, mode) in T.items():
    OPS.setdefault(mn, {})[mode] = code


def lo(x): return x & 0xff
def hi(x): return (x >> 8) & 0xff


class AsmError(Exception):
    pass


def _ev(expr, labels, final):
    e = re.sub(r'\$([0-9a-fA-F]+)', r'0x\1', expr.strip())
    e = re.sub(r'%([01]+)', r'0b\1', e)
    try:
        return eval(e, {'lo': lo, 'hi': hi, '__builtins__': {}}, labels)
    except NameError:
        if final:
            raise AsmError(f'undefined: {expr}')
        return None


def _split_args(s):
    out, depth, cur, q = [], 0, '', False
    for ch in s:
        if ch == '"':
            q = not q
        if not q:
            if ch == '(':
                depth += 1
            elif ch == ')':
                depth -= 1
            elif ch == ',' and depth == 0:
                out.append(cur); cur = ''; continue
        cur += ch
    out.append(cur)
    return [x.strip() for x in out]


def _encode(mn, opnd, pc, labels, final):
    modes = OPS.get(mn)
    if modes is None:
        raise AsmError(f'bad mnemonic {mn}')
    o = opnd.strip()
    force_abs = o.startswith('!')
    if force_abs:
        o = o[1:]
    ev = lambda x: _ev(x, labels, final)

    def zp_or_abs(val, zpm, absm):
        if not force_abs and zpm in modes and val is not None and val < 0x100:
            return zpm
        if absm in modes:
            return absm
        if zpm in modes:
            return zpm
        raise AsmError(f'{mn}: no mode for {opnd}')

    if o == '':
        mode = 'acc' if 'acc' in modes else 'imp'
        return bytes([modes[mode]])
    if o.lower() == 'a' and 'acc' in modes:
        return bytes([modes['acc']])
    if mn.startswith(('bbr', 'bbs')):
        z, t = _split_args(o)
        zv, tv = ev(z), ev(t)
        r = 0 if tv is None else tv - (pc + 3)
        if final and not -128 <= r <= 127:
            raise AsmError(f'branch out of range {opnd} at {pc:04x}')
        return bytes([modes['zprel'], (zv or 0) & 0xff, r & 0xff])
    if 'rel' in modes:
        tv = ev(o)
        r = 0 if tv is None else tv - (pc + 2)
        if final and not -128 <= r <= 127:
            raise AsmError(f'branch out of range {opnd} at {pc:04x}')
        return bytes([modes['rel'], r & 0xff])
    if o.startswith('#'):
        parts = _split_args(o[1:])
        iv = ev(parts[0]) or 0
        if len(parts) == 1:
            return bytes([modes['imm'], iv & 0xff])
        av = ev(parts[1])
        if len(parts) == 3:
            m = zp_or_abs(av, 'immzpx', 'immabx')
        else:
            m = zp_or_abs(av, 'immzp', 'immabs')
        av = av or 0
        if m.startswith('immzp'):
            return bytes([modes[m], iv & 0xff, av & 0xff])
        return bytes([modes[m], iv & 0xff, av & 0xff, av >> 8 & 0xff])
    mm = re.fullmatch(r'\((.*),\s*[xX]\)', o)
    if mm:
        v = ev(mm.group(1))
        m = zp_or_abs(v, 'izx', 'iax')
        v = v or 0
        return bytes([modes[m], v & 0xff]) if m == 'izx' else bytes([modes[m], v & 0xff, v >> 8 & 0xff])
    mm = re.fullmatch(r'\((.*)\),\s*[yY]', o)
    if mm:
        v = ev(mm.group(1)) or 0
        return bytes([modes['izy'], v & 0xff])
    mm = re.fullmatch(r'\((.*)\)', o)
    if mm and _split_args(o)[0] == o:
        v = ev(mm.group(1))
        m = zp_or_abs(v, 'izp', 'ind')
        v = v or 0
        return bytes([modes[m], v & 0xff]) if m == 'izp' else bytes([modes[m], v & 0xff, v >> 8 & 0xff])
    parts = _split_args(o)
    if len(parts) == 3 and 'blk' in modes:
        vs = [ev(p) or 0 for p in parts]
        return bytes([modes['blk']] + [b for v in vs for b in (v & 0xff, v >> 8 & 0xff)])
    v = ev(parts[0])
    if len(parts) == 2:
        reg = parts[1].lower()
        m = zp_or_abs(v, 'zp' + reg, 'ab' + reg)
    else:
        m = zp_or_abs(v, 'zp', 'abs')
    v = v or 0
    if m.startswith('zp'):
        return bytes([modes[m], v & 0xff])
    return bytes([modes[m], v & 0xff, v >> 8 & 0xff])


def asm(src, org=0, labels=None):
    base = dict(labels or {})
    prev = None
    for final in (False, False, True):
        lab = dict(base)
        if prev:
            lab.update(prev)
        out = bytearray()
        pc = org
        start = org
        defined = {}
        for ln, raw in enumerate(src.splitlines(), 1):
            line = raw.split(';')[0].rstrip()
            if not line.strip():
                continue
            try:
                m = re.match(r'\s*([A-Za-z_.][\w.]*):\s*(.*)$', line)
                if m:
                    defined[m.group(1)] = pc
                    lab[m.group(1)] = pc
                    line = m.group(2)
                    if not line.strip():
                        continue
                m = re.match(r'\s*([A-Za-z_]\w*)\s*=\s*(.+)$', line)
                if m:
                    v = _ev(m.group(2), lab, final)
                    defined[m.group(1)] = v
                    if v is not None:
                        lab[m.group(1)] = v
                    continue
                s = line.strip()
                mn, _, opnd = s.partition(' ')
                mn = mn.lower()
                if mn == '.org':
                    v = _ev(opnd, lab, True)
                    if out:
                        raise AsmError('.org only allowed before code')
                    pc = start = v
                    continue
                if mn in ('.db', '.byte'):
                    for a in _split_args(opnd):
                        if a.startswith('"'):
                            b = a[1:-1].encode('latin1')
                        else:
                            b = bytes([(_ev(a, lab, final) or 0) & 0xff])
                        out += b; pc += len(b)
                    continue
                if mn in ('.dw', '.word'):
                    for a in _split_args(opnd):
                        v = _ev(a, lab, final) or 0
                        out += bytes([v & 0xff, v >> 8 & 0xff]); pc += 2
                    continue
                if mn == '.ds':
                    n = _ev(opnd, lab, True)
                    out += bytes(n); pc += n
                    continue
                b = _encode(mn, opnd, pc, lab, final)
                out += b; pc += len(b)
            except AsmError as e:
                raise AsmError(f'line {ln}: {raw.strip()}: {e}')
        prev = {k: v for k, v in defined.items() if v is not None}
    return bytes(out), prev


if __name__ == '__main__':
    from hudis import dis
    code, labs = asm('''
        .org $4000
    start:
        lda #$01
        sta $ff
        jsr $e060
        lda ($20),y
        sta $2000,x
        bbr7 $f9, start
        tii src, $22e2, $0020
        tst #$80, $f9
        jmp (tbl,x)
        bne start
    src: .db 1, 2, "AB"
    tbl: .dw start, src
    ''')
    print('\n'.join(dis(code, 0x4000)))
    print(labs)
