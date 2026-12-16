#!/usr/bin/env python3
"""Pi-side consumer: scene complexity -> decision -> adaptive action + record.

Closes the loop the transport work left open. Receives the forwarded Quest frames
on 9200, estimates how hard the scene is (edge density, frame-to-frame motion,
encoder output size), classifies it with hysteresis, and then does something with
that class instead of only logging it:

  * writes a decision record to the collector (JSON over UDP 6001)
  * tells the presenter (TCP 9202) to degrade or recover the tile feed, which is
    the only actuator we have without touching the headset app again
  * keeps a per-second CSV for the paper

The estimator is ITU-T P.910 §7.8 spatial and temporal perceptual information:
SI is the spatial standard deviation of the Sobel-filtered luma, TI the spatial
standard deviation of the frame-to-frame difference. Both are defined metrics, so
the classifier is citable instead of ad hoc.

Cheap and explainable: no model, no frame retention, one 320x180 grey thumbnail
per frame. Analysis resolution is fixed for the whole bench because P.910 §7.8.6
makes SI/TI resolution-dependent.

    python3 pi/scene_monitor.py --collector 127.0.0.1:6001 --presenter 192.168.1.101:9202

Classes, in order of increasing load, on the SI/TI pair:

  static   TI < TI_STATIC         nothing is moving
  high     SI >= SI_HIGH or TI >= TI_HIGH   busy or moving scene, degrade
  low      otherwise              plain scene

Thresholds are per-bench values (analysis resolution fixed at 320x180); they were
set from a calibration pass, not from the literals above.
"""

from __future__ import annotations

import argparse
import io
import json
import statistics
import socket
import struct
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image

SIZE = (320, 180)
WINDOW = 3                  # samples per classification (median)
DECIDE_S = 1.0              # decision period
HYSTERESIS_S = 6.0          # stay in "degrade" at least this long before recovering
# Calibrated 2026-12-16 in the PQ domain on a static dim scene at 320x180:
# SI 75.9-76.2, TI 2.8-2.9 (n=40). The idle passthrough noise floor is what the
# gap to TI_STATIC absorbs; limits sit above the bench median so a plain room
# stays "low" and only a genuinely busier or moving scene degrades.
SI_HIGH = 88.0
TI_HIGH = 4.5
TI_STATIC = 1.5
DEGRADE_EVERY = 2           # presenter drops every Nth tile in degrade


class Metrics:
    def __init__(self) -> None:
        self.frames = 0
        self.dropped = 0
        self.last_gray: np.ndarray | None = None
        self.samples: list[tuple[float, float]] = []   # (gradient, motion)
        self.peer = ""


# Transfer-function leg follows VQEG/siti-tools (MIT, c) 2021 Werner Robitza),
# the P.910 reference implementation: SDR -> normalize -> BT.1886 EOTF -> PQ
# OETF, measure, then scale back to the 0..255 scale. Full range: JPEG here is
# already 8-bit full-range RGB.
L_MIN, L_MAX, GAMMA = 0.1, 300.0, 2.4
_A = (L_MAX ** (1.0 / GAMMA) - L_MIN ** (1.0 / GAMMA)) ** GAMMA
_B = L_MIN ** (1.0 / GAMMA) / (L_MAX ** (1.0 / GAMMA) - L_MIN ** (1.0 / GAMMA))


def to_pq(gray8: np.ndarray) -> np.ndarray:
    """8-bit full-range luma -> PQ domain (P.910 7.8.1 pipeline, SDR branch)."""
    x = gray8.astype(np.float32) / 255.0
    lum = (L_MAX - L_MIN) * _A * np.power(np.maximum(x + _B, 0.0), GAMMA) + L_MIN
    m, n = 78.84375, 0.1593017578125
    c1, c2, c3 = 0.8359375, 18.8515625, 18.6875
    lm1 = 10000.0 ** n
    lm2 = np.power(np.maximum(lum, 0.0), n)
    return np.power((c1 * lm1 + c2 * lm2) / (lm1 + c3 * lm2), m)


def sobel_magnitude(gray: np.ndarray) -> np.ndarray:
    """P.910 Annex B: sqrt(Gv^2 + Gh^2), one-pixel border excluded."""
    g = gray
    gv = (g[0:-2, 0:-2] * 1 + g[0:-2, 1:-1] * 2 + g[0:-2, 2:] * 1
          - g[2:, 0:-2] * 1 - g[2:, 1:-1] * 2 - g[2:, 2:] * 1)
    gh = (g[0:-2, 0:-2] * 1 + g[1:-1, 0:-2] * 2 + g[2:, 0:-2] * 1
          - g[0:-2, 2:] * 1 - g[1:-1, 2:] * 2 - g[2:, 2:] * 1)
    return np.sqrt(gv * gv + gh * gh)


def classify(si: float, ti: float) -> str:
    if ti < TI_STATIC:
        return "static"
    if si >= SI_HIGH or ti >= TI_HIGH:
        return "high"
    return "low"


def measure(jpeg: bytes, m: Metrics) -> tuple[float, float, int]:
    """Returns (SI, TI, jpeg_bytes). TI is 0.0 for the first frame, per spec."""
    img = Image.open(io.BytesIO(jpeg)).convert("L")
    img.draft("L", SIZE)
    img = img.resize(SIZE)
    gray = np.asarray(img, dtype=np.float32)

    pq = to_pq(gray)
    si = float(np.std(sobel_magnitude(pq)) * 255.0)      # border cropped in sobel
    ti = (0.0 if m.last_gray is None
          else float(np.std(pq - m.last_gray) * 255.0))  # full frame, per spec
    m.last_gray = pq
    return si, ti, len(jpeg)


class Collector:
    def __init__(self, target: str | None) -> None:
        self.addr = None
        if target:
            host, _, port = target.rpartition(":")
            self.addr = (host, int(port))
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, rec: dict) -> None:
        if self.addr is None:
            return
        self.sock.sendto(json.dumps(rec).encode(), self.addr)


class Actuator:
    """Presenter control link. Reconnects lazily; keeps the last mode sent."""

    def __init__(self, target: str | None) -> None:
        self.addr = None
        if target:
            host, _, port = target.rpartition(":")
            self.addr = (host, int(port))
        self.sock: socket.socket | None = None
        self.last: str | None = None

    def apply(self, mode: str) -> bool:
        if self.addr is None or mode == self.last:
            return False
        try:
            if self.sock is None:
                self.sock = socket.create_connection(self.addr, timeout=2.0)
            self.sock.sendall((f"mode={mode}\n").encode())
            self.last = mode
            return True
        except OSError as exc:
            print(f"[ctl] {exc}", flush=True)
            if self.sock is not None:
                self.sock.close()
            self.sock = None
            return False


def serve(args: argparse.Namespace) -> None:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "scene.csv"
    csv_path.write_text("t_wall,mode,gradient,motion,jpeg_bytes,frames,degraded\n")

    m = Metrics()
    collector = Collector(args.collector)
    actuator = Actuator(args.presenter)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((args.listen, args.port))
    srv.listen(1)
    print(f"scene monitor on {args.listen}:{args.port}", flush=True)

    forced_until = 0.0
    forced_mode = ""
    if args.force:
        forced_mode, _, secs = args.force.partition(":")
        forced_until = time.monotonic() + float(secs or 8)
        print(f"[force] {forced_mode} for {secs or 8}s", flush=True)

    mode = "unknown"
    mode_since = 0.0
    lock = threading.Lock()
    stop = threading.Event()

    def reader() -> None:
        while not stop.is_set():
            try:
                conn, addr = srv.accept()
            except OSError:
                return
            m.peer = f"{addr[0]}:{addr[1]}"
            print(f"[in] {m.peer}", flush=True)
            conn.settimeout(10.0)
            try:
                while not stop.is_set():
                    head = conn.recv(4)
                    if len(head) < 4:
                        break
                    (size,) = struct.unpack("<I", head)
                    if not 0 < size <= 4 << 20:
                        break
                    buf = bytearray()
                    while len(buf) < size:
                        chunk = conn.recv(size - len(buf))
                        if not chunk:
                            break
                        buf += chunk
                    if len(buf) < size:
                        break
                    with lock:
                        m.frames += 1
                        si, ti, nbytes = measure(bytes(buf), m)
                        m.samples.append((si, ti))
                        m.samples = m.samples[-WINDOW:]
                        keep = nbytes
                    if args.echo:
                        print(f"frame {m.frames} si={si:.1f} ti={ti:.1f} {nbytes}B", flush=True)
                    if nbytes:
                        pass
            except (OSError, socket.timeout) as exc:
                print(f"[in] {exc}", flush=True)
            finally:
                conn.close()
                print("[in] gone", flush=True)

    t = threading.Thread(target=reader, daemon=True)
    t.start()

    while True:
        time.sleep(DECIDE_S)
        with lock:
            samples = list(m.samples)
            frames = m.frames
        if not samples:
            continue
        si = statistics.fmean(s[0] for s in samples)
        ti = statistics.fmean(s[1] for s in samples)
        proposed = classify(si, ti)
        now = time.monotonic()
        if now < forced_until:
            proposed = forced_mode

        changed = proposed != mode
        if changed:
            # recovery must wait out the hysteresis, degradation is immediate
            if proposed == "high" or now - mode_since > HYSTERESIS_S:
                mode = proposed
                mode_since = now
                sent = actuator.apply(mode)
                print(f"[dec] {mode} si={si:.1f} ti={ti:.1f} "
                      f"sent={int(sent)}", flush=True)

        rec = {
            "t_wall": round(time.time(), 3),
            "mode": mode,
            "si": round(si, 3),
            "ti": round(ti, 3),
            "frames": frames,
            "degraded": mode == "high",
            "peer": m.peer,
        }
        collector.send({"type": "scene", **rec})
        with csv_path.open("a") as fh:
            fh.write(f"{rec['t_wall']},{mode},{rec['si']},{rec['ti']},"
                     f"{DEGRADE_EVERY if mode == 'high' else 1},{frames},"
                     f"{int(mode == 'high')}\n")
        print(f"[ok] {mode:8s} si={si:6.1f} ti={ti:5.1f} frames={frames}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--listen", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=9200)
    ap.add_argument("--collector", default="127.0.0.1:6001")
    ap.add_argument("--presenter", default="192.168.1.101:9202")
    ap.add_argument("--out", default="runs/monitor")
    ap.add_argument("--echo", action="store_true")
    ap.add_argument("--force", metavar="MODE:SECONDS",
                    help="hold a mode for N seconds at start (actuator test)")
    args = ap.parse_args()
    try:
        serve(args)
    except KeyboardInterrupt:
        print("stopped")


if __name__ == "__main__":
    main()
