#!/usr/bin/env python3
"""Orchestrator seed: node registry, staleness, status table, JSONL log.

Listens for heartbeats (UDP 6100) and channel results, then prints one status
line every 2 s. A node that stops beating is marked stale after `stale_s` — that
is the point: a hung presenter or a wedged board shows up here instead of as a
silent half-dead run.

This is the skeleton the real tick/fault scheduler grows out of: the message
schema already carries job and counters, so replacing a counter with a verdict
does not touch the plumbing.

    python3 pi/orchestrator.py
"""

from __future__ import annotations

import argparse
import json
import socket
import time
from pathlib import Path

STALE_S = 5.0
PRINT_S = 2.0


class Node:
    __slots__ = ("node", "job", "host", "last", "seq", "stats", "beats")

    def __init__(self, node, job, host):
        self.node = node
        self.job = job
        self.host = host
        self.last = time.time()
        self.seq = 0
        self.stats = {}
        self.beats = 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", default="192.168.1.51")
    ap.add_argument("--port", type=int, default=6100)
    ap.add_argument("--stale-s", type=float, default=STALE_S)
    ap.add_argument("--out", default="runs/orchestrator")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"status-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.bind, args.port))
    sock.settimeout(0.5)
    print(f"orchestrator on {args.bind}:{args.port} -> {path}", flush=True)

    nodes: dict[str, Node] = {}
    last_print = 0.0
    with path.open("a", buffering=1) as fh:
        while True:
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                data = None
            except KeyboardInterrupt:
                break

            if data:
                try:
                    rec = json.loads(data)
                    node = str(rec["node"])
                except (json.JSONDecodeError, KeyError, UnicodeDecodeError):
                    node = None
                if node:
                    n = nodes.get(node)
                    if n is None:
                        n = nodes[node] = Node(node, rec.get("job", "?"), addr[0])
                        print(f"[join] {node} {n.job} from {addr[0]}", flush=True)
                    elif addr[0] != n.host:
                        n.host = addr[0]
                    n.last = time.time()
                    n.seq = rec.get("seq", n.seq)
                    n.beats += 1
                    n.stats = {k: v for k, v in rec.items()
                               if k not in ("node", "job", "seq", "t", "host")}
                    fh.write(json.dumps(rec) + "\n")

            now = time.time()
            if now - last_print >= PRINT_S:
                last_print = now
                if not nodes:
                    print("status: no nodes yet", flush=True)
                for n in sorted(nodes.values(), key=lambda x: x.node):
                    age = now - n.last
                    flag = "STALE" if age > args.stale_s else "ok"
                    detail = " ".join(f"{k}={v}" for k, v in sorted(n.stats.items()))
                    line = (f"{n.node:>4} {n.job:<10} {flag:<5} age={age:5.1f}s "
                            f"beats={n.beats} {detail}")
                    print(line, flush=True)
                    fh.write(json.dumps({"t": round(now, 3), "status": line.strip(),
                                         "node": n.node, "stale": flag == "STALE"}) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
