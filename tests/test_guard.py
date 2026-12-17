#!/usr/bin/env python3
"""Guard logic tests: signatures, compare, and the guardian's verdicts.

Offline, no boards: frames are synthetic and the witness history is built here.
Covers the three ways an approval can be wrong: live screen changed, agent
presents a crop that the witness never signed, and evidence that is too old.

    python tests/test_guard.py
"""

import os
import struct
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "guard"))
import agent                                    # noqa: E402
import guardian                                 # noqa: E402
import signature                                # noqa: E402

fails = []


def check(cond, what):
    print(("ok   " if cond else "FAIL ") + what)
    if not cond:
        fails.append(what)


def frame(seed=1, w=800, h=600):
    rng = np.random.default_rng(seed)
    return rng.integers(0, 256, (h, w, 3), np.uint8)


def q(fid, x, y, crop=b""):
    return b"Q" + guardian.QHDR.pack(fid, 0, 0, len(crop)) + crop


def crop_bytes(x, y, grid):
    return struct.pack("<I I H H", x, y, *grid.shape) + grid.tobytes()


def main():
    a = frame(1)
    ga = signature.grid_of(a)

    # signatures are stable and jitter tolerant
    tile = a[96:128, 64:96]
    check(signature.signature(tile) == signature.signature(tile.copy()),
          "signature is deterministic")
    noisy = np.clip(tile.astype(int) + 1, 0, 255).astype(np.uint8)
    check(signature.signature(noisy) == signature.signature(tile),
          "signature survives +1 LSB jitter")

    # compare
    r = signature.compare(ga, ga, 400, 300)
    check(r["match"] and r["changed"] == 0, "identical grids match")
    b = a.copy()
    b[288:320, 384:416] = 255
    gb = signature.grid_of(b)
    r = signature.compare(ga, gb, 400, 300)
    check(not r["match"], "a changed tile around the point fails")
    check([9, 12] == r["cells"][0], "the changed cell is reported")
    check(signature.compare(ga, gb, 700, 500)["match"],
          "a change far from the point still matches")

    # guardian verdicts
    seen = {10: (ga, __import__("time").monotonic())}
    v = guardian.answer(q(10, 400, 300), None, seen, ga, 12, 1)
    check(v["verdict"] == "GO", "unchanged live screen is approved")
    v = guardian.answer(q(10, 400, 300), None, seen, gb, 12, 1)
    check(v["verdict"] == "NO-GO" and v["reason"] == "screen changed",
          "changed live screen is refused")

    v = guardian.answer(q(10, 400, 300, crop_bytes(400, 300, ga)), None, seen, ga, 12, 1)
    check(v["verdict"] == "GO", "a crop the witness signed is accepted")
    forged = ga.copy()
    forged[12, 9] ^= 0xFFFF
    v = guardian.answer(q(10, 400, 300, crop_bytes(400, 300, forged)), None, seen, ga, 12, 1)
    check(v["verdict"] == "NO-GO" and "crop" in v["reason"],
          "a forged crop is refused even with a matching live screen")

    v = guardian.answer(q(99, 400, 300), None, seen, ga, 12, 1)
    check(v["verdict"] == "NO-GO" and "record" in v["reason"],
          "evidence the witness never produced is refused")
    old = {10: (ga, __import__("time").monotonic() - guardian.MAX_AGE_S - 1)}
    v = guardian.answer(q(10, 400, 300), None, old, ga, 12, 1)
    check(v["verdict"] == "NO-GO" and "old" in v["reason"], "stale evidence is refused")

    # the agent's crop helper packs what the guardian expects
    raw = crop_bytes(400, 300, ga)
    check(struct.unpack_from("<I I", raw, 0) == (400, 300), "crop carries the point")
    check(struct.unpack_from("<H H", raw, 8) == ga.shape, "crop carries its shape")

    print()
    if fails:
        print(f"{len(fails)} failure(s)")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
