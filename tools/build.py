"""Build a private, single-BIN test image from a verified source."""

import shutil
import sys
from pathlib import Path

from art import graphics
from cdimg import header_lba, make_sector
from hasm import asm
from pack import scripts
from script import ROOT, START, read_track
from voice import install_voice


def install(data):
    code, labels = asm((ROOT / "tools/render.asm").read_text(), 0x5DD0)
    assert len(code) <= 0x230 and data[0x2DD0:0x3000] == data[0x25D0:0x2800]
    data[0x2DD0 : 0x2DD0 + len(code)] = code
    data[0x23F4:0x23F7] = b"\x4c\xd0\x5d"
    data[0x24A9:0x24AC] = b"\x20" + labels["draw"].to_bytes(2, "little")
    print("renderer", len(code), hex(labels["draw"]))


def build(src, dest):
    orig = read_track(src)
    data = bytearray(orig)
    scripts(orig, data)
    install(data)
    graphics(data)
    install_voice(orig, data)
    assert len(data) == len(orig)
    with dest.open("xb") as out, src.open("rb") as f:
        shutil.copyfileobj(f, out)
        count = 0
        for i in range(0, len(data), 2048):
            if orig[i : i + 2048] == data[i : i + 2048]:
                continue
            off = (START + i // 2048) * 2352
            f.seek(off)
            raw = f.read(2352)
            lba = header_lba(raw)
            assert make_sector(lba, raw[16:2064]) == raw
            out.seek(off)
            out.write(make_sector(lba, data[i : i + 2048]))
            count += 1
    print(count, "sectors patched")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
