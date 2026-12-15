#!/usr/bin/env python3
"""Time barcode.decode on one real frame."""
import sys
import time
sys.path.insert(0, "/home/xilinx")
sys.path.insert(0, "/home/xilinx/ps")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay
import barcode

b = BaseOverlay("base.bit")
hi = b.video.hdmi_in
hi.configure(PIXEL_RGB)
hi.start()
for _ in range(3):
    hi.readframe()
f = np.asarray(hi.readframe(), dtype=np.uint8)
hi.stop()

t0 = time.time()
for _ in range(10):
    r = barcode.decode(f)
ms = (time.time() - t0) * 100
print("per_decode_ms %.1f" % ms, r, flush=True)

t0 = time.time()
for _ in range(50):
    x = np.asarray(f).mean()
print("frame_mean_ms %.2f" % ((time.time() - t0) * 20), flush=True)
