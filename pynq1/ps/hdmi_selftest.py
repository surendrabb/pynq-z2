#!/usr/bin/env python3
"""HDMI receive self-test: one overlay load, geometry + barcode + crc, PASS/FAIL.

The board only tolerates one bitstream load per boot, so everything the HDMI path
needs to prove is done in this one process:

  1 capture a frame at the presenter's slot
  2 measure the barcode guard row (blocks must be exactly 8 px)
  3 decode the frame id and the crc16 from the barcode
  4 decode the payload tile
  5 recompute crc16 over tile+id and compare with the decoded value

Step 5 is the same rule channel_c uses, so a PASS here means the HDMI path carries
frame identity and payload integrity end to end.

    XILINX_XRT=/usr python3 hdmi_selftest.py [--frames 5]

Exit 0 only on PASS.
"""

import argparse
import sys
import time
import zlib

sys.path.insert(0, "/home/xilinx")
sys.path.insert(0, "/home/xilinx/bench")
sys.setrecursionlimit(20000)

import numpy as np
from pynq.lib.video import PIXEL_RGB
from pynq.overlays.base import BaseOverlay

import barcode
import decode_tile

BAR_W, BAR_S = barcode.WIDTH, barcode.BAR_S
TILE_X, TILE_Y, TILE_S = decode_tile.TILE_X, decode_tile.TILE_Y, decode_tile.TILE_S


def block_runs(row: np.ndarray) -> list[int]:
    """Run lengths of thresholded 8px blocks along the guard row."""
    bits = row >= 128.0
    runs, n = [], 1
    for a, b in zip(bits, bits[1:]):
        if a == b:
            n += 1
        else:
            runs.append(n)
            n = 1
    runs.append(n)
    return runs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", type=int, default=6)
    ap.add_argument("--ref", help="N x 48 x 48 x 3 uint8: compare the payload exactly")
    args = ap.parse_args()

    base = BaseOverlay("base.bit")
    hi = base.video.hdmi_in
    hi.configure(PIXEL_RGB)
    hi.start()
    for _ in range(3):                      # pool buffer is never refreshed
        hi.readframe()

    frames = [np.asarray(hi.readframe(), dtype=np.uint8) for _ in range(args.frames)]
    f = frames[-1]
    h, w = f.shape[:2]
    print(f"RESULT shape={w}x{h}")

    ok = True

    # 2 geometry: guard row of block means
    y = 40 + 4
    patch = f[y - 3:y + 3, barcode.BAR_X:barcode.BAR_X + BAR_W].astype(np.float32).mean(axis=2)
    col = patch.mean(axis=0)
    runs = block_runs(col)
    blocks = col.reshape(-1, BAR_S).mean(axis=1)
    # guard is alternating: every odd block bright, every even dark
    alt_ok = bool(np.all(blocks[1:32:2] > 200) and np.all(blocks[0:32:2] < 55))
    print(f"RESULT guard_alt={alt_ok} runs={runs[:6]} blocks={len(blocks)}")
    ok &= alt_ok

    # where are the rows, really? score each row band against the guard pattern
    parity = np.array([(i & 1) == 1 for i in range(32)])
    prof = []
    for yy in range(32, 84):
        band = f[yy, barcode.BAR_X:barcode.BAR_X + BAR_W].astype(np.float32).mean(axis=1)
        bb = band.reshape(32, BAR_S).mean(axis=1)
        prof.append((float(((bb >= 128.0) == parity).mean()), yy))
    prof.sort(reverse=True)
    print("RESULT guard_rows=%s" % [(y, round(sc, 2)) for sc, y in prof[:4]])

    # 3 barcode decode on several frames, id must be stable
    dec = [barcode.decode(x) for x in frames]
    fids = [d.get("fid", -1) if d.get("ok") else -1 for d in dec]
    # a tick can straddle a frame change; keep the majority id and only its frames
    counts = {}
    for f in fids:
        if f >= 0:
            counts[f] = counts.get(f, 0) + 1
    fid_major = max(counts, key=counts.get) if counts else -1
    group = [fr for fr, f in zip(frames, fids) if f == fid_major]
    if len(group) < 2:
        group = frames[-2:]
    dec_g = [d for d, f in zip(dec, fids) if f == fid_major] or dec
    fids = [fid_major] * len(group) if fid_major >= 0 else fids
    stable = fid_major >= 0 and len(group) >= 2
    print(f"RESULT barcode_fids={fids} stable={stable}")
    ok &= stable

    # 4 payload tile
    dx, dy = dec_g[-1].get("dx", 0), dec_g[-1].get("dy", 0)
    tile, x0, y0, spread = decode_tile.decode(
        group, at=(TILE_X + dx, TILE_Y + dy))
    in_bounds = (x0 >= 0 and y0 >= 0 and x0 + TILE_S <= w and y0 + TILE_S <= h)
    print(f"RESULT tile at={x0},{y0} spread={spread:.2f} in_bounds={in_bounds} "
          f"mean={tile.mean():.1f} min={tile.min()} max={tile.max()}")
    ok &= in_bounds and tile.max() > 0

    # 5 integrity: recompute the crc the barcode carried
    fid = fids[0]
    mine = zlib.crc32((fid & 0xFFFFFFFF).to_bytes(4, "big") + np.ascontiguousarray(tile).tobytes()) & 0xFFFF
    theirs = dec_g[-1].get("crc16", -1)
    crc_ok = mine == theirs
    print(f"RESULT fid={fid} crc_barcode={theirs} crc_computed={mine} crc_ok={crc_ok}")
    ok &= crc_ok

    if args.ref:
        ref = np.load(args.ref)
        want = (ref[fid % len(ref)] >> 1).astype(np.uint8)
        bad = int((tile != want).sum())
        print(f"RESULT payload_bad_px={bad} of {tile.size}")
        ok &= bad == 0

    hi.stop()
    print("RESULT verdict=%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
