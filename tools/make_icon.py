#!/usr/bin/env python3
"""Generate the app icon PNGs (no dependencies). Usage: make_icon.py OUTDIR"""
import math
import os
import struct
import sys
import zlib

SIZES = [86, 108, 128, 172]


def png(path, w, h, rgba):
    raw = b"".join(b"\x00" + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))

    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        f.write(chunk(b"IEND", b""))


def rounded_box(px, py, cx, cy, hw, hh, r):
    dx = abs(px - cx) - (hw - r)
    dy = abs(py - cy) - (hh - r)
    out = math.hypot(max(dx, 0), max(dy, 0))
    return out + min(max(dx, dy), 0) - r            # signed distance


def blend(dst, src, a):
    return [d * (1 - a) + s * a for d, s in zip(dst, src)]


def shade(u, v):
    """Colour at normalised coords u, v in [0, 1]. Returns (r, g, b, a)."""
    col = [0, 0, 0]
    alpha = 0.0
    # background circle
    dc = math.hypot(u - 0.5, v - 0.5) - 0.48
    if dc < 0:
        t = v
        col = [20 + 20 * t, 60 + 40 * t, 120 + 60 * t]
        alpha = 1.0
    # card
    d = rounded_box(u, v, 0.47, 0.55, 0.30, 0.19, 0.04)
    if d < 0:
        t = (u + v) / 2
        col = [240 - 30 * t, 180 - 40 * t, 60 - 20 * t]
        # chip
        if rounded_box(u, v, 0.30, 0.52, 0.06, 0.045, 0.012) < 0:
            col = [235, 225, 200]
        # stripes (number)
        for x0 in (0.22, 0.36, 0.50, 0.64):
            if rounded_box(u, v, x0 + 0.05, 0.64, 0.05, 0.012, 0.01) < 0:
                col = [110, 70, 20]
    # contactless waves (top right)
    for r in (0.07, 0.12, 0.17):
        rd = math.hypot(u - 0.66, v - 0.36)
        ang = math.atan2(v - 0.36, u - 0.66)
        if abs(rd - r) < 0.018 and -1.0 < ang < 0.15 + 0 * r and ang > -1.2:
            col = [255, 255, 255]
    return col, alpha


def render(size):
    ss = 4
    out = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            acc = [0.0, 0.0, 0.0]
            a_acc = 0.0
            for sy in range(ss):
                for sx in range(ss):
                    u = (x + (sx + 0.5) / ss) / size
                    v = (y + (sy + 0.5) / ss) / size
                    c, a = shade(u, v)
                    acc = [p + q * a for p, q in zip(acc, c)]
                    a_acc += a
            n = ss * ss
            i = (y * size + x) * 4
            if a_acc > 0:
                out[i:i + 3] = bytes(int(min(255, c / a_acc)) for c in acc)
            out[i + 3] = int(255 * a_acc / n)
    return out


def main():
    outdir = sys.argv[1] if len(sys.argv) > 1 else "icons"
    for s in SIZES:
        d = os.path.join(outdir, "%dx%d" % (s, s))
        os.makedirs(d, exist_ok=True)
        png(os.path.join(d, "harbour-cardreader.png"), s, s, render(s))


if __name__ == "__main__":
    main()
