#!/usr/bin/env python3
"""Ladder probe: capture one frame at whatever the sink is locked to and report
the 16 stairs bands scaled to the frame width, plus monotonicity/spacing.

Pass criteria are evaluated by the caller; this only measures.
"""
import sys
sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

b = BaseOverlay("base.bit")
hi = b.video.hdmi_in
hi.configure(PIXEL_RGB)
hi.start()
for _ in range(2):
    hi.readframe()
f = np.asarray(hi.readframe(), dtype=np.uint8)
hi.stop()

h, w, _ = f.shape
bw = w // 16
mid = f[h // 2 - h // 8: h // 2 + h // 8]
means, sds = [], []
for i in range(16):
    band = mid[:, i * bw:(i + 1) * bw].mean(axis=2)
    means.append(float(band.mean()))
    sds.append(float(band.std()))

print("mode %dx%d" % (w, h), flush=True)
print("means", " ".join("%.1f" % m for m in means), flush=True)
print("sds", " ".join("%.1f" % s for s in sds), flush=True)
steps = np.diff(means)
print("step_min", round(float(steps.min()), 2), "step_max", round(float(steps.max()), 2), flush=True)
print("monotonic", bool((steps > 0).all()), "top_band", round(means[-1], 1), flush=True)
print("max_sd", round(float(max(sds)), 2), "frame_max", int(f.max()), flush=True)
