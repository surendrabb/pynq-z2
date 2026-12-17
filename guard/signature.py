#!/usr/bin/env python3
"""Tile signatures: the shared vocabulary of the guard.

The screen is cut into a fixed grid of 32x32 tiles and every tile is reduced to a
16-bit signature. Signatures travel between the two boards and are never produced
by the agent, so a compromised agent cannot forge them.

Signature = crc16 of the horizontal and vertical gradients of the tile downscaled
to 8x8. Using gradients rather than absolute values makes it invariant to a
uniform level shift, which is exactly what the link's +-1 LSB jitter and a
brightness change are; a 16-bit value keeps accidental collisions rare for the
3x3-tile compare.

Grid: 40 columns x 23 rows covers 1280x736, which contains 800x600 and 1280x720.
"""

import zlib

import numpy as np

TILE = 32
DOWN = 8
COLS, ROWS = 40, 23


def signature(tile: np.ndarray) -> int:
    """16-bit signature of one 32x32x3 tile."""
    small = tile.reshape(DOWN, TILE // DOWN, DOWN, TILE // DOWN, 3).mean(axis=(1, 3))
    # gradients, not levels: a uniform +-1 shift then cannot flip the signature
    hrow = small[:, :-1] > small[:, 1:]          # 8 x 7
    vcol = small[:-1, :] > small[1:, :]          # 7 x 8
    return zlib.crc32(np.packbits(hrow).tobytes() +
                      np.packbits(vcol).tobytes()) & 0xFFFF


def grid_of(frame: np.ndarray) -> np.ndarray:
    """(ROWS, COLS) uint16 signature grid. Crops what fits, pads the rest."""
    h, w = frame.shape[:2]
    out = np.zeros((ROWS, COLS), np.uint16)
    for r in range(ROWS):
        y = r * TILE
        if y + TILE > h:
            break
        for c in range(COLS):
            x = c * TILE
            if x + TILE > w:
                break
            out[r, c] = signature(frame[y:y + TILE, x:x + TILE])
    return out


def cell(x: int, y: int) -> tuple[int, int]:
    return y // TILE, x // TILE


def compare(seen: np.ndarray, live: np.ndarray, x: int, y: int, radius: int = 1) -> dict:
    """Compare the tiles around a click point between what was seen and what is live.

    Returns dict(match, changed, total, cells) — `match` only when every compared
    tile agrees, so one swapped button fails the verdict.
    """
    r, c = cell(x, y)
    changed, total, cells = 0, 0, []
    for rr in range(max(0, r - radius), min(ROWS, r + radius + 1)):
        for cc in range(max(0, c - radius), min(COLS, c + radius + 1)):
            total += 1
            if int(seen[rr, cc]) != int(live[rr, cc]):
                changed += 1
                cells.append([int(rr), int(cc)])
    return {"match": changed == 0, "changed": changed, "total": total,
            "cells": cells}
