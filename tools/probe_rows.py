#!/usr/bin/env python3
"""Locate the barcode rows and the tile in a captured PPM, and say what is where.

Writes the profile to stdout so a row offset is obvious instead of guessed. The
presenter draws guards at y=40 and y=64, id at 48, crc at 56; a correct capture
shows alternating blocks at 40 and 64 and the highest guard score at those rows.

    python tools/probe_rows.py cap.ppm
"""

import sys

import numpy as np

BAR_X, BAR_W, BAR_S = 64, 256, 8


def read_ppm(path):
    raw = open(path, "rb").read()
    head, _, body = raw.partition(b"\n255\n")
    magic = head.split(b"\n")
    w, h = (int(v) for v in magic[1].split())
    px = np.frombuffer(body, np.uint8)[: w * h * 3].reshape(h, w, 3)
    return px


def main() -> int:
    px = read_ppm(sys.argv[1])
    g = px.mean(axis=2)
    parity = np.array([(i & 1) == 1 for i in range(32)])

    print(f"shape {px.shape[1]}x{px.shape[0]}")
    scored = []
    for y in range(32, 90):
        band = g[y, BAR_X:BAR_X + BAR_W]
        blocks = band.reshape(32, BAR_S).mean(axis=1)
        scored.append((float(((blocks >= 128.0) == parity).mean()), y,
                       round(float(blocks.mean()), 0)))
    scored.sort(reverse=True)
    print("guard-like rows:", [(y, round(s, 2)) for s, y, _ in scored[:6]])

    # block alternation at the best row: runs of equal parity
    y = scored[0][1]
    bits = (g[y, BAR_X:BAR_X + BAR_W] >= 128.0)
    runs, n = [], 1
    for a, b in zip(bits, bits[1:]):
        if a == b:
            n += 1
        else:
            runs.append(n)
            n = 1
    runs.append(n)
    print(f"row {y} runs {runs[:8]}")

    tile = g[96:288, 64:256]
    print(f"tile mean {tile.mean():.1f} min {tile.min():.0f} max {tile.max():.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
