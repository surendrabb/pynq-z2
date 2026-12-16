#!/usr/bin/env python3
"""Collector: listen for channel results and monitor decisions, keep them.

UDP 6001, append-only JSONL plus an in-memory tail for quick looks. This is the
"nothing goes to a closed port" endpoint the pipeline needed; the voter will feed
the same socket later.

    python3 pi/collector.py --out runs/collector

Terminates on Ctrl-C after flushing, and never blocks a sender: one datagram in,
one line out, no acks.
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from pathlib import Path

PORT = 6001
MAX_DGRAM = 4096


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="192.168.1.51")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--out", default="runs/collector")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"collect-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4 << 20)
    sock.bind((args.bind, args.port))
    print(f"collector on {args.bind}:{args.port} -> {path}", flush=True)

    n = 0
    last = 0.0
    with path.open("a", buffering=1) as fh:
        while True:
            try:
                data, addr = sock.recvfrom(MAX_DGRAM)
            except KeyboardInterrupt:
                break
            src = f"{addr[0]}:{addr[1]}"
            try:
                rec = json.loads(data)
                rec["src"] = src
                rec["t_rx"] = round(time.time(), 3)
                kind = rec.get("type", "packet")
            except (json.JSONDecodeError, UnicodeDecodeError):
                kind = "raw"
                rec = {"type": "raw", "src": src, "hex": data[:64].hex(),
                       "t_rx": round(time.time(), 3)}
            fh.write(json.dumps(rec) + "\n")
            n += 1
            now = time.monotonic()
            if now - last >= 1.0:
                last = now
                print(f"[{kind}] {src} {json.dumps(rec)[:140]}", flush=True)

    print(f"collected {n}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
