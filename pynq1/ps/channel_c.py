#!/usr/bin/env python3
"""Channel C — capture or tile feed, check, infer, packet.

Per tick: obtain the tile and its frame id, check both, run the model, build a
result packet and send it. Any tick that fails a check is counted and still
reported (as a fault-status packet with the previous result), so a broken link is
visible at the voter rather than silent.

Two sources, one tail:

  HDMI (default)   three captures per tick at the tile slot, barcode for the id
                   and the crc, jitter-averaged block decode.
  --net HOST:PORT  one tile per tick from the presenter over TCP (net_source.py).
                   No HDMI receiver needed; id and crc arrive in the record and
                   a bad record is rejected before it reaches the decoder.

Run as root with XILINX_XRT=/usr on the board. Not the capture probe: this is the
production loop.

    XILINX_XRT=/usr python3 channel_c.py --ref /tmp/ref.npy --model stub
    XILINX_XRT=/usr python3 channel_c.py --net 192.168.1.102:9300 --model stub

HDMI timing: three captures (~50 ms at 60 Hz) for the jitter-averaged decode,
then inference. At the 10 Hz tick this leaves room; at 20 Hz it will not.
--net has no jitter to average and needs a single sample.
"""

import argparse
import faulthandler
import signal
import socket
import sys
import time
import zlib

sys.path.insert(0, "/home/xilinx")
sys.path.insert(0, "/home/xilinx/ps")
sys.setrecursionlimit(20000)

import numpy as np

import barcode
import decode_tile
import heartbeat
import model as models
import net_source

sys.path.insert(0, "/home/xilinx/ps/../../common")
try:
    import protocol as P
except ImportError:                                    # board copy
    sys.path.insert(0, "/home/xilinx/common")
    import protocol as P

CAPTURES = 3
VOTER = ("192.168.1.103", 6000)
COLLECTOR = ("192.168.1.51", 6001)
BIND = "192.168.1.102"          # default only; see --bind / local_ip()


def local_ip():
    """The bench address of this board, so the same file runs on either board."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.51", 6001))
        return s.getsockname()[0]
    finally:
        s.close()


def node_id(ip):
    return ip.rsplit(".", 1)[-1]


def crc16_of(tile, fid):
    return zlib.crc32(fid.to_bytes(4, "big") + np.ascontiguousarray(tile).tobytes()) & 0xFFFF


def top5(logits):
    order = np.argsort(logits)[::-1][:P.K]
    return [int(i) for i in order], [P.quantise_logit(float(logits[i])) for i in order]


class HdmiSource:
    name = "hdmi"

    def __init__(self):
        from pynq.lib.video import PIXEL_RGB
        from pynq.overlays.base import BaseOverlay

        base = BaseOverlay("base.bit")
        self.hi = base.video.hdmi_in
        self.hi.configure(PIXEL_RGB)
        self.hi.start()
        for _ in range(3):                # one pool buffer is never refreshed
            self.hi.readframe()

    def tick(self):
        """(fid, tile48, ok, note) or None when the tick straddled a change."""
        frames = [np.asarray(self.hi.readframe(), dtype=np.uint8)
                  for _ in range(CAPTURES)]
        # decode after all reads: decoding between reads drags past the tick
        bcs = [barcode.decode(f) for f in frames]
        fids = [(b["fid"] if b["ok"] else -1) for b in bcs]
        if len(set(fids)) != 1 or fids[0] < 0:
            return None
        fid = fids[0]
        tile, x0, y0, spread = decode_tile.decode(frames)
        ok = crc16_of(tile, fid) == bcs[0]["crc16"]
        return fid, tile, ok, "crc16 spread=%.2f at=%d,%d" % (spread, x0, y0)

    def close(self):
        self.hi.stop()


class NetSource:
    """Presenter tiles; the transport crc is checked here, before decoding."""

    name = "net"

    def __init__(self, host, port):
        self.srv = net_source.TileServer(host, port)
        self.srv.start()
        self.last_seq = self.srv.mark()
        self.stale = 0
        self.crc_bad = 0
        self.started = False

    def tick(self):
        seq, fid, raw, age, crc = self.srv.latest()
        if raw is None or seq == self.last_seq:
            self.stale += 1
            if self.started:                 # warm-up is not a fault
                print("starved feed stale=%d" % self.stale, flush=True)
            return None
        self.last_seq = seq
        self.started = True
        if age > net_source.STALE_S:
            self.stale += 1
            print("stale feed age=%.1fs" % age, flush=True)
            return None
        if net_source.crc_of(fid, raw) != crc:
            self.crc_bad += 1
            return fid, np.zeros((net_source.H, net_source.W, 3), np.uint8), False, "crc32"
        doubled = np.frombuffer(raw, dtype=np.uint8).reshape(
            net_source.H, net_source.W, 3)
        # the presenter sends the drawn (doubled) levels; the payload is x//2
        return fid, doubled >> 1, True, "tcp"

    def close(self):
        self.srv.stop()


def main():
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", help="N x 48 x 48 x 3 uint8 reference rows (HDMI)")
    ap.add_argument("--model", default="stub", choices=["stub", "hls"])
    ap.add_argument("--net", metavar="HOST:PORT",
                    help="take tiles from a TCP feed instead of HDMI")
    ap.add_argument("--tick-hz", type=float, default=10.0)
    ap.add_argument("--frames", type=int, default=0, help="0 = forever")
    ap.add_argument("--dry-run", action="store_true", help="decode and print, no sockets")
    ap.add_argument("--bind", help="bench address; default is this board's own IP")
    ap.add_argument("--node", help="heartbeat node id; default is the last IP octet")
    ap.add_argument("--no-heartbeat", action="store_true")
    args = ap.parse_args()

    if not args.net and not args.ref:
        ap.error("--ref is required for the HDMI path")

    bind = args.bind or local_ip()
    global BIND
    BIND = bind
    ref = np.load(args.ref) if args.ref else None
    net = None
    if not args.dry_run:
        net = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        net.bind((bind, 0))

    if args.net:
        host, _, port = args.net.rpartition(":")
        src = NetSource(host or bind, int(port))
    else:
        src = HdmiSource()

    mdl = models.StubModel() if args.model == "stub" else models.HlsModel(None)

    bad = sent = 0
    hb = None
    if not args.no_heartbeat:
        hb = heartbeat.Heartbeat(args.node or node_id(bind), "channel_c",
                                 lambda: {"ok": sent, "bad": bad})
        hb.start()
    last_fid = -1
    period = 1.0 / args.tick_hz
    while args.frames == 0 or sent + bad < args.frames:
        t_tick = time.time()
        got = src.tick()
        if got is None:
            if getattr(src, "started", True):     # pre-connect ticks are warm-up
                bad += 1
            delay = period - (time.time() - t_tick)
            if delay > 0:
                time.sleep(delay)
            continue

        fid, tile, ok, note = got
        if ref is not None and tile.size:
            expect = (ref[fid % len(ref)] >> 1).astype(np.uint8)
            ok = ok and bool(np.array_equal(tile, expect))
        if fid == last_fid:
            print("repeat fid=%d (%s)" % (fid, note), flush=True)
        last_fid = fid

        logits = mdl.infer(tile)
        cls, lq = top5(logits)
        pkt = P.Packet(P.CHANNEL_C, fid & 0xFFFFFFFF, time.time_ns(), cls, lq,
                       status=P.STATUS_OK if ok else P.STATUS_FAULT)
        wire = pkt.encode()
        if net:
            net.sendto(wire, VOTER)
            net.sendto(wire, COLLECTOR)

        if ok:
            sent += 1
        else:
            bad += 1
            print("BAD fid=%d %s" % (fid, note), flush=True)
        if sent % 10 == 0 or not ok:
            print("ok fid=%d top1=%d tiles_ok=%d bad=%d" % (fid, cls[0], sent, bad),
                  flush=True)

        delay = period - (time.time() - t_tick)
        if delay > 0:
            time.sleep(delay)

    src.close()
    print("DONE ok=%d bad=%d" % (sent, bad), flush=True)


if __name__ == "__main__":
    main()
