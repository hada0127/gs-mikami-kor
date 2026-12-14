"""Scan track 2 user data. Offsets are relative to INDEX 01, excluding ECC."""

import hashlib
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = 5738
SECTORS = 18613
DIGEST = "1278bdeb73fbdc4ba6764f793f164c0c2fe59fc771463df37cd8b4cb459c236a"


def read_track(path):
    with open(path, "rb") as f:
        f.seek(2352 * START)
        data = b"".join(f.read(2352)[16:2064] for _ in range(SECTORS))
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("Unexpected track 2. Use a single BIN from chdman extractcd.")
    return data


def scan(data):
    # FF15 selects a speaker. A color command may follow. Case intros, save prompts,
    # and the alternate Nightmare entrance start directly with FF16.
    starts = {
        k: k for k in (0x3B129A, 0x3B12BC, 0xBC93CE, 0x3BC770, 0x3BC792, 0x3BC7B4)
    }
    for m in re.finditer(
        rb"\xff\x15[\x00-\x03].(?:\xff\x03)?(?=\xff\x16|[\x81-\x9f\xe0-\xea])",
        data,
        re.S,
    ):
        starts[m.start()] = m.end()
    for key, start in sorted(starts.items()):
        pos = start
        chars = []
        speeds = []
        while pos < len(data):
            if data[pos] == 255:
                cmd = data[pos + 1]
                if cmd == 16:
                    chars.append("|")
                    pos += 2
                elif cmd == 22:
                    speeds.append((len(chars), data[pos + 2]))
                    pos += 3
                else:
                    break
            else:
                try:
                    c = data[pos : pos + 2].decode("shift_jis")
                except UnicodeError:
                    break
                if len(c) != 1:
                    break
                chars.append(c)
                pos += 2
        if chars:
            yield key, start, pos, "".join(chars), speeds


def translations():
    rows = {}
    for line in (ROOT / "text/ko.tsv").read_text().splitlines():
        offset, ko = line.split("\t")
        addr = int(offset, 16)
        if addr in rows or not ko.strip():
            raise ValueError(line)
        rows[addr] = ko
    return rows


if __name__ == "__main__":
    import sys

    data = read_track(sys.argv[1])
    rows = list(scan(data))
    ko = translations()
    by_jp = {jp: ko[k] for k, _, _, jp, _ in rows if k in ko}
    print(
        len(rows),
        len(by_jp),
        "missing",
        [(hex(k), jp) for k, _, _, jp, _ in rows if jp not in by_jp][:10],
    )
    print("unused", [hex(k) for k in ko.keys() - {r[0] for r in rows}][:30])
    print(Counter(data[end : end + 2].hex() for _, _, end, _, _ in rows))
