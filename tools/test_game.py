"""Run the Japanese System Card and patched disc with Beetle PCE Fast.

Only the emulator's volatile memory is changed. Never use the frontend's
ordinary save folder or include these states, screenshots or BIOS in a patch.
"""

import argparse
import hashlib
import tempfile
from pathlib import Path

from retro import Emu
from pack import DESCRIPTORS
from script import START


def signatures(image):
    # Some locations share text byte for byte. Use the loader descriptor
    # as well as the actual transferred data to distinguish those visits.
    def read(offset, n):
        sector, inside = divmod(offset, 2048)
        assert inside + n <= 2048
        image.seek((START + sector) * 2352 + 16 + inside)
        return image.read(n)

    result = {}
    for ptr in DESCRIPTORS:
        desc = read(ptr, 8)
        sector = int.from_bytes(desc[1:3], "little")
        size = int.from_bytes(desc[5:8], "little")
        payload = b"".join(read((sector + i) * 2048, 2048) for i in range(desc[3]))
        result[desc] = payload[:size]
    assert len(result) == 43
    return result


def run(e, out, banks):
    r = e.ram()
    cd = e.mem(0x100000)

    loaded = set()

    def record_bank():
        scene = bytes(cd[0xC000:0xE000])
        script = bytes(cd[0xE000:])
        for desc, payload in banks.items():
            if desc in scene and script.startswith(payload):
                loaded.add(desc)
            elif scene.startswith(payload):
                loaded.add(desc)

    def shot(name):
        image = e.image()
        assert image.getbbox(), name
        e.shot(out / (name + ".png"), 1)

    def tap(n, battle=False):
        for _ in range(n):
            if (
                battle
                and 0 < r[0x812] <= r[0x814]
                and not r[0x803]
                and not r[0x813]
                and r[0x801]
                and r[0x811]
                and max(r[0x800], r[0x810]) < 25
            ):
                r[0x812] = 1
                r[0x802] = r[0x804]
            e.press("i", 4, 16)

    e.run(150)
    e.press("start")
    e.run(1100)
    shot("logo")
    e.run(700)
    before = e.save_state()
    e.run(4400)
    shot("title")
    e.press("start")
    e.run(500)
    assert bytes(cd[0x2000:0x2004]) == bytes.fromhex("a9348518")
    shot("menu")
    menu = e.save_state()
    print("full intro -> RUN -> menu", flush=True)
    for i in range(3):
        e.load_state(before)
        # Force the game's error handler without damaging a save.
        cd[0x1802:0x1807] = [0xA9, i, 0x4C, 0xB5, 0x5B]
        e.press("start")
        e.run(510)
        assert r[0x85] == 0x60
        shot("warning-" + str(i))
    e.load_state(menu)
    e.press("down")
    e.press("i")
    e.run(200)
    shot("files")
    e.load_state(menu)
    for k in ["i", "down", "i"]:
        e.press(k)
    e.run(400)
    shot("roster")
    e.press("i")
    e.run(220)
    e.press("i")
    e.run(700)
    shot("versus")
    for episode in [1, 2]:
        e.load_state(menu)
        e.press("i")
        e.press("i")
        e.run(70)
        r[0xC01] = episode
        e.run(245)
        shot(f"tarot-{episode}")
        e.run(715)
        assert r[0x85] == 0x87 and r[0x84] == 0x92 + 34 * episode
        shot(f"order-{episode}")
    e.load_state(menu)
    e.press("i")
    e.run(100)
    shot("mode")
    e.press("i")
    e.run(420)
    assert r[0x85] == 0x87 and r[0x84] == 0x92
    shot("order-0")
    e.run(6900)
    shot("cards")
    battle = e.save_state()
    for t in range(120):
        tap(6, True)
        if e.image().getbbox() and r[0xB53]:
            shot(f"battle-{r[0x810]}")
        if bytes(r[0xB50:0xB54]) == bytes.fromhex("d6870000") and e.image().getbbox():
            e.run(8)
            shot("chapter")
            break
    else:
        raise AssertionError("chapter not reached")
    stage = e.save_state()
    assert bytes(cd[0xC000:0xC004]) == bytes.fromhex("ad012cf0")
    e.load_state(battle)
    # Lose both rounds to reach the distinct continuation menu.
    for _ in range(100):
        if 0 < r[0x802] <= r[0x804] and r[0x803] == 0:
            r[0x802] = 1
            r[0x812] = r[0x814]
        tap(6)
        if bytes(cd[0x4000:0x4004]) == bytes.fromhex("a9348518"):
            break
    else:
        raise AssertionError("continue screen not reached")
    e.run(310)
    shot("continue")
    print("warnings, file slots, arena, orders, card battles", flush=True)
    for episode, count in enumerate((8, 7, 7)):
        for scene in range(count):
            e.load_state(stage)
            r[0xC01] = episode
            r[0xC02] = scene
            for _ in range(200):
                e.run(4)
                if bytes(cd[0xC000:0xC004]) != bytes.fromhex("ad012cf0"):
                    break
            else:
                raise RuntimeError((episode, scene, "scene did not load"))
            start = e.save_state()
            for i in range(5):
                tap(8)
                record_bank()
                if i in (1, 4) and e.image().getbbox():
                    shot(f"scene-{episode}-{scene}-{i}")
            assert (out / f"scene-{episode}-{scene}-4.png").exists() or (
                out / f"scene-{episode}-{scene}-1.png"
            ).exists()
        print("episode", episode + 1, "loaded", count, "scene entries", flush=True)

    # Substitute a location number for the map cursor. Return at $7311 so
    # the game still initializes the palette and loads each room from CD.
    for episode, scene in ((1, 2), (1, 3), (2, 1), (2, 2)):
        e.load_state(stage)
        r[0xC01], r[0xC02] = episode, scene
        cd[0x32F0] = 0x60  # Return from map to its story destination.
        for i in range(3):
            tap(8)
            record_bank()
        shot(f"destination-{episode}-{scene}")
    for location in range(24):
        e.load_state(stage)
        r[0xC01] = 1 + location // 12
        r[0xC02] = 2 if location < 12 else 1
        if location in (7, 12):
            r[0xC02] += 1  # These are mandatory stops on the first visit.
        cd[0x32F0:0x32F8] = [
            0xA9,
            1 + location % 12,
            0x8D,
            0x35,
            0x2A,
            0x4C,
            0x11,
            0x73,
        ]
        r[0xB13] = 0
        for i in range(3):
            tap(8)
            record_bank()
        shot(f"location-{location:02}")
    print("24 map locations,", len(loaded), "distinct script banks matched", flush=True)
    assert loaded == set(banks), sorted(set(banks) - loaded)

    # Test slot 1 using a known chapter and scene, then return the emulated
    # backup RAM to the title screen. Select Load -> File 1 -> Scenario.
    e.load_state(start)
    tap(114)
    r[0xC01] = 1
    r[0xC02] = 1
    tap(20)
    saved = bytes(e.mem(0x1EE000))
    assert saved[0x31:0x33] == b"\x01\x01"
    e.load_state(menu)
    e.mem(0x1EE000)[:] = saved
    e.press("down")
    e.press("i")
    e.run(200)
    e.press("i")
    e.run(350)
    e.press("i")
    e.run(700)
    assert bytes(r[0xC01:0xC03]) == b"\x01\x01"
    shot("loaded")
    print("slot 1 saved and loaded", flush=True)

    # Play from the last story scene through the save prompt, settlement
    # and credits. There are 24 alternating staff and illustration screens.
    e.load_state(start)
    backup = bytes(e.mem(0x1EE000))
    credits = set()
    for i in range(85):
        tap(6)
        if i in (18, 19, 22, 24, 83):
            shot(f"finish-{i}")
        if (
            r[0xC01] == 255
            and 0 < r[0xC02] < 24
            and r[0xC02] % 2
            and e.image().getbbox()
        ):
            credits.add(r[0xC02])
            shot(f"credits-{r[0xC02]:02d}")
    assert bytes(cd[0x2000:0x2004]) == bytes.fromhex("20c8629c")
    assert bytes(e.mem(0x1EE000)) != backup
    assert len(credits) == 12, credits
    print(
        "save prompt -> settlement ->", len(credits), "credit pages -> final accounts"
    )

    # Unlock the bonus illustration, then use the game's hidden sequence.
    r[0xC0A] = 1
    for _ in range(2):
        e.press("i")
        e.run(300)
    for key in ("up", "down", "up", "right", "left", "select"):
        e.press(key)
    e.run(510)
    shot("bonus")
    first = e.image()
    e.press("i")
    e.run(330)
    shot("preview")
    assert (
        first.getbbox()
        and e.image().getbbox()
        and first.tobytes() != e.image().tobytes()
    )
    print("bonus menu -> scenario previews")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "disc", "bios", "bin", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    bios = args.bios.read_bytes()
    if len(bios) == 262656:
        bios = bios[512:]
    if hashlib.md5(bios).hexdigest() != "38179df8f4ac870017db21ebcbf53114":
        raise ValueError("Expected Japanese Super System Card 3.0")
    args.out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        system = Path(temp).resolve()
        (system / "syscard3.pce").write_bytes(bios)
        emu = Emu(args.core.resolve(), args.disc.resolve(), system)
        try:
            with args.bin.open("rb") as image:
                run(emu, args.out, signatures(image))
        finally:
            emu.close()
