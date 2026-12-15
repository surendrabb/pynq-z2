#!/usr/bin/env python3
"""Collector tests: rows land, corrupt packets are counted, verdicts parse."""

import os
import struct
import sys
import tempfile
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "common"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pi"))

import collector as C
import protocol as P


def verdict(frame, state, mask, suspect, present, cycles=1234):
    head = struct.pack("<HIBBBBQI", 0xD1A6, frame, state, mask, suspect, present,
                       1111, cycles)
    return head + struct.pack("<I", zlib.crc32(head) & 0xFFFFFFFF)


def main():
    tmp = tempfile.mkdtemp()
    c = C.Collector(tmp, run_id=7, bind="127.0.0.1", port=0, batch=2)

    for fid in (1, 2, 3):
        c.handle(P.Packet(P.CHANNEL_A, fid, 5, [1, 2, 3, 4, 5], [0] * 5).encode(),
                 "192.168.1.200")
    bad = bytearray(P.Packet(P.CHANNEL_B, 4, 5, [1, 2, 3, 4, 5], [0] * 5).encode())
    bad[20] ^= 1
    c.handle(bytes(bad), "192.168.1.201")
    c.handle(verdict(4, 1, 0b0101, 3, 0b1111), "192.168.1.103")
    c.handle(b"\x00" * 5, "192.168.1.103")          # unknown size, ignored
    c.close()

    import pyarrow.parquet as pq
    t = pq.read_table(c.path).to_pylist()
    assert len(t) == 5, "expected 5 rows, got %d" % len(t)

    results = [r for r in t if r["kind"] == "result"]
    verdicts = [r for r in t if r["kind"] == "verdict"]
    assert len(results) == 4 and len(verdicts) == 1
    assert [r["frame_id"] for r in results if not r["bad_crc"]] == [1, 2, 3]
    assert sum(1 for r in results if r["bad_crc"]) == 1
    v = verdicts[0]
    assert v["state"] == "DEGRADED" and v["suspect_channel"] == 3
    assert v["pl_cycles"] == 1234 and v["agree_mask"] == 0b0101
    assert all(r["run_id"] == 7 for r in t)

    s = c.summary()
    assert s["results"] == 4 and s["verdicts"] == 1 and s["bad_crc"] == 1
    assert os.path.getsize(c.path) > 0
    print("OK: 5 rows, corrupt counted, verdict decoded, run_id stamped")


if __name__ == "__main__":
    main()
