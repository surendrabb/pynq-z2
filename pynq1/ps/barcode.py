#!/usr/bin/env python3
"""Barcode decode for the frame id and payload crc.

Layout matches linux/hdmi_presenter.py: four 8x8 rows of 32 blocks at x=64 and
y=40, 48, 56, 64 — alternating guard, frame id (MSB first), crc16 (MSB first,
upper 16 blocks), alternating guard. Each block is averaged over its inner 6x6
and thresholded at 128, the same jitter treatment the tile gets.

The strip is located by scoring the guard rows, coarsely then refined, so a
placement error of several pixels does not matter. A bad guard score means
"no barcode here" rather than a guess.
"""

import numpy as np

BAR_X, BAR_Y, BAR_S = 64, 40, 8
GUARD0 = BAR_Y
FID = BAR_Y + 8
CRC = BAR_Y + 16
GUARD1 = BAR_Y + 24
NBLK = 32
WIDTH = NBLK * BAR_S

GUARD = np.array([(i & 1) == 1 for i in range(NBLK)])


def _row_means(frame, x0, y0):
    """Per-block means for one 8px row, inner 6x6 only."""
    reg = frame[y0 + 1:y0 + 7, x0:x0 + WIDTH].mean(axis=2)     # (6, 256)
    return reg.mean(axis=0).reshape(NBLK, BAR_S).mean(axis=1)  # (32,)


def _row_bits(frame, x0, y0):
    return _row_means(frame, x0, y0) >= 128.0


def _score(frame, x0, dy):
    """Mean agreement of BOTH guard rows.

    One guard alone is not selective: the white frame line the presenter draws
    above the barcode scores a perfect guard on its own and used to capture the
    search. Two guard rows 24 px apart cannot both be faked by a single line.
    """
    g0 = _row_bits(frame, x0, GUARD0 + dy)
    g1 = _row_bits(frame, x0, GUARD1 + dy)
    return 0.5 * float((g0 == GUARD).mean()) + 0.5 * float((g1 == GUARD).mean())


def locate(frame):
    """Return (dy, dx, guard_score).

    The guard row is 8 px tall and the sampler uses the inner 6 rows, so every
    offset within +-3 scores the same 1.0 — a plateau, not a peak. Taking the
    first hit therefore reads the id and crc up to 3 px off (into the adjacent
    guard row). The plateau centre is the real row, so candidates within a
    tolerance of the best score are collected and their median is used.
    """
    h, w = frame.shape[:2]
    scored = []
    best = -1.0
    for dy in range(-8, 9):
        if GUARD1 + dy + 7 >= h or GUARD0 + dy < 1:
            continue
        for dx in range(-8, 9):
            if BAR_X + dx + WIDTH >= w or BAR_X + dx < 1:
                continue
            s = _score(frame, BAR_X + dx, dy)
            scored.append((s, dx, dy))
            if s > best:
                best = s

    near = [(dx, dy) for s, dx, dy in scored if s >= best - 0.02]
    dy = int(round(float(np.median([n[1] for n in near]))))
    dx = int(round(float(np.median([n[0] for n in near]))))
    return dy, dx, best


def decode(frame, min_guard=0.94):
    """Decode one frame. Returns dict with ok/fid/crc16/guard."""
    dy, dx, score = locate(frame)
    if score < min_guard:
        return {"ok": False, "reason": "guard", "guard": score}
    x0 = BAR_X + dx
    fid_bits = _row_bits(frame, x0, FID + dy)
    crc_bits = _row_bits(frame, x0, CRC + dy)[:16]
    fid = 0
    for b in fid_bits:
        fid = (fid << 1) | int(b)
    crc16 = 0
    for b in crc_bits:
        crc16 = (crc16 << 1) | int(b)
    return {"ok": True, "fid": fid, "crc16": crc16, "guard": score, "dx": dx, "dy": dy}
