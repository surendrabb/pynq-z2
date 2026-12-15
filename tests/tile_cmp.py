#!/usr/bin/env python3
"""Grab a frame, print the tile crc32 and the sentinel pixels, for comparison
against the presenter's own log."""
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
tile = f[64:256, 64:256]
print("tile_crc", zlib.crc32(tile.tobytes()) & 0xFFFFFFFF, flush=True)
print("corner", tile[0:4, 0:4, 0].tolist(), flush=True)
print("tile_mean", round(float(tile.mean()), 2), flush=True)
print("tile_min", int(tile.min()), "tile_max", int(tile.max()), flush=True)
hi.stop()
