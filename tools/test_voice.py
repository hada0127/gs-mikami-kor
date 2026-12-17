"""Play the three scenario previews and check their subtitle band.

The patched disc is booted fresh and taken to the bonus menu. Each preview is
compared frame by frame against the same disc with the subtitle start call
replaced by NOPs in RAM, and the slide frames also against the Japanese disc
from a saved bonus-menu state.
"""

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import bdf
import voice
from retro import Emu
from script import ROOT

X, Y = 32, 219  # Band: BAT rows 27-29, columns 4-27. Frames have 3 extra top lines.
FRAMES = 1900  # Past the menu redraw at cmd+1742.
SLIDES = (92, 1634)  # Slide frames, the same picture data on both discs.
TOLERANCE = 6  # 100 ms at 59.826 frames per second.
# Game-caused blanking of the white subtitle text, measured in WP5 voice-01
# (.work/voice/wp5/voice-01/report.json dropout_frames): the slide palette fade
# drops one frame in every 10, and the BAT clear between slides lasts up to 11
# frames. Any other gap in a cue fails.
FADE_BLINK = 1  # Frames per fade blink.
FADE_PERIOD = 10  # Frames between fade blinks.
SLIDE_CLEAR = 11  # Longest slide-change clear.
SLIDE_PERIOD = 300  # Frames per slide: clears start near cmd+82, +383, +684, +985, +1285.
START_CALL = 0x2000 + voice.HOOK[0] - 0x6000 + 0x41  # sec / jsr call, CD-RAM bank $81.


def to_bonus(e):
    """Fresh boot -> first case -> last scene -> ending -> hidden bonus menu."""
    r = e.ram()
    cd = e.mem(0x100000)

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
    e.run(1800)
    e.press("start")
    e.run(500)
    assert bytes(cd[0x2000:0x2004]) == bytes.fromhex("a9348518"), "menu"
    e.press("i")
    e.press("i")
    e.run(7320)
    for _ in range(120):
        tap(6, True)
        if bytes(r[0xB50:0xB54]) == bytes.fromhex("d6870000") and e.image().getbbox():
            break
    else:
        raise AssertionError("chapter not reached")
    e.run(8)
    r[0xC01], r[0xC02] = 2, 6
    for _ in range(200):
        e.run(4)
        if bytes(cd[0xC000:0xC004]) != bytes.fromhex("ad012cf0"):
            break
    tap(85 * 6)
    r[0xC0A] = 1
    for _ in range(2):
        e.press("i")
        e.run(300)
    for key in ("up", "down", "up", "right", "left", "select"):
        e.press(key)
    e.run(510)


def wait_play(e, i):
    """Run until the CD-DA play command for preview i. Returns the previous frame."""
    r = e.ram()
    for _ in range(400):
        before = np.asarray(e.image())
        e.run(1)
        if r[0xF8] == 0x15 + i and r[0xFF] == 0x83:
            return before
    raise AssertionError(("play command not seen", i))


def play(e, state, i, disable=False, frames=FRAMES):
    """Select preview i from the bonus menu. Returns frames cmd-1 .. cmd+frames."""
    e.load_state(state)
    e.press("i")
    e.run(330)
    for _ in range(i):
        e.press("down")
    if disable:
        cd = e.mem(0x100000)
        assert bytes(cd[START_CALL : START_CALL + 2]) == b"\x38\x20"
        cd[START_CALL : START_CALL + 4] = [0xEA] * 4
    e.run(4, ["i"])
    out = [wait_play(e, i), np.asarray(e.image())]
    for _ in range(frames):
        e.run(1)
        out.append(np.asarray(e.image()))
    return np.array(out)


def footprint(want):
    """Text pixels and the one-pixel ring around them, clipped to the band."""
    padded = np.pad(want, 1)
    near = np.zeros_like(want)
    for dy in range(3):
        for dx in range(3):
            near |= padded[dy : dy + want.shape[0], dx : dx + want.shape[1]]
    return want, near & ~want


def shows(band, want):
    """Light text pixels with a dark outline: the picture may show elsewhere."""
    text, ring = footprint(want)
    return bool((band[text].min(axis=-1) >= 200).all() and (band[ring].max(axis=-1) <= 40).all())


def stray(run, other, cues, font, first, last):
    """Frames first..last-1 (cmd-relative) differing outside the footprints of
    the cues that may be on screen (start .. end + TOLERANCE)."""
    masks = [(start, end, np.logical_or(*footprint(voice.bitmap(lines, font))))
             for start, end, lines in cues]
    frames = []
    for f in range(first, last):
        diff = (run[f + 1] != other[f + 1]).any(axis=2)
        allowed = np.zeros((voice.HEIGHT, voice.WIDTH), bool)
        for start, end, mask in masks:
            if start <= f <= end + TOLERANCE:
                allowed |= mask
        diff[Y : Y + voice.HEIGHT, X : X + voice.WIDTH] &= ~allowed
        if diff.any():
            frames.append(f)
    return frames


# Previews 1 and 2 start their first cue while the bonus menu is still up;
# until the game blanks it, the glyph tiles hide the menu behind the text
# span. Only these frames, and only band pixels, are excused.
MENU_OVERLAP = {"preview_15": range(1, 10), "preview_16": range(1, 10)}


def footprint_diffs(name, cues, font, run, reference):
    """(excused menu-overlap frames, failing frames) against the reference run."""
    band = np.zeros(run.shape[1:3], bool)
    band[Y : Y + voice.HEIGHT, X : X + voice.WIDTH] = True
    excused, failing = [], []
    for f in stray(run, reference, cues, font, -1, len(run) - 1):
        inside = not (run[f + 1] != reference[f + 1]).any(axis=2)[~band].any()
        (excused if inside and f in MENU_OVERLAP.get(name, ()) else failing).append(f)
    return excused, failing


def text(frame):
    return frame[Y : Y + voice.HEIGHT, X : X + voice.WIDTH].min(axis=2) >= 200


def gaps(frames):
    """Runs of consecutive frame numbers as (first, length)."""
    out = []
    for f in frames:
        if out and f == out[-1][0] + out[-1][1]:
            out[-1] = (out[-1][0], out[-1][1] + 1)
        else:
            out.append((f, 1))
    return out


def judge(start, end, shown, dark):
    """Continuity verdict for one cue.

    shown: frames in start-1 .. end where the band equals the cue bitmap.
    dark: frame -> True when the band shows no text at all.
    """
    dropouts = [f for f in range(start, end) if f not in shown]
    runs = gaps(dropouts)
    blinks = [f for f, n in runs if n == FADE_BLINK]
    clears = [n for _, n in runs if n > FADE_BLINK]
    first = min(shown) if shown else None
    last = max(shown) if shown else None
    cue = {
        "start": start,
        "end": end,
        "first_shown": first,
        "last_shown": last,
        "dropout_frames": dropouts,
        "longest_dropout": max((n for _, n in runs), default=0),
        "slide_clears": len(clears),
    }
    cue["pass"] = bool(
        shown
        and start - 1 not in shown
        and end not in shown
        and first - start <= TOLERANCE
        and end - 1 - last <= SLIDE_CLEAR  # last-visible boundary
        and cue["longest_dropout"] <= SLIDE_CLEAR
        and len(clears) <= 1 + (end - start) // SLIDE_PERIOD
        and all(b - a >= FADE_PERIOD for a, b in zip(blinks, blinks[1:]))
        and all(dark[f] for f in dropouts)
    )
    return cue


def self_check():
    """A cue visible only on its first frame must fail."""
    start, end = 106, 263
    dark = dict.fromkeys(range(start - 1, end + 1), True)
    assert not judge(start, end, {start}, dark)["pass"], "first-frame-only cue passed"
    assert judge(start, end, set(range(start, end)), dark)["pass"], "full cue failed"


def overlap_self_check():
    """Band differences are excused only in previews 1-2, frames 1-9."""
    reference = np.zeros((40, 243, 256, 3), np.uint8)
    for name, f, y, expect in (("preview_15", 5, Y, ([5], [])),
                               ("preview_15", 20, Y, ([], [20])),
                               ("preview_17", 5, Y, ([], [5])),
                               ("preview_16", 5, Y - 1, ([], [5]))):
        run = reference.copy()
        run[f + 1, y, X] = 255
        got = footprint_diffs(name, [], None, run, reference)
        assert got == expect, (name, f, y, got)


def tsv_self_check():
    """voice.check must reject each malformed timing or source row."""
    ja = voice.rows("voice_ja.tsv", ["segment_id", "cue_id", "start_ms", "end_ms", "speaker",
                                     "text", "source", "review_status"])
    ko = voice.rows("voice_ko.tsv", ["segment_id", "cue_id", "start_frame", "end_frame", "text"])
    first, second = ("preview_15", "1"), ("preview_15", "2")
    cases = (  # (table, key, field, value, expected error)
        ("ja", first, "end_ms", ja[first]["start_ms"], "Japanese interval"),
        ("ja", second, "start_ms", str(int(ja[first]["end_ms"]) - 1), "Japanese interval"),
        ("ja", first, "text", "", "empty Japanese"),
        ("ja", first, "source", " ", "empty Japanese"),
        ("ko", second, "start_frame", str(int(ko[second]["start_frame"]) + 2), "frames differ"),
    )
    voice.check(ja, ko)
    for table, key, field, value, error in cases:
        rows = {"ja": dict(ja), "ko": dict(ko)}
        rows[table][key] = {**rows[table][key], field: value}
        try:
            voice.check(rows["ja"], rows["ko"])
        except ValueError as raised:
            assert error in str(raised), (field, raised)
            continue
        raise AssertionError(("TSV check accepted", table, key, field, value))


def check_segment(name, cues, font, run, reference, jp, out):
    report = {"segment": name, "cues": []}
    excused, failing = footprint_diffs(name, cues, font, run, reference)
    report["menu_overlap_frames"] = excused
    report["outside_footprint_diff_frames_vs_disabled"] = failing
    report["outside_footprint_diff_frames_vs_jp"] = stray(run, jp, cues, font, *SLIDES)
    report["after_stop_equal"] = bool((run[-1] == reference[-1]).all())
    ok = not report["outside_footprint_diff_frames_vs_disabled"]
    ok &= not report["outside_footprint_diff_frames_vs_jp"] and report["after_stop_equal"]
    shots = []
    band = [text(frame) for frame in run[1:]]  # band[f] is frame cmd+f
    dark = [not mask.any() for mask in band]
    covered = set()
    for n, (start, end, lines) in enumerate(cues, 1):
        want = voice.bitmap(lines, font)
        shown = {f for f in range(start - 1, end + 1) if (text(run[f + 1]) == want).all()}
        cue = {"cue": n, **judge(start, end, shown, dark)}
        ok &= cue["pass"]
        covered.update(range(start, end))
        report["cues"].append(cue)
        for label, f in (("s-1", start - 1), ("s", start), ("e-1", end - 1), ("e", end)):
            path = out / f"{name}-{n:02d}-{label}.png"
            Image.fromarray(run[f + 1]).save(path)
            shots.append((f"{name} #{n} {label} f{f}", run[f + 1]))
    # Between cues after the first slide is drawn, the band stays empty.
    loose = [f for f in range(SLIDES[0], voice.LAST_FRAME) if f not in covered and not dark[f]]
    report["text_outside_cues"] = loose
    ok &= not loose
    report["pass"] = bool(ok)
    return report, shots


def sheet(shots, path):
    """Bottom 72 lines of each capture, four per row."""
    cell_w, cell_h = 256, 72 + 12
    rows = (len(shots) + 3) // 4
    image = Image.new("RGB", (4 * cell_w, rows * cell_h), (40, 40, 40))
    draw = ImageDraw.Draw(image)
    for k, (label, frame) in enumerate(shots):
        x, y = (k % 4) * cell_w, (k // 4) * cell_h
        draw.text((x + 2, y), label, fill=(255, 255, 0))
        image.paste(Image.fromarray(frame[-72:]), (x, y + 12))
    image.save(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "jp_cue", "ko_cue", "system", "jp_state", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    tsv_self_check()
    self_check()
    overlap_self_check()
    print("self-checks pass: TSV rejects 5 malformed rows; first-frame-only cue fails; "
          "band differences fail outside previews 1-2 frames 1-9", flush=True)
    font = bdf.load(ROOT / "font/Galmuri11.bdf")
    cues = voice.cues()
    e = Emu(args.core.resolve(), args.ko_cue.resolve(), args.system.resolve())
    to_bonus(e)
    e.shot(args.out / "bonus.png", 1)
    state = e.save_state(args.out / "ko-bonus.state")
    # A second copy of the core: a library reused after retro_deinit keeps state.
    core = args.out / "jp-core.so"
    core.write_bytes(args.core.read_bytes())
    jp = Emu(core.resolve(), args.jp_cue.resolve(), args.system.resolve())
    jp_state = args.jp_state.read_bytes()
    jp_runs = [play(jp, jp_state, i) for i in range(3)]
    jp.close()
    core.unlink()
    reports, shots = [], []
    for i, name in enumerate(voice.PREVIEWS):
        run = play(e, state, i)
        reference = play(e, state, i, disable=True)
        report, images = check_segment(name, cues[name], font, run, reference, jp_runs[i], args.out)
        reports.append(report)
        shots += images
        print(name, "pass" if report["pass"] else "FAIL", flush=True)
    # Save and load in the middle of preview 16.
    play(e, state, 1, frames=500)
    middle = e.save_state()
    first, second = [], []
    for frames in (first, second):
        e.load_state(middle)
        for _ in range(200):
            e.run(1)
            frames.append(text(np.asarray(e.image())))
    resumed = any(f.any() for f in first) and all((p == q).all() for p, q in zip(first, second))
    # Back in the menu after preview 15, select it again.
    play(e, state, 0, frames=FRAMES + 300)
    e.press("i")
    wait_play(e, 0)
    start, end, lines = cues["preview_15"][1]
    e.run(start + 10)
    replay = bool((text(np.asarray(e.image())) == voice.bitmap(lines, font)).all())
    e.shot(args.out / "replay.png", 1)
    e.close()
    summary = {
        "segments": reports,
        "save_load_resume_equal": bool(resumed),
        "replay_preview_15_cue_2": replay,
    }
    (args.out / "report.json").write_text(json.dumps(summary, indent=1) + "\n")
    sheet(shots, args.out / "contact-sheet.png")
    failed = [r["segment"] for r in reports if not r["pass"]]
    print("save/load", resumed, "replay", replay, "failed", failed)
    if failed or not resumed or not replay:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
