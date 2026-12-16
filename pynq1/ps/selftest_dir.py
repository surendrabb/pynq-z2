#!/usr/bin/env python3
"""Bidirectional link self-test for one board.

Both boards are deployed identically, so both must be able to act as producer and
as consumer. This proves it per board, per direction, without involving a camera
or the presenter:

  inbound   PC -> board : CT48 tile records into net_source (the channel C input)
  outbound  board -> PC : 40-byte result packets (the channel C output)

Prints one `RESULT` line either way; exit code 0 only if both directions moved
data. The PC side is passthrough/verify_boards.sh, which is the sender/receiver
for each check, so nothing here needs to know bench addresses beyond its own bind.

    python3 selftest_dir.py --bind 192.168.1.102 --pc 192.168.1.201:9600
"""

import argparse
import socket
import sys
import threading
import time
import zlib

sys.path.insert(0, "/home/xilinx")
sys.path.insert(0, "/home/xilinx/bench")
sys.setrecursionlimit(20000)

import numpy as np

import net_source
import protocol as P


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", required=True)
    ap.add_argument("--pc", required=True, help="HOST:PORT of the PC listener")
    ap.add_argument("--seconds", type=float, default=8.0)
    ap.add_argument("--tile-port", type=int, default=9300)
    args = ap.parse_args()

    host, _, port = args.pc.rpartition(":")
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    out.bind((args.bind, 0))
    target = (host, int(port))

    srv = net_source.TileServer(args.bind, args.tile_port)
    srv.start()
    print("RESULT inbound_listener=up bind=%s port=%d" % (args.bind, args.tile_port),
          flush=True)

    sent = 0
    deadline = time.monotonic() + args.seconds
    while time.monotonic() < deadline:
        # outbound: a real packet, correct crc, the board's own address as id
        pkt = P.Packet(P.CHANNEL_C, sent & 0xFFFFFFFF, time.time_ns(),
                       [1, 2, 3, 4, 5], [10, 20, 30, 40, 50])
        wire = pkt.encode()
        if zlib.crc32(wire[:-4]) & 0xFFFFFFFF != int.from_bytes(wire[-4:], "little"):
            print("RESULT pkt_crc=bad", flush=True)
            return 1
        out.sendto(wire, target)
        sent += 1
        time.sleep(0.1)

    seq, fid, raw, age, crc = srv.latest()
    got_in = seq > 0 and raw is not None
    crc_ok = got_in and net_source.crc_of(fid, raw) == crc
    print("RESULT inbound=%s records=%d last_fid=%s crc=%s"
          % ("ok" if got_in else "none", seq, fid, "ok" if crc_ok else "bad"),
          flush=True)
    print("RESULT outbound=%s packets=%d" % ("ok" if sent else "none", sent),
          flush=True)
    srv.stop()
    return 0 if (got_in and crc_ok and sent) else 1


if __name__ == "__main__":
    raise SystemExit(main())
