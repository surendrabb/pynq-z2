#!/usr/bin/env python3
"""Tile-feed framing test: sender record <-> board receiver, on loopback.

Covers the record layout, the crc convention, torn/garbage rejection and the
"newest wins / starved" behaviour the channel depends on. No board, no pynq.

    python3 tests/test_net_tile.py
"""

import os
import socket
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "linux"))
sys.path.insert(0, os.path.join(ROOT, "pynq1", "ps"))

import net_source                                   # noqa: E402
import tile_sender                                  # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def tile(seed=7):
    return np.random.default_rng(seed).integers(0, 256, (48, 48, 3), np.uint8)


def main():
    t = tile()

    # -- record layout ------------------------------------------------------
    rec = tile_sender.record(41, t)
    check(len(rec) == net_source.MAX_LEN, "record length is header + tile")
    ln, magic, fid, crc = net_source.HEADER.unpack(rec[:net_source.HEADER.size])
    check(ln == net_source.MAX_LEN, "length field matches")
    check(magic == b"CT48", "magic is CT48")
    check(fid == 41, "frame id carried")
    check(crc == net_source.crc_of(41, t.tobytes()), "crc is over fid and bytes")
    check(crc == tile_sender.zlib.crc32((41).to_bytes(4, "big") + t.tobytes())
          & 0xFFFFFFFF, "sender and receiver crc agree")
    check(rec[net_source.HEADER.size:] == t.tobytes(), "payload byte-exact")

    # -- live loopback ------------------------------------------------------
    port = free_port()
    srv = net_source.TileServer("127.0.0.1", port)
    srv.start()
    deadline = time.time() + 3
    while srv.connects == 0 and time.time() < deadline:
        try:
            s = socket.create_connection(("127.0.0.1", port), timeout=1)
        except OSError:
            time.sleep(0.02)
    check(srv.connects == 1, "receiver accepted")

    seq0, _, none_bytes, _, _ = srv.latest()
    check(none_bytes is None and seq0 == 0, "nothing held before a frame")

    s.sendall(tile_sender.record(1, t))
    time.sleep(0.2)
    seq, fid, raw, age, crc = srv.latest()
    check(seq == 1 and fid == 1, "frame stored with its id")
    check(raw == t.tobytes(), "stored bytes byte-exact")
    check(net_source.crc_of(fid, raw) == crc, "stored crc verifies")
    check(age < 1.0, "age is live")

    # newer frame replaces, seq bumps
    t2 = tile(9)
    s.sendall(tile_sender.record(2, t2))
    time.sleep(0.2)
    seq, fid, raw, _, _ = srv.latest()
    check(seq == 2 and fid == 2 and raw == t2.tobytes(), "newest frame wins")

    # bad crc is still stored, so the channel sees a fault instead of starving
    bad = tile_sender.record(3, t2)
    bad = bad[:-8] + bytes([bad[-8] ^ 0xFF]) + bad[-7:]
    s.sendall(bad)
    time.sleep(0.2)
    seq, fid, raw, _, crc = srv.latest()
    check(fid == 3 and net_source.crc_of(fid, raw) != crc, "bad crc stored and detected")

    # bad magic drops the connection
    s.sendall(net_source.HEADER.pack(net_source.MAX_LEN, b"XXXX", 4, 0) + t.tobytes())
    time.sleep(0.2)
    check(srv.bad >= 1, "bad header counted")
    s.close()

    # reconnect is accepted again
    time.sleep(0.3)
    s2 = socket.create_connection(("127.0.0.1", port), timeout=1)
    s2.sendall(tile_sender.record(5, t))
    time.sleep(0.2)
    seq, fid, raw, _, _ = srv.latest()
    check(fid == 5, "reconnect accepted and resumed")

    # -- sender thread ------------------------------------------------------
    snd = tile_sender.TileSender("127.0.0.1", port)
    snd.start()
    for i in range(10):
        snd.offer(100 + i, t)
        time.sleep(0.02)
    time.sleep(0.5)
    check(snd.sent >= 1, "sender delivers (sent=%d)" % snd.sent)
    snd.stop()

    s2.close()
    srv.stop()
    time.sleep(0.2)

    print()
    if fails:
        print("%d failure(s)" % len(fails))
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
