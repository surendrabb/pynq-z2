#!/usr/bin/env python3
"""Hold HPD on the HDL HDMI input and retry until a source locks.

configure() drives the receiver init: it asserts HPD, then blocks until a mode
is detected and raises on timeout (dropping HPD again). Retrying the whole
configure keeps HPD asserted while the host brings its output up, which is the
only way out of the HPD/source deadlock.

    cd /home/xilinx
    echo xilinx | sudo -S -p '' env PYTHONPATH=/home/xilinx XILINX_XRT=/usr \
        python3 /home/xilinx/bench/hdmi_hpd_hold.py
"""

import sys
import time

sys.setrecursionlimit(20000)
from pynq.overlays.base import BaseOverlay
from pynq.lib.video import PIXEL_RGB

base = BaseOverlay("base.bit")
print("overlay loaded", flush=True)
hdmi_in = base.video.hdmi_in

attempt = 0
while True:
    attempt += 1
    try:
        hdmi_in.configure(PIXEL_RGB)
        hdmi_in.start()
        print(f"locked on attempt {attempt}, holding", flush=True)
        while True:
            time.sleep(1)
    except Exception as exc:
        print(f"attempt {attempt}: {exc}", flush=True)
        time.sleep(1)
