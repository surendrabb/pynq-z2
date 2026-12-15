#!/usr/bin/env python3
"""Collector: raw result packets and verdicts to Parquet, one file per run.

Listens on UDP 6001. Two record shapes share the file, tagged by `kind`:
`result` (from a channel) and `verdict` (from pynq2). Packets that fail their crc
are counted and logged as `bad_crc` rather than dropped silently — a link that
starts corrupting must show up in the data.

Records are buffered and written in batches; the file is sealed on stop so a
killed run loses at most the last batch.
"""

import argparse
import json
import os
import socket
import struct
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "common"))

import protocol as P

VERDICT_LAYOUT = "<HIBBBBQII"
VERDICT_SIZE = struct.calcsize(VERDICT_LAYOUT)
assert VERDICT_SIZE == 26, VERDICT_SIZE        # magic,frame,state,mask,suspect,present,t,cycles,crc
STATES = {0: "OK", 1: "DEGRADED", 2: "SAFE_STOP"}

RESULT_SCHEMA = {
    "kind": "string", "run_id": "uint32", "recv_ns": "uint64",
    "channel_id": "uint8", "frame_id": "uint32", "t_send_ns": "uint64",
    "status": "uint8", "class_ids": "list<uint8>", "logits_q": "list<int16>",
    "bad_crc": "bool", "src": "string",
}
VERDICT_SCHEMA = {
    "kind": "string", "run_id": "uint32", "recv_ns": "uint64",
    "frame_id": "uint32", "state": "string", "agree_mask": "uint8",
    "suspect_channel": "uint8", "present_mask": "uint8",
    "t_decide_ns": "uint64", "pl_cycles": "uint32", "bad_crc": "bool",
}


def parse_verdict(buf):
    if len(buf) != VERDICT_SIZE:
        return None
    (magic, frame, state, mask, suspect, present, tdec, cycles,
     crc) = struct.unpack(VERDICT_LAYOUT, buf)
    if magic != 0xD1A6:
        return None
    # crc over the first 22 bytes
    import zlib
    if zlib.crc32(buf[:22]) & 0xFFFFFFFF != crc:
        return None
    return {"frame_id": frame, "state": STATES.get(state, "?"),
            "agree_mask": mask, "suspect_channel": suspect,
            "present_mask": present, "t_decide_ns": tdec, "pl_cycles": cycles}


class Collector:
    def __init__(self, out_dir, run_id, bind, port, batch=64):
        self.run_id = run_id
        self.bind = bind
        self.port = port
        self.batch = batch
        self.rows = []
        self.bad_crc = 0
        self.counts = {"result": 0, "verdict": 0}
        os.makedirs(out_dir, exist_ok=True)
        self.path = os.path.join(out_dir, "run-%04d-%d.parquet" % (run_id, int(time.time())))
        self._writer = None
        self._started = time.time()

    def _sink(self):
        if self._writer is None:
            import pyarrow as pa
            import pyarrow.parquet as pq
            schema = pa.schema([
                pa.field("kind", pa.string()), pa.field("run_id", pa.uint32()),
                pa.field("recv_ns", pa.uint64()), pa.field("channel_id", pa.uint8()),
                pa.field("frame_id", pa.uint32()), pa.field("t_send_ns", pa.uint64()),
                pa.field("status", pa.uint8()), pa.field("class_ids", pa.list_(pa.uint8())),
                pa.field("logits_q", pa.list_(pa.int16())), pa.field("bad_crc", pa.bool_()),
                pa.field("src", pa.string()), pa.field("state", pa.string()),
                pa.field("agree_mask", pa.uint8()), pa.field("suspect_channel", pa.uint8()),
                pa.field("present_mask", pa.uint8()), pa.field("t_decide_ns", pa.uint64()),
                pa.field("pl_cycles", pa.uint32()),
            ])
            self._writer = pq.ParquetWriter(self.path, schema)
            self._schema = schema
        return self._writer

    def flush(self):
        if not self.rows:
            return
        self._sink()                      # creates the writer and schema
        import pyarrow as pa
        cols = {name: [r.get(name) for r in self.rows] for name in self._schema.names}
        self._writer.write_table(pa.table(cols, schema=self._schema))
        self.rows.clear()

    def add(self, row):
        self.rows.append(row)
        if len(self.rows) >= self.batch:
            self.flush()

    def handle(self, buf, src):
        now = time.time_ns()
        if len(buf) == P.SIZE:
            try:
                p = P.Packet.decode(buf)
                self.counts["result"] += 1
                self.add({"kind": "result", "run_id": self.run_id, "recv_ns": now,
                          "channel_id": p.channel_id, "frame_id": p.frame_id,
                          "t_send_ns": p.t_send_ns, "status": p.status,
                          "class_ids": p.class_ids, "logits_q": p.logits_q,
                          "bad_crc": False, "src": src})
                return
            except ValueError:
                self.counts["result"] += 1
                self.bad_crc += 1
                self.add({"kind": "result", "run_id": self.run_id, "recv_ns": now,
                          "channel_id": 0, "frame_id": 0, "t_send_ns": 0,
                          "status": 0, "class_ids": [], "logits_q": [],
                          "bad_crc": True, "src": src})
                return
        v = parse_verdict(buf)
        if v:
            self.counts["verdict"] += 1
            v.update({"kind": "verdict", "run_id": self.run_id, "recv_ns": now,
                      "bad_crc": False})
            self.add(v)

    def close(self):
        self.flush()
        if self._writer:
            self._writer.close()

    def summary(self):
        return {"results": self.counts["result"], "verdicts": self.counts["verdict"],
                "bad_crc": self.bad_crc, "rows_out": self.path,
                "seconds": round(time.time() - self._started, 2)}


def main():
    c = None
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs")
    ap.add_argument("--run-id", type=int, required=True)
    ap.add_argument("--bind", default="192.168.1.51")
    ap.add_argument("--port", type=int, default=6001)
    ap.add_argument("--seconds", type=float, default=0, help="0 = until signal")
    args = ap.parse_args()

    c = Collector(args.out, args.run_id, args.bind, args.port)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind((args.bind, args.port))
    s.settimeout(0.5)
    end = time.time() + args.seconds if args.seconds else None
    try:
        while end is None or time.time() < end:
            try:
                buf, (src, _) = s.recvfrom(2048)
            except socket.timeout:
                continue
            c.handle(buf, src)
    except KeyboardInterrupt:
        pass
    finally:
        s.close()
        c.close()
    print(json.dumps(c.summary()))


if __name__ == "__main__":
    main()
