#!/usr/bin/env python3
"""Channel C model interface.

The real kernel is the HLS `tinycnn` IP; until that overlay exists this exposes
the same call shape plus a deterministic stub, so the transport, timing and
packet path can be exercised and measured now and swapped later without touching
channel_c.
"""

import hashlib

import numpy as np

N_CLASSES = 43


class StubModel:
    """Deterministic pseudo-inference: stable per tile, no hardware.

    Not accurate — it exists so packet/timing paths run before the kernel does.
    Logits land in a plausible range so the quantiser and voter see real data.
    """

    name = "stub"

    def infer(self, tile48):
        h = hashlib.sha256(np.ascontiguousarray(tile48).tobytes()).digest()
        rng = np.random.default_rng(int.from_bytes(h[:8], "little"))
        logits = rng.normal(0.0, 4.0, size=N_CLASSES)
        logits[int.from_bytes(h[8:12], "little") % N_CLASSES] += 12.0
        return logits

    def latency_cycles(self):
        return 0


class HlsModel:
    """The real path: drive the tinycnn IP through its AXI-Lite control register.

    Buffer handling and the register map come with the HLS IP; the shape here is
    fixed so channel_c does not change when it lands.
    """

    name = "hls"

    def __init__(self, ip):
        self.ip = ip

    def infer(self, tile48):
        raise NotImplementedError("tinycnn overlay not built yet")

    def latency_cycles(self):
        return int(self.ip.read(0x10))
