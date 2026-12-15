#!/usr/bin/env python3
"""Read one frame and report the 16 vertical band levels (and noise) for --stairs."""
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
f = np.asarray(hi.readframe(), dtype=np.uint8)
m = f.mean(axis=2)
row = m[300:420, :]
out = []
for i in range(16):
    x0 = i * 80
    band = row[:, x0:x0 + 64]
    out.append("%d:%.1f/sd%.1f" % (i, band.mean(), band.std()))
print("bands", " ".join(out), flush=True)
print("frame_min", int(f.min()), "frame_max", int(f.max()), flush=True)
hi.stop()
