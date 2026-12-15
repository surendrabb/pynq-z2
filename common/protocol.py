"""Result packet, little-endian, 40 bytes on the wire.

The spec table totals 39 bytes with `pad u8[2]`, so the wire image was one byte
short of the advertised 40. The fix is a 3-byte pad; `SIZE` below is the single
source of truth and every implementation (Python, C header, C#) must assert it.

crc32 covers every byte before it, i.e. the first 36.
"""

import struct
import zlib

MAGIC = 0xD1A5
VERSION = 1
CHANNEL_A, CHANNEL_B, CHANNEL_C, CHANNEL_D = 1, 2, 3, 4
K = 5
N_CLASSES = 43

_LAYOUT = "<HBBIQBB5B5h3sI"
SIZE = struct.calcsize(_LAYOUT)
assert SIZE == 40, SIZE

STATUS_OK = 0
STATUS_FAULT = 1        # ground truth for logs; the voter ignores it


class Packet:
    __slots__ = ("channel_id", "frame_id", "t_send_ns", "status",
                 "class_ids", "logits_q")

    def __init__(self, channel_id, frame_id, t_send_ns, class_ids,
                 logits_q, status=STATUS_OK):
        if len(class_ids) != K or len(logits_q) != K:
            raise ValueError("expected %d classes and logits" % K)
        self.channel_id = channel_id
        self.frame_id = frame_id
        self.t_send_ns = t_send_ns
        self.status = status
        self.class_ids = list(class_ids)
        self.logits_q = list(logits_q)

    def encode(self):
        body = struct.pack(
            _LAYOUT[:-1], MAGIC, VERSION, self.channel_id, self.frame_id,
            self.t_send_ns, self.status, K, *self.class_ids, *self.logits_q,
            b"\x00\x00\x00")
        return body + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)

    @classmethod
    def decode(cls, buf):
        if len(buf) != SIZE:
            raise ValueError("bad length %d, expected %d" % (len(buf), SIZE))
        body, crc = buf[:-4], struct.unpack("<I", buf[-4:])[0]
        if zlib.crc32(body) & 0xFFFFFFFF != crc:
            raise ValueError("crc mismatch")
        (magic, version, chan, frame, ts, status, k,
         *rest) = struct.unpack(_LAYOUT[:-1], body)
        if magic != MAGIC:
            raise ValueError("bad magic 0x%04x" % magic)
        if version != VERSION:
            raise ValueError("bad version %d" % version)
        if k != K:
            raise ValueError("bad k %d" % k)
        class_ids = rest[:K]
        logits_q = rest[K:K + K]
        return cls(chan, frame, ts, class_ids, logits_q, status)

    def __eq__(self, other):
        return (self.channel_id, self.frame_id, self.t_send_ns, self.status,
                self.class_ids, self.logits_q) == (
                other.channel_id, other.frame_id, other.t_send_ns, other.status,
                other.class_ids, other.logits_q)

    def __repr__(self):
        return ("Packet(chan=%d frame=%d t=%d status=%d cls=%s logits=%s)"
                % (self.channel_id, self.frame_id, self.t_send_ns,
                   self.status, self.class_ids, self.logits_q))


def quantise_logit(value):
    """logit x 256, saturated to i16 — shared so every channel matches."""
    q = int(round(value * 256))
    return max(-32768, min(32767, q))
