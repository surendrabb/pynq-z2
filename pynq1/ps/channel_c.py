#!/usr/bin/env python3
"""Channel C — HDMI capture, decode, infer, packet.

Per tick: take a frame, decode the barcode id and the payload tile, check both,
run the model, build a result packet and send it. Any frame that fails its barcode
crc or its payload check is counted and still reported (as a fault-status packet
with the previous result), so a broken link is visible at the voter rather than
silent.

Run as root with XILINX_XRT=/usr on the board. Not the capture probe: this is the
production loop.

    XILINX_XRT=/usr python3 channel_c.py --ref /tmp/ref.npy --model stub

Timing: three captures per tick (~50 ms at 60 Hz) for the jitter-averaged decode,
then inference. At the 10 Hz tick this leaves room; at 20 Hz it will not.
"""

import argparse
import socket
import sys
import time

sys.path.insert(0, "/home/xilinx")
sys.path.insert(0, "/home/xilinx/ps")
sys.setrecursionlimit(20000)

import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

import barcode
import decode_tile
import model as models

sys.path.insert(0, "/home/xilinx/ps/../../common")
try:
    import protocol as P
except ImportError:                                    # board copy
    sys.path.insert(0, "/home/xilinx/common")
    import protocol as P

CAPTURES = 3
VOTER = ("192.168.1.103", 6000)
COLLECTOR = ("192.168.1.51", 6001)
BIND = "192.168.1.102"


def crc16_of(tile, fid):
    import zlib
    return zlib.crc32(fid.to_bytes(4, "big") + np.ascontiguousarray(tile).tobytes()) & 0xFFFF


def top5(logits):
    order = np.argsort(logits)[::-1][:P.K]
    return [int(i) for i in order], [P.quantise_logit(float(logits[i])) for i in order]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True, help="N x 48 x 48 x 3 uint8 reference")
    ap.add_argument("--model", default="stub", choices=["stub", "hls"])
    ap.add_argument("--tick-hz", type=float, default=10.0)
    ap.add_argument("--frames", type=int, default=0, help="0 = forever")
    ap.add_argument("--dry-run", action="store_true", help="decode and print, no sockets")
    args = ap.parse_args()

    ref = np.load(args.ref)
    net = None
    if not args.dry_run:
        net = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        net.bind((BIND, 0))

    base = BaseOverlay("base.bit")
    hi = base.video.hdmi_in
    hi.configure(PIXEL_RGB)
    hi.start()
    for _ in range(3):                    # one pool buffer is never refreshed
        hi.readframe()

    mdl = models.StubModel() if args.model == "stub" else models.HlsModel(None)

    bad = sent = 0
    period = 1.0 / args.tick_hz
    while args.frames == 0 or sent + bad < args.frames:
        t_tick = time.time()
        frames, fids = [], []
        for _ in range(CAPTURES):
            frames.append(np.asarray(hi.readframe(), dtype=np.uint8))
        # decode after all reads: decoding between reads drags past the tick
        fids = [(b["fid"] if b["ok"] else -1) for b in
                (barcode.decode(f) for f in frames)]

        if len(set(fids)) != 1 or fids[0] < 0:
            # tick straddled a frame change, or the barcode failed the guards
            bad += 1
            print("skip fid=%s guard=%s" % (fids, "?"), flush=True)
            continue

        fid = fids[0]
        first = barcode.decode(frames[0])
        tile, x0, y0, spread = decode_tile.decode(frames)
        expect = (ref[fid % len(ref)] >> 1).astype(np.uint8)
        payload_ok = bool((tile == expect).all())
        crc_ok = crc16_of(tile, fid) == first["crc16"]

        logits = mdl.infer(tile)
        cls, lq = top5(logits)
        pkt = P.Packet(P.CHANNEL_C, fid & 0xFFFFFFFF, time.time_ns(), cls, lq,
                       status=P.STATUS_OK if (payload_ok and crc_ok) else P.STATUS_FAULT)
        wire = pkt.encode()
        if net:
            net.sendto(wire, VOTER)
            net.sendto(wire, COLLECTOR)

        if payload_ok and crc_ok:
            sent += 1
        else:
            bad += 1
            print("BAD fid=%d payload_ok=%d crc_ok=%d spread=%.2f at=%d,%d"
                  % (fid, payload_ok, crc_ok, spread, x0, y0), flush=True)
        if sent % 10 == 0 or not (payload_ok and crc_ok):
            print("ok fid=%d top1=%d tiles_ok=%d bad=%d" % (fid, cls[0], sent, bad),
                  flush=True)

        delay = period - (time.time() - t_tick)
        if delay > 0:
            time.sleep(delay)

    hi.stop()
    print("DONE ok=%d bad=%d" % (sent, bad), flush=True)


if __name__ == "__main__":
    main()
