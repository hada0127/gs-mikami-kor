"""Link Korean glyphs into each script bank without moving entry points."""

import re
from collections import Counter

import bdf
from script import ROOT, scan, translations

# Track-relative loading descriptors, not run-time CPU addresses.
DESCRIPTORS = [
    int(p, 16)
    for p in """
55996f 6e0173 97d16e aa7900 bc6962 dd9928 e96189 eed17f f7e96d
109c977 1293979 13d5961 15a3179 15f288f 15fb885 1631080 165a885
1664080 16e7080 176c080 1817080 182c880 183e880 1888880 18ba080
190712f 1b6612e 1d48107 1e25922 1eec127 2056911 3b0bf9 20ef878
210488b 218a08b 220b88b 2245084 227d88b 22bb08b 2338084 234e090
237788b 238086a
""".split()
]


def glyph(g):
    # Left eight pixels per line followed by a 33-bit stream for the right edge.
    cell = bdf.cell(g, w=11, h=11)
    bits = "".join(str(int(x)) for x in cell.flat)
    lines = [bits[i : i + 11] for i in range(0, 121, 11)]
    edge = "".join(row[8:] for row in lines)
    return bytes(int(row[:8], 2) for row in lines) + (int(edge, 2) << 7).to_bytes(
        5, "big"
    )


def wrap(text):
    while len(text) > 16:
        split = text.rfind(" ", 8, 17)
        if split < 0:
            split = 16
            while text[split] in ".,?!…~·’":
                split -= 1
        yield text[:split]
        text = text[split:].lstrip()
    yield text


def encode(text, speeds, source, table):
    out = bytearray()
    lines = list(wrap(text))
    msg = "|".join(lines)
    events = {}
    for at, speed in speeds:
        idx = min(len(msg) - 1, round(at * len(msg) / len(source)))
        events[idx] = speed
    for i, c in enumerate(msg):
        if i in events:
            out.extend([255, 22, events[i]])
        out.extend(b"\xff\x10" if c == "|" else table[c])
    return out


def link(bank, source, group, ko, font, minimum):
    freq = Counter("".join(ko[jp] for _, _, _, jp, _ in group))
    first = max(4096, (minimum + 15) & ~15)
    offsets = list(range(first, 8192, 16))
    extra = max(0, len(freq) - len(offsets))
    keys = sorted(freq, key=freq.get, reverse=True)
    table = {}
    for c, addr in zip(keys, offsets + [0] * extra):
        table[c] = (
            bytes([addr // 16 - 224])
            if 4096 <= addr < 7632
            else addr.to_bytes(2, "big")
        )
    for iteration in range(2):
        holes = []
        for k, start, end, jp, speeds in group:
            stream = encode(ko[jp], speeds, jp, table)
            room = end - start - len(stream)
            if room < 0:
                raise ValueError((hex(k), room, ko[jp]))
            pos = start - source
            bank[pos : pos + len(stream)] = stream
            pos += len(stream)
            if room == 1:
                bank[pos] = 254
            if room >= 2:
                bank[pos : pos + room] = bytes([253, room - 2]) + bytes(room - 2)
                holes.extend(range(pos + 2, pos + room - 15, 16))
        if len(holes) < extra:
            raise ValueError((hex(source), extra, len(holes)))
        for c, addr in zip(keys[len(offsets) :], holes):
            table[c] = addr.to_bytes(2, "big")
    for c, token in table.items():
        pos = (token[0] + 224) * 16 if len(token) == 1 else int.from_bytes(token, "big")
        bank[pos : pos + 16] = font[c]
    return first + 16 * min(len(keys), len(offsets)), table


def scripts(orig, data):
    rows = list(scan(orig))
    ko = translations()
    strings = {jp: ko[k] for k, _, _, jp, _ in rows if k in ko}
    assert len(ko) == len(strings) == 858
    g = bdf.load(ROOT / "font/Galmuri11.bdf")
    font = {c: glyph(g[ord(c)]) for c in set("".join(ko.values()))}
    next_sector = 18463
    active = set()
    for ptr in DESCRIPTORS:
        desc = orig[ptr : ptr + 8]
        source = int.from_bytes(desc[1:3], "little") * 2048
        length = int.from_bytes(desc[5:8], "little")
        group = [r for r in rows if source <= r[0] < source + length]
        assert group and max(r[2] for r in group) <= source + length
        bank = bytearray(orig[source : source + length]).ljust(8192, b"\0")
        size, _ = link(bank, source, group, strings, font, length)
        active.update(r[0] for r in group)
        sectors = (size + 2047) // 2048
        assert next_sector + sectors <= 18606  # Reserved for the memory warning.
        off = next_sector * 2048
        assert off + size <= len(data) and not any(data[off : off + size]), (
            hex(source),
            next_sector,
        )
        data[off : off + size] = bank[:size]
        new = (
            bytes([0])
            + next_sector.to_bytes(2, "little")
            + bytes([sectors, 0])
            + size.to_bytes(3, "little")
        )
        for m in re.finditer(re.escape(desc), orig):
            data[m.start() : m.end()] = new
        next_sector += sectors
    # The case selection is embedded in code at $8000, loaded as four sectors.
    base = 0x3BC000
    group = [r for r in rows if r[0] in (0x3BC770, 0x3BC792, 0x3BC7B4)]
    bank = data[base : base + 8192]
    size, _ = link(bank, base, group, strings, font, 0x1DA7)
    assert size <= 8192
    data[base : base + 8192] = bank
    active.update(r[0] for r in group)
    base = 0x3AF800
    group = [r for r in rows if r[0] in (0x3B129A, 0x3B12BC)]
    bank = data[base : base + 8192]
    link(bank, base, group, strings, font, 0x1B00)
    data[base : base + 8192] = bank
    active.update(r[0] for r in group)
    print(
        "scene entries",
        len(active),
        "sectors",
        next_sector - 18463,
        "glyphs",
        len(font),
    )
    return active
