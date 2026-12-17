"""Compile preview and order subtitles and install them into track 2."""

import numpy as np

import bdf
from hasm import asm
from pack import DESCRIPTORS
from script import ROOT, SECTORS

PREVIEWS = ("preview_15", "preview_16", "preview_17")
ORDERS = (
    "order_01_intro", "order_02_intro", "order_03_intro",
    "order_01_prebattle", "order_02_prebattle",
)
SEGMENTS = PREVIEWS + ORDERS
UNUSED = (
    "version_13", "preview_select",
)  # Excluded clips.
LAST_FRAME = 1733  # Earliest track 8 command after a preview play command.
SEGMENT_LAST_FRAME = {**dict.fromkeys(PREVIEWS, LAST_FRAME),
                      **dict(zip(ORDERS, (580, 825, 1008, 2627, 2383)))}
WIDTH, HEIGHT = 192, 24  # 24 x 3 BAT cells.
FPS = 59.826  # Measured core frame rate (WP1/WP4 traces).
TIMING_SLACK = 1  # Frames of rounding allowed between Korean frames and frame(ms).
SECTOR = 2048
FIRST_SECTOR = 18607  # Free sectors 18607-18612 before the track 3 pregap.
IMAGE = 2 * SECTOR  # One two-sector bank $7F image per preview.
ORDER_TILES = 64  # Composited tiles per half in voice_order.asm.
ORDER_SECTORS = ((9513, 9514), (2743, 2744), (3524, 3525),
                 (12818, 12819, 12820), (6033, 6034, 5459))
ORDER_TAIL = 1887 * SECTOR + (0x6CAD - 0x6000)
OVERLAY = 18287 * SECTOR - 0x6000  # Bonus overlay, bank $81 at $6000.
HOOK = (0x6B1E, 0x6B98)
STOP = 0x6BED
HOOK_BYTES = bytes.fromhex(
    "ad2068c903d025a9008d046da9008d056da9988518a96b8519ad0827207e40a9158510"
    "a9168511208a408066c904d025a9008d046da9018d056da9a08518a96b8519ad082720"
    "7e40a9168510a9178511208a40803da9008d046da9028d056da9a88518a96b8519ad08"
    "27207e40a9178510a9188511208a408018"
)
STOP_BYTES = bytes.fromhex("208d40")


def rows(name, header):
    lines = (ROOT / "text" / name).read_text().splitlines()
    if lines[0].split("\t") != header:
        raise ValueError((name, "header", lines[0]))
    out = {}
    for line in lines[1:]:
        fields = line.split("\t")
        if len(fields) != len(header):
            raise ValueError((name, "columns", line))
        row = dict(zip(header, fields))
        key = (row["segment_id"], row["cue_id"])
        if row["segment_id"] not in SEGMENTS + UNUSED:
            raise ValueError((name, "unknown segment", key))
        if key in out:
            raise ValueError((name, "duplicate cue", key))
        out[key] = row
    return out


def cues():
    """Validated Korean cues per segment: [(start, end, lines)]."""
    ja = rows(
        "voice_ja.tsv",
        ["segment_id", "cue_id", "start_ms", "end_ms", "speaker", "text", "source", "review_status"],
    )
    ko = rows("voice_ko.tsv", ["segment_id", "cue_id", "start_frame", "end_frame", "text"])
    return check(ja, ko)


def frame(ms):
    """Japanese milliseconds to frames at the measured core rate."""
    return round(int(ms) * FPS / 1000)


def check(ja, ko):
    """Validate paired rows and return the compiled cue list per segment.

    Korean start/end frames must equal the Japanese start_ms/end_ms converted
    with frame() within TIMING_SLACK frames. There is no editorial exemption:
    to move a Korean cue, move the Japanese interval with it.
    """
    if ja.keys() != ko.keys():
        raise ValueError(("cue ids differ", sorted(ja.keys() ^ ko.keys())))
    result = {}
    for segment in SEGMENTS:
        keys = sorted((k for k in ko if k[0] == segment), key=lambda k: int(k[1]))
        if not keys or [int(k[1]) for k in keys] != list(range(1, len(keys) + 1)):
            raise ValueError((segment, "cue ids", [k[1] for k in keys]))
        end = ja_end = 0
        result[segment] = []
        for key in keys:
            source = ja[key]
            status = source["review_status"]
            if not status.startswith("reviewed") or "unresolved" in source["text"] + status:
                raise ValueError((key, "unreviewed", status))
            if not source["text"].strip() or not source["source"].strip():
                raise ValueError((key, "empty Japanese text or source"))
            ja_start, ja_stop = int(source["start_ms"]), int(source["end_ms"])
            if not ja_end <= ja_start < ja_stop:
                raise ValueError((key, "Japanese interval", ja_start, ja_stop))
            ja_end = ja_stop
            start, stop = int(ko[key]["start_frame"]), int(ko[key]["end_frame"])
            if not end <= start < stop <= SEGMENT_LAST_FRAME[segment]:
                raise ValueError((key, "interval", start, stop))
            end = stop
            if (abs(start - frame(ja_start)) > TIMING_SLACK
                    or abs(stop - frame(ja_stop)) > TIMING_SLACK):
                raise ValueError((key, "frames differ from Japanese ms", start, stop,
                                  frame(ja_start), frame(ja_stop)))
            lines = ko[key]["text"].split("|")
            if len(lines) > 2 or any(not 0 < len(line) <= 16 for line in lines):
                raise ValueError((key, "lines", lines))
            result[segment].append((start, stop, lines))
    return result


def bitmap(lines, font):
    """Center one or two lines in the 192 x 24 band."""
    image = np.zeros((HEIGHT, WIDTH), bool)
    for i, line in enumerate(lines):
        missing = [c for c in line if ord(c) not in font]
        if missing:
            raise ValueError((line, "glyphs", missing))
        width = sum(font[ord(c)]["dw"] for c in line)
        if width > WIDTH:
            raise ValueError((line, "width", width))
        x = (WIDTH - width) // 2
        y = 4 if len(lines) == 1 else 12 * i
        for c in line:
            image[y : y + 12, x : x + 12] |= bdf.cell(font[ord(c)], w=12, h=12)[:, : WIDTH - x]
            x += font[ord(c)]["dw"]
    return image


def cue_bytes(start, end, image, address, buffer):
    """Header, a blank tile and the 1bpp tiles of the non-blank span in each tile row."""
    spans = []
    tiles = bytearray(8)
    for r in range(3):
        cells = [np.packbits(image[8 * r : 8 * r + 8, 8 * c : 8 * c + 8]).tobytes() for c in range(24)]
        used = [c for c in range(24) if any(cells[c])]
        first, last = (used[0], used[-1] + 1) if used else (0, 0)
        spans += [first, last - first]
        tiles += b"".join(cells[first:last])
    if len(tiles) == 8:
        raise ValueError((start, "empty cue"))
    size = 15 + len(tiles)
    head = start.to_bytes(2, "little") + end.to_bytes(2, "little")
    head += (address + size).to_bytes(2, "little")
    head += bytes([0x80 * buffer, 0x10 + 8 * buffer, len(tiles) // 8])
    return head + bytes(spans) + tiles


def outlined_cells(image):
    """Band cells touched by the text or its one-pixel outline."""
    padded = np.pad(image, 1)
    near = np.zeros_like(image)
    for dy in range(3):
        for dx in range(3):
            near |= padded[dy : dy + HEIGHT, dx : dx + WIDTH]
    return sum(near[8 * r : 8 * r + 8, 8 * c : 8 * c + 8].any()
               for r in range(3) for c in range(24))


def order_cue_bytes(start, end, image, address):
    """Header and the 1bpp rows of the text's bounding box in whole bytes."""
    if outlined_cells(image) > ORDER_TILES:
        raise ValueError((start, "more outlined cells than tiles", outlined_cells(image)))
    rows = np.flatnonzero(image.any(axis=1))
    columns = np.flatnonzero(image.any(axis=0)) // 8
    if not len(rows):
        raise ValueError((start, "empty cue"))
    top, height = rows[0], rows[-1] + 1 - rows[0]
    first, width = columns[0], columns[-1] + 1 - columns[0]
    box = image[top : top + height, 8 * first : 8 * (first + width)]
    data = np.packbits(box, axis=1).tobytes()
    head = start.to_bytes(2, "little") + end.to_bytes(2, "little")
    head += (address + 10 + len(data)).to_bytes(2, "little")
    return head + bytes([first, width, top, height]) + data


def images():
    """Two-sector bank $7F image per preview segment, and the hook bytes."""
    hook, labels = asm((ROOT / "tools/voice_hook.asm").read_text(), HOOK[0])
    if len(hook) > HOOK[1] - HOOK[0]:
        raise ValueError(("hook overflow", len(hook)))
    code, runtime = asm((ROOT / "tools/voice.asm").read_text(), 0xC000, {"irq": labels["irq"]})
    font = bdf.load(ROOT / "font/Galmuri11.bdf")
    result = []
    all_cues = cues()
    for segment in PREVIEWS:
        items = all_cues[segment]
        image = bytearray(code)
        for n, (start, end, lines) in enumerate(items):
            try:
                tiles = bitmap(lines, font)
            except ValueError as error:
                raise ValueError((segment, n + 1) + error.args[0]) from None
            image += cue_bytes(start, end, tiles, 0xC000 + len(image), n % 2)
        image += b"\xff\xff\xff\xff"
        if len(image) > IMAGE:
            raise ValueError((segment, "image overflow", len(image)))
        result.append(bytes(image))
    return hook, labels, runtime, result


def order_images():
    render, _ = asm((ROOT / "tools/render.asm").read_text(), 0x5DD0)
    hook_start = 0x5DD0 + len(render)
    hook, labels = asm((ROOT / "tools/voice_order_hook.asm").read_text(), hook_start)
    if hook_start + len(hook) > 0x6000:
        raise ValueError(("order hook overflow", len(hook)))
    code, runtime = asm((ROOT / "tools/voice_order.asm").read_text(), 0xC000,
                        {"irq": labels["irq"]})
    font = bdf.load(ROOT / "font/Galmuri11.bdf")
    result = []
    all_cues = cues()
    for segment, sectors in zip(ORDERS, ORDER_SECTORS):
        image = bytearray(code)
        for n, (start, end, lines) in enumerate(all_cues[segment], 1):
            try:
                tiles = bitmap(lines, font)
            except ValueError as error:
                raise ValueError((segment, n) + error.args[0]) from None
            image += order_cue_bytes(start, end, tiles, 0xC000 + len(image))
        image += b"\xff\xff\xff\xff"
        if len(image) > len(sectors) * SECTOR:
            raise ValueError((segment, "image overflow", len(image), sectors))
        result.append(bytes(image))
    hook = bytearray(hook)
    for n, sectors in enumerate(ORDER_SECTORS):
        # The fifth image's third sector is loaded first, then copied to $D000.
        main = sectors[:2] if n == 4 else sectors
        at = labels["clips"] - hook_start + 8 * n
        hook[at + 1:at + 4] = bytes((main[0] & 255, main[0] >> 8, len(main)))
    at = labels["extra"] - hook_start
    hook[at + 1:at + 3] = ORDER_SECTORS[4][2].to_bytes(2, "little")
    return bytes(hook), labels, runtime, result


def redirected_sectors(original, patched):
    """Original dialogue source sectors whose pack.py descriptors no longer exist."""
    sectors = set()
    for pointer in DESCRIPTORS:
        descriptor = original[pointer:pointer + 8]
        if descriptor in patched:
            raise ValueError(("descriptor not redirected", hex(pointer)))
        start = int.from_bytes(descriptor[1:3], "little")
        sectors.update(range(start, start + descriptor[3]))
    return sectors


def check_ownership(original, patched, preview_sectors):
    """Reused order sectors are redirected and untouched; preview sectors were zero."""
    redirected = redirected_sectors(original, patched)
    for sector in (s for group in ORDER_SECTORS for s in group):
        span = slice(sector * SECTOR, (sector + 1) * SECTOR)
        if sector not in redirected:
            raise ValueError(("order sector not a redirected source", sector))
        if patched[span] != original[span]:
            raise ValueError(("order sector already written by the build", sector))
    for sector in preview_sectors:
        if any(original[sector * SECTOR:(sector + 1) * SECTOR]):
            raise ValueError(("preview sector not zero in the original", sector))


def install_voice(original, patched):
    hook, labels, runtime, banks = images()
    order_hook, order_labels, order_runtime, order_banks = order_images()
    preview_sectors = range(FIRST_SECTOR, FIRST_SECTOR + 2 * len(banks))
    assert preview_sectors[-1] < SECTORS
    check_ownership(original, patched, preview_sectors)
    stop = b"\x20" + labels["stop"].to_bytes(2, "little")
    resident = 0x1000 + (order_labels["tail"] - 0x4000)
    writes = [(OVERLAY + HOOK[0], hook), (OVERLAY + STOP, stop), (resident, order_hook),
              (ORDER_TAIL, b"\x4c" + order_labels["tail"].to_bytes(2, "little"))]
    expected = {OVERLAY + HOOK[0]: HOOK_BYTES, OVERLAY + STOP: STOP_BYTES,
                ORDER_TAIL: b"\x4c\x3f\xe0"}
    for i, bank in enumerate(banks):
        writes.append(((FIRST_SECTOR + 2 * i) * SECTOR, bank))
    for sectors, bank in zip(ORDER_SECTORS, order_banks):
        for part, sector in enumerate(sectors):
            writes.append((sector * SECTOR, bank[part * SECTOR:(part + 1) * SECTOR]))
    writes.sort()
    for (offset, new), (after, _) in zip(writes, writes[1:] + [(len(patched), b"")]):
        if offset + len(new) > after:
            raise ValueError(("voice writes overlap", hex(offset)))
        want = expected.get(offset)
        if want is not None and original[offset:offset + len(want)] != want:
            raise ValueError(("hook mismatch", hex(offset)))
        if patched[offset:offset + len(new)] != original[offset:offset + len(new)]:
            raise ValueError(("overlapping write", hex(offset)))
    for offset, new in writes:
        patched[offset:offset + len(new)] = new
    print(
        "voice hook",
        len(hook),
        "runtime",
        runtime["cues"] - 0xC000,
        "images",
        [len(b) for b in banks],
    )
    print("order hook", len(order_hook), "runtime", order_runtime["cues"] - 0xC000,
          "images", [len(b) for b in order_banks])
