"""Build a fresh disc and verify five ADPCM order subtitle clips."""

import argparse
import ctypes as C
import hashlib
import json
import os
import re
import shutil
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

import bdf
import voice
from build import build
from pack import DESCRIPTORS
from retro import Emu
from script import ROOT, SECTORS, START, read_track
from test_voice import footprint, shows

BAND = (32, 219, 192, 24)
TOLERANCE = 6  # 100 ms at 59.826 frames/s.
FRAMES = (4300, 4800, 2400)
SEGMENTS = (
    ("order_01_intro", "order_01_prebattle"),
    ("order_02_intro", "order_02_prebattle"),
    ("order_03_intro",),
)
EXPECTED = ((558, 1422), (1030, 2135), (1030,))


# The VBlank hook polls ADPCM status $180C bit 3 once per frame, so the runtime
# anchor (state 1) lands on the hardware AD START frame or the next one.
MAX_ANCHOR_OFFSET = 1
# A cue not prepared in time is shown late instead of delaying the game.
MAX_START_DELAY = 2
ACCEPTANCE = ("Acceptance: total boundary error (anchor offset from hardware AD START + "
              "first display / BAT restore delay) <= 6 frames (100 ms), and every cue "
              "first shown <= 2 frames after its start. The exact s/e boundary captures "
              "are informational and not acceptance criteria.")
# Banks holding the order and bonus loaders: resident $80, order bank $81
# (sectors 1887-1890), bonus bank $81 (voice.OVERLAY) and bank $86 (0x3BC000).
CODE_BANKS = ((0x1000, 0x4000), (1887 * 2048, 0x6000),
              (voice.OVERLAY + 0x6000, 0x6000), (0x3BC000, 0x8000))
# Record-shaped bytes in CODE_BANKS that are not loader records.
KNOWN = {0x3BD10F: "bank $86 $910E code (cmp #$00, bne, stz $3200,x), not a record; "
                   "present in the original"}


def reused_sectors():
    previews = range(voice.FIRST_SECTOR, voice.FIRST_SECTOR + 2 * len(voice.PREVIEWS))
    return {s for group in voice.ORDER_SECTORS for s in group} | set(previews)


def patched_track(path):
    with path.open("rb") as image:
        image.seek(START * 2352)
        return b"".join(image.read(2352)[16:2064] for _ in range(SECTORS))


def check_redirected(original, data):
    """Every reused order sector is an original dialogue source sector whose
    pack.py descriptor bytes are gone from the patched track."""
    selected = {s for group in voice.ORDER_SECTORS for s in group}
    source = read_track(original)
    obsolete = set()
    for pointer in DESCRIPTORS:
        descriptor = source[pointer:pointer+8]
        sector = int.from_bytes(descriptor[1:3], "little")
        obsolete.update(range(sector, sector + descriptor[3]))
        if descriptor in data:
            raise AssertionError(("obsolete descriptor remains", hex(pointer)))
    assert selected <= obsolete, sorted(selected - obsolete)
    return sorted(selected)


def heuristic_descriptor_scan(data, selected):
    """Heuristic whole-track scan, not an exhaustive reader proof: 8-byte
    loader-shaped records (zero byte 0 and 4, count 1-32, byte length within
    the span) covering a reused sector. Records of another shape are missed."""
    aliases = []
    pos = 0
    while True:
        pos = data.find(b"\0", pos)
        if pos < 0 or pos + 8 > len(data):
            break
        sector = data[pos+1] | data[pos+2] << 8
        count = data[pos+3]
        size = int.from_bytes(data[pos+5:pos+8], "little")
        if (0 < count <= 32 and data[pos+4] == 0 and size <= count * 2048
                and any(sector <= s < sector + count for s in selected)):
            aliases.append((pos, sector, count))
        pos += 1
    return aliases


def bank_references(data, selected, own):
    """References to reused sectors in the loader banks (CODE_BANKS).

    1. Each sector number in the game's LBA byte orders: table order 00 lo mid
       ($407E/$4081 descriptors and $6C65 clip records: byte 0 = LBA bits
       16-23, bytes 1-2 = bits 0-15), BIOS _cl/_ch/_dl order 00 mid lo, and
       immediate stores lda #lo/sta $FE and lda #mid/sta $FD.
    2. Every offset shaped like such a record (bytes 0 and 4 zero, count in
       byte 3) whose range covers a reused sector, however its pointer is
       computed. Records outside these banks are not covered.
    Hits inside this build's hook ranges (own) or listed in KNOWN are
    explained; any other hit fails.
    """
    hits, calls = [], 0
    for start, base in CODE_BANKS:
        bank = data[start:start + 0x2000]
        calls += len(re.findall(rb"\x20(?:\x7e\x40|\x81\x40|\x39\x60)", bank))
        for sector in selected:
            lo, mid = sector & 255, sector >> 8
            for kind, pattern in (("table", bytes([0, lo, mid])), ("bios", bytes([0, mid, lo])),
                                  ("lda-sta-fe", bytes([0xA9, lo, 0x85, 0xFE])),
                                  ("lda-sta-fd", bytes([0xA9, mid, 0x85, 0xFD]))):
                for m in re.finditer(re.escape(pattern), bank):
                    hits.append((start + m.start(), kind, sector))
        for at in range(len(bank) - 7):
            if bank[at] == bank[at+4] == 0 and bank[at+3]:
                first, count = bank[at+1] | bank[at+2] << 8, bank[at+3]
                for sector in (s for s in selected if first <= s < first + count):
                    hits.append((start + at, f"record {first}+{count}", sector))
    listed = []
    for offset, kind, sector in sorted(set(hits)):
        explanation = KNOWN.get(offset, "UNEXPLAINED")
        if any(a <= offset < b for a, b in own):
            explanation = "this build's loader record"
        listed.append({"offset": hex(offset), "kind": kind, "sector": sector,
                       "explanation": explanation})
    return {"loader_call_sites": calls, "hits": listed}


def timing(anchor, ad_start, delays):
    """Anchor offset from hardware AD START and total boundary errors per cue.

    delays: first-display or BAT-restore delay frames (None = not seen).
    """
    offset = None if anchor is None else anchor - ad_start
    totals = [None if offset is None or d is None else offset + d for d in delays]
    ok = (offset is not None and 0 <= offset <= MAX_ANCHOR_OFFSET
          and all(t is not None and t <= TOLERANCE for t in totals))
    return offset, totals, ok


def self_check():
    """A runtime anchor later than the hardware start bound must fail."""
    assert timing(100, 100, [0, 1])[2], "on-time anchor failed"
    assert not timing(101 + MAX_ANCHOR_OFFSET, 100, [0, 1])[2], "delayed anchor passed"
    assert not timing(100, 100, [TOLERANCE + 1])[2], "late cue passed"


def selected_reads(log):
    selected = {s for group in voice.ORDER_SECTORS for s in group}
    result = []
    for frame, lba, count in re.findall(r"CD READ (\d+) lba=(\d+) count=(\d+)",
                                       Path(log).read_text()):
        sector = int(lba) - START
        count = int(count)
        if any(sector <= s < sector + count for s in selected):
            result.append((sector, count))
    return result


def stream_reads(log, baseline, start, stop):
    return [(int(lba) - START, int(count))
            for frame, lba, count in re.findall(
                r"CD READ (\d+) lba=(\d+) count=(\d+)", Path(log).read_text())
            if start <= int(frame) - baseline - 1 <= stop]


def bat_band(emu):
    vram = np.zeros(65536, np.uint16)
    sat = np.zeros(256, np.uint16)
    pal = np.zeros(512, np.uint16)
    regs = np.zeros(12, np.uint16)
    ptr = lambda a: a.ctypes.data_as(C.c_void_p)
    emu.core.retro_diag_vdc(ptr(vram), ptr(sat), ptr(pal), ptr(regs))
    return np.concatenate([vram[0x6C4 + 64 * row:0x6DC + 64 * row] for row in range(3)])


def diag_take(emu):
    written = np.zeros(0x200000, np.uint8)
    executed = np.zeros(0x200000, np.uint32)
    emu.core.retro_diag_take(written.ctypes.data_as(C.c_void_p),
                             executed.ctypes.data_as(C.c_void_p))
    return written


def outside_hash(image):
    pixels = image.copy()
    x, y, w, h = BAND
    pixels[y:y+h, x:x+w] = 0
    return hashlib.sha256(pixels.tobytes()).hexdigest()


def audio_events(path, baseline, expected):
    log = path.read_text()
    starts = [int(n) - baseline - 1 for n in re.findall(r"AD START (\d+)", log)]
    ends = [int(n) - baseline - 1 for n in re.findall(r"AD END (\d+)", log)]
    pcm = {int(frame) - baseline - 1: (int(count), digest)
           for frame, count, digest in re.findall(
               r"AD PCM (\d+) samples=(\d+) hash=([0-9a-f]+)", log)}
    result = []
    for guess in expected:
        matches = [n for n in starts if abs(n - guess) < 100]
        if len(matches) != 1:
            raise AssertionError((path, "AD start", guess, matches))
        start = matches[0]
        stop = next((n for n in ends if n > start), None)
        if stop is None:
            raise AssertionError((path, "AD end", start))
        result.append((start, stop, pcm.get(stop)))
    return result


def run(core, disc, system, out, ep, variant, cues):
    log = out / f"{variant}-{ep}.log"
    os.environ["PCE_TRACE"] = str(log)
    os.environ["PCE_TRACE_NOVIDEO"] = "1"
    os.environ["PCE_ADPCM_PCM_PREFIX"] = str(out / f"{variant}-{ep}")
    os.environ.pop("PCE_TRACE_PCS", None)
    core_copy = out / f"{variant}-{ep}-core.so"
    shutil.copyfile(core, core_copy)
    emu = Emu(core_copy.resolve(), disc.resolve(), system.resolve())
    emu.run(150)
    emu.press("start")
    emu.run(1800)
    emu.press("start")
    emu.run(500)
    assert bytes(emu.mem(0x100000)[0x2000:0x2004]) == bytes.fromhex("a9348518")
    baseline = emu.nframe
    if variant == "jp":
        diag_take(emu)  # Exclude boot/setup writes from the order path.
    ram = emu.ram()
    cd = emu.mem(0x100000)
    bank7f = emu.mem(0xD0000)
    bank7f_before = bytes(bank7f[0x2E000:0x30000]) if variant == "jp" else None
    _, _, labels, order_banks = voice.order_images()
    state_at = 0x2E000 + labels["state"] - 0xC000
    mode_at = 0x2E000 + labels["mode"] - 0xC000
    anchor = {}
    pictures = {}
    bats = {}
    edges = {}
    hashes = []
    bands = []
    previous = None
    disabled_modes = set()
    update_at = 0x2E000 + labels["update"] - 0xC000
    for f in range(FRAMES[ep]):
        if f == 118:
            ram[0xC01] = ep
        emu.run(1, ["i"] if f in (0, 24) else ())
        if variant == "disabled":
            for segment in SEGMENTS[ep]:
                mode = voice.ORDERS.index(segment)
                if (mode not in disabled_modes and bank7f[mode_at] == mode
                        and bank7f[state_at] == 0
                        and bytes(bank7f[0x2E000:0x2E004]) == order_banks[mode][:4]
                        and bank7f[update_at] == 0xAD):
                    bank7f[update_at] = 0x60  # RTS: keep loader, hook and audio timing.
                    disabled_modes.add(mode)
        image = np.asarray(emu.image())
        hashes.append(outside_hash(image))
        bands.append(image[219:243, 32:224].copy())
        if variant in ("patched", "disabled"):
            for n, segment in enumerate(SEGMENTS[ep]):
                mode = voice.ORDERS.index(segment)
                if segment not in anchor and bank7f[state_at] == 1 and bank7f[mode_at] == mode:
                    anchor[segment] = f
                    for j, (start, end, _) in enumerate(cues[segment], 1):
                        if start == 0 and previous is not None:
                            pictures[(segment, j, "s-1")] = previous.copy()
                            bats[(segment, j, "s-1")] = previous_bat.copy()
                if segment not in anchor:
                    continue
                rel = f - anchor[segment]
                for j, (start, end, _) in enumerate(cues[segment], 1):
                    for kind, when in (("s", start), ("e", end)):
                        if 0 <= rel - when <= TOLERANCE:
                            edges[(segment, j, kind, rel - when)] = (
                                image[219:243, 32:224].copy(), bat_band(emu))
                    for label, when in (("s-1", start-1), ("s", start),
                                        ("e-1", end-1), ("e", end)):
                        if rel == when:
                            pictures[(segment, j, label)] = image.copy()
                            bats[(segment, j, label)] = bat_band(emu)
        previous = image
        if variant in ("patched", "disabled"):
            previous_bat = bat_band(emu) if f < max(EXPECTED[ep]) + 30 else None
    events = audio_events(log, baseline, EXPECTED[ep])
    all_starts = [int(n) - baseline - 1 for n in re.findall(
        r"AD START (\d+)", log.read_text())]
    raw_audio = [out / f"{variant}-{ep}-{all_starts.index(event[0]) + 1}.pcm"
                 for event in events]
    game_writes = int(np.count_nonzero(diag_take(emu)[0xFE000:0x100000] & 1)) if variant == "jp" else None
    changed = (sum(a != b for a, b in zip(bank7f_before, bank7f[0x2E000:0x30000]))
               if variant == "jp" else None)
    emu.close()
    core_copy.unlink()
    return dict(anchor=anchor, pictures=pictures, bats=bats, hashes=hashes, bands=bands,
                edges=edges, events=events,
                game_writes_bank7f=game_writes, changed_bytes_bank7f=changed,
                raw_audio=raw_audio, baseline=baseline, log=str(log))


def contact_sheet(shots, path):
    cell_w, cell_h = 256, 60
    image = Image.new("RGB", (4*cell_w, ((len(shots)+3)//4)*cell_h), (40, 40, 40))
    draw = ImageDraw.Draw(image)
    for k, (label, frame) in enumerate(shots):
        x, y = k % 4 * cell_w, k // 4 * cell_h
        draw.text((x+2, y), label, fill=(255, 255, 0))
        image.paste(Image.fromarray(frame[-48:]), (x, y+12))
    image.save(path)


def save_load_order(core, disc, system, out):
    os.environ.pop("PCE_TRACE", None)
    os.environ.pop("PCE_ADPCM_PCM_PREFIX", None)
    core_copy = out / "save-load-core.so"
    shutil.copyfile(core, core_copy)
    emu = Emu(core_copy.resolve(), disc.resolve(), system.resolve())
    emu.run(150)
    emu.press("start")
    emu.run(1800)
    emu.press("start")
    emu.run(500)
    ram = emu.ram()
    for f in range(1700):
        if f == 118:
            ram[0xC01] = 0
        emu.run(1, ["i"] if f in (0, 24) else ())
    state = emu.save_state()
    first = []
    for _ in range(120):
        emu.run(1)
        first.append(hashlib.sha256(np.asarray(emu.image()).tobytes()).hexdigest())
    emu.shot(out / "order-save-load-before.png", 1)
    emu.load_state(state)
    second = []
    for _ in range(120):
        emu.run(1)
        second.append(hashlib.sha256(np.asarray(emu.image()).tobytes()).hexdigest())
    emu.shot(out / "order-save-load-after.png", 1)
    emu.close()
    core_copy.unlink()
    return first == second


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("core", "jp_cue", "system", "jp_bin", "out"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=False)
    self_check()
    print("self-check pass: delayed anchor and late cue fail", flush=True)
    print(ACCEPTANCE, flush=True)
    patched_bin = args.out / "ko.bin"
    build(args.jp_bin, patched_bin)
    data = patched_track(patched_bin)
    order_hook, labels, _, _ = voice.order_images()
    resident = 0x1000 + labels["tail"] - 0x4000
    own = ((resident, resident + len(order_hook)),
           (voice.OVERLAY + voice.HOOK[0], voice.OVERLAY + voice.HOOK[1]))
    selected = sorted(reused_sectors())
    space = {
        "redirected_order_sectors": check_redirected(args.jp_bin, data),
        "heuristic_descriptor_aliases": [
            alias for alias in heuristic_descriptor_scan(data, selected)
            if not any(a <= alias[0] < b for a, b in own)],
        "loader_bank_references": bank_references(data, selected, own),
        "coverage": "heuristic: loader banks $80/$81/$81(bonus)/$86 and loader-shaped "
                    "records; other overlays only through the traced forced paths below",
        "trace_bounds": "forced order 1-3 paths from the menu for %s frames each; "
                        "not a natural playthrough" % (FRAMES,),
    }
    unexplained = [h for h in space["loader_bank_references"]["hits"]
                   if h["explanation"] == "UNEXPLAINED"]
    assert not space["heuristic_descriptor_aliases"] and not unexplained, space
    for hit in space["loader_bank_references"]["hits"]:
        print("sector reference", hit, flush=True)
    patched_cue = args.out / "ko.cue"
    patched_cue.write_text(args.jp_cue.read_text().replace('"jp.bin"', '"ko.bin"'))
    cues = voice.cues()
    font = bdf.load(ROOT / "font/Galmuri11.bdf")
    report = {"acceptance": ACCEPTANCE, "sector_space": space}
    shots = []
    passed = True
    for ep in range(3):
        runs = {
            name: run(args.core, patched_cue if name != "jp" else args.jp_cue,
                      args.system, args.out, ep, name, cues)
            for name in ("patched", "disabled", "jp")
        }
        expected_reads = (
            ((9513, 2), (12818, 3)),
            ((2743, 2), (5459, 1), (6033, 2)),
            ((3524, 2),),
        )[ep]
        assert selected_reads(runs["patched"]["log"]) == list(expected_reads)
        assert selected_reads(runs["disabled"]["log"]) == list(expected_reads)
        assert selected_reads(runs["jp"]["log"]) == []
        assert runs["jp"]["game_writes_bank7f"] == 0
        assert runs["jp"]["changed_bytes_bank7f"] == 0
        for n, segment in enumerate(SEGMENTS[ep]):
            patched, disabled, clean = (runs[k] for k in ("patched", "disabled", "jp"))
            pa, pb, ph = patched["events"][n]
            da, db, dh = disabled["events"][n]
            ja, jb, jh = clean["events"][n]
            audio_ok = ph is not None and ph == dh == jh
            raw = [runs[name]["raw_audio"][n] for name in ("patched", "disabled", "jp")]
            raw_hashes = [hashlib.sha256(path.read_bytes()).hexdigest() for path in raw]
            raw_ok = len(set(raw_hashes)) == 1
            streams = [stream_reads(run_["log"], run_["baseline"], start, stop)
                       for run_, start, stop in ((patched, pa, pb), (disabled, da, db),
                                                 (clean, ja, jb))]
            stream_ok = streams[0] == streams[1] == streams[2]
            a = patched["anchor"].get(segment)
            d = disabled["anchor"].get(segment)
            outside = [] if a is None or d is None else [
                r for r in range(min(pb-a, db-d))
                if patched["hashes"][a+r] != disabled["hashes"][d+r]]
            # Inside the band only the text and outline of a cue that may be
            # on screen (start .. end + TOLERANCE) may differ from the
            # subtitle-off run.
            prints = [(start, end, np.logical_or(*footprint(voice.bitmap(lines, font))))
                      for start, end, lines in cues[segment]]
            stray = [] if a is None or d is None else [
                r for r in range(min(pb-a, db-d))
                if ((patched["bands"][a+r] != disabled["bands"][d+r]).any(axis=2)
                    & ~np.logical_or.reduce([np.zeros((24, 192), bool)] + [
                        mask for start, end, mask in prints
                        if start <= r <= end + TOLERANCE])).any()]
            cue_reports = []
            for j, (start, end, lines) in enumerate(cues[segment], 1):
                want = voice.bitmap(lines, font)
                checks = {}
                for label in ("s-1", "s", "e-1", "e"):
                    key = (segment, j, label)
                    frame = patched["pictures"].get(key)
                    if frame is None:
                        checks[label] = False
                        continue
                    if label in ("s", "e-1"):
                        checks[label] = shows(frame[219:243, 32:224], want)
                    else:
                        checks[label] = bool(np.array_equal(
                            patched["bats"][key], disabled["bats"].get(key)))
                    path = args.out / f"{segment}-{j:02}-{label}.png"
                    Image.fromarray(frame).save(path)
                    shots.append((f"{segment} {j} {label}", frame))
                start_delay = next((delay for delay in range(TOLERANCE+1)
                                    if (entry := patched["edges"].get((segment, j, "s", delay))) is not None
                                    and shows(entry[0], want)), None)
                end_delay = next((delay for delay in range(TOLERANCE+1)
                                  if np.array_equal(
                                      patched["edges"].get((segment, j, "e", delay), (None, None))[1],
                                      disabled["edges"].get((segment, j, "e", delay), (None, None))[1])
                                  and patched["edges"].get((segment, j, "e", delay)) is not None), None)
                checks["start_delay_frames"] = start_delay
                checks["end_restore_delay_frames"] = end_delay
                cue_reports.append(checks)
            delays = ([c["start_delay_frames"] for c in cue_reports]
                      + [c["end_restore_delay_frames"] for c in cue_reports])
            offset, totals, timing_ok = timing(a, pa, delays)
            for c, start_total, end_total in zip(cue_reports, totals, totals[len(cue_reports):]):
                c["total_start_error_frames"] = start_total
                c["total_end_error_frames"] = end_total
            result = dict(audio_sample_equal=audio_ok and raw_ok,
                          adpcm_sample_hash=ph, adpcm_raw_sha256=raw_hashes[0],
                          stream_reads_equal=stream_ok, stream_reads=streams[0],
                          outside_band_diff_frames=outside[:20], outside_band_diff_count=len(outside),
                          outside_footprint_diff_frames=stray[:20],
                          outside_footprint_diff_count=len(stray),
                          cues=cue_reports,
                          game_writes_bank7f=clean["game_writes_bank7f"],
                          changed_bytes_bank7f=clean["changed_bytes_bank7f"],
                          ad_start_frames=(pa, da, ja), ad_end_frames=(pb, db, jb),
                          runtime_anchor_frame=a, anchor_offset_frames=offset,
                          max_total_error_frames=max((t for t in totals if t is not None),
                                                     default=None))
            late = [j for j, c in enumerate(cue_reports, 1)
                    if c["start_delay_frames"] is None or c["start_delay_frames"] > MAX_START_DELAY]
            result["late_cues"] = late
            result["pass"] = (audio_ok and raw_ok and stream_ok and not outside and not stray
                              and timing_ok and not late) and all(
                c["s-1"] and c["e-1"] for c in cue_reports)
            passed &= result["pass"]
            report[segment] = result
            print(segment, "PASS" if result["pass"] else "FAIL", "AD START", pa,
                  "anchor", a, "offset", offset, "max total error",
                  result["max_total_error_frames"], "outside", len(outside),
                  "outside footprint", len(stray), "late cues", late,
                  "audio", audio_ok, flush=True)
    contact_sheet(shots, args.out / "contact-sheet.png")
    resumed = save_load_order(args.core, patched_cue, args.system, args.out)
    report["save_load_order_01_prebattle"] = resumed
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print("order save/load", resumed, flush=True)
    if not passed or not resumed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
