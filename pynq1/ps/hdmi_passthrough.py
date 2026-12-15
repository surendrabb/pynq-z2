#!/usr/bin/env python3
"""HDMI IN -> HDMI OUT passthrough on pynq1, for verifying the link with a monitor.

Use this to prove the cable and port without involving .101 at all: point a
monitor at HDMI OUT, feed HDMI IN from any source, and you should see the
source on the monitor.

    Note: `pynq` here is a source tree, so PYTHONPATH is required.
    cd /home/xilinx
    echo xilinx | sudo -S -p '' env PYTHONPATH=/home/xilinx XILINX_XRT=/usr \
        python3 /tmp/hdmi_passthrough.py

Retries the input configure forever (that call asserts HPD and drops it again
on timeout), then pumps frames until killed.
"""

import sys
import time

sys.setrecursionlimit(20000)
from pynq.overlays.base import BaseOverlay
from pynq.lib.video import PIXEL_RGB

base = BaseOverlay("base.bit")
print("overlay loaded", flush=True)
hdmi_in = base.video.hdmi_in
hdmi_out = base.video.hdmi_out

while True:
    try:
        hdmi_in.configure(PIXEL_RGB)
        hdmi_in.start()
        print("input locked", flush=True)
        break
    except Exception as exc:
        print(f"waiting for input: {exc}", flush=True)
        time.sleep(1)

mode = hdmi_in.mode
print(f"mode {mode.width}x{mode.height}@{mode.fps}", flush=True)
hdmi_out.configure(mode, PIXEL_RGB)
hdmi_out.start()
print("output started, pumping", flush=True)

frames = 0
last = time.monotonic()
# Rule 7: the VDMA keeps one pool buffer that is never refreshed, so the first
# two reads after start() are stale. Discard them or the first frames tear.
for _ in range(2):
    hdmi_in.readframe()
time.sleep(0.2)

while True:
    hdmi_out.writeframe(hdmi_in.readframe())
    frames += 1
    now = time.monotonic()
    if now - last >= 1.0:
        print(f"frames {frames} ({frames / (now - last):.1f}/s)", flush=True)
        frames = 0
        last = now
