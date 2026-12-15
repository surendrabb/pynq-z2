#!/usr/bin/env python3
"""Channel-C acceptance gate: N consecutive frames, id + payload must be exact.

Run against linux/hdmi_presenter.py with --step2 at the tick rate the system
uses (10 Hz). Per frame three captures are taken; the frame id must agree across
all three (otherwise the tick is straddling a change and is not counted), the
crc16 field must match the decoded payload, and the payload must equal the
reference halved. Any failure is logged with its reason.

    python3 gate_runner.py --npy /tmp/ref.npy --frames 1000 --csv /tmp/gate.csv

Reference is a N x 48 x 48 x 3 uint8 array, the same file the presenter draws.
"""

import argparse
import csv
import sys
import time

sys.path.insert(0, "/home/xilinx")
sys.path.insert(0, "/home/xilinx/ps")
sys.setrecursionlimit(20000)

import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

import barcode
import decode_tile

CAPTURES = 3


def crc16_of(tile, fid):
    import zlib
    return zlib.crc32(fid.to_bytes(4, "big") + np.ascontiguousarray(tile).tobytes()) & 0xFFFF


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--npy", required=True)
    ap.add_argument("--frames", type=int, default=1000)
    ap.add_argument("--csv", default="/tmp/gate.csv")
    ap.add_argument("--timeout", type=float, default=20.0, help="seconds for the first frame")
    args = ap.parse_args()

    ref = np.load(args.npy)
    if args.npy and ref.ndim != 4:
        raise SystemExit("reference must be N x 48 x 48 x 3")

    base = BaseOverlay("base.bit")
    hi = base.video.hdmi_in
    hi.configure(PIXEL_RGB)
    hi.start()
    for _ in range(3):                      # one pool buffer is never refreshed
        hi.readframe()

    passed = failed = skipped = 0
    first_expected = None
    last_fid = None
    t0 = time.time()
    rows = []

    while passed + failed < args.frames:
        frames = []
        for _ in range(CAPTURES):
            frames.append(np.asarray(hi.readframe(), dtype=np.uint8))
        # decode only after all reads: decoding between reads drags past the tick
        fids = [(b["fid"] if b["ok"] else -1) for b in
                (barcode.decode(f) for f in frames)]

        if len(set(fids)) != 1 or fids[0] < 0:
            skipped += 1
            continue

        fid = fids[0]
        want = first_expected if last_fid is None else last_fid + 1
        if first_expected is None:
            first_expected = fid
            want = fid
        first = barcode.decode(frames[0])
        tile, x0, y0, spread = decode_tile.decode(frames)
        expect = (ref[fid % len(ref)] >> 1).astype(np.uint8)
        exact = float((tile == expect).mean())
        crc_ok = crc16_of(tile, fid) == first["crc16"]
        id_ok = fid == want

        ok = exact == 1.0 and crc_ok and id_ok
        reason = "" if ok else (
            "id" if not id_ok else "crc" if not crc_ok else "payload")
        if ok:
            passed += 1
        else:
            failed += 1
        last_fid = fid
        if passed + failed <= 20 or not ok or (passed + failed) % 100 == 0:
            rows.append([fid, want, round(exact, 5), int(crc_ok), int(id_ok),
                         x0, y0, round(spread, 2), reason])
            print(",".join(str(r) for r in rows[-1]), flush=True)
        if time.time() - t0 > args.timeout and passed + failed == 0:
            print("no frame decoded within timeout", flush=True)
            break

    hi.stop()
    with open(args.csv, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["fid", "want", "exact_frac", "crc_ok", "id_ok", "x0", "y0",
                    "spread", "reason"])
        w.writerows(rows)

    total = passed + failed
    print("RESULT passed=%d failed=%d skipped=%d of %d" % (passed, failed, skipped, total), flush=True)
    print("GATE", "PASS" if failed == 0 and passed == args.frames else "FAIL", flush=True)


if __name__ == "__main__":
    main()
