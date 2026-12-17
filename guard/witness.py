#!/usr/bin/env python3
"""Witness (PYNQ A): look at the live HDMI signal and publish tile signatures.

This is the board the agent is allowed to look through. It never trusts anything
the agent sends; it only signs what is physically on the wire. Records go to the
guardian (PYNQ B) over UDP:

    b"W" u32 frame_len  u16 fid  u16 rows  u16 cols  grid bytes (rows*cols*2)

A frame counter is attached to every grid, so the guardian can say whether the
evidence the agent cites is the frame the agent claims to have seen.

    XILINX_XRT=/usr python3 witness.py --peer 192.168.1.112:9400
"""

import argparse
import os
import socket
import struct
import sys
import time

sys.setrecursionlimit(20000)

import numpy as np

sys.path.insert(0, "/home/xilinx/bench")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import signature

try:                                     # tests run off-board
    from pynq.lib.video import PIXEL_RGB
    from pynq.overlays.base import BaseOverlay
except ImportError:
    PIXEL_RGB = None
    BaseOverlay = None

HDR = struct.Struct("<I H H H")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--peer", action="append", default=None,
                    help="HOST:PORT to publish to; repeatable")
    ap.add_argument("--fps", type=float, default=10.0)
    ap.add_argument("--bind", default=None)
    args = ap.parse_args()

    peers = args.peer or ["192.168.1.112:9400"]
    targets = []
    for peer in peers:
        host, _, port = peer.rpartition(":")
        targets.append((host, int(port)))
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    if args.bind:
        out.bind((args.bind, 0))

    base = BaseOverlay("base.bit")
    hi = base.video.hdmi_in
    hi.configure(PIXEL_RGB)
    hi.start()
    for _ in range(3):
        hi.readframe()

    fid = 0
    period = 1.0 / args.fps
    print("witness up -> %s" % ", ".join("%s:%d" % t for t in targets), flush=True)
    while True:
        t0 = time.time()
        frame = np.asarray(hi.readframe(), dtype=np.uint8)
        g = signature.grid_of(frame)
        body = g.tobytes()
        rec = b"W" + HDR.pack(len(body), fid & 0xFFFF,
                              signature.ROWS, signature.COLS) + body
        for target in targets:
            out.sendto(rec, target)
        fid += 1
        if fid % 10 == 0:
            print("fid %d %dx%d" % (fid, frame.shape[1], frame.shape[0]), flush=True)
        delay = period - (time.time() - t0)
        if delay > 0:
            time.sleep(delay)


if __name__ == "__main__":
    raise SystemExit(main())
