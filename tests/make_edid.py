#!/usr/bin/env python3
"""Build a DVI-only EDID with 1280x720@60 as its one preferred timing.

Needed because the HDMI splitter passes no DDC, so the GPU sees no EDID and
falls back to 1024x768. Loaded with drm.edid_firmware and paired with
video=HDMI-A-1:1280x720@60D. No CEA block on purpose: HDMI 1.3a 8.3.3 then makes
the source frame as DVI, which is what dvi2rgb decodes.

    python3 tests/make_edid.py edid-bench720.bin
"""

import struct
import sys


def dtd(x, y, refresh_hz, clock_khz):
    """18-byte DTD with CEA-861 style porches."""
    h_front, h_sync, h_back = 110, 40, 220
    v_front, v_sync, v_back = 5, 5, 20
    h_blank, v_blank = h_front + h_sync + h_back, v_front + v_sync + v_back
    h_active, v_active = x, y
    d = bytearray(18)
    struct.pack_into("<H", d, 0, clock_khz // 10)
    d[2] = h_active & 0xFF                  # horizontal active, low
    d[3] = h_blank & 0xFF                   # horizontal blanking, low
    d[4] = v_active & 0xFF                  # vertical active, low
    d[5] = v_blank & 0xFF                   # vertical blanking, low
    d[6] = h_front & 0xFF                   # h front porch, low
    d[7] = h_sync & 0xFF                    # h sync width, low
    d[8] = (v_front & 0x0F) << 4 | (v_sync & 0x0F)
    d[9] = ((h_front >> 8) & 0x03) << 6 | ((h_sync >> 8) & 0x03) << 4         | ((v_front >> 4) & 0x03) << 2 | ((v_sync >> 4) & 0x03)
    d[10] = ((h_active >> 8) & 0x0F) << 4 | ((v_active >> 8) & 0x0F)
    d[11] = ((h_blank >> 8) & 0x0F) << 4 | ((v_blank >> 8) & 0x0F)
    d[12] = 0                               # no digital separators
    d[13] = 0
    d[14] = 0
    d[15], d[16] = 0, 0
    d[17] = 0x1E                            # +H sync, +V sync
    return bytes(d)


def text_desc(tag, text):
    b = bytearray(18)
    b[3] = tag
    body = text.encode()[:13].ljust(13, b" ")
    b[4:17] = body
    b[17] = 0x0A
    return bytes(b)


def build():
    e = bytearray(128)
    e[0:8] = bytes.fromhex("00ffffffffffff00")
    e[8:10] = struct.pack(">H", (19 << 10) | (14 << 5) | 1)   # "DGI"
    e[10:12] = struct.pack("<H", 0x0720)
    e[12:16] = bytes(4)
    e[16], e[17] = 6, 30
    e[18], e[19] = 1, 4
    e[20] = 0xA1                                   # digital, 8 bpc, RGB 4:4:4
    e[21], e[22] = 50, 29
    e[23] = 0x78
    e[24:35] = bytes([0x0A] * 11)
    e[35] = 0x0E                                   # preferred timing = DTD 1
    e[38:54] = bytes(16)
    # also offer 1280x720@60 as a standard timing (aspect 16:9, 60 Hz)
    e[38] = (1280 // 8 - 31) | 0x80          # 0x81 = 1280
    e[39] = (2 << 6) | 0                     # ratio 16:9, refresh 60
    e[54:72] = dtd(1280, 720, 60, 74250)
    e[72:90] = text_desc(0xFC, "BENCH720")
    e[90:108] = text_desc(0x10, "")
    e[108:126] = text_desc(0x10, "")
    e[126] = 0
    e[127] = (-sum(e[:127])) & 0xFF
    return bytes(e)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "edid-bench720.bin"
    data = build()
    assert sum(data) % 256 == 0 and len(data) == 128
    with open(out, "wb") as fh:
        fh.write(data)
    print(f"wrote {out}: {len(data)} B, checksum {data[127]:#04x}, "
          f"clock {int.from_bytes(data[54:56], 'little') * 10} kHz")
