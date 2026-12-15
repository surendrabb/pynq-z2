#!/usr/bin/env python3
"""Capture several frames, discard the sample least like the others (one VDMA
pool buffer is never refreshed), median the rest, decode >>1 and compare.

Usage: tile_median.py /tmp/ref7.npy
"""
import sys
sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

ref = np.load(sys.argv[1]).astype(np.int16)

b = BaseOverlay("base.bit")
hi = b.video.hdmi_in
hi.configure(PIXEL_RGB)
hi.start()
for _ in range(2):          # first reads can come from a stale pool buffer
    hi.readframe()
stack = []
for _ in range(4):
    f = np.asarray(hi.readframe(), dtype=np.uint8)
    stack.append(f[64 + 3:256 + 3:4, 64 + 1:256 + 1:4].astype(np.uint8))
hi.stop()

med_all = np.median(np.stack(stack), axis=0)
dist = [float(np.abs(s.astype(np.int16) - med_all).mean()) for s in stack]
keep = np.argsort(dist)[:3]
med = np.median(np.stack([stack[i] for i in keep]), axis=0).astype(np.uint8)
dec = (med >> 1).astype(np.int16)
d = np.abs(dec - ref)

print("dist", [round(x, 3) for x in dist], "kept", keep.tolist(), flush=True)
print("median_exact_frac", round(float((d == 0).mean()), 5), flush=True)
print("max_abs", int(d.max()), "mean_abs", round(float(d.mean()), 4), flush=True)
for i, s in enumerate(stack):
    di = np.abs((s.astype(np.int16) >> 1) - ref)
    print("single", i, "exact", round(float((di == 0).mean()), 5), "max", int(di.max()), flush=True)
