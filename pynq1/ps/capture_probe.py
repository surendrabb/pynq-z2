#!/usr/bin/env python3
"""Capture probe for pynq1 (192.168.1.102).

Locks the HDMI input, reads one frame and reports enough about it to tell a
correct capture from a wrong one: checksum of the 192x192 tile the presenter
draws at (64,64), the marker corner (should be pure white), the global max
(the pattern reaches 255) and optionally a coarse brightness grid to find
where content actually landed.

The board is fragile across runs: if this segfaults, reboot the board before
retrying.

Deploy and run:
    scp pynq1/ps/capture_probe.py xilinx@192.168.1.102:/tmp/
    ssh xilinx@192.168.1.102
    echo xilinx | sudo -S -p '' env XILINX_XRT=/usr timeout 90 python3 /tmp/capture_probe.py
"""

import argparse
import hashlib
import sys
import zlib

sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)

import numpy as np
from pynq.lib.video import PIXEL_BGR, PIXEL_RGB
from pynq.overlays.base import BaseOverlay

TILE_X, TILE_Y, TILE_S = 64, 64, 192


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", action="store_true")
    ap.add_argument("--fmt", default="rgb", choices=["rgb", "bgr"])
    ap.add_argument("--ppm", default=None, help="write the frame here as PPM")
    ap.add_argument("--solid", type=int, default=None,
                    help="fill the whole window with this grey level and skip the tile")
    args = ap.parse_args()

    base = BaseOverlay("base.bit")
    hdmi_in = base.video.hdmi_in
    hdmi_in.configure(PIXEL_RGB if args.fmt == "rgb" else PIXEL_BGR)
    hdmi_in.start()

    frame = hdmi_in.readframe()
    tile = frame[TILE_Y:TILE_Y + TILE_S, TILE_X:TILE_X + TILE_S]

    print("shape", frame.shape, flush=True)
    print("tile_crc", zlib.crc32(tile.tobytes()) & 0xFFFFFFFF, flush=True)
    print("tile_mean", round(float(tile.mean()), 1), flush=True)
    print("marker_px", tile[0:4, 0:4, 0].tolist(), flush=True)
    print("frame_max", int(frame.max()), "frame_mean", round(float(frame.mean()), 2), flush=True)
    print("frame_sha", hashlib.sha256(frame.tobytes()).hexdigest()[:16], flush=True)

    if args.grid:
        g = frame.mean(axis=2)
        gs = np.asarray(g).reshape(18, 40, 40, 32).mean(axis=(1, 3))
        for row in gs:
            print(" ".join(f"{v:5.1f}" for v in row), flush=True)

    if args.ppm:
        h, w, _ = frame.shape
        with open(args.ppm, "wb") as fh:
            fh.write(f"P6\n{w} {h}\n255\n".encode())
            fh.write(np.asarray(frame).tobytes())
        print("wrote", args.ppm, flush=True)

    hdmi_in.stop()


if __name__ == "__main__":
    main()
