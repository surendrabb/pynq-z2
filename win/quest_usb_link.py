#!/usr/bin/env python3
"""Keep the USB link armed for the Quest passthrough stream.

adb reverse maps 127.0.0.1:PORT on the headset to 127.0.0.1:PORT here, over the
cable. adbd drops a mapping when its host connection closes (replug, reboot,
adbd restart), so this supervisor re-arms it, relaunches the app if it dies, and
restarts it when the stream stalls — Horizon OS revokes camera access when the
headset comes off and the app then sits there "playing" with a dead image.

Run before the receiver, or alongside it: this script does not listen itself.

    python win/quest_usb_link.py --port 9100
    python win/quest_usb_link.py --port 9100 --no-launch   # only arm the tunnel
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

PKG = "com.ieee.bench.passthroughstream"
ACTIVITY = f"{PKG}/com.unity3d.player.UnityPlayerGameActivity"
CAMERA_PERM = "horizonos.permission.HEADSET_CAMERA"

ARM_EVERY_S = 5.0
STALL_S = 8.0


def adb(*args: str, timeout: float = 10.0) -> tuple[int, str]:
    try:
        p = subprocess.run(["adb", *args], capture_output=True, text=True,
                           timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def device() -> str | None:
    rc, out = adb("devices")
    for line in out.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[1] == "device":
            return parts[0]
    return None


def armed(port: int) -> bool:
    rc, out = adb("reverse", "--list")
    return rc == 0 and re.search(rf"tcp:{port}\s+tcp:{port}", out) is not None


def arm(port: int) -> bool:
    adb("reverse", "--remove", f"tcp:{port}")
    rc, out = adb("reverse", f"tcp:{port}", f"tcp:{port}")
    if rc != 0:
        print(f"[usb] arm failed: {out.strip()}", flush=True)
        return False
    print(f"[usb] tunnel tcp:{port} armed", flush=True)
    return True


def launch(port: int, fps: int, quality: int) -> None:
    adb("shell", "am", "broadcast", "-a", "com.oculus.vrpowermanager.prox_close")
    adb("shell", "pm", "grant", PKG, CAMERA_PERM)
    rc, out = adb("shell", "am", "start", "-n", ACTIVITY,
                  "--es", "transport", "tcp",
                  "--es", "host", "127.0.0.1",
                  "--ei", "port", str(port),
                  "--ei", "fps", str(fps),
                  "--ei", "quality", str(quality))
    if rc != 0:
        print(f"[usb] launch failed: {out.strip()}", flush=True)
    else:
        print(f"[usb] app launched -> 127.0.0.1:{port}", flush=True)


def latest_mtime(probe: Path) -> float:
    try:
        return probe.stat().st_mtime
    except OSError:
        return 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9100)
    ap.add_argument("--fps", type=int, default=10)
    ap.add_argument("--quality", type=int, default=75)
    ap.add_argument("--no-launch", action="store_true")
    ap.add_argument("--probe", default="runs/passthrough/frames/latest.jpg",
                    help="receiver output watched for stalls")
    args = ap.parse_args()

    probe = Path(args.probe)
    print(f"[usb] supervising port {args.port}, probe {probe}", flush=True)

    had_device = False
    last_launch = 0.0
    last_mtime = latest_mtime(probe)      # epoch, like time.time()

    while True:
        dev = device()
        if dev is None:
            if had_device:
                print("[usb] device gone", flush=True)
                had_device = False
            time.sleep(1.0)
            continue

        if not had_device:
            print(f"[usb] device {dev} present", flush=True)
            had_device = True
            last_mtime = latest_mtime(probe)

        if not armed(args.port):
            if not arm(args.port):
                time.sleep(ARM_EVERY_S)
                continue
            if not args.no_launch:
                launch(args.port, args.fps, args.quality)
                last_launch = time.time()

        if not args.no_launch:
            # both stamps are epoch seconds, so this compares like with like
            now = time.time()
            mtime = latest_mtime(probe)
            stalled = mtime <= last_mtime and now - max(last_launch, last_mtime) > STALL_S
            if stalled:
                print("[usb] stream stalled, relaunching app (camera revoked?)", flush=True)
                launch(args.port, args.fps, args.quality)
                last_launch = now
                last_mtime = mtime
            elif mtime > last_mtime:
                last_mtime = mtime

        time.sleep(1.0)


if __name__ == "__main__":
    sys.exit(main())
