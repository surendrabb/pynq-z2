#!/usr/bin/env python3
"""Tile decode: locate the payload tile and recover the 48x48 image.

The tile is nearest-neighbour scaled x4 and sent with the LSB cleared, so a 4x4
block is exactly one source pixel. Each block is averaged over several frames
(the link adds +-1 LSB jitter, biased upward) and then halved and rounded, which
makes the result exact. The tile is located by search because the capture can sit
a few pixels off nominal depending on how the window was placed.

Only a cropped window around the nominal position is searched, and the frame
stack is collapsed once, because both used to dominate the tick on the 512 MB
board.
"""

import numpy as np

TILE_X, TILE_Y, TILE_S = 64, 96, 192
SCALE = 4
OUT = TILE_S // SCALE


def _blocks(win, x0, y0):
    t = win[y0:y0 + TILE_S, x0:x0 + TILE_S]
    return t.reshape(OUT, SCALE, OUT, SCALE, 3).mean(axis=(1, 3))


def decode(frames, search=8, at=None):
    """frames: list of same-shaped uint8 frames. Returns (tile48, x0, y0, spread).

    spread is the mean per-block standard deviation across frames — a cheap
    health figure; a collapsed strip raises it.
    """
    stack = np.stack([f.astype(np.float32) for f in frames])
    acc = stack.mean(axis=0)
    spread = float(stack.std(axis=0).mean()) if len(frames) > 1 else 0.0
    del stack

    h, w = acc.shape[:2]

    if at is not None:
        # anchored: the caller already located the frame (barcode), and the tile
        # moves with it, so do not wander off the 4-px block grid
        ax, ay = at
        blk = _blocks(acc, ax, ay)
        dec = np.rint(blk / 2.0).clip(0, 127).astype(np.uint8)
        return dec, ax, ay, spread

    left = max(1, TILE_X - search)
    top = max(1, TILE_Y - search)
    win = acc[top:min(h - 1, TILE_Y + search + TILE_S),
              left:min(w - 1, TILE_X + search + TILE_S)]

    best = None
    for dy in range(0, win.shape[0] - TILE_S + 1):
        for dx in range(0, win.shape[1] - TILE_S + 1):
            blk = _blocks(win, dx, dy)
            # sentinel corner bright AND the block set contrasty: an empty black
            # region is dark with no contrast, the tile is bright with plenty
            score = -(float(blk[0:6, 0:6].mean()) + 2.0 * float(blk.std()))
            if best is None or score < best[0]:
                best = (score, dx, dy)

    _, dx, dy = best
    dec = np.rint(_blocks(win, dx, dy) / 2.0).clip(0, 127).astype(np.uint8)
    return dec, left + dx, top + dy, spread
