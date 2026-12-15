#!/usr/bin/env python3
"""Receive forwarded passthrough frames on the Pi (bench Ethernet, port 9200).

The Windows receiver sends length-prefixed JPEG frames over TCP after reassembling
the Quest's UDP stream, so this box only sees whole frames.

    python3 pi/passthrough_sink.py --port 9200 --out /home/ben/passthrough

Writes latest.jpg always and every Nth frame to disk on request; prints one line
per frame with size and inter-frame gap so a stalled link is obvious.
"""

from __future__ import annotations

import argparse
import socket
import struct
import time
from pathlib import Path

MAX_FRAME = 4 << 20


def serve(host: str, port: int, out: Path, save_every: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    latest = out / "latest.jpg"

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(1)
    print(f"sink listening {host}:{port} -> {out}", flush=True)

    while True:
        conn, addr = srv.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        print(f"[tcp] {addr[0]}:{addr[1]} connected", flush=True)
        frames = 0
        last = time.monotonic()
        try:
            while True:
                head = recv_exact(conn, 4)
                if head is None:
                    break
                (size,) = struct.unpack("<I", head)
                if not 0 < size <= MAX_FRAME:
                    print(f"[tcp] bad size {size}", flush=True)
                    break
                frame = recv_exact(conn, size)
                if frame is None or not frame.startswith(b"\xff\xd8"):
                    break
                now = time.monotonic()
                gap_ms = (now - last) * 1000.0
                last = now
                frames += 1
                latest.write_bytes(frame)
                if save_every and frames % save_every == 0:
                    (out / f"f{frames:06d}.jpg").write_bytes(frame)
                print(f"[ok] frame {frames} {size}B gap {gap_ms:5.1f}ms", flush=True)
        except OSError as exc:
            print(f"[tcp] {exc}", flush=True)
        finally:
            conn.close()
            print("[tcp] disconnected", flush=True)


def recv_exact(conn: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="192.168.1.51")
    ap.add_argument("--port", type=int, default=9200)
    ap.add_argument("--out", default="/home/ben/passthrough")
    ap.add_argument("--save-every", type=int, default=0)
    args = ap.parse_args()
    try:
        serve(args.host, args.port, Path(args.out), args.save_every)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
