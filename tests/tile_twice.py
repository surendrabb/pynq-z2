#!/usr/bin/env python3
"""Capture two consecutive frames of a static screen and compare them with each
other. Tells dither (temporal, differs) from a fixed rounding pattern (stable).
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
a = np.asarray(hi.readframe(), dtype=np.int16)
c = np.asarray(hi.readframe(), dtype=np.int16)
hi.stop()

ta = a[64:256:4, 64:256:4]
tc = c[64:256:4, 64:256:4]
d = np.abs(ta - tc)
print("exact_frac_between_captures", round(float((d == 0).mean()), 4), flush=True)
print("mean_abs", round(float(d.mean()), 4), "max_abs", int(d.max()), flush=True)
print("whole_frame_exact_frac", round(float((a == c).mean()), 5), flush=True)
