"""GS Mikami block flags, planar tiles and sprite lettering."""

from functools import lru_cache

import bdf
import numpy as np
from script import ROOT


def unpack(data, pos, block):
    mode, low, high = data[pos : pos + 3]
    unit = mode & 127
    start = pos + 3
    body = start + low + (high & 127) * 256
    stop = body - (high >> 7)
    out = bytearray()
    cursor = 0

    def bit():
        nonlocal cursor
        value = (data[start + cursor // 8] >> (7 - cursor % 8)) & 1
        cursor += 1
        return value

    while start + cursor // 8 < stop or len(out) % block:
        if bit():
            out.extend(data[body : body + unit])
            body += unit
        else:
            out.extend(bytes([255 if mode & 128 and bit() else 0]) * unit)
    return bytes(out), body


def compress(raw, unit, solid):
    flags = []
    body = bytearray()
    for i in range(0, len(raw), unit):
        chunk = raw[i : i + unit]
        if not any(chunk):
            flags.extend([0, 0] if solid else [0])
        elif solid and min(chunk) == 255:
            flags.extend([0, 1])
        else:
            flags.append(1)
            body.extend(chunk)
    mask = np.packbits(flags).tobytes()
    length = len(mask) | (0x8000 if len(flags) % 8 else 0)
    return bytes([unit + 128 * solid]) + length.to_bytes(2, "little") + mask + body


def insert(data, pos, raw, block):
    old, end = unpack(data, pos, block)
    assert len(old) == len(raw)
    options = [
        compress(raw, u, solid)
        for u in (1, 2, 4, 8)
        for solid in (False, True)
        if not (block == 32 and u > 4 and not solid)
    ]
    blob = min(
        (v for v in options if unpack(v + b"\0" * 64, 0, block)[0] == raw), key=len
    )
    if len(blob) > end - pos:
        raise ValueError((hex(pos), len(blob), end - pos))
    data[pos : pos + len(blob)] = blob
    assert unpack(data, pos, block)[0] == raw


@lru_cache(None)
def face(size):
    return bdf.load(ROOT / f"font/Galmuri{size}.bdf")


def label(s, size, step):
    out = np.zeros((size, len(s) * step), np.uint8)
    for i, c in enumerate(s):
        glyph = face(size)[ord(c)]
        cell = bdf.cell(glyph, w=step, h=size, baseline=size)
        shift = max(0, (step - glyph["bbx"][0]) // 2)
        out[:, i * step : (i + 1) * step] = np.roll(cell, shift, axis=1)
    return out


def planes(a, side):
    bits = (a[:, None, :, :] >> np.arange(4)[None, :, None, None]) & 1
    raw = np.packbits(bits, axis=3)
    return (raw[:, :, :, ::-1] if side == 16 else raw).tobytes()


def sprite(data, pos, labels):
    raw, _ = unpack(data, pos, 128)
    bits = np.unpackbits(
        np.frombuffer(raw, np.uint8).reshape(-1, 4, 16, 2)[:, :, :, ::-1], axis=3
    )
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    for start, n, s in labels:
        width = n * 16
        line = np.zeros((16, width), np.uint8)
        size = 14 if len(s) <= n else 11
        txt = label(s, size, min(16, width // len(s)))
        left = (width - txt.shape[1]) // 2
        line[1 : size + 1, left : left + txt.shape[1]] = txt
        tiles[start : start + n] = line.reshape(16, n, 16).transpose(1, 0, 2)
    insert(data, pos, planes(tiles, 16), 128)


def logo(data):
    pos = 0x3CC0FA
    raw, _ = unpack(data, pos, 32)
    idx = np.frombuffer(data, np.uint8, 78, 0x3CC0AC).reshape(6, 13)
    bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(-1, 4, 8, 1), axis=3)
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    a = tiles[idx].transpose(0, 2, 1, 3).reshape(48, 104)
    a[:8] = 0
    a[:7, :48] = label("고스트스위퍼", 7, 8) * 2
    a[8:, 41:] = 0
    a[40:, 34:] = 0
    # Sloped strokes follow the original GS mark. Preserve its five ink indices.
    m = np.zeros_like(a)
    for y in range(12, 42):
        for n in range(3):
            x = 40 + 18 * n + (42 - y) // 4
            m[y, x + 12 : x + 15] = 1
            if y < 39:
                if y < 15 or (n == 1 and 23 <= y < 26) or (n != 1 and y >= 36):
                    m[y, x : x + 10] = 1
                if n != 1:
                    m[y, x : x + 3] = 1
                m[y, x + 7 : x + 10] = 1
            if n == 1 and 24 <= y < 27:
                m[y, x + 15 : x + 17] = 1
    for dx in [-1, 0, 1]:
        for dy in [-1, 0, 1]:
            a[np.roll(m, (dy, dx), (0, 1)) != 0] = 1
    a[m != 0] = 4
    a[(m != 0) & (np.roll(m, 1, axis=0) == 0)] = 5
    unique, rev = np.unique(
        a.reshape(6, 8, 13, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8),
        axis=0,
        return_inverse=True,
    )
    assert len(unique) <= len(tiles)
    data[0x3CC0AC:pos] = rev.astype(np.uint8).tobytes()
    tiles[:] = 0
    tiles[: len(unique)] = unique
    insert(data, pos, planes(tiles, 8), 32)


def graphics(data):
    opening(data)
    intro_logo(data)
    reports(data)
    tarot(data)
    bonus(data)
    hearts(data)
    for pos, pattern in [
        (0x1EE860, 0x1EEA30),
        (0x15A8758, 0x15A888A),
        (0x15F4020, 0x15F4152),
        (0x20F1020, 0x20F1152),
    ]:
        backgrounds(data, pattern, [pos], storefronts)
    for pos, pattern in (
        (0x188A0E0, 0x188A24A),
        (0x188B9A4, 0x188BB4E),
        (0x218C0E0, 0x218C28A),
    ):
        backgrounds(data, pattern, [pos], bath)
    accounts(data, False)
    accounts(data, True)
    backgrounds(data, 0x13DA9EA, [0x13DA860], sale)
    backgrounds(
        data, 0x18F8800, [0x1900E32, 0x19013D2, 0x1901994, 0x1901F66, 0x190212A], city
    )
    bubble(data, 0x1CD29E, "완쾌")
    bubble(data, 0x1CD89E, "회복", 32)
    bubble(data, 0x1CDE9E, "피해", 32)
    battle_cards(data)
    signs(data)
    warnings(data)
    versus(data)
    roster(data)
    credits(data)
    commands(data)
    for p in (0x65ECC, 0x666CC):
        sprite(
            data,
            p,
            [
                (0, 6, "처음부터"),
                (6, 4, "시나리오"),
                (10, 6, "카드 배틀"),
                (16, 6, "이어서"),
                (22, 3, "파일"),
                (32, 7, "계속하기"),
                (40, 6, "다시 도전"),
                (46, 6, "그만하기"),
            ],
        )
    for p in (0xA22B, 0xAA2B):
        sprite(data, p, [(0, 12, "RUN 버튼을 누르세요")])
    logo(data)


COMMANDS = (
    "보기 대화 이동 메이코 미카미 의사 "
    "뒤 구매 사장 생각 주위 오키누 "
    "소녀 말상 메이코 그만 카오스 카메라 "
    "마네킹 테레사 마리아 성 소룡희 가짜 "
    "표범 메두사 손 심층의식 만주 순간이동 "
    "번뇌 특제 가짜미카미 아이템 도망 불러오기 "
    "파일1 파일2 파일3 파일4 예 아니요"
).split()


def commands(data):
    # $759a copies 12 consecutive raw tiles per button, sourced from $a0e0.
    start = 0x3B18E0
    for i, text in enumerate(COMMANDS):
        off = start + i * 384
        raw = np.frombuffer(data, np.uint8, 384, off).reshape(12, 2, 8, 2)
        bits = np.unpackbits(
            raw.transpose(0, 1, 3, 2).copy().reshape(12, 4, 8, 1), axis=3
        )
        a = (
            (bits * (1 << np.arange(4))[None, :, None, None])
            .sum(axis=1)
            .astype(np.uint8)
        )
        a = a.reshape(2, 6, 8, 8).transpose(0, 2, 1, 3).reshape(16, 48)
        a[2:14, 2:46] = 12
        size = 11 if len(text) <= 4 else 7
        mask = label(text, size, min(14, 44 // len(text))).astype(bool)
        x, y = (48 - mask.shape[1]) // 2, (16 - size) // 2
        a[y + 1 : y + 1 + size, x + 1 : x + 1 + mask.shape[1]][mask] = 10
        a[y : y + size, x : x + mask.shape[1]][mask] = 11
        tiles = a.reshape(2, 8, 6, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
        raw = np.frombuffer(planes(tiles, 8), np.uint8).reshape(12, 2, 2, 8)
        data[off : off + 384] = raw.transpose(0, 1, 3, 2).tobytes()


def roster(data):
    names = (
        "미카미 요코시마 오키누 에미 삼인조 타이거 카오스 마리아 집주인 "
        "나이트메어 메두사 마네킹 빅이터 소룡희 테레사 메이코 "
        "초등학생·미카미 중학생·미카미 고등학생·미카미 하이퍼·미카미"
    ).split()
    battle_names(
        data,
        names + ["미카미", "요코시마", "가짜 미카미", "가짜 요코시마", "가짜 오키누"],
    )
    for i, name in enumerate(names):
        a = np.full((16, 96), 7, np.uint8)
        txt = label(name, 11, 12)
        left = (96 - txt.shape[1]) // 2
        a[2:13, left : left + txt.shape[1]] += txt
        tiles = a.reshape(2, 8, 12, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
        raw = np.frombuffer(planes(tiles, 8), np.uint8).reshape(24, 2, 2, 8)
        off = 0x71CBA + i * 768
        data[off : off + 768] = raw.transpose(0, 1, 3, 2).tobytes()


def credits(data):
    pages = (ROOT / "text/credits.txt").read_text().split("---")
    assert len(pages) == 12
    for i, page in enumerate(pages):
        rec = 0x2389131 + (2 * i + 1) * 16

        def address(bank, ptr, rec=rec):
            return (
                0x2389800
                + (data[rec + bank] - 8) * 8192
                + int.from_bytes(data[rec + ptr : rec + ptr + 2], "little")
                - 32768
            )

        bat, pattern = address(6, 10), address(0, 2)
        assert data[bat : bat + 2] == b"\x20\x9c" and pattern - bat == 906
        frame = np.zeros((224, 256), np.uint8)
        lines = page.strip().splitlines()
        top = (14 - len(lines)) // 2 * 16
        for n, line in enumerate(lines):
            if not line:
                continue
            size = 7 if 6 <= i <= 9 else 11
            text = label(line, size, size + 1)
            x = (256 - text.shape[1]) // 2
            assert x >= 0, line
            y = top + n * 16
            frame[y : y + size, x : x + text.shape[1]] = text
        tiles = frame.reshape(28, 8, 32, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
        unique, idx = np.unique(tiles, axis=0, return_inverse=True)
        assert len(unique) <= 256
        pos = bat + 2
        for start in range(0, 896, 255):
            block = idx[start : start + 255]
            data[pos : pos + 2 + len(block)] = (
                bytes([0, len(block)]) + block.astype(np.uint8).tobytes()
            )
            pos += 2 + len(block)
        assert pos == pattern
        old, _ = unpack(data, pattern, 32)
        raw = planes(unique, 8)
        insert(data, pattern, raw.ljust(len(old), b"\0"), 32)


def warnings(data):
    from hasm import asm

    # The original error screen never returns. Its font is loaded only there.
    lines = ["!!경고!!"] + [
        "".join(s.ljust(14) for s in parts)
        for parts in [
            ["백업 메모리의 데이터가", "손상되었습니다.", "초기화해 주세요."],
            ["GS 미카미의 저장", "데이터가 손상됐습니다.", "삭제해 주세요."],
            [
                "백업 메모리의 공간이",
                "부족합니다. 파일을 지워",
                "공간을 확보해 주세요.",
            ],
        ]
    ]
    chars = sorted(set("".join(lines)))
    sector = 18606
    body = bytearray(2048)
    for i, c in enumerate(chars):
        body[320 + i * 32 : 352 + i * 32] = np.packbits(
            np.pad(label(c, 14, 16), ((1, 1), (0, 0)))
        ).tobytes()
    for pos, line in zip([0, 16, 104, 192], lines):
        for n, c in enumerate(line):
            body[pos + 2 * n : pos + 2 * n + 2] = (
                0x6140 + chars.index(c) * 32
            ).to_bytes(2, "big")
    assert len(body) == 2048 and not any(data[sector * 2048 : (sector + 1) * 2048])
    data[sector * 2048 : (sector + 1) * 2048] = body
    data[0x2BCE:0x2BD6] = bytes.fromhex("a9008584a9608585")
    data[0x2CCB:0x2CD1] = bytes.fromhex("10606860c060")
    data[0x2CD1:0x2CD5] = bytes([0, sector % 256, sector >> 8, 1])
    code, _ = asm(
        """
        jsr $49b4
        lda #$d1
        sta $18
        lda #$5c
        sta $19
        lda $2701
        jsr $5613
        lda $2701
        tam #$08
        rts
    """,
        0x5CD5,
    )
    data[0x2CD5 : 0x2CD5 + len(code)] = code
    data[0x2BBB:0x2BBE] = bytes.fromhex("20d55c")
    copy, _ = asm(
        """
        ldy #31
    loop:
        lda ($f8),y
        sta $3800,y
        dey
        bpl loop
        jmp $5728
    """,
        0x5715,
    )
    data[0x2715 : 0x2715 + len(copy)] = copy


def versus(data):
    # Character selector BAT is split into four runs with palette zero.
    p = 0x7100A
    rows = []
    for _ in range(4):
        n = data[p + 1]
        rows.extend(data[p + 2 : p + 2 + n])
        p += 2 + n
    assert p == 0x713B2
    raw, _ = unpack(data, p, 32)
    bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(-1, 4, 8, 1), axis=3)
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    pic = tiles[np.array(rows).reshape(29, 32)].transpose(0, 2, 1, 3).reshape(232, 256)
    logo = pic[8:48, 128:232].copy()
    logo[:, 40:] = 1
    logo[32:, 35:] = 1
    mark = np.repeat(label("미카미", 14, 16), 2, axis=0)
    for y, row in enumerate(mark):
        x = 46 + (28 - y) // 4
        logo[y + 5, x : x + 48][row > 0] = 5
    for x, y, w, h in [
        (128, 8, 104, 40),
        (192, 80, 64, 32),
        (0, 128, 104, 40),
        (72, 192, 64, 40),
    ]:
        pic[y : y + h, x : x + w] = logo[:h, :w]
    for x, y, w, text, color in [
        (128, 48, 96, "플레이어", 3),
        (56, 160, 48, "컴퓨터", 13),
    ]:
        pic[y : y + 16, x : x + w] = 1
        letters = label(text, 14, 16)
        left = x + (w - letters.shape[1]) // 2
        pic[y + 1 : y + 15, left : left + letters.shape[1]][letters > 0] = color
    new, rev = np.unique(
        pic.reshape(29, 8, 32, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8),
        axis=0,
        return_inverse=True,
    )
    assert len(new) <= len(tiles), len(new)
    p = 0x7100A
    for start in range(0, len(rows), 255):
        block = rev[start : start + 255]
        data[p : p + 2 + len(block)] = (
            bytes([0, len(block)]) + block.astype("uint8").tobytes()
        )
        p += 2 + len(block)
    insert(data, p, planes(new, 8).ljust(len(raw), b"\0"), 32)


def battle_cards(data):
    pos = 0x1CE4BE
    raw, _ = unpack(data, pos, 128)
    bits = np.unpackbits(
        np.frombuffer(raw, np.uint8).reshape(-1, 4, 16, 2)[:, :, :, ::-1], axis=3
    )
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    for i, name in enumerate("파마 봉인 방해 방어 회복 필살 완쾌 교환 의문".split(), 1):
        a = (
            tiles[8 * i : 8 * i + 6]
            .reshape(3, 2, 16, 16)
            .transpose(0, 2, 1, 3)
            .reshape(48, 32)
        )
        a[5:43, 6:27] = 2
        for y, c in zip((7, 26), name):
            mask = label(c, 14, 16).astype(bool)
            # Only soften diagonal steps. A full offset shadow fills the
            # single-pixel gaps in Hangul. Palette 4 is the lighter gray.
            glyph = a[y : y + 14, 8:24]
            tl, tr = mask[:-1, :-1], mask[:-1, 1:]
            bl, br = mask[1:, :-1], mask[1:, 1:]
            diagonal = (tl == br) & (tr == bl) & (tl != tr)
            glyph[:-1, :-1][diagonal] = 4
            glyph[:-1, 1:][diagonal] = 4
            glyph[1:, :-1][diagonal] = 4
            glyph[1:, 1:][diagonal] = 4
            glyph[mask] = 1
        tiles[8 * i : 8 * i + 6] = (
            a.reshape(3, 16, 2, 16).transpose(0, 2, 1, 3).reshape(6, 16, 16)
        )
    insert(data, pos, planes(tiles, 16), 128)


def sign(data, offset, edits):
    w, h = data[offset : offset + 2]
    pos = offset + 2
    idx = []
    while len(idx) < w * (h & 127):
        hi, n = data[pos : pos + 2]
        n = n or 256
        idx.extend((hi & 15) * 256 + i for i in data[pos + 2 : pos + 2 + n])
        pos += 2 + n
    raw, _ = unpack(data, pos, 32)
    bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(-1, 4, 8, 1), axis=3)
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    frame = tiles[idx].reshape(-1, w, 8, 8).transpose(0, 2, 1, 3).reshape(-1, w * 8)
    for x, y, width, fg, bg, text in edits:
        block = label(text, 7, 8)
        frame[y : y + 7, x : x + width] = bg
        left = x + (width - block.shape[1]) // 2
        frame[y : y + 7, left : left + block.shape[1]][block > 0] = fg
    if offset == 0x1E9860:
        mask = label("탕", 11, 11) > 0
        for x, color in [(106, 8), (122, 15)]:
            frame[59:71, x : x + 12] = 4
            frame[59:70, x : x + 11][mask] = color
    if offset == 0x60920:
        # The seal on the talisman is 35 pixels across.
        yy, xx = np.ogrid[: frame.shape[0], : frame.shape[1]]
        region = (xx - 180) ** 2 + (yy - 190) ** 2 < 22**2
        frame[region & (frame == 5)] = 1
        frame[204:212, 170:189] = 1
        stamp = np.repeat(np.repeat(label("흡", 14, 14), 2, 0), 2, 1)
        frame[176:204, 166:194][stamp > 0] = 5
    if offset in (0x1E5060, 0x3F28F6):
        letters = label("퇴마소", 7, 8)
        for x in range(128, 183):
            y = 34 + (x - 128) // 3
            frame[y : y + 8, x] = 6
            if 142 <= x < 166:
                frame[y : y + 7, x][letters[:, x - 142] > 0] = 3
    target = frame.reshape(-1, 8, w, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
    tiles[idx] = target
    assert np.array_equal(tiles[idx], target), hex(offset)
    insert(data, pos, planes(tiles, 8), 32)


def signs(data):
    edits = [
        (120, 8 + i * 12, 24, 3, 5, text)
        for i, text in enumerate(["개발", "사무실", "로비", "지하"])
    ]
    sign(data, 0x1E9860, [])
    sign(data, 0x60920, [])
    for pos in [0x1E5060, 0x3F28F6]:
        sign(data, pos, [])
    edits.append((10, 97, 37, 10, 8, "안내"))
    for pos in [0x1632880, 0x234F880]:
        sign(data, pos, edits)


def opening(data):
    # Opening animation and static title use different tile orders and palettes.
    pos = 0x165DA
    raw, _ = unpack(data, pos, 32)
    indices = np.frombuffer(data, np.uint8, 198, 0x16514).reshape(9, 22)
    bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(-1, 4, 8, 1), axis=3)
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    frame = tiles[indices].transpose(0, 2, 1, 3).reshape(72, 176)
    frame[:, 72:] = 0
    frame[60:, 60:] = 0
    ink = np.zeros_like(frame)
    for y in range(9, 54):
        for n in range(3):
            x = 68 + n * 31 + (58 - y) // 4
            ink[y, x + 22 : x + 28] = 1
            if y < 52:
                if y < 14 or (n == 1 and 26 <= y < 31) or (n != 1 and y >= 47):
                    ink[y, x : x + 18] = 1
                if n != 1:
                    ink[y, x : x + 5] = 1
                ink[y, x + 13 : x + 18] = 1
            if n == 1 and 28 <= y < 33:
                ink[y, x + 26 : x + 30] = 1
    for x in range(61, 134):
        y = 63 - ((x - 94) ** 2) // 123
        ink[y : y + 2, x] = 1
    for dx in [-1, 0, 1]:
        for dy in [-1, 0, 1]:
            frame[np.roll(ink, (dy, dx), (0, 1)) != 0] = 1
    frame[ink != 0] = 4
    frame[(ink != 0) & (np.roll(ink, 1, axis=0) == 0)] = 5
    unique, rev = np.unique(
        frame.reshape(9, 8, 22, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8),
        axis=0,
        return_inverse=True,
    )
    assert len(unique) <= len(tiles)
    data[0x16514:pos] = rev.astype(np.uint8).tobytes()
    insert(data, pos, planes(unique, 8).ljust(len(raw), b"\0"), 32)
    raw, _ = unpack(data, 0x155B6, 128)
    sprites = np.zeros((112, 16, 16), np.uint8)
    sprites[72:80] = 5
    image = np.pad(np.array([0, 2, 0, 0, 1, 3], np.uint8)[frame], ((0, 24), (0, 16)))
    for i in range(72):
        x, y = (i // 4) * 32 if i < 24 else (i - 24) // 8 * 32, 0 if i < 24 else 32
        x += i % 2 * 16
        y += (i % (4 if i < 24 else 8)) // 2 * 16
        sprites[i] = image[y : y + 16, x : x + 16]
    for ptr, n, s, color in [
        (80, 6, "고스트 스위퍼", 6),
        (86, 13, "©시이나 타카시·쇼가쿠칸·아사히통신사", 4),
        (100, 11, "토에이동화 ©BANPRESTO 1994", 4),
    ]:
        glyphs = []
        for c in s:
            g = face(11)[ord(c)]
            width = 3 if c == " " else g["bbx"][0] + 1
            bit = bdf.cell(g, w=16, h=16, baseline=13)
            glyphs.append(np.roll(bit, -g["bbx"][2], axis=1)[:, :width])
        text = np.hstack(glyphs)
        line = np.zeros((16, n * 16), np.uint8)
        left = (n * 16 - text.shape[1]) // 2
        assert left >= 0, (s, text.shape[1], n * 16)
        line[:, left : left + text.shape[1]] = text * color
        sprites[ptr : ptr + n] = line.reshape(16, n, 16).transpose(1, 0, 2)
    insert(data, 0x155B6, planes(sprites, 16), 128)


def battle_names(data, names):
    for i, name in enumerate(names):
        pos = 0x200400 + 0xE000 * i
        for delta in (0x600, 0xE00):
            bubble(data, pos + delta, name.replace("·", "") + " 승리")
        raw = data[pos : pos + 1536]
        bits = np.unpackbits(
            np.frombuffer(raw, np.uint8).reshape(-1, 4, 16, 2)[:, :, :, ::-1], axis=3
        )
        tiles = (
            (bits * (1 << np.arange(4))[None, :, None, None])
            .sum(axis=1)
            .astype(np.uint8)
        )
        a = tiles.reshape(3, 2, 2, 16, 16).transpose(1, 3, 0, 2, 4).reshape(32, 96)
        yy, xx = np.indices(a.shape)
        mask = (a == 15) | (a == 2)
        a[mask] = np.where((yy + xx) % 2, 5, 0)[mask]
        for y, x, c, color in [(2, 48, name, 15), (18, 16, "체", 2), (18, 56, "영", 2)]:
            txt = label(c, 11, 12)
            left = x - txt.shape[1] // 2
            a[y : y + 11, left : left + txt.shape[1]][txt > 0] = color
        tiles = a.reshape(2, 16, 3, 2, 16).transpose(2, 0, 3, 1, 4).reshape(-1, 16, 16)
        data[pos : pos + 1536] = planes(tiles, 16)


def intro_logo(data):
    # At $81c2 ten 15-byte sprite fields are followed by the next descriptor.
    # Reading its $0c,$19 header as an eleventh pointer writes to $1910
    # (the mirrored CD port) and stalls the following menu load.
    assert data[0xD1C2:0xD1C4] == bytes([11, 15]) and data[0xD272:0xD274] == bytes(
        [12, 25]
    )
    data[0xD1C2] = 10
    pos = 0x5DF92
    raw, _ = unpack(data, pos, 128)
    bits = np.unpackbits(
        np.frombuffer(raw, np.uint8).reshape(-1, 4, 16, 2)[:, :, :, ::-1], axis=3
    )
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    a = tiles.reshape(4, 4, 2, 16, 16).transpose(1, 3, 0, 2, 4).reshape(64, 128)
    a[:18] = 0
    # The S tip reaches column 43. The old kanji underline curls back
    # under it at (35, 50), outside the main lettering rectangle.
    a[18:, 44:] = 0
    a[48:, 35:] = 0
    a[6:13, 2:50] = label("고스트스위퍼", 7, 8) * 4

    # Hand-letter 미카미 at the same cap height and slant as the GS sprite.
    ink = np.zeros_like(a, dtype=bool)
    for y in range(19, 49):
        for n in range(3):
            x = (40, 59, 79)[n] + (49 - y) // 4
            ink[y, x + 13 : x + 16] = True
            if 20 <= y < 48:
                ink[y, x + 7 : x + 10] = True
                if n != 1:
                    ink[y, x : x + 3] = True
                if y < 24 or (30 <= y < 34 if n == 1 else y >= 44):
                    ink[y, x : x + 10] = True
            if n == 1 and 32 <= y < 36:
                ink[y, x + 16 : x + 18] = True
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            a[np.roll(ink, (dy, dx), (0, 1))] = 2
    a[ink] = 1
    a[ink & ~np.roll(ink, 1, axis=0)] = 3
    tiles = a.reshape(4, 16, 4, 2, 16).transpose(2, 0, 3, 1, 4).reshape(-1, 16, 16)
    insert(data, pos, planes(tiles, 16), 128)


def bubble(data, pos, text, left=6):
    # Three 32x32 sprites. The damage number occupies the first sprite.
    raw = data[pos : pos + 1536]
    bits = np.unpackbits(
        np.frombuffer(raw, np.uint8).reshape(-1, 4, 16, 2)[:, :, :, ::-1], axis=3
    )
    a = (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    a = a.reshape(3, 2, 2, 16, 16).transpose(1, 3, 0, 2, 4).reshape(32, 96)
    a[8:24, 6:90] = 2
    step = min(12, (90 - left) // len(text))
    mask = label(text, 11 if step >= 11 else 7, step)
    x = (left + 90 - mask.shape[1]) // 2
    y = (32 - mask.shape[0]) // 2
    a[y : y + mask.shape[0], x : x + mask.shape[1]][mask > 0] = 1
    tiles = a.reshape(2, 16, 3, 2, 16).transpose(2, 0, 3, 1, 4).reshape(-1, 16, 16)
    data[pos : pos + 1536] = planes(tiles, 16)


def reports(data):
    # Each index selects a 32x32 sprite. All three reports share 21 slots.
    titles = [" 사건1 꿈속으로!", " 사건2 미카미가둘", " 사건3 사상최대의결전!"]
    chars = list(dict.fromkeys("".join(titles)))
    assert len(chars) == 21
    for off, title in zip([0x3BC88A, 0x3BC8F0, 0x3BC977], titles):
        assert data[off - 2 : off] == b"\x80\x34"
        data[off : off + len(title)] = bytes(64 + 8 * chars.index(c) for c in title)
    sheets = []
    for c in chars:
        a = np.zeros((32, 32), np.uint8)
        mask = np.pad(label(c, 14, 16)[np.arange(22) * 14 // 22], ((0, 0), (4, 4))) > 0
        for x, y in ((0, 1), (2, 1), (1, 0), (1, 2)):
            a[2 + y : 24 + y, 1 + x : 25 + x][mask] = 1
        a[3:25, 2:26][mask] = 2
        sheets.append(a.reshape(2, 16, 2, 16).transpose(0, 2, 1, 3).reshape(-1, 16, 16))
    insert(data, 0x3DF3B2, planes(np.vstack(sheets), 16), 128)


def backgrounds(data, pattern, positions, edit):
    raw, _ = unpack(data, pattern, 32)
    bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(-1, 4, 8, 1), axis=3)
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    targets = {}
    for pos in positions:
        w, h = data[pos : pos + 2]
        ids = []
        p = pos + 2
        while len(ids) < w * (h & 127):
            hi, n = data[p : p + 2]
            p += 2
            n = n or 256
            ids.extend((hi & 15) * 256 + k for k in data[p : p + n])
            p += n
        a = tiles[ids].reshape(-1, w, 8, 8).transpose(0, 2, 1, 3).reshape(-1, w * 8)
        edit(a, pos)
        for k, t in zip(
            ids, a.reshape(-1, 8, w, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
        ):
            targets.setdefault(k, []).append(t)
    for k, group in targets.items():
        assert all(np.array_equal(t, group[0]) for t in group), (hex(pattern), k)
        tiles[k] = group[0]
    insert(data, pattern, planes(tiles, 8), 32)


def accounts(data, ending):
    # The seal is plane 2. Only replace the overlaid type, keeping the scroll,
    # palette and the spaces used by the amount sprites.
    if ending:
        pattern = 0x23B8AA6
        positions = [0x23BAA9C, 0x23BAF64]
        headings = [
            (16, 2, "경비 정산서"),
            (40, 3, "수입"),
            (160, 6, "지출"),
            (288, 7, "합계"),
        ]
        labels = [
            (y, f"사건 {n + 1}")
            for base in (56, 176)
            for n, y in enumerate(range(base, base + 96, 32))
        ]
    else:
        pattern = 0x54B040
        positions = [0x54D1A8, 0x54D664]
        headings = [
            (24, 2, "경비 정산서"),
            (40, 3, "수입"),
            (120, 6, "지출"),
            (296, 7, "합계"),
        ]
        labels = list(
            zip(
                (56, 88, 136, 168, 200, 232, 264),
                [
                    "의뢰비",
                    "추가 퇴마비",
                    "필요 경비",
                    "아이템 구입비",
                    "사례금",
                    "요코시마 급여",
                    "오키누 일당",
                ],
            )
        )
    raw, _ = unpack(data, pattern, 32)
    bits = np.unpackbits(np.frombuffer(raw, np.uint8).reshape(-1, 4, 8, 1), axis=3)
    tiles = (
        (bits * (1 << np.arange(4))[None, :, None, None]).sum(axis=1).astype(np.uint8)
    )
    frames = []
    for pos in positions:
        p = pos + 2
        ids = []
        while len(ids) < 32 * (data[pos + 1] & 127):
            hi, n = data[p : p + 2]
            n = n or 256
            ids.extend(hi * 256 + k for k in data[p + 2 : p + 2 + n])
            p += 2 + n
        frames.append(
            tiles[ids].reshape(-1, 32, 8, 8).transpose(0, 2, 1, 3).reshape(-1, 256)
        )
    a = np.vstack(frames)
    a[(a > 1) & (a != 4)] = 1

    def stamp(x, y, text, color):
        m = label(text, 11, 12)
        a[y + 2 : y + 13, x : x + m.shape[1]][m > 0] = color

    for y, color, text in headings:
        stamp(92 if color == 2 else 26, y, text, color)
    for y, text in labels:
        stamp(40, y, text, 5)
        stamp(218, y + 16, "엔", 5)
    stamp(218, headings[-1][0] + 16, "엔", 5)
    target = a.reshape(-1, 8, 32, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
    unique, idx = np.unique(target, axis=0, return_inverse=True)
    assert len(unique) <= len(tiles), (len(unique), len(tiles))
    # Keep the header in the first tile page and order the rest by last
    # use. This fits the original high-byte run budget of both screens.
    first = np.argsort(np.unique(idx, return_index=True)[1])[: 224 if ending else 128]
    last = np.argsort(np.unique(idx[::-1], return_index=True)[1])[::-1]
    order = np.concatenate([first, last[~np.isin(last, first)]])
    ids = np.argsort(order)[idx]
    arranged = unique[order]
    for start, end, pos, stop in [
        (0, 1024, positions[0], positions[1]),
        (1024, len(ids), positions[1], p),
    ]:
        j = pos + 2
        while start < end:
            hi = int(ids[start]) >> 8
            n = 1
            while n < 255 and start + n < end and int(ids[start + n]) >> 8 == hi:
                n += 1
            assert j + 2 + n <= stop, (hex(pos), j + 2 + n - stop)
            data[j : j + 2 + n] = (
                bytes([hi, n]) + ids[start : start + n].astype(np.uint8).tobytes()
            )
            start += n
            j += n + 2
    insert(data, pattern, planes(arranged, 8).ljust(len(raw), b"\0"), 32)


def sale(a, pos):
    mark = label("세일", 7, 8)
    for j in range(16):
        x = 127 + j
        top = 14 - j // 2
        a[top - 1 : 22, x] = 2
        a[top : top + 7, x][mark[:, j] > 0] = 7
    for x in range(86, 145):
        top = max(89, 103 - (x - 86) // 3)
        a[top:119, x] = 6
    a[102:113, 104:140][label("반값!", 11, 12) > 0] = 3


def city(a, pos):
    if pos == 0x1900E32:
        a[108:115, 102:115] = 12
        a[109:114, 102:115][label("중립", 7, 8)[[0, 2, 3, 4, 6], 1:14] > 0] = 6
        for y, s in [(124, "떨이"), (131, "판매")]:
            a[y : y + 7, 120:136] = 12
            a[y : y + 7, 120:136][label(s, 7, 8) > 0] = 8


def tarot(data):
    # Lettering is on the same plane as the figures. Keep overlapping feet
    # and props in the centre of the plaques.
    cards = [
        (0x3BE060, 0x3BE224, 8, ["정", "의"], 44, 61),
        (0x3BF8DE, 0x3BFA60, 9, ["매달린", "사람"], 45, 59),
        (0x3C122A, 0x3C13C6, 7, ["별"], 0, 0),
        (0x3C2DDA, 0x3C2F72, 3, ["여제"], 0, 0),
        (0x3C44C6, 0x3C4652, 5, ["악", "마"], 38, 49),
        (0x3C619C, 0x3C6324, 5, ["은둔자"], 0, 0),
    ]
    for layout, pattern, bg, words, l, r in cards:

        def plaque(a, pos, bg=bg, l=l, r=r, words=words):
            slots = [(9, 87)] if not r else [(9, l), (r, 87)]
            for word, (start, end) in zip(words, slots):
                a[170:188, start:end] = bg
                m = label(word, 11, 12)
                x = (start + end - m.shape[1]) // 2
                a[173:184, x : x + m.shape[1]][m > 0] = 1

        backgrounds(data, pattern, [layout], plaque)


def bath(a, pos):
    # The entrance has separate palettes before/after the customers walk in.
    empty = pos == 0x188A0E0
    left, right, ink = (7, 11, 12) if empty else (3, 13, 15)
    a[40:55, 46:66] = left
    a[55:66, 46:54] = left
    a[55:58, 54:58] = left
    a[40:54, 111 if empty else 121 : 133] = right
    if empty:
        a[54:62, 120:132] = right
    else:
        a[54:62, 122:131] = right
    a[40:54, 48:64][label("남", 14, 16) > 0] = ink
    a[41:52, 120:132][label("여", 11, 12) > 0] = ink


def bonus(data):
    # Each choice uses a different palette entry so the game can highlight it.
    for layout, pattern, heading, items, colors in [
        (
            0x240C860,
            0x240CC6C,
            "보너스 모드",
            ["시나리오 예고편", "보너스 그림 보기", "다른 버전 비교하기"],
            [6, 2, 3],
        ),
        (
            0x240DF5E,
            0x240E36A,
            "시나리오 예고편",
            ["사건 1 예고편", "사건 2 예고편", "사건 3 예고편"],
            [6, 3, 2],
        ),
    ]:
        a = np.ones((256, 256), np.uint8)
        a[240:] = 0
        mark = label("GS 미카미", 14, 16)
        for n, y in enumerate((0, 40, 88, 136, 184, 212)):
            for x in range(-48 if n % 2 else 0, 256, 96):
                left, right = max(0, x), min(256, x + 96)
                m = mark[:, left - x : right - x] > 0
                a[y + 5 : y + 19, left:right][m] = 4
                a[y + 4 : y + 18, left:right][m] = 5
        for y, text, color in zip((24, 64, 112, 160), [heading] + items, [7] + colors):
            m = label(text, 14, 16)
            x = (256 - m.shape[1]) // 2
            a[y : y + 16] = 1
            a[y + 1 : y + 15, x : x + m.shape[1]][m > 0] = color
            if y != 24:
                a[y + 7 : y + 10, 24:27] = 7
        write_panel(data, layout, pattern, a)


def write_panel(data, layout, pattern, a):
    h, w = a.shape
    tiles = a.reshape(h // 8, 8, w // 8, 8).transpose(0, 2, 1, 3).reshape(-1, 8, 8)
    unique, idx = np.unique(tiles, axis=0, return_inverse=True)
    raw, _ = unpack(data, pattern, 32)
    assert len(unique) <= min(256, len(raw) // 32), len(unique)
    pos = layout + 2
    for i in range(0, len(idx), 255):
        ids = idx[i : i + 255]
        data[pos : pos + len(ids) + 2] = (
            bytes([0, len(ids)]) + ids.astype(np.uint8).tobytes()
        )
        pos += len(ids) + 2
    assert pos == pattern
    insert(data, pattern, planes(unique, 8).ljust(len(raw), b"\0"), 32)


def hearts(data):
    a = np.ones((120, 160), np.uint8)
    heart = np.array(
        [
            [0, 1, 1, 0, 0, 1, 1, 0],
            [1] * 8,
            [1] * 8,
            [0, 1, 1, 1, 1, 1, 1, 0],
            [0, 0, 1, 1, 1, 1, 0, 0],
            [0, 0, 0, 1, 1, 0, 0, 0],
        ],
        bool,
    )
    for y in range(0, 120, 12):
        for x in range(0, 160, 16):
            left = x + (8 if y % 24 else 0)
            a[y + 3 : y + 9, left : left + 8][heart] = 5
    for x, y, text in [(10, 14, "사랑"), (54, 64, "평화")]:
        mask = np.zeros_like(a)
        mask[y : y + 42, x : x + 96] = np.kron(label(text, 14, 16) > 0, np.ones((3, 3)))
        for dy in range(-3, 5):
            for dx in range(-3, 5):
                a[np.roll(mask, (dy, dx), (0, 1)) > 0] = 2
        a[np.roll(mask, (2, 2), (0, 1)) > 0] = 4
        a[mask > 0] = 7
    write_panel(data, 0xBE243C, 0xBE256E, a)


def storefronts(a, pos):
    if pos == 0x1EE860:
        for x, y, bg, text in [(100, 32, 9, "남"), (166, 31, 11, "여")]:
            a[y : y + 15, x : x + 22] = bg
            a[y + 1 : y + 15, x + 3 : x + 19][label(text, 14, 16) > 0] = (
                11 if text == "남" else 12
            )
        a[47:58, 102:111] = 9
        a[46:54, 175:187] = 11
    elif pos == 0x15A8758:
        for x in range(1, 24):
            a[17 - x // 2 : 39, x] = 2
        for x in range(48, 93):
            a[(x - 40) // 2 + 1 : 39 + (x - 48) // 3, x] = 2
        for x, c in [(2, "무"), (49, "중"), (72, "무")]:
            y = 14 if x < 60 else 25
            for j in range(20):
                top = y + (j // 3 if x > 40 else -j // 3)
                a[top : top + 20, x + j] = 2
                if 2 <= j < 18:
                    a[top + 2 : top + 16, x + j][label(c, 14, 16)[:, j - 2] > 0] = 7
        a[61:, 16:39] = 1
        for y, c in [(62, "백"), (81, "화"), (101, "점")]:
            a[y : y + 14, 19:35][label(c, 14, 16) > 0] = 13
    else:
        for x, ink in [(58, 9), (74, 11)]:
            a[87:104, x : x + 12] = 4
            a[90:101, x : x + 12][label("탕", 11, 12) > 0] = ink
