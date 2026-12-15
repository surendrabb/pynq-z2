"""Fault injection, shared by channels A and B (spec 4.1).

Two layers:

* packet faults — delay, drop, stale, forged. Pure data, no framework, tested.
* model faults — weight/activation bit flips and systematic operator error. These
  need a live model; they are written against the small part of the torch API
  they actually use (state_dict entries and forward hooks) so they can be tested
  with stand-ins and used unchanged on real models.

A fault is armed for a frame window and then expires, so the scheduler can drive
one injection per run without leaving residue.
"""

import copy
import random

# ---------------------------------------------------------------- packet faults


class PacketFaults:
    """Arm packet-layer faults for a frame window."""

    def __init__(self, rng=None):
        self.rng = rng or random.Random(0)
        self._window = {}          # kind -> (first_frame, last_frame, params)

    def _arm(self, kind, first, last, **params):
        if last < first:
            raise ValueError("window ends before it starts")
        self._window[kind] = (first, last, params)

    def arm_delay(self, first, last, ms):
        self._arm("delay", first, last, ms=int(ms))

    def arm_drop(self, first, last):
        self._arm("drop", first, last)

    def arm_stale(self, first, last):
        self._arm("stale", first, last)

    def arm_forge(self, first, last, class_id, logit=8.0):
        self._arm("forge", first, last, class_id=int(class_id), logit=float(logit))

    def clear(self):
        self._window.clear()

    def active(self, kind, frame_id):
        w = self._window.get(kind)
        return bool(w) and w[0] <= frame_id <= w[1]

    def apply(self, packet, last_packet, frame_id):
        """Return (packet or None, delay_ms). None means drop."""
        delay = 0

        w = self._window.get("delay")
        if w and w[0] <= frame_id <= w[1]:
            delay = w[2]["ms"]

        if self.active("drop", frame_id):
            return None, delay

        if self.active("stale", frame_id):
            if last_packet is None:            # nothing to repeat
                return None, delay
            packet = copy.deepcopy(last_packet)
            packet.frame_id = frame_id          # keeps it plausible, wrong content

        if self.active("forge", frame_id):
            p = self._window["forge"][2]
            packet = copy.deepcopy(packet)
            ids = [p["class_id"]]
            for c in packet.class_ids:
                if c not in ids:
                    ids.append(c)
            nxt = 0
            while len(ids) < 5:                 # fill from unused classes
                if nxt not in ids:
                    ids.append(nxt)
                nxt += 1
            packet.class_ids = ids[:5]
            packet.logits_q = [int(p["logit"] * 256)] + list(packet.logits_q[1:])

        return packet, delay

    def describe(self, frame_id):
        return sorted(k for k in self._window
                      if self._window[k][0] <= frame_id <= self._window[k][1])


# ---------------------------------------------------------------- model faults


def _flat(state, layer):
    if layer not in state:
        raise KeyError("layer %r not in state dict" % layer)
    return state[layer]


def weight_bitflip(state, layer, index, bit):
    """Flip one bit of one weight and return a restore callable."""
    t = _flat(state, layer)
    flat = t.reshape(-1)
    old = flat[index].item() if hasattr(flat[index], "item") else flat[index]
    flipped = _flip_value(old, bit)
    _set(flat, index, flipped, t)
    return lambda: _set(flat, index, old, t)


def act_bitflip(tensor, layer_index, bit):
    """Flip one bit of an activation tensor in place; returns restore callable."""
    flat = tensor.reshape(-1)
    old = flat[layer_index].item() if hasattr(flat[layer_index], "item") else flat[layer_index]
    flipped = _flip_value(old, bit)
    _set(flat, layer_index, flipped, tensor)
    return lambda: _set(flat, layer_index, old, tensor)


def systematic_op(tensor, kind):
    """Persistent, backend-only perturbation of one output for a window.

    'half' halves the tensor, 'offset' adds one LSB-ish epsilon, 'truncate'
    clears the low mantissa-ish bits. Wrong on purpose and the same every frame,
    so it is a systematic error rather than noise.
    """
    if kind == "half":
        tensor *= 0.5
    elif kind == "offset":
        tensor += 0.05
    elif kind == "truncate":
        if hasattr(tensor, "trunc"):
            tensor.trunc_()
        else:
            import numpy as np
            np.trunc(tensor, out=tensor)
    else:
        raise ValueError("unknown systematic_op %r" % kind)
    return tensor


def _flip_value(value, bit):
    """Flip a given bit of a float's IEEE-754 image (float32)."""
    import struct
    raw = struct.unpack("<I", struct.pack("<f", float(value)))[0] ^ (1 << bit)
    return struct.unpack("<f", struct.pack("<I", raw))[0]


def _set(container, index, value, owner):
    """Assign into a tensor or a numpy array in a way both accept."""
    elem = container[index]
    if hasattr(elem, "copy_"):
        elem.copy_(value)
    elif hasattr(elem, "fill"):
        elem.fill(value)
    else:
        container[index] = value
    if hasattr(owner, "__setitem__") and not hasattr(container, "copy_"):
        container[index] = value
