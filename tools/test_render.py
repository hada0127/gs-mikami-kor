"""Run the patched text decoder in a BIOS-free HuCard test fixture."""

import sys
from pathlib import Path

import bdf
import numpy as np
from hasm import asm
from pack import DESCRIPTORS, wrap
from retro import Emu
from script import ROOT, START, read_track, scan, translations

source = read_track(sys.argv[1])
d = open(sys.argv[2], "rb")
folder = Path(sys.argv[4]).resolve()
folder.mkdir(exist_ok=True)


def sector(i):
    d.seek(2352 * (START + i) + 16)
    return d.read(2048)


rom = bytearray(524288)
rom[8192:16384] = b"".join(sector(i) for i in range(2, 6))
rows = list(scan(source))
ko = translations()
strings = {s: ko[k] for k, _, _, s, _ in rows if k in ko}
font = bdf.load(ROOT / "font/Galmuri11.bdf")


def check_stream(bank, pos, end, msg):
    # Validate every line, including text that later scrolls out of VRAM.
    expected = iter("|".join(wrap(msg)))
    count = 0
    while pos < end:
        token = bank[pos]
        pos += 1
        if token == 254:
            continue
        if token == 253:
            pos += 1 + bank[pos]
            continue
        if token == 255:
            if bank[pos] == 22:
                pos += 2
                continue
            assert bank[pos] == 16 and next(expected) == "|"
            pos += 1
            continue
        if token < 32:
            offset = token * 256 + bank[pos]
            pos += 1
        else:
            offset = (token + 224) * 16
        bits = np.unpackbits(np.frombuffer(bank, np.uint8, 16, offset))
        bitmap = np.hstack((bits[:88].reshape(11, 8), bits[88:121].reshape(11, 3)))
        assert np.array_equal(bitmap, bdf.cell(font[ord(next(expected))], w=11, h=11))
        count += 1
    assert pos == end and next(expected, None) is None
    return count


checked = 0
cases = []
for num, ptr in enumerate(DESCRIPTORS + [0x3B0A46, None], 2):
    if ptr is None:
        begin = 0x3AF800
        dest = begin // 2048
        size = 8192
        n = 4
    else:
        begin = int.from_bytes(source[ptr + 1 : ptr + 3], "little") * 2048
        size = int.from_bytes(source[ptr + 5 : ptr + 8], "little")
        offset = ptr % 2048
        desc = sector(ptr // 2048)[offset : offset + 8]
        dest = int.from_bytes(desc[1:3], "little")
        n = desc[3]
    bank = b"".join(sector(dest + i) for i in range(n))
    rom[num * 8192 : num * 8192 + len(bank)] = bank
    for k, start, end, jp, _ in rows:
        if begin <= k < begin + size:
            advance = {b"\xff\x15": 2, b"\xff\x12": 3}[source[end : end + 2]]
            checked += check_stream(bank, start - begin, end - begin, strings[jp])
            cases.append((num, start - begin, end - begin + advance, k, strings[jp]))
d.close()
print(checked, "glyph positions verified")


def put(i, s):
    a, _ = asm(s, i)
    rom[i & 8191 : (i & 8191) + len(a)] = a


rom[0x21A5] = 0x60
rom[0xAB:0xC0] = bytes.fromhex("4cb1e04cb5e00301800203008d02008e0300030260")
init = """
 sei
 csh
 lda #$ff
 tam #1
 lda #$f8
 tam #2
 ldx #$ff
 txs
 lda #1
 tam #4
 lda #2
 tam #$20
 stz $2000
 tii $2000,$2001,$1eff
 stz $402
 stz $403
 lda #$ff
 sta $404
 lda #1
 sta $405
 ldx #3
light:
 lda #255
 sta $404
 lda #1
 sta $405
 dex
 bne light
 ldx #12
black:
 stz $404
 stz $405
 dex
 bne black
"""
for r, v in [
    (5, 0),
    (9, 0),
    (10, 0x0202),
    (11, 0x041F),
    (12, 0x0F02),
    (13, 223),
    (14, 4),
    (0, 0),
]:
    init += f" st0 #{r}\n st1 #{v & 255}\n st2 #{v >> 8}\n"
put(
    0xE200,
    init
    + """
 st0 #2
 lda #$40
 sta $20
 lda #5
 sta $21
 ldx #4
 cly
bat:
 lda $20
 sta !$0002
 lda $21
 sta !$0003
 inc $20
 bne nocarry
 inc $21
nocarry:
 iny
 bne bat
 dex
 bne bat
wait:
 lda $2fff
 beq wait
 tam #$20
 st0 #5
 st1 #0
 st2 #0
 st0 #0
 st1 #0
 st2 #$5c
 st0 #2
 ldx #16
 cly
white:
 st1 #255
 st2 #255
 iny
 bne white
 dex
 bne white
 lda #$5c
 sta $9b
 lda $2ffe
 sta $85
 lda $2ffd
 sta $84
 lda #$01
 sta $9e
 lda #$e5
 sta $9f
 lda #4
 sta $298a
 sta $29a0
 lda #2
 sta $29a1
 jsr $53e5
 st0 #5
 st1 #$80
 st2 #0
 stz $2fff
 jmp wait
""",
)
# Stop at a speaker change just as at a page terminator.
put(0xE501, "lda #1\nsta $2987\nrts")
rom[8190:8192] = bytes([0, 226])
p = folder / "proof.pce"
p.write_bytes(rom)
emu = Emu(Path(sys.argv[3]).resolve(), p, folder)
emu.run(5)
ram = emu.ram()
errors = []
for num, offset, end, k, msg in cases:
    ram[0xFFD] = offset & 255
    ram[0xFFE] = 0xA0 + (offset >> 8)
    ram[0xFFF] = num
    for _ in range(32):
        emu.run()
        if not ram[0xFFF]:
            break
    assert not ram[0xFFF], hex(k)
    assert ram[0x84] + 256 * ram[0x85] == 0xA000 + end, hex(k)
    emu.run(2)
    frame = emu.image()
    expected = np.zeros((32, 200), bool)
    for y, line in enumerate(list(wrap(msg))[-2:]):
        for x, c in enumerate(line):
            left = 4 + x * 12
            top = 2 + y * 16
            expected[top : top + 11, left : left + 11] = bdf.cell(
                font[ord(c)], w=11, h=11
            )
    got = np.asarray(frame)[35:67, :200, 0] > 100
    if not np.array_equal(got, expected):
        errors.append((hex(k), int((got != expected).sum())))
    if k in [0x55B800, 0x55B872, 0x3B129A, 0x1909000] or (
        errors and len(errors) < 3 and errors[-1][0] == hex(k)
    ):
        emu.shot(folder / f"{k:x}.png")
emu.close()
print(
    "Beetle PCE Fast", len(cases), "cases", len(errors), "pixel mismatches", errors[:10]
)
assert len(cases) == 870 and not errors
