#!/usr/bin/env python3
"""Find the tile offset the capture actually shows, then decode there.

Usage: tile_blockfind.py /tmp/refhalf.npy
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
for _ in range(3):
    hi.readframe()
f = np.asarray(hi.readframe(), dtype=np.uint8).astype(np.float32)
hi.stop()

best = None
for dy in range(-2, 8):
    for dx in range(-2, 8):
        y0, x0 = 64 + dy, 64 + dx
        if y0 < 0 or x0 < 0 or y0 + 192 > f.shape[0] or x0 + 192 > f.shape[1]:
            continue
        t = f[y0:y0 + 192, x0:x0 + 192]
        blk = t.reshape(48, S, 48, S, 3).mean(axis=(1, 3))
        d = np.abs(np.rint(blk / 2).astype(np.int16) - ref)
        frac = float((d == 0).mean())
        if best is None or frac > best[0]:
            best = (frac, dx, dy, int(d.max()))
print("best exact", round(best[0], 5), "dx", best[1], "dy", best[2], "max", best[3], flush=True)
