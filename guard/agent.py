#!/usr/bin/env python3
"""Agent side of the guard: look through the witness, ask, then act.

The agent sees only the witness's signature grids — never the raw screen — which
is what makes a tampered observation detectable. Before clicking it asks the
guardian for approval and, on NO-GO, either waits or re-reads.

    python guard/agent.py --witness 192.168.1.111:9400 --guardian 192.168.1.112:9400
    python guard/agent.py --once 400 300          # single decision, for tests
"""

import argparse
import json
import socket
import struct
import sys
import time
import uuid

sys.path.insert(0, "/home/xilinx/bench")

WHDR = struct.Struct("<I H H H")
QHDR = struct.Struct("<H H H I")

GO, NOGO = "GO", "NO-GO"


class Witness:
    """Collects signed frames; keeps the newest one and a request for its id."""

    def __init__(self, bind="0.0.0.0", port=9500):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
        self.sock.bind((bind, port))
        self.latest = None
        self.fid = -1
        self.rows, self.cols = 0, 0

    def poll(self, seconds=0.2):
        end = time.time() + seconds
        self.sock.settimeout(0.02)
        while time.time() < end:
            try:
                data, _ = self.sock.recvfrom(65535)
            except socket.timeout:
                continue
            if data[:1] != b"W":
                continue
            ln, fid, rows, cols = WHDR.unpack_from(data, 1)
            body = data[1 + WHDR.size:1 + WHDR.size + ln]
            if len(body) >= rows * cols * 2:
                self.latest = body
                self.fid = fid
                self.rows, self.cols = rows, cols
                return True
        return False

    def ask_for(self, seconds=1.0):
        """Force a fresh frame: wait for an id that differs from the last one."""
        want = (self.fid + 1) & 0xFFFF
        end = time.time() + seconds
        while time.time() < end:
            if self.poll(0.05) and self.fid != want:
                return True
        return False


def request(guardian, fid, x, y, crop=b"", timeout=1.0):
    host, _, port = guardian.rpartition(":")
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    payload = b"Q" + QHDR.pack(fid, 0, 0, len(crop)) + crop
    sock.sendto(payload, (host, int(port)))
    try:
        data, _ = sock.recvfrom(65535)
        return json.loads(data)
    except socket.timeout:
        return {"verdict": NOGO, "reason": "guardian timeout"}
    finally:
        sock.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--witness", default="192.168.1.111:9400")
    ap.add_argument("--guardian", default="192.168.1.112:9400")
    ap.add_argument("--crop", action="store_true",
                    help="attach the claimed full grid (tests tamper detection)")
    ap.add_argument("--once", nargs=2, type=int, metavar=("X", "Y"))
    ap.add_argument("--tries", type=int, default=5)
    ap.add_argument("--click", action="store_true",
                    help="apply the click with xdotool when approved")
    ap.add_argument("--port", type=int, default=9500, help="witness listen port")
    ap.add_argument("--think", type=float, default=0.0,
                    help="seconds to 'reason' between looking and asking")
    args = ap.parse_args()

    import subprocess
    wit = Witness(bind="0.0.0.0", port=args.port)
    if not wit.ask_for(2.0):
        print("no witness frames")
        return 1

    if args.once:
        targets = [tuple(args.once)]
    else:
        targets = [(400, 300)] * args.tries

    for x, y in targets:
        crop = struct.pack("<I I", x, y)          # the point is always carried
        if args.crop and wit.latest is not None:  # plus the crop the agent saw
            crop += struct.pack("<H H", wit.rows, wit.cols) + wit.latest
        print(f"LOOK fid={wit.fid}", flush=True)
        if args.think:
            time.sleep(args.think)
        verdict = request(args.guardian, wit.fid, x, y, crop)
        print(f"{time.strftime('%H:%M:%S')} fid={wit.fid} at={x},{y} "
              f"-> {verdict['verdict']} ({verdict.get('reason')}) "
              f"changed={verdict.get('changed')}", flush=True)
        if verdict["verdict"] != GO:
            return 1
        if args.click:
            subprocess.run(["xdotool", "mousemove", str(x), str(y), "click", "1"],
                           check=False)
            print(f"   clicked {x},{y}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
