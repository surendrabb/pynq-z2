#!/usr/bin/env python3
"""Receive the Quest passthrough JPEG stream and forward it onward.

Quest --(UDP over Wi-Fi | TCP over USB/adb reverse)--> this --TCP--> Pi / PYNQ

Both transports carry the same record: one JPEG per frame split into
MTU-sized chunks, 28-byte little-endian header (see
quest/Streamer/Assets/Scripts/FrameSender.cs). Over TCP the records simply
concatenate, which is why the parser is shared unchanged.

Frames are only written to disk on demand (--save-every) so a long run does not
fill the disk; the latest frame is always kept for the forwarder to pick up.

    # Wi-Fi (UDP)
    python win/quest_passthrough_receiver.py --listen 192.168.8.7 --port 9100
    # USB (adb reverse tcp:9100 tcp:9100), app dials 127.0.0.1
    python win/quest_passthrough_receiver.py --transport tcp --listen 127.0.0.1
"""

from __future__ import annotations

import argparse
import os
import socket
import struct
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

MAGIC = 0x31465351
HEADER = struct.Struct("<IHHHHIHHIBBH")

MAGIC_OFF = 0
FRAME_ID = 4
CHUNK_INDEX = 6
CHUNK_COUNT = 8
PAYLOAD_LEN = 10
FRAME_BYTES = 12
WIDTH = 16
HEIGHT = 18
SEND_MS = 20
QUALITY = 24
FPS = 25

TCP_IDLE_S = 5.0

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "common"))
try:
    import heartbeat
except ImportError:                     # deployed without the repo tree
    heartbeat = None


@dataclass
class Partial:
    chunk_count: int
    frame_bytes: int
    width: int
    height: int
    quality: int
    fps: int
    send_ms: int
    chunks: dict[int, bytes] = field(default_factory=dict)
    first_seen: float = field(default_factory=time.monotonic)


class Stats:
    def __init__(self) -> None:
        self.frames = 0
        self.dropped = 0
        self.datagrams = 0
        self.bytes = 0
        self.started = time.monotonic()
        self._window = time.monotonic()
        self._window_frames = 0
        self.best_lag: int | None = None

    def frame(self, nbytes: int) -> float:
        self.frames += 1
        self.bytes += nbytes
        self._window_frames += 1
        now = time.monotonic()
        span = now - self._window
        if span >= 2.0:
            rate = self._window_frames / span
            self._window = now
            self._window_frames = 0
            return rate
        return -1.0


class Forwarder(threading.Thread):
    """Length-prefixed TCP fan-out. Retries each target independently, so one
    live sink never masks a dead one, and drops frames while a target is down."""

    RETRY_S = 3.0

    def __init__(self, targets: list[tuple[str, int]]) -> None:
        super().__init__(daemon=True)
        self.targets = targets
        self.socks: dict[tuple[str, int], socket.socket] = {}
        self.next_attempt: dict[tuple[str, int], float] = {t: 0.0 for t in targets}
        self.lock = threading.Lock()
        self.latest: bytes | None = None
        self.event = threading.Event()
        self.sent = 0

    def _try_connect(self, target: tuple[str, int]) -> None:
        now = time.monotonic()
        if now < self.next_attempt.get(target, 0.0):
            return
        self.next_attempt[target] = now + self.RETRY_S
        host, port = target
        try:
            s = socket.create_connection((host, port), timeout=3.0)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            with self.lock:
                self.socks[target] = s
            print(f"[fwd] connected {host}:{port}", flush=True)
        except OSError as exc:
            print(f"[fwd] {host}:{port} unavailable: {exc}", flush=True)

    def run(self) -> None:
        while True:
            if not self.targets:
                time.sleep(1.0)
                continue
            for target in list(self.targets):
                with self.lock:
                    if target in self.socks:
                        continue
                self._try_connect(target)

            self.event.wait(0.5)
            self.event.clear()
            payload = self.latest
            if payload is None:
                continue

            dead = []
            with self.lock:
                for target, s in list(self.socks.items()):
                    try:
                        s.sendall(struct.pack("<I", len(payload)) + payload)
                    except OSError:
                        dead.append(target)
                for target in dead:
                    s = self.socks.pop(target)
                    try:
                        s.close()
                    except OSError:
                        pass
                    self.next_attempt[target] = 0.0
            if dead:
                print(f"[fwd] lost {len(dead)} target(s)", flush=True)
            else:
                self.sent += 1

    def push(self, jpeg: bytes) -> None:
        self.latest = jpeg
        self.event.set()


class Assembler:
    """Validates records, reassembles frames, writes latest.jpg and forwards."""

    def __init__(self, out: Path, forwarder: Forwarder | None, save_every: int) -> None:
        self.out = out
        self.forwarder = forwarder
        self.save_every = save_every
        self.stats = Stats()
        self.partial: dict[int, Partial] = {}
        self.latest_path = out / "latest.jpg"
        self.last_sender = ""

    def feed(self, data: bytes, sender: str) -> None:
        self.stats.datagrams += 1
        if len(data) < HEADER.size:
            return
        if struct.unpack_from("<I", data, MAGIC_OFF)[0] != MAGIC:
            return

        if sender != self.last_sender:
            print(f"[in] sender {sender}", flush=True)
            self.last_sender = sender

        frame_id, chunk_index, chunk_count, payload_len = struct.unpack_from(
            "<HHHH", data, FRAME_ID)
        if len(data) < HEADER.size + payload_len:
            return
        payload = data[HEADER.size:HEADER.size + payload_len]

        if chunk_index == 0:
            frame_bytes, width, height, send_ms, quality, fps = struct.unpack_from(
                "<IHHIBB", data, FRAME_BYTES)
            self.partial[frame_id] = Partial(chunk_count, frame_bytes, width, height,
                                             quality, fps, send_ms)
        p = self.partial.get(frame_id)
        if p is None:          # first chunk lost, skip this frame
            return

        p.chunks[chunk_index] = payload
        if len(p.chunks) < p.chunk_count:
            return

        self.partial.pop(frame_id, None)
        # drop stale partials so a lost tail cannot leak memory
        for key in [k for k, v in self.partial.items()
                    if time.monotonic() - v.first_seen > 0.5]:
            self.partial.pop(key, None)

        jpeg = b"".join(p.chunks[i] for i in range(p.chunk_count))
        if len(jpeg) != p.frame_bytes or not jpeg.startswith(b"\xff\xd8"):
            self.stats.dropped += 1
            return

        rate = self.stats.frame(len(jpeg))
        self.latest_path.write_bytes(jpeg)

        if self.save_every and self.stats.frames % self.save_every == 0:
            (self.out / f"f{frame_id:05d}_{p.width}x{p.height}.jpg").write_bytes(jpeg)

        if self.forwarder:
            self.forwarder.push(jpeg)

        if rate >= 0 or self.stats.frames % 25 == 1:
            # The Quest clock is free-running and offset from ours, so report the signed
            # difference and the jitter about the running minimum (the best-case path).
            raw = (int(time.time() * 1000) - p.send_ms) & 0xFFFFFFFF
            signed = raw - (1 << 32) if raw > (1 << 31) else raw
            self.stats.best_lag = (min(self.stats.best_lag, signed)
                                  if self.stats.best_lag is not None else signed)
            jitter = signed - self.stats.best_lag
            print(f"[ok] {sender} frame {frame_id} {p.width}x{p.height} "
                  f"{len(jpeg)}B q{p.quality} rate {rate:4.1f}fps "
                  f"drop {self.stats.dropped} lag {signed:+d}ms jit {jitter}ms "
                  f"fwd {self.forwarder.sent if self.forwarder else 0}", flush=True)


def serve_udp(args, asm: Assembler) -> None:
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    udp.bind((args.listen, args.port))
    print(f"udp listening {args.listen}:{args.port}", flush=True)
    while True:
        data, addr = udp.recvfrom(2048)
        asm.feed(data, f"{addr[0]}:{addr[1]}")


def _read_exact(conn: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = conn.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


def serve_tcp(args, asm: Assembler) -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.listen, args.port))
    srv.listen(1)
    print(f"tcp listening {args.listen}:{args.port} (expect adb reverse)", flush=True)
    while True:
        conn, addr = srv.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn.settimeout(TCP_IDLE_S)
        peer = f"{addr[0]}:{addr[1]}"
        print(f"[tcp] connected {peer}", flush=True)
        try:
            while True:
                head = _read_exact(conn, HEADER.size)
                if head is None:
                    break
                payload_len = struct.unpack_from("<H", head, PAYLOAD_LEN)[0]
                body = _read_exact(conn, payload_len)
                if body is None:
                    print("[tcp] truncated record", flush=True)
                    break
                asm.feed(head + body, peer)
        except socket.timeout:
            print("[tcp] idle timeout", flush=True)
        except OSError as exc:
            print(f"[tcp] error: {exc}", flush=True)
        finally:
            conn.close()
            print("[tcp] disconnected", flush=True)


def serve(args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    targets = [(host, int(port)) for host, port in (t.rsplit(":", 1) for t in args.forward)]
    forwarder = Forwarder(targets) if targets else None
    if forwarder:
        forwarder.start()

    asm = Assembler(out, forwarder, args.save_every)
    if heartbeat is not None and not args.no_heartbeat:
        hb = heartbeat.Heartbeat("201", "receiver",
                                 lambda: {"frames": asm.stats.frames,
                                          "dropped": asm.stats.dropped,
                                          "fwd": forwarder.sent if forwarder else 0})
        hb.start()
    if args.transport == "tcp":
        serve_tcp(args, asm)
    else:
        serve_udp(args, asm)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--transport", choices=["udp", "tcp"], default="udp",
                    help="tcp pairs with adb reverse over USB; app must dial 127.0.0.1")
    ap.add_argument("--listen", default="192.168.8.7")
    ap.add_argument("--port", type=int, default=9100)
    ap.add_argument("--out", default="runs/passthrough/frames")
    ap.add_argument("--save-every", type=int, default=0,
                    help="write every Nth frame to --out (0 = only latest.jpg)")
    ap.add_argument("--no-heartbeat", action="store_true")
    ap.add_argument("--forward", nargs="*", default=[],
                    metavar="HOST:PORT", help="TCP sinks to forward JPEG frames to")
    args = ap.parse_args()
    try:
        serve(args)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
