"""Minimal BDF reader -> 12x12 numpy bitmaps (row-major, bool)."""
import numpy as np


def load(path):
    glyphs = {}
    asc = 14
    with open(path, encoding='latin-1') as f:
        cur = None
        for line in f:
            if line.startswith('FONT_ASCENT'):
                asc = int(line.split()[1])
            elif line.startswith('ENCODING'):
                cur = {'enc': int(line.split()[1])}
            elif line.startswith('DWIDTH') and cur is not None:
                cur['dw'] = int(line.split()[1])
            elif line.startswith('BBX') and cur is not None:
                cur['bbx'] = tuple(map(int, line.split()[1:]))
            elif line.startswith('BITMAP') and cur is not None:
                cur['rows'] = []
            elif line.startswith('ENDCHAR') and cur is not None:
                glyphs[cur['enc']] = cur
                cur = None
            elif cur is not None and 'rows' in cur:
                cur['rows'].append(int(line.strip(), 16))
    return glyphs


def cell(g, top=1, w=12, h=12, baseline=11):
    """Render glyph into h x w cell. baseline row index (y=0 of BDF) = baseline."""
    a = np.zeros((h, w), bool)
    bw, bh, bx, by = g['bbx']
    nbits = ((bw + 7) // 8) * 8
    for r, v in enumerate(g['rows']):
        y = baseline - (by + bh) + r
        for c in range(bw):
            if v >> (nbits - 1 - c) & 1:
                x = bx + c
                if 0 <= y < h and 0 <= x < w:
                    a[y, x] = True
    return a
