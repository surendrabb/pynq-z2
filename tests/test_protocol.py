#!/usr/bin/env python3
"""Round-trip and cross-language layout test for common/protocol.py.

Emits tests/golden_packet.hex so the C and C# implementations can be checked
against the same bytes. Run: python3 tests/test_protocol.py
"""

import os
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "common"))

import protocol as P


def check(cond, msg):
    if not cond:
        raise AssertionError(msg)


def main():
    check(P.SIZE == 40, "packet must be 40 bytes, got %d" % P.SIZE)

    pkt = P.Packet(P.CHANNEL_C, 0x0BADC0DE, 1_700_000_000_000_000_000,
                   [3, 11, 42, 0, 7], [-32768, -1, 0, 256, 32767],
                   status=P.STATUS_FAULT)
    buf = pkt.encode()
    check(len(buf) == 40, "encode length")
    check(P.Packet.decode(buf) == pkt, "round trip")

    # byte layout spot checks
    check(buf[0:2] == b"\xa5\xd1", "magic little-endian")
    check(buf[2] == 1 and buf[3] == P.CHANNEL_C, "version/channel")
    check(buf[16] == P.STATUS_FAULT and buf[17] == 5, "status/k")
    check(buf[33:36] == b"\x00\x00\x00", "3-byte pad")
    check(buf[36:] == zlib.crc32(buf[:36]).to_bytes(4, "little"), "crc placement")

    # corruption must be caught
    bad = bytearray(buf)
    bad[20] ^= 0x01
    try:
        P.Packet.decode(bytes(bad))
        raise AssertionError("corrupt packet decoded")
    except ValueError as exc:
        check("crc" in str(exc), "expected crc complaint, got %s" % exc)

    # short/long length rejected
    for n in (39, 41):
        try:
            P.Packet.decode(buf[:n] + b"\x00" * (n - len(buf)))
            raise AssertionError("length %d accepted" % n)
        except ValueError as exc:
            check("length" in str(exc), "expected length complaint")

    check(P.quantise_logit(1.5) == 384, "quantise")
    check(P.quantise_logit(-1.5) == -384, "quantise negative")
    check(P.quantise_logit(1000.0) == 32767, "quantise saturates high")
    check(P.quantise_logit(-1000.0) == -32768, "quantise saturates low")

    with open(os.path.join(os.path.dirname(__file__), "golden_packet.hex"), "w") as fh:
        fh.write(buf.hex() + "\n")

    print("OK: 40 bytes, round trip, crc, length guards, quantise")
    print("golden:", buf.hex())


if __name__ == "__main__":
    main()
