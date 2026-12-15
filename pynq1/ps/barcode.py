#!/usr/bin/env python3
"""Barcode decode for the frame id and payload crc.

Layout matches linux/hdmi_presenter.py: four 8x8 rows of 32 blocks at x=64 and
y=40, 48, 56, 64 — alternating guard, frame id (MSB first), crc16 (MSB first,
upper 16 blocks), alternating guard. Every block is averaged over its inner
6x6 and thresholded at 128, the same jitter treatment the tile gets.

The strip is located by scoring the guard rows, so a placement error of several
pixels does not matter. A bad guard score means "no barcode here", not a guess.
"""

import numpy as np

BAR_X, BAR_Y, BAR_S = 64, 40, 8
GUARD0 = BAR_Y
FID = BAR_Y + 8
CRC = BAR_Y + 16
GUARD1 = BAR_Y + 24
NBLK = 32

GUARD = np.array([(i & 1) == 1 for i in range(NBLK)])


def _samples(frame, dx, dy, row_y):
    """Inner 6x6 of every block in one row → (32, 6, 6, 3) region means."""
    y0 = row_y + dy + 1
    out = np.empty(NBLK)
    for i in range(NBLK):
        x0 = BAR_X + dx + i * BAR_S + 1
        out[i] = frame[y0:y0 + 6, x0:x0 + 6].mean()
    return out


def _bits(frame, dx, dy, row_y):
    return _samples(frame, dx, dy, row_y) >= 128.0


def locate(frame):
    """Return (dx, dy, guard_score) for the best guard match."""
    h, w = frame.shape[:2]
    best = (-1.0, 0, 0)
    for dy in range(-8, 9):
        if GUARD1 + dy + 7 >= h:
            continue
        for dx in range(-8, 9):
            if BAR_X + dx + NBLK * BAR_S - 1 >= w:
                continue
            g0 = _bits(frame, dx, dy, GUARD0)
            g1 = _bits(frame, dx, dy, GUARD1)
            score = (g0 == GUARD).mean() * 0.5 + (g1 == GUARD).mean() * 0.5
            if score > best[0]:
                best = (score, dx, dy)
    return best[2], best[1], best[0]


def decode(frame, min_guard=0.94):
    """Decode one frame. Returns dict with ok/fid/crc16/guard."""
    dy, dx, score = locate(frame)
    if score < min_guard:
        return {"ok": False, "reason": "guard", "guard": score}
    fid_bits = _bits(frame, dx, dy, FID)
    crc_bits = _bits(frame, dx, dy, CRC)[:16]
    fid = 0
    for b in fid_bits:
        fid = (fid << 1) | int(b)
    crc16 = 0
    for b in crc_bits:
        crc16 = (crc16 << 1) | int(b)
    return {"ok": True, "fid": fid, "crc16": crc16, "guard": score, "dx": dx, "dy": dy}
