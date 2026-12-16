#!/usr/bin/env python3
"""Voter stub: receive channel results, emit a vote, keep the tally.

Not the real voter — no model comparison, no tau thresholds — but it is a real
consumer of the 40-byte packets: it decodes them, checks the crc, counts per
channel, and emits a vote on 6001 (the collector socket) plus a heartbeat. That
gives the voter a running process, and turns "UDP to a closed port" into a
measured path.

    XILINX_XRT=/usr python3 voter_stub.py

Vote rule: `ok` while at least two channels reported inside the deadline,
`low` while fewer did.
"""

import argparse
import socket
import sys
import time

sys.path.insert(0, "/home/xilinx")
sys.path.insert(0, "/home/xilinx/common")
sys.setrecursionlimit(20000)

import heartbeat
import protocol as P

DEADLINE_S = 0.5


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.1.51", 6001))
        return s.getsockname()[0]
    finally:
        s.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", help="bench address; default is this board's own IP")
    ap.add_argument("--node", help="heartbeat node id; default is the last IP octet")
    ap.add_argument("--port", type=int, default=6000)
    ap.add_argument("--collector", default="192.168.1.51:6001")
    ap.add_argument("--tick-hz", type=float, default=10.0)
    args = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
    bind = args.bind or local_ip()
    sock.bind((bind, args.port))
    sock.settimeout(0.02)

    host, _, port = args.collector.rpartition(":")
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    target = (host, int(port))

    seen = {}          # channel -> (frame_id, last_seen)
    counter = {"packets": 0, "crc_bad": 0, "votes": 0}

    hb = heartbeat.Heartbeat(args.node or bind.rsplit(".", 1)[-1], "voter",
                             lambda: dict(counter, channels=len(seen)))
    hb.start()
    print(f"voter stub on {bind}:{args.port}", flush=True)

    period = 1.0 / args.tick_hz
    while True:
        t0 = time.time()
        while True:
            try:
                data, addr = sock.recvfrom(256)
            except socket.timeout:
                break
            counter["packets"] += 1
            try:
                pkt = P.Packet.decode(data)
            except ValueError:
                counter["crc_bad"] += 1
                continue
            seen[pkt.channel_id] = (pkt.frame_id, time.time())

        now = time.time()
        live = {c: f for c, (f, t) in seen.items() if now - t <= DEADLINE_S}
        vote = "ok" if len(live) >= 2 else "low"
        rec = {"type": "vote", "vote": vote, "channels": sorted(live),
               "frames": {str(c): f for c, f in live.items()},
               "t": round(now, 3)}
        out.sendto(__import__("json").dumps(rec).encode(), target)
        counter["votes"] += 1

        if counter["votes"] % 20 == 1:
            print(f"vote={vote} live={sorted(live)} packets={counter['packets']} "
                  f"bad={counter['crc_bad']}", flush=True)

        delay = period - (time.time() - t0)
        if delay > 0:
            time.sleep(delay)


if __name__ == "__main__":
    raise SystemExit(main())
