#!/usr/bin/env python3
"""Tile feed to a board (channel C) over TCP — the HDMI-free path.

Sends exactly the tile that was drawn, doubled levels included, with the frame id
and a crc32 over both, so the receiver can reject a torn record instead of
inferring on it. Reconnects on its own; a dead board never stalls the presenter.

Wire format, little-endian, one record per frame:

    u32 len = 4 + 4 + 4 + 6912
    b"CT48"
    u32 frame_id
    u32 crc32 over (frame_id big-endian || tile bytes)
    tile bytes, 48*48*3

Matches pynq1/ps/net_source.py.
"""

import socket
import struct
import threading
import time
import zlib

import numpy as np

MAGIC = b"CT48"
HEADER = struct.Struct("<I4sII")
TILE_BYTES = 48 * 48 * 3


def record(fid, tile):
    raw = np.ascontiguousarray(tile, dtype=np.uint8).tobytes()
    head = HEADER.pack(HEADER.size + TILE_BYTES, MAGIC, fid,
                       zlib.crc32(struct.pack(">I", fid) + raw) & 0xFFFFFFFF)
    return head + raw


class TileSender(threading.Thread):
    """Non-blocking queue of one record per frame; newest wins on overflow."""

    def __init__(self, host, port):
        super().__init__(daemon=True)
        self.addr = (host, port)
        self._lock = threading.Lock()
        self._pending = None
        self._pending_since = 0.0
        self._conn = None
        self.sent = self.errors = 0
        self.stopping = False

    def offer(self, fid, tile):
        rec = record(fid, tile)                 # crc on the caller's thread
        with self._lock:
            if self._pending is None:
                self._pending_since = time.monotonic()
            self._pending = rec

    def _connect(self):
        s = socket.create_connection(self.addr, timeout=3.0)
        s.settimeout(3.0)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        for opt, val in (("TCP_KEEPIDLE", 2), ("TCP_KEEPINTVL", 2),
                         ("TCP_KEEPCNT", 3)):
            if hasattr(socket, opt):
                try:
                    s.setsockopt(socket.IPPROTO_TCP, getattr(socket, opt), val)
                except OSError:
                    pass
        print("tile feed -> %s:%d" % self.addr, flush=True)
        return s

    def run(self):
        while not self.stopping:
            with self._lock:
                rec, self._pending = self._pending, None
                stuck = rec is None and self._conn is not None and                     self._pending_since and                     time.monotonic() - self._pending_since > 2.0
            if rec is None:
                if stuck:
                    # a peer that stopped reading will never error on its own
                    print("tile feed stalled, reconnecting", flush=True)
                    self.errors += 1
                    self._close()
                time.sleep(0.002)
                continue
            try:
                if self._conn is None:
                    self._conn = self._connect()
                self._conn.sendall(rec)
                self.sent += 1
            except OSError as exc:
                self.errors += 1
                print("tile feed error: %s" % exc, flush=True)
                if self._conn is not None:
                    try:
                        self._conn.close()
                    except OSError:
                        pass
                self._conn = None
                time.sleep(0.5)

    def _close(self):
        if self._conn is not None:
            try:
                self._conn.close()
            except OSError:
                pass
        self._conn = None

    def stop(self):
        self.stopping = True
        if self._conn is not None:
            try:
                self._conn.close()
            except OSError:
                pass
