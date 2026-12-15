#!/usr/bin/env python3
"""Compare a captured frame against an expected 48x48 tile, searching a small
pixel window for the alignment that matches best.

Usage: tile_align.py /tmp/exp.npy
"""
import sys
import zlib
sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

exp = np.load(sys.argv[1]).astype(np.int16)

b = BaseOverlay("base.bit")
hi = b.video.hdmi_in
hi.configure(PIXEL_RGB)
hi.start()
f = np.asarray(hi.readframe(), dtype=np.uint8).astype(np.int16)

best = None
for dy in range(-6, 7):
    for dx in range(-6, 7):
        t = f[64 + dy:256 + dy:4, 64 + dx:256 + dx:4]
        if t.shape != exp.shape:
            continue
        d = np.abs(t - exp)
        score = float(d.mean())
        if best is None or score < best[0]:
            best = (score, dx, dy, float((d == 0).mean()))

print("best_mean_abs", round(best[0], 3), "at_dx", best[1], "at_dy", best[2],
      "exact_frac", round(best[3], 4), flush=True)
t = f[64 + best[2]:256 + best[2]:4, 64 + best[1]:256 + best[1]:4]
print("crc_at_best", zlib.crc32(np.asarray(t, dtype=np.uint8).tobytes()) & 0xFFFFFFFF, flush=True)
print("exp_crc", zlib.crc32(np.asarray(exp, dtype=np.uint8).tobytes()) & 0xFFFFFFFF, flush=True)
hi.stop()
