#!/usr/bin/env python3
"""ממיר את הלוגו (לבן על שחור) ללוגו לבן על רקע שקוף: site/assets/img/logo-white.png
הרצה (מתוך תיקיית המאגר): python3 -I tools/make_logo.py"""
import os, struct, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
SRC = os.path.join(HERE, "logo-source.png")  # לוגו לבן על רקע שחור
DST = os.path.join(SITE, "assets", "img", "logo-white.png")


def read_png(path):
    data = open(path, "rb").read()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    i, idat, w = 8, b"", 0
    while i < len(data):
        ln = struct.unpack(">I", data[i:i + 4])[0]
        typ = data[i + 4:i + 8]
        body = data[i + 8:i + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype, _, _, inter = struct.unpack(">IIBBBBB", body)
            assert depth == 8 and inter == 0, "unsupported PNG"
            bpp = {6: 4, 2: 3, 4: 2, 0: 1}[ctype]
        elif typ == b"IDAT":
            idat += body
        i += 12 + ln
    raw = zlib.decompress(idat)
    stride = w * bpp
    rows, prev = [], bytearray(stride)
    p = 0
    for _ in range(h):
        f = raw[p]; line = bytearray(raw[p + 1:p + 1 + stride]); p += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if f == 1: line[x] = (line[x] + a) & 255
            elif f == 2: line[x] = (line[x] + b) & 255
            elif f == 3: line[x] = (line[x] + (a + b) // 2) & 255
            elif f == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pr = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[x] = (line[x] + pr) & 255
        rows.append(line); prev = line
    return w, h, bpp, rows


def write_png(path, w, h, rows):
    def chunk(t, b):
        return struct.pack(">I", len(b)) + t + b + struct.pack(">I", zlib.crc32(t + b) & 0xffffffff)
    raw = b"".join(b"\x00" + bytes(r) for r in rows)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")
    open(path, "wb").write(png)


w, h, bpp, rows = read_png(SRC)
out = []
for r in rows:
    o = bytearray(w * 4)
    for x in range(w):
        px = r[x * bpp:(x + 1) * bpp]
        lum = max(px[:3]) if bpp >= 3 else px[0]
        alpha = px[3] if bpp == 4 else 255
        o[x * 4:x * 4 + 4] = bytes((255, 255, 255, lum * alpha // 255))
    out.append(o)
# חיתוך השוליים השחורים
ys = [y for y in range(h) if any(out[y][x * 4 + 3] > 24 for x in range(w))]
xs = [x for x in range(w) if any(out[y][x * 4 + 3] > 24 for y in ys)]
pad = 8
x0, x1 = max(min(xs) - pad, 0), min(max(xs) + pad + 1, w)
y0, y1 = max(min(ys) - pad, 0), min(max(ys) + pad + 1, h)
out = [r[x0 * 4:x1 * 4] for r in out[y0:y1]]
write_png(DST, x1 - x0, y1 - y0, out)
print("✓", DST, x1 - x0, "x", y1 - y0)
