#!/usr/bin/env python3
"""Small HuC6280 disassembler. dis(data, base_addr) -> lines."""
# modes: imp, imm, zp, zpx, zpy, izp(zp), izx((zp,x)), izy((zp),y), abs, abx, aby, ind, iax((abs,x)), rel,
#        zprel (bbr/bbs), immzp (tst #,zp), immzpx, immabs, immabx, blk (tii etc), acc
T = {}
def op(code, mn, mode): T[code] = (mn, mode)
G = [('ora',0x00),('and',0x20),('eor',0x40),('adc',0x60),('sta',0x80),('lda',0xa0),('cmp',0xc0),('sbc',0xe0)]
for mn, b in G:
    op(b+0x01, mn, 'izx'); op(b+0x05, mn, 'zp'); op(b+0x0d, mn, 'abs'); op(b+0x11, mn, 'izy')
    op(b+0x12, mn, 'izp'); op(b+0x15, mn, 'zpx'); op(b+0x19, mn, 'aby'); op(b+0x1d, mn, 'abx')
    if mn != 'sta': op(b+0x09, mn, 'imm')
for mn, b in [('asl',0x00),('rol',0x20),('lsr',0x40),('ror',0x60)]:
    op(b+0x06, mn, 'zp'); op(b+0x0a, mn, 'acc'); op(b+0x0e, mn, 'abs'); op(b+0x16, mn, 'zpx'); op(b+0x1e, mn, 'abx')
for c, mn, m in [
 (0x00,'brk','imp'),(0x02,'sxy','imp'),(0x03,'st0','imm'),(0x04,'tsb','zp'),(0x08,'php','imp'),(0x0c,'tsb','abs'),
 (0x10,'bpl','rel'),(0x13,'st1','imm'),(0x14,'trb','zp'),(0x18,'clc','imp'),(0x1a,'inc','acc'),(0x1c,'trb','abs'),
 (0x20,'jsr','abs'),(0x22,'sax','imp'),(0x23,'st2','imm'),(0x24,'bit','zp'),(0x28,'plp','imp'),(0x2c,'bit','abs'),
 (0x30,'bmi','rel'),(0x34,'bit','zpx'),(0x38,'sec','imp'),(0x3a,'dec','acc'),(0x3c,'bit','abx'),
 (0x40,'rti','imp'),(0x42,'say','imp'),(0x43,'tma','imm'),(0x44,'bsr','rel'),(0x48,'pha','imp'),(0x4c,'jmp','abs'),
 (0x50,'bvc','rel'),(0x53,'tam','imm'),(0x54,'csl','imp'),(0x58,'cli','imp'),(0x5a,'phy','imp'),
 (0x60,'rts','imp'),(0x62,'cla','imp'),(0x64,'stz','zp'),(0x68,'pla','imp'),(0x6c,'jmp','ind'),
 (0x70,'bvs','rel'),(0x73,'tii','blk'),(0x74,'stz','zpx'),(0x78,'sei','imp'),(0x7a,'ply','imp'),(0x7c,'jmp','iax'),
 (0x80,'bra','rel'),(0x82,'clx','imp'),(0x83,'tst','immzp'),(0x84,'sty','zp'),(0x86,'stx','zp'),(0x88,'dey','imp'),
 (0x89,'bit','imm'),(0x8a,'txa','imp'),(0x8c,'sty','abs'),(0x8e,'stx','abs'),
 (0x90,'bcc','rel'),(0x93,'tst','immabs'),(0x94,'sty','zpx'),(0x96,'stx','zpy'),(0x98,'tya','imp'),(0x9a,'txs','imp'),
 (0x9c,'stz','abs'),(0x9e,'stz','abx'),
 (0xa0,'ldy','imm'),(0xa2,'ldx','imm'),(0xa3,'tst','immzpx'),(0xa4,'ldy','zp'),(0xa6,'ldx','zp'),(0xa8,'tay','imp'),
 (0xaa,'tax','imp'),(0xac,'ldy','abs'),(0xae,'ldx','abs'),
 (0xb0,'bcs','rel'),(0xb3,'tst','immabx'),(0xb4,'ldy','zpx'),(0xb6,'ldx','zpy'),(0xb8,'clv','imp'),(0xba,'tsx','imp'),
 (0xbc,'ldy','abx'),(0xbe,'ldx','aby'),
 (0xc0,'cpy','imm'),(0xc2,'cly','imp'),(0xc3,'tdd','blk'),(0xc4,'cpy','zp'),(0xc6,'dec','zp'),(0xc8,'iny','imp'),
 (0xca,'dex','imp'),(0xcc,'cpy','abs'),(0xce,'dec','abs'),
 (0xd0,'bne','rel'),(0xd3,'tin','blk'),(0xd4,'csh','imp'),(0xd6,'dec','zpx'),(0xd8,'cld','imp'),(0xda,'phx','imp'),
 (0xde,'dec','abx'),
 (0xe0,'cpx','imm'),(0xe3,'tia','blk'),(0xe4,'cpx','zp'),(0xe6,'inc','zp'),(0xe8,'inx','imp'),(0xea,'nop','imp'),
 (0xec,'cpx','abs'),(0xee,'inc','abs'),
 (0xf0,'beq','rel'),(0xf3,'tai','blk'),(0xf4,'set','imp'),(0xf6,'inc','zpx'),(0xf8,'sed','imp'),(0xfa,'plx','imp'),
 (0xfe,'inc','abx')]:
    op(c, mn, m)
for i in range(8):
    op(0x07+i*0x10, f'rmb{i}', 'zp'); op(0x87+i*0x10, f'smb{i}', 'zp')
    op(0x0f+i*0x10, f'bbr{i}', 'zprel'); op(0x8f+i*0x10, f'bbs{i}', 'zprel')
SIZE = {'imp':1,'acc':1,'imm':2,'zp':2,'zpx':2,'zpy':2,'izp':2,'izx':2,'izy':2,'rel':2,'abs':3,'abx':3,'aby':3,
        'ind':3,'iax':3,'zprel':3,'immzp':3,'immzpx':3,'immabs':4,'immabx':4,'blk':7}


def dis1(d, i, pc):
    c = d[i]
    mn, m = T.get(c, ('.db', 'imp'))
    n = SIZE[m]
    b = d[i:i+n]
    if len(b) < n:
        return 1, f'.db ${c:02x}'
    w = lambda k: (b[k] | b[k+1] << 8) if k + 1 < len(b) else 0
    b1 = b[1] if n > 1 else 0
    b2 = b[2] if n > 2 else 0
    s = {'imp':'', 'acc':'', 'imm':f'#${b1:02x}', 'zp':f'${b1:02x}', 'zpx':f'${b1:02x},x', 'zpy':f'${b1:02x},y',
         'izp':f'(${b1:02x})', 'izx':f'(${b1:02x},x)', 'izy':f'(${b1:02x}),y',
         'rel':f'${(pc+2+((b1^0x80)-0x80))&0xffff:04x}' if n == 2 else '',
         'abs':f'${w(1):04x}', 'abx':f'${w(1):04x},x', 'aby':f'${w(1):04x},y', 'ind':f'(${w(1):04x})',
         'iax':f'(${w(1):04x},x)', 'zprel':f'${b1:02x},${(pc+3+((b2^0x80)-0x80))&0xffff:04x}' if n == 3 else '',
         'immzp':f'#${b1:02x},${b2:02x}', 'immzpx':f'#${b1:02x},${b2:02x},x',
         'immabs':f'#${b1:02x},${w(2):04x}', 'immabx':f'#${b1:02x},${w(2):04x},x',
         'blk':f'${w(1):04x},${w(3):04x},${w(5):04x}'}[m]
    if mn == '.db':
        s = f'${c:02x}'
    return n, f'{mn} {s}'.strip()


def dis(d, base, start=0, end=None):
    out = []
    i = start
    end = len(d) if end is None else end
    while i < end:
        n, s = dis1(d, i, base + i)
        out.append(f'{base+i:04x}: {" ".join(f"{x:02x}" for x in d[i:i+n]):<21} {s}')
        i += n
    return out


if __name__ == '__main__':
    import sys
    d = open(sys.argv[1], 'rb').read()
    off = int(sys.argv[2], 16); base = int(sys.argv[3], 16); n = int(sys.argv[4], 16)
    print('\n'.join(dis(d[off:off+n], base)))
