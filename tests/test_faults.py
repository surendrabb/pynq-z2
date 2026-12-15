#!/usr/bin/env python3
"""Fault library tests. Packet faults on real packets; model faults on numpy
stand-ins that mimic the torch API they touch."""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "common"))

import faults as F
import protocol as P


def pkt(fid, cls=3):
    return P.Packet(P.CHANNEL_A, fid, 1234, [cls, 1, 2, 3, 4], [-1, -2, -3, -4, -5])


# --- packet layer
f = F.PacketFaults()
prev = pkt(9, cls=7)

assert f.apply(pkt(10), prev, 10)[0].class_ids[0] == 3, "baseline passes through"

f.arm_drop(11, 11)
assert f.apply(pkt(11), prev, 11)[0] is None, "drop"
assert f.apply(pkt(12), prev, 12)[0] is not None, "drop expires"

f.arm_delay(13, 14, 250)
assert f.apply(pkt(13), prev, 13)[1] == 250, "delay armed"
assert f.apply(pkt(15), prev, 15)[1] == 0, "delay expires"

f.clear()
f.arm_stale(20, 20)
p, _ = f.apply(pkt(20), prev, 20)
assert p.class_ids[0] == 7 and p.frame_id == 20, "stale copies content, keeps id"

f.clear()
f.arm_forge(30, 30, class_id=41, logit=9.0)
p, _ = f.apply(pkt(30), prev, 30)
assert p.class_ids[0] == 41, "forge puts the wrong class first"
assert len(p.class_ids) == 5 and len(set(p.class_ids)) == 5, "forge stays unique"
assert p.logits_q[0] == int(9.0 * 256), "forge logit"

f.clear()
f.arm_stale(40, 40)
assert f.apply(pkt(40), None, 40)[0] is None, "stale with no previous drops"
try:
    f.arm_delay(5, 4, 10)
    raise AssertionError("bad window accepted")
except ValueError:
    pass
assert f.describe(30) == [] and F.PacketFaults().describe(0) == []

# --- model layer against a numpy stand-in
state = {"conv1.weight": np.arange(8, dtype=np.float32).reshape(2, 4)}
before = state["conv1.weight"].copy()
restore = F.weight_bitflip(state, "conv1.weight", 3, 0)
assert not np.array_equal(state["conv1.weight"], before), "bit flip changed the weight"
restore()
assert np.array_equal(state["conv1.weight"], before), "restore is exact"

try:
    F.weight_bitflip(state, "nope", 0, 0)
    raise AssertionError("missing layer accepted")
except KeyError:
    pass

act = np.full(4, 2.0, dtype=np.float32)
r = F.act_bitflip(act, 1, 1)
assert act[1] != 2.0, "activation flip"
r()
assert act[1] == 2.0, "activation restore"

t = np.array([4.0, 8.0], dtype=np.float32)
assert np.array_equal(F.systematic_op(t.copy(), "half"), np.array([2.0, 4.0], dtype=np.float32))
assert np.allclose(F.systematic_op(np.zeros(2, dtype=np.float32), "offset"), 0.05)

print("OK: drop, delay, stale, forge, windows, model flips, systematic ops")
