"""Raw MODE1/2352 sector helpers: EDC/ECC (ECMA-130) and writing 2048-byte user data into a BIN image."""

EDC_LUT = []
for i in range(256):
    e = i
    for _ in range(8):
        e = (e >> 1) ^ (0xD8018001 if e & 1 else 0)
    EDC_LUT.append(e)
ECC_F = [0] * 256
ECC_B = [0] * 256
for i in range(256):
    j = ((i << 1) ^ (0x11D if i & 0x80 else 0)) & 0xFF
    ECC_F[i] = j
    ECC_B[i ^ j] = i


def edc(data):
    e = 0
    for b in data:
        e = (e >> 8) ^ EDC_LUT[(e ^ b) & 0xFF]
    return e


def _ecc_block(sec, major_count, minor_count, major_mult, minor_inc, dest):
    size = major_count * minor_count
    src = 0xC
    for major in range(major_count):
        index = (major >> 1) * major_mult + (major & 1)
        a = b = 0
        for _ in range(minor_count):
            t = sec[src + index]
            index += minor_inc
            if index >= size:
                index -= size
            a ^= t
            b ^= t
            a = ECC_F[a]
        a = ECC_B[ECC_F[a] ^ b]
        sec[dest + major] = a
        sec[dest + major + major_count] = a ^ b


def bcd(n):
    return (n // 10) << 4 | n % 10


def make_sector(lba_abs, user):
    """lba_abs: absolute disc LBA (MSF = lba+150). user: 2048 bytes. Returns 2352-byte MODE1 sector."""
    assert len(user) == 2048
    s = bytearray(2352)
    s[0] = 0
    s[1:11] = b'\xff' * 10
    s[11] = 0
    m = lba_abs + 150
    s[12], s[13], s[14] = bcd(m // 4500), bcd(m // 75 % 60), bcd(m % 75)
    s[15] = 1
    s[16:2064] = user
    s[0x810:0x814] = edc(s[0:0x810]).to_bytes(4, 'little')
    _ecc_block(s, 86, 24, 2, 86, 0x81C)
    _ecc_block(s, 52, 43, 86, 88, 0x8C8)
    return bytes(s)


def header_lba(sec):
    def unbcd(x):
        return (x >> 4) * 10 + (x & 15)
    return unbcd(sec[12]) * 4500 + unbcd(sec[13]) * 75 + unbcd(sec[14]) - 150


if __name__ == '__main__':
    import sys
    f = open(sys.argv[1], 'rb')
    off = int(sys.argv[2])
    f.seek(off)
    s = f.read(2352)
    t = make_sector(header_lba(s), s[16:2064])
    print('lba', header_lba(s), 'match', t == s)
