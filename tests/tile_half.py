#!/usr/bin/env python3
"""Decode the doubled-level payload (>>1) and compare with the 7-bit reference.

Usage: tile_half.py /tmp/ref7.npy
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
f = np.asarray(hi.readframe(), dtype=np.uint8).astype(np.int16)
t = f[64 + 3:256 + 3:4, 64 + 1:256 + 1:4]
dec = t >> 1
d = np.abs(dec - ref)
print("shape", t.shape, flush=True)
print("exact_frac", round(float((d == 0).mean()), 5), flush=True)
print("max_abs", int(d.max()), "mean_abs", round(float(d.mean()), 4), flush=True)
print("even_pixel_frac_raw", round(float((t % 2 == 0).mean()), 4), flush=True)
hi.stop()
