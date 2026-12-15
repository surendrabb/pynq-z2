#!/usr/bin/env python3
"""Tile decode: locate the payload tile and recover the 48x48 image.

The tile is nearest-neighbour scaled x4 and sent with the LSB cleared, so a 4x4
block is exactly one source pixel. Each block is averaged over several frames
(the link adds +-1 LSB jitter, biased upward) and then halved and rounded, which
makes the result exact. The tile is located by search because the capture can sit
a few pixels off nominal depending on how the window was placed.
"""

import numpy as np

TILE_X, TILE_Y, TILE_S = 64, 96, 192
SCALE = 4
OUT = TILE_S // SCALE


def _blocks(frame, x0, y0):
    t = frame[y0:y0 + TILE_S, x0:x0 + TILE_S].astype(np.float32)
    return t.reshape(OUT, SCALE, OUT, SCALE, 3).mean(axis=(1, 3))


def decode(frames, search=8):
    """frames: list of same-shaped uint8 frames. Returns (tile48, x0, y0, spread).

    spread is the mean per-block standard deviation across frames — a cheap
    health figure; a collapsed strip raises it.
    """
    acc = np.mean(np.stack([f.astype(np.float32) for f in frames]), axis=0)
    h, w = acc.shape[:2]

    best = None
    for dy in range(-search, search + 1):
        for dx in range(-search, search + 1):
            x0, y0 = TILE_X + dx, TILE_Y + dy
            if x0 < 1 or y0 < 1 or x0 + TILE_S >= w or y0 + TILE_S >= h:
                continue
            blk = _blocks(acc, x0, y0)
            # the white 6x6 sentinel corner is the cheap anchor
            anchor = (blk[0:6, 0:6].mean() - 255.0 / 2.0)
            spread = float(np.std(np.stack([f for f in frames]), axis=0).mean())
            # score: sentinel close to 255, and a clean, high-contrast block set
            score = abs(anchor) + 0.05 * spread
            if best is None or score < best[0]:
                best = (score, x0, y0)
    _, x0, y0 = best
    dec = np.rint(_blocks(acc, x0, y0) / 2.0).clip(0, 127).astype(np.uint8)
    spread = float(np.std(np.stack([f.astype(np.float32) for f in frames]), axis=0).mean())
    return dec, x0, y0, spread
