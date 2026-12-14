"""Build a patched CHD from the user's original. Requires chdman on PATH."""

import argparse
import hashlib
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from build import build

ORIGINAL = "c4b3db085972da6b94d0813ec41e4b4f05ec0a07826282dbb62cef3d24c1ce81"


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def convert(src, dest):
    if dest.exists():
        raise FileExistsError(dest)
    if digest(src) != ORIGINAL:
        raise ValueError("The CHD does not match the supported Japanese release.")
    with TemporaryDirectory(dir=dest.parent) as work:
        base = Path(work)

        def chd(*args):
            run(["chdman", *args], cwd=base, check=True)

        chd("extractcd", "-i", src, "-o", "jp.cue", "-ob", "jp.bin")
        build(base / "jp.bin", base / "ko.bin")
        cue = (base / "jp.cue").read_text()
        assert cue.count('"jp.bin"') == 1
        (base / "ko.cue").write_text(cue.replace('"jp.bin"', '"ko.bin"'))
        chd("createcd", "-i", "ko.cue", "-o", "ko.chd")
        chd("verify", "-i", "ko.chd")
        chd("extractcd", "-i", "ko.chd", "-o", "check.cue", "-ob", "check.bin")
        if digest(base / "ko.bin") != digest(base / "check.bin"):
            raise ValueError("CHD round-trip changed sector data.")
        if (base / "check.cue").read_text().replace('"check.bin"', '"jp.bin"') != cue:
            raise ValueError("CHD round-trip changed track layout.")
        dest.hardlink_to(base / "ko.chd")
    print(dest, digest(dest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    convert(args.source.resolve(), args.destination.resolve())
