#!/usr/bin/env python3
"""Channel A registration stub for `.200`.

No model, no presenter — it exists so the channel A node is in the orchestrator
table with a real process behind it, and so the tick can be pointed at it later
without inventing plumbing. Reports the host's load average as its only stat.

    python3 linux/node_stub.py --node 200 --job channel_a
"""

import argparse
import os
import socket
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "common"))
import heartbeat


def stats():
    load1, load5, _ = os.getloadavg()
    return {"load1": round(load1, 2), "load5": round(load5, 2)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", default="200")
    ap.add_argument("--job", default="channel_a")
    ap.add_argument("--target", default=None, help="HOST:PORT for the orchestrator")
    args = ap.parse_args()

    hb = heartbeat.Heartbeat(args.node, args.job, stats,
                             target=args.target and tuple(
                                 (args.target.rsplit(":", 1)[0],
                                  int(args.target.rsplit(":", 1)[1]))))
    print(f"node stub {args.node}/{args.job}", flush=True)
    hb.start()
    while True:
        time.sleep(1)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
