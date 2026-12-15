#!/usr/bin/env python3
"""Decode the doubled-level payload: locate the tile by search, average each
4x4 block over several frames, halve and round. The reference is the 7-bit
value (original >> 1).

Usage: tile_blockmean.py /tmp/refhalf.npy
"""
import sys
sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

ref = np.load(sys.argv[1]).astype(np.int16)
S = 4

b = BaseOverlay("base.bit")
hi = b.video.hdmi_in
hi.configure(PIXEL_RGB)
hi.start()
for _ in range(3):          # a pool buffer is never refreshed; drop warm-up
    hi.readframe()
frames = []
for _ in range(3):
    f = np.asarray(hi.readframe(), dtype=np.uint8).astype(np.float32)
    frames.append(f)
hi.stop()
acc = np.mean(np.stack(frames), axis=0)

# locate the best-fitting placement once, then decode there
best = None
for dy in range(-2, 8):
    for dx in range(-2, 8):
        y0, x0 = 64 + dy, 64 + dx
        if y0 < 0 or x0 < 0 or y0 + 192 > acc.shape[0] or x0 + 192 > acc.shape[1]:
            continue
        blk = acc[y0:y0 + 192, x0:x0 + 192].reshape(48, S, 48, S, 3).mean(axis=(1, 3))
        d = np.abs(np.rint(blk / 2).astype(np.int16) - ref)
        frac = float((d == 0).mean())
        if best is None or frac > best[0]:
            best = (frac, x0, y0)

_, x0, y0 = best
blk = acc[y0:y0 + 192, x0:x0 + 192].reshape(48, S, 48, S, 3).mean(axis=(1, 3))
dec = np.rint(blk / 2).astype(np.int16)
d = np.abs(dec - ref)
print("offset", x0, y0, flush=True)
print("blockmean_exact_frac", round(float((d == 0).mean()), 5), flush=True)
print("max_abs", int(d.max()), "mean_abs", round(float(d.mean()), 4), flush=True)
