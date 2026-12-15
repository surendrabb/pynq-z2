#!/usr/bin/env python3
"""Mirror pynq1 HDMI-in to HDMI-out so a monitor shows the frame the FPGA
actually received. Diagnostic only: proves the out chain and gives a visual of
the capture.

Usage: hdmi_mirror.py [frames]
"""
import sys
sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

n = int(sys.argv[1]) if len(sys.argv) > 1 else 300

b = BaseOverlay("base.bit")
hi = b.video.hdmi_in
ho = b.video.hdmi_out
hi.configure(PIXEL_RGB)
hi.start()
print("in mode", hi.mode, flush=True)
ho.configure(hi.mode)
ho.start()

for i in range(n):
    f = hi.readframe()
    ho.writeframe(f)
    if i % 60 == 0:
        print("frame", i, "mean", round(float(np.asarray(f).mean()), 1), flush=True)

print("done", n, flush=True)
ho.stop()
hi.stop()
