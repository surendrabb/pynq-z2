#!/usr/bin/env python3
"""Receive the Quest passthrough JPEG stream and forward it onward.

Quest (Wi-Fi) --UDP--> this process --TCP--> Pi / PYNQ (bench Ethernet)

The transport is one JPEG per frame split into datagrams; see
quest/Streamer/Assets/Scripts/FrameSender.cs for the 28-byte header.

Frames are only written to disk on demand (--save-every) so a long run does not
fill the disk; the latest frame is always kept for --preview and for the
forwarder to pick up.

    python win/quest_passthrough_receiver.py --listen 192.168.8.7 --port 9100
    python win/quest_passthrough_receiver.py --forward 192.168.1.51:9200 --save-every 30
"""

from __future__ import annotations

import argparse
import socket
import struct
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
    """Length-prefixed TCP fan-out. Reconnects; drops frames while down."""

    def __init__(self, targets: list[tuple[str, int]]) -> None:
        super().__init__(daemon=True)
        self.targets = targets
        self.socks: list[socket.socket] = []
        self.lock = threading.Lock()
        self.latest: bytes | None = None
        self.event = threading.Event()
        self.sent = 0

    def _connect(self) -> None:
        for host, port in self.targets:
            try:
                s = socket.create_connection((host, port), timeout=3.0)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                with self.lock:
                    self.socks.append(s)
                print(f"[fwd] connected {host}:{port}", flush=True)
            except OSError as exc:
                print(f"[fwd] {host}:{port} unavailable: {exc}", flush=True)

    def run(self) -> None:
        while True:
            if not self.targets:
                time.sleep(1.0)
                continue
            if not self.socks:
                self._connect()
                if not self.socks:
                    time.sleep(3.0)
                    continue
            self.event.wait(1.0)
            self.event.clear()
            payload = self.latest
            if payload is None:
                continue
            dead = []
            with self.lock:
                for s in self.socks:
                    try:
                        s.sendall(struct.pack("<I", len(payload)) + payload)
                    except OSError:
                        dead.append(s)
                for s in dead:
                    self.socks.remove(s)
                    s.close()
            if dead:
                print(f"[fwd] lost {len(dead)} target(s)", flush=True)
            self.sent += 1 if not dead else 0

    def push(self, jpeg: bytes) -> None:
        self.latest = jpeg
        self.event.set()


def serve(args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    udp.bind((args.listen, args.port))
    print(f"listening {args.listen}:{args.port}", flush=True)

    targets = [(host, int(port)) for host, port in (t.rsplit(":", 1) for t in args.forward)]
    forwarder = Forwarder(targets) if targets else None
    if forwarder:
        forwarder.start()

    stats = Stats()
    partial: dict[int, Partial] = {}
    latest_path = out / "latest.jpg"
    last_sender = ""

    while True:
        data, addr = udp.recvfrom(2048)
        stats.datagrams += 1
        if len(data) < HEADER.size:
            continue
        if struct.unpack_from("<I", data, MAGIC_OFF)[0] != MAGIC:
            continue

        sender = f"{addr[0]}:{addr[1]}"
        if sender != last_sender:
            print(f"[udp] sender {sender}", flush=True)
            last_sender = sender

        frame_id, chunk_index, chunk_count, payload_len = struct.unpack_from("<HHHH", data, FRAME_ID)
        if len(data) < HEADER.size + payload_len:
            continue
        payload = data[HEADER.size:HEADER.size + payload_len]

        if chunk_index == 0:
            frame_bytes, width, height, send_ms, quality, fps = struct.unpack_from(
                "<IHHIBB", data, FRAME_BYTES)
            partial[frame_id] = Partial(chunk_count, frame_bytes, width, height,
                                        quality, fps, send_ms)
        p = partial.get(frame_id)
        if p is None:          # first chunk lost, skip this frame
            continue

        p.chunks[chunk_index] = payload
        if len(p.chunks) < p.chunk_count:
            continue

        partial.pop(frame_id, None)
        # drop stale partials so a lost tail cannot leak memory
        for key in [k for k, v in partial.items() if time.monotonic() - v.first_seen > 0.5]:
            partial.pop(key, None)

        jpeg = b"".join(p.chunks[i] for i in range(p.chunk_count))
        if len(jpeg) != p.frame_bytes or not jpeg.startswith(b"\xff\xd8"):
            stats.dropped += 1
            continue

        rate = stats.frame(len(jpeg))
        latest_path.write_bytes(jpeg)

        if args.save_every and stats.frames % args.save_every == 0:
            (out / f"f{frame_id:05d}_{p.width}x{p.height}.jpg").write_bytes(jpeg)

        if forwarder:
            forwarder.push(jpeg)

        turn = stats.frames
        if rate >= 0 or turn % 25 == 1:
            # The Quest clock is free-running and offset from ours, so report the signed
            # difference and the jitter about the running minimum (the best-case path).
            raw = (int(time.time() * 1000) - p.send_ms) & 0xFFFFFFFF
            signed = raw - (1 << 32) if raw > (1 << 31) else raw
            stats.best_lag = min(stats.best_lag, signed) if stats.best_lag is not None else signed
            jitter = signed - stats.best_lag
            print(f"[ok] {sender} frame {frame_id} {p.width}x{p.height} "
                  f"{len(jpeg)}B q{p.quality} rate {rate:4.1f}fps "
                  f"drop {stats.dropped} lag {signed:+d}ms jit {jitter}ms "
                  f"fwd {forwarder.sent if forwarder else 0}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--listen", default="192.168.8.7")
    ap.add_argument("--port", type=int, default=9100)
    ap.add_argument("--out", default="runs/passthrough/frames")
    ap.add_argument("--save-every", type=int, default=0,
                    help="write every Nth frame to --out (0 = only latest.jpg)")
    ap.add_argument("--forward", nargs="*", default=[],
                    metavar="HOST:PORT", help="TCP sinks to forward JPEG frames to")
    args = ap.parse_args()
    try:
        serve(args)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
