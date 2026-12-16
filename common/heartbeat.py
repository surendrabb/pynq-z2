"""Node heartbeat: one JSON line to the orchestrator, derived from real work.

Every node runs one of these. The payload is deliberately boring — a sequence
number, the node id, its job, and whatever counters the work already keeps — but
it is *emitted by the work*, so a hung node stops sending instead of lying. The
orchestrator marks a node stale after `stale_s`, which is what makes a stall
visible instead of silent.

    hb = Heartbeat("101", "presenter", lambda: {"sent": sender.sent})
    hb.start()
    ...
    hb.stop()

UDP, JSON, one port (config.yaml nodes.heartbeat_udp). Kept dependency-free so
the same file deploys to the Pi, the PCs and the boards.
"""

import json
import os
import socket
import threading
import time

DEFAULT_TARGET = ("192.168.1.51", 6100)


class Heartbeat(threading.Thread):
    def __init__(self, node, job, stats=None, target=None, period=2.0):
        super().__init__(daemon=True)
        host, port = target or _target_from_env()
        self.addr = (host, int(port))
        self.node = str(node)
        self.job = job
        self.stats = stats
        self.period = period
        self.seq = 0
        self.stopping = False
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.bind = None

    def _payload(self):
        body = {"node": self.node, "job": self.job, "seq": self.seq,
                "t": round(time.time(), 3), "host": self.bind}
        if self.stats is not None:
            try:
                body.update(self.stats() or {})
            except Exception as exc:              # a broken stat must not stop the beat
                body["stat_error"] = str(exc)[:80]
        return json.dumps(body).encode()

    def run(self):
        while not self.stopping:
            self.seq += 1
            try:
                self.sock.sendto(self._payload(), self.addr)
            except OSError as exc:
                print("heartbeat: %s" % exc, flush=True)
            time.sleep(self.period)

    def stop(self):
        self.stopping = True


def _target_from_env():
    """HOST:PORT override, so a node can be pointed without editing code."""
    val = os.environ.get("HB_TARGET")
    if val and ":" in val:
        host, _, port = val.rpartition(":")
        return host, int(port)
    return DEFAULT_TARGET
