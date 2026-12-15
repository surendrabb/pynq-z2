#!/usr/bin/env python3
"""Grab a frame, downsample the 192x192 tile by 4 (as channel_c will), and print
the crc32 of the resulting 48x48 array for comparison with the presenter log."""
import sys
import zlib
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
tile = f[64:256:4, 64:256:4]
print("arr", tile.shape, flush=True)
print("tile48_crc", zlib.crc32(tile.tobytes()) & 0xFFFFFFFF, flush=True)
print("corner6", tile[0:3, 0:3, 0].tolist(), flush=True)
print("sub_min", int(tile.min()), "sub_max", int(tile.max()), flush=True)
hi.stop()
