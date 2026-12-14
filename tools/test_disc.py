"""Check that changes are confined to valid track 2 MODE1 sectors."""

import sys
from pathlib import Path

from cdimg import header_lba, make_sector
from script import SECTORS, START, read_track


def check(source, patched):
    read_track(source)
    changed = 0
    with source.open("rb") as original, patched.open("rb") as target:
        for sector, raw in enumerate(iter(lambda: original.read(2352), b"")):
            new = target.read(2352)
            if raw == new:
                continue
            assert START <= sector < START + SECTORS, sector
            assert new == make_sector(header_lba(raw), new[16:2064]), sector
            changed += 1
        assert not target.read(1)
    assert changed > 0
    print(f"{changed} changed sectors, EDC/ECC OK, audio unchanged")


if __name__ == "__main__":
    check(Path(sys.argv[1]), Path(sys.argv[2]))
