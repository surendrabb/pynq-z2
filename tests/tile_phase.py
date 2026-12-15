#!/usr/bin/env python3
"""Search offsets and intra-block sample phase, and report the diff histogram at
the best fit. Distinguishes a phase/geometry problem from real pixel noise.

Usage: tile_phase.py /tmp/expT.npy
"""
import sys
sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

exp = np.load(sys.argv[1]).astype(np.int16)
h, w, _ = exp.shape

b = BaseOverlay("base.bit")
hi = b.video.hdmi_in
hi.configure(PIXEL_RGB)
hi.start()
f = np.asarray(hi.readframe(), dtype=np.uint8).astype(np.int16)

best = None
for dy in range(0, 8):
    for dx in range(0, 8):
        for py in range(4):
            for px in range(4):
                ys = 64 + dy + py + 4 * np.arange(h)
                xs = 64 + dx + px + 4 * np.arange(w)
                if ys[-1] >= f.shape[0] or xs[-1] >= f.shape[1]:
                    continue
                t = f[np.ix_(ys, xs)]
                d = np.abs(t - exp)
                frac = float((d == 0).mean())
                if best is None or frac > best[0]:
                    best = (frac, dx, dy, px, py)

frac, dx, dy, px, py = best
ys = 64 + dy + py + 4 * np.arange(h)
xs = 64 + dx + px + 4 * np.arange(w)
t = f[np.ix_(ys, xs)]
d = np.abs(t - exp)
print("best exact_frac", round(frac, 4), "dx", dx, "dy", dy, "phase", px, py, flush=True)
print("mean_abs", round(float(d.mean()), 4), "max_abs", int(d.max()), flush=True)
vals, counts = np.unique(d, return_counts=True)
print("hist", dict(zip(vals.tolist(), counts.tolist())), flush=True)
print("signed_mean", round(float((t - exp).mean()), 4), flush=True)
hi.stop()
