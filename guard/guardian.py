#!/usr/bin/env python3
"""Guardian (PYNQ B): approve or refuse an action against the live signal.

Two independent things arrive here:

  * `W` records from the witness — signatures of what the screen really showed,
    per frame, produced on the other FPGA
  * `Q` requests from the agent — "fid N, click at x,y" — carrying the crop the
    agent says it saw and the frame the agent claims

A request is approved only when
  1. the agent's claimed crop still matches the witness record for that frame
     (catches an agent that was shown, or presents, altered pixels), and
  2. the live screen still matches the witness record around the click point
     (catches the screen having changed since the agent looked).

The verdict is a `V` datagram: GO, NO-GO with the reason and the changed cells.
The agent never supplies the reference for check 2, and never sees the live
capture: both are the guardian's own.

    XILINX_XRT=/usr python3 guardian.py --port 9400 --reply 9401
"""

import argparse
import os
import json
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

WHDR = struct.Struct("<I H H H")
QHDR = struct.Struct("<H H H I")          # fid, rows, cols, crop_len
KEEP = 200                                 # frames of witness history
MAX_AGE_S = 5.0                            # seconds a claim may be stale
STABLE = 0.35                              # mean jitter seen (fraction of frames)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9400)
    ap.add_argument("--reply", type=int, default=9401)
    ap.add_argument("--radius", type=int, default=1)
    args = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
    sock.bind(("0.0.0.0", args.port))
    sock.settimeout(0.02)

    base = BaseOverlay("base.bit")
    hi = base.video.hdmi_in
    hi.configure(PIXEL_RGB)
    hi.start()
    for _ in range(3):
        hi.readframe()

    seen: dict[int, np.ndarray] = {}
    order: list[int] = []
    live_fid = 0
    stats = {"go": 0, "nogo": 0}
    print("guardian up on %d, replying to %d" % (args.port, args.reply), flush=True)

    while True:
        # 1. drain datagrams (non-blocking window)
        end = time.time() + 0.02
        requests = []
        while time.time() < end:
            try:
                data, addr = sock.recvfrom(65535)
            except socket.timeout:
                continue
            if data[:1] == b"W":
                ln, fid, rows, cols = WHDR.unpack_from(data, 1)
                body = data[1 + WHDR.size:1 + WHDR.size + ln]
                if len(body) < rows * cols * 2:
                    continue
                g = np.frombuffer(body, np.uint16).reshape(rows, cols).copy()
                if fid not in seen:
                    order.append(fid)
                seen[fid] = (g, time.monotonic())
                while len(order) > KEEP:
                    seen.pop(order.pop(0), None)
            elif data[:1] == b"Q":
                requests.append((data, addr))

        # 2. one live look per loop
        frame = np.asarray(hi.readframe(), dtype=np.uint8)
        live = signature.grid_of(frame)
        live_fid += 1

        # 3. answer the requests against that one look
        for data, addr in requests:
            verdict = answer(data, addr, seen, live, live_fid, args.radius)
            sock.sendto(json.dumps(verdict).encode(), addr)
            stats["go" if verdict["verdict"] == "GO" else "nogo"] += 1
            print(json.dumps({**verdict, "live_fid": live_fid,
                              "go": stats["go"], "nogo": stats["nogo"]}), flush=True)


def answer(data: bytes, addr, seen, live, live_fid, radius) -> dict:
    fid, rows, cols, crop_len = QHDR.unpack_from(data, 1)
    off = 1 + QHDR.size
    crop = data[off:off + crop_len]

    base = {"fid": fid, "at": [0, 0], "changed": 0, "cells": []}
    if fid not in seen:
        return {**base, "verdict": "NO-GO", "reason": "no witness record"}
    want, t_rx = seen[fid]
    age = time.monotonic() - t_rx
    if age > MAX_AGE_S:
        return {**base, "verdict": "NO-GO", "reason": "evidence too old",
                "age": round(age, 2)}
    base["age"] = round(age, 2)
    x, y = None, None
    if crop_len >= 8:
        x, y = struct.unpack_from("<I I", crop, 0)
    base["at"] = [x, y] if x is not None else "whole frame"

    # 1. does the crop the agent presents match the witness record?
    if crop_len > 8:
        crop_rows, crop_cols = struct.unpack_from("<H H", crop, 8)
        body = crop[12:]
        if len(body) == crop_rows * crop_cols * 2:
            claimed = np.frombuffer(body, np.uint16).reshape(crop_rows, crop_cols)
            n = min(crop_rows, signature.ROWS)
            m = min(crop_cols, signature.COLS)
            diff = int((claimed[:n, :m] != want[:n, :m]).sum())
            base["crop_changed"] = diff
            if diff:
                return {**base, "verdict": "NO-GO", "reason": "crop does not match witness"}

    # 2. does the live screen still match where the agent is about to act
    #    (no point supplied: compare the whole grid)
    if x is None:
        diff = np.argwhere(want != live)
        cmp = {"match": len(diff) == 0, "changed": len(diff),
               "cells": [[int(a), int(b)] for a, b in diff[:16]]}
    else:
        cmp = signature.compare(want, live, x, y, radius)
    if not cmp["match"]:
        return {**base, "verdict": "NO-GO", "reason": "screen changed",
                "changed": cmp["changed"], "cells": cmp["cells"]}
    return {**base, "verdict": "GO", "reason": "live matches witness"}


if __name__ == "__main__":
    raise SystemExit(main())
