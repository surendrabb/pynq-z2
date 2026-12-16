#!/usr/bin/env python3
"""Channel C tile feed over Ethernet, so the channel needs no HDMI receiver.

The presenter already builds the exact 48x48 tile that would go into the HDMI
tile slot. Here it is handed to the board over TCP instead, and the board keeps
only the newest complete one. Framing, little-endian:

    u32 len = 4 + 4 + 4 + TILE_BYTES
    b"CT48"
    u32 frame_id
    u32 crc32 over (frame_id big-endian || tile bytes)
    tile bytes, 48*48*3, doubled levels exactly as drawn (--step2)

The crc makes a partial or corrupted write a counted fault instead of a silently
wrong inference. Three-frames-per-tick averaging is *not* needed here: there is
no link jitter, so one sample per tick is the whole protocol.

Used by channel_c.py --net. Never starts a thread twice.
"""

import socket
import struct
import threading
import time
import zlib

MAGIC = b"CT48"
W = H = 48
TILE_BYTES = W * H * 3
HEADER = struct.Struct("<I4sII")
MAX_LEN = HEADER.size + TILE_BYTES
STALE_S = 2.0                       # a feed older than this is reported stale
CONN_IDLE_S = 10.0


def crc_of(fid, tile_bytes):
    return zlib.crc32(struct.pack(">I", fid) + tile_bytes) & 0xFFFFFFFF


class TileServer(threading.Thread):
    """One-at-a-time listener that keeps the newest tile in memory."""

    def __init__(self, bind, port):
        super().__init__(daemon=True)
        self.bind = bind
        self.port = port
        self._lock = threading.Lock()
        self._seq = 0
        self._fid = -1
        self._crc = 0
        self._bytes = None
        self._t_rx = 0.0
        self.connects = self.bad = self.got = 0
        self.stopping = False
        self._conn = None

    # -- reader side -------------------------------------------------------
    def latest(self):
        """(seq, fid, tile_bytes, age_s, crc32 as sent). seq changes per tile."""
        with self._lock:
            if self._bytes is None:
                return 0, -1, None, float("inf"), 0
            return (self._seq, self._fid, self._bytes,
                    time.time() - self._t_rx, self._crc)

    def mark(self):
        """Current seq, to compare against latest() on the next tick."""
        with self._lock:
            return self._seq

    # -- network side ------------------------------------------------------
    def _read(self, conn, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                return None
            buf += chunk
        return bytes(buf)

    def _serve_conn(self, conn):
        conn.settimeout(CONN_IDLE_S)
        conn.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        while not self.stopping:
            head = self._read(conn, HEADER.size)
            if head is None:
                return
            ln, magic, fid, crc = HEADER.unpack(head)
            if magic != MAGIC or ln != MAX_LEN:
                self.bad += 1
                print("bad header magic=%r len=%d" % (magic, ln), flush=True)
                return
            tile = self._read(conn, TILE_BYTES)
            self.got += 1
            if self.got % 250 == 0:
                print("feed records %d" % self.got, flush=True)
            if tile is None:
                self.bad += 1
                return
            if crc_of(fid, tile) != crc:
                self.bad += 1
                print("bad crc fid=%d" % fid, flush=True)
                # keep it: the channel reports a fault rather than starving
            with self._lock:
                self._bytes = tile
                self._fid = fid
                self._crc = crc
                self._t_rx = time.time()
                self._seq += 1

    def _read_one(self, conn, mine):
        """Reader for one connection; exits once a newer connection replaces it."""
        try:
            self._serve_conn(conn)
        except (OSError, socket.timeout) as exc:
            print("feed error: %r" % exc, flush=True)
        except Exception:
            import traceback
            traceback.print_exc()
        finally:
            if self._conn is mine:
                self._conn = None
            try:
                conn.close()
            except OSError:
                pass
            print("feed gone", flush=True)

    def run(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.bind, self.port))
        srv.listen(2)
        srv.settimeout(1.0)
        print("tile feed on %s:%d" % (self.bind, self.port), flush=True)
        while not self.stopping:
            try:
                conn, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            # a presenter restart must not queue behind the dead socket
            old, self._conn = self._conn, conn
            if old is not None:
                print("feed replaced", flush=True)
                try:
                    old.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            self.connects += 1
            print("feed from %s:%d" % addr, flush=True)
            threading.Thread(target=self._read_one, args=(conn, conn),
                             daemon=True).start()
        srv.close()

    def stop(self):
        self.stopping = True
