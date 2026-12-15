#!/usr/bin/env python3
"""Known-good loopback, after pynq/lib/tests/test_video.py.

Writes a deterministic reference image out of hdmi_out at 720p, reads it back
from hdmi_in and reports how exactly it survives. The PC is not involved.

Needs a cable from pynq1 HDMI out to pynq1 HDMI in.

Usage: hdmi_loopback.py [frames_to_write]
"""
import sys
sys.path.insert(0, "/home/xilinx")
sys.setrecursionlimit(20000)
import numpy as np
from pynq.lib.video import PIXEL_RGB, VideoMode
from pynq.overlays.base import BaseOverlay


def reference(h, w):
    """Deterministic pattern: ramp + seeded noise + white corner."""
    a = np.zeros((h, w, 3), dtype=np.uint8)
    ramp = np.arange(w, dtype=np.uint16) * 255 // (w - 1)
    a[:, :, 0] = ramp[None, :]
    a[:, :, 1] = np.arange(h, dtype=np.uint16)[:, None] * 255 // (h - 1)
    a[:, :, 2] = 128
    rng = np.random.default_rng(1234)
    a[:, :, :] ^= 0
    a[::7, ::5, 2] = rng.integers(0, 256, size=a[::7, ::5, 2].shape, dtype=np.uint8)
    a[0:16, 0:16] = 255
    return a


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    mode = VideoMode(1280, 720, 24)
    ref = reference(mode.height, mode.width)

    b = BaseOverlay("base.bit")
    ho = b.video.hdmi_out
    hi = b.video.hdmi_in

    ho.configure(mode)
    ho.start()
    for _ in range(n):
        f = ho.newframe()
        f[:] = ref
        ho.writeframe(f)
    print("wrote", n, flush=True)

    hi.configure(PIXEL_RGB)
    hi.start()
    for _ in range(3):
        hi.readframe()
    got = np.asarray(hi.readframe(), dtype=np.uint8)
    got2 = np.asarray(hi.readframe(), dtype=np.uint8)

    hi.stop()
    ho.stop()

    d = np.abs(got.astype(np.int16) - ref.astype(np.int16))
    d2 = np.abs(got2.astype(np.int16) - ref.astype(np.int16))
    print("shape", got.shape, flush=True)
    print("exact_frac", round(float((d == 0).mean()), 5), "max", int(d.max()), flush=True)
    print("exact_frac_2", round(float((d2 == 0).mean()), 5), "max", int(d2.max()), flush=True)
    print("ARRAY_EQUAL", bool(np.array_equal(got, ref)), flush=True)


if __name__ == "__main__":
    main()
