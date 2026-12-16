#!/usr/bin/env python3
"""HDMI presenter for the cross-vendor voter bench.

Draws one 48x48 test frame per tick, scaled x4 with nearest neighbour, at a
fixed position, with a 32-bit frame_id barcode above it and a 4-colour
reference strip below. Logs frame_id,crc32 per frame so the capture side has
something to compare against.

Runs on the RTX 4080 output (HDMI-A-1) under GNOME/Wayland. The connector is
forced on via the kernel cmdline (video=HDMI-A-1:1280x720@60e) because the
eGPU riser carries no HPD; the desktop lays that output out at x=3840.

No dataset is needed yet: without --npy the frame content is derived
deterministically from frame_id, so capture can be proved bit-exact before the
models exist. Same code path, same checksum.
"""

import argparse
import faulthandler
import io
import os
import signal
import socket
import struct
import sys
import threading
import zlib

import numpy as np
import pygame

import heartbeat
import tile_sender

W, H = 1280, 720
TILE_X, TILE_Y, TILE_S = 64, 96, 192
BAR_X, BAR_Y, BAR_S = 64, 40, 8
BAR_GUARD0, BAR_FID, BAR_CRC, BAR_GUARD1 = BAR_Y, BAR_Y + 8, BAR_Y + 16, BAR_Y + 24
STRIP_X, STRIP_Y = 64, 300
STRIP_COLOURS = [(255, 255, 255), (128, 128, 128), (255, 0, 0), (0, 255, 0)]


class QuestReceiver(threading.Thread):
    """TCP sink for forwarded Quest passthrough frames (length-prefixed JPEG).

    Keeps the newest frame downscaled to 48x48 with nearest neighbour; the draw
    path then scales it x4 into the same 192 px tile the decoder already knows.
    """

    MAX_FRAME = 4 << 20

    def __init__(self, port):
        super().__init__(daemon=True)
        self.port = port
        self._tile = None
        self._seq = 0
        self._lock = threading.Lock()

    def tile(self):
        with self._lock:
            return None if self._tile is None else self._tile.copy()

    def received(self):
        with self._lock:
            return self._seq

    def run(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", self.port))
        srv.listen(1)
        print(f"quest receiver on {self.port}", flush=True)
        while True:
            conn, addr = srv.accept()
            print(f"quest source {addr[0]}:{addr[1]}", flush=True)
            try:
                while True:
                    head = self._recv(conn, 4)
                    if head is None:
                        break
                    (size,) = struct.unpack("<I", head)
                    if not 0 < size <= self.MAX_FRAME:
                        break
                    frame = self._recv(conn, size)
                    if frame is None:
                        break
                    surf = pygame.image.load(io.BytesIO(frame), "frame.jpg")
                    small = pygame.transform.scale(surf, (48, 48))
                    tile = np.ascontiguousarray(
                        pygame.surfarray.array3d(small).swapaxes(0, 1))
                    with self._lock:
                        self._tile = tile
                        self._seq += 1
            except OSError as exc:
                print(f"quest source error: {exc}", flush=True)
            finally:
                conn.close()
                print("quest source gone", flush=True)

    @staticmethod
    def _recv(conn, n):
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                return None
            buf += chunk
        return bytes(buf)


class ControlReceiver(threading.Thread):
    """Decision channel from the Pi monitor: `mode=high|low|static`.

    The only actuator available without touching the headset app is our own
    output: in `high` the tile feed (and the HDMI draw) is decimated so the board
    and the link get every Nth tick only. The barcode id keeps counting on the
    ticks that are drawn, so the far side sees gaps, not errors.
    """

    def __init__(self, port):
        super().__init__(daemon=True)
        self.port = port
        self._mode = "unknown"
        self._lock = threading.Lock()

    def mode(self):
        with self._lock:
            return self._mode

    def run(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", self.port))
        srv.listen(1)
        print(f"control on {self.port}", flush=True)
        while True:
            conn, addr = srv.accept()
            print(f"control source {addr[0]}:{addr[1]}", flush=True)
            buf = b""
            try:
                while True:
                    chunk = conn.recv(256)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line, buf = buf.split(b"\n", 1)
                        text = line.decode(errors="replace").strip()
                        if text.startswith("mode="):
                            with self._lock:
                                self._mode = text[5:]
                            print(f"control mode {self._mode}", flush=True)
            except OSError as exc:
                print(f"control error: {exc}", flush=True)
            finally:
                conn.close()
                print("control source gone", flush=True)


def synthetic(frame_id):
    rng = np.random.default_rng(frame_id)
    tile = rng.integers(0, 256, size=(48, 48, 3), dtype=np.uint8)
    # a bright corner makes rotation/mirroring visible at a glance
    tile[0:6, 0:6] = (255, 255, 255)
    return tile


def tile_from_npy(arr, frame_id):
    return arr[frame_id % len(arr)]


def payload_crc16(tile, frame_id):
    """16-bit check over the id and the (already halved) payload."""
    h = zlib.crc32(frame_id.to_bytes(4, "big") + np.ascontiguousarray(tile).tobytes())
    return h & 0xFFFF


def draw_bar_row(surf, y, bits):
    for i, bit in enumerate(bits):
        colour = (255, 255, 255) if bit else (0, 0, 0)
        pygame.draw.rect(surf, colour, (BAR_X + i * BAR_S, y, BAR_S, BAR_S))


def draw(surf, tile, frame_id, solid=None, stairs=False):
    w, h = surf.get_size()
    if stairs:
        bw = w // 16
        for i in range(16):
            v = i * 17
            pygame.draw.rect(surf, (v, v, v), (i * bw, 0, bw, h))
        return
    if solid is not None:
        surf.fill((solid, solid, solid))
        return
    surf.fill((0, 0, 0))

    py = pygame.surfarray
    # make_surface indexes [x][y][c]; tile is [row][col][c], so swap the axes or
    # every tile is blitted transposed (square tiles hide it).
    up = np.repeat(np.repeat(tile, 4, axis=0), 4, axis=1)
    big = py.make_surface(np.ascontiguousarray(up.swapaxes(0, 1)))
    surf.blit(big, (TILE_X, TILE_Y))

    pygame.draw.rect(surf, (255, 255, 255),
                     (TILE_X - 2, TILE_Y - 2, TILE_S + 4, TILE_S + 4), 2)

    # Barcode: alternating guard row, the frame id, a crc over id+payload, guard.
    # Guards give the decoder phase lock; the crc means a misread cannot pass
    # silently. 32 blocks wide, MSB first.
    guard = [(i & 1) == 1 for i in range(32)]
    fid_bits = [((frame_id >> (31 - i)) & 1) == 1 for i in range(32)]
    # crc over the *halved* tile: that is what the receiver reconstructs
    c16 = payload_crc16(tile >> 1, frame_id)
    crc_bits = [((c16 >> (15 - i)) & 1) == 1 if i < 16 else (i & 1) == 1
                for i in range(32)]
    draw_bar_row(surf, BAR_GUARD0, guard)
    draw_bar_row(surf, BAR_FID, fid_bits)
    draw_bar_row(surf, BAR_CRC, crc_bits)
    draw_bar_row(surf, BAR_GUARD1, guard)
    pygame.draw.rect(surf, (255, 255, 255),
                     (BAR_X - 2, BAR_GUARD0 - 2, 32 * BAR_S + 4, 4 * BAR_S + 4), 2)

    for i, c in enumerate(STRIP_COLOURS):
        pygame.draw.rect(surf, c, (STRIP_X + i * 20, STRIP_Y, 16, 16))


def main():
    faulthandler.register(signal.SIGUSR1, all_threads=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--npy", default=None, help="N x 48 x 48 x 3 uint8 array")
    ap.add_argument("--start", type=int, default=0)
    ap.add_argument("--count", type=int, default=600)
    ap.add_argument("--fps", type=float, default=60.0)
    ap.add_argument("--x", type=int, default=3840, help="window x on the layout")
    ap.add_argument("--y", type=int, default=0)
    ap.add_argument("--solid", type=int, default=None,
                    help="fill the window with this grey level instead of drawing")
    ap.add_argument("--stairs", action="store_true",
                    help="draw 16 vertical grey bands at 0,17,...,255")
    ap.add_argument("--size", default="1280x720", help="window WxH, e.g. 640x480")
    ap.add_argument("--hold", action="store_true",
                    help="draw one frame then idle, pumping events, until killed")
    ap.add_argument("--quest", action="store_true",
                    help="tile content comes from forwarded Quest passthrough "
                         "frames on --quest-port instead of the dataset; runs "
                         "until killed")
    ap.add_argument("--quest-port", type=int, default=9201)
    ap.add_argument("--net-tile", metavar="HOST:PORT",
                    help="also feed the drawn tile to a board over TCP (channel C "
                         "without an HDMI receiver)")
    ap.add_argument("--dump-every", type=int, default=0,
                    help="save the composed 1280x720 surface every Nth drawn frame")
    ap.add_argument("--dump-dir", default="/tmp/presenter")
    ap.add_argument("--control", type=int, default=0,
                    help="TCP port for monitor decisions; mode=high decimates the feed")
    ap.add_argument("--step2", action="store_true",
                    help="draw levels doubled and even (7-bit payload); the "
                         "decoder averages each 4x4 block and halves it, which "
                         "cancels the link's +-1 LSB jitter")
    args = ap.parse_args()

    if args.x is None:
        args.x = 3840
    os.environ.setdefault("SDL_VIDEO_WINDOW_POS", f"{args.x},{args.y}")

    arr = np.load(args.npy) if args.npy else None

    quest = None
    if args.quest:
        quest = QuestReceiver(args.quest_port)
        quest.start()

    control = None
    if args.control:
        control = ControlReceiver(args.control)
        control.start()

    hb = heartbeat.Heartbeat("101", "presenter",
                             lambda: {"fid": fid, "mode": control.mode() if control else "-",
                                      "sent": feed.sent if feed else 0})
    hb.start()

    feed = None
    if args.net_tile:
        feed_host, _, feed_port = args.net_tile.rpartition(":")
        feed = tile_sender.TileSender(feed_host, int(feed_port))
        feed.start()

    w, h = (int(v) for v in args.size.lower().split("x"))
    pygame.init()
    surf = pygame.display.set_mode((w, h), pygame.NOFRAME)
    pygame.display.set_caption("gtsrb-bench")
    clock = pygame.time.Clock()
    print("frame_id,crc32,crc16", flush=True)

    fid = args.start
    end = args.start + args.count
    while args.quest or fid < end:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT or (
                ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE
            ):
                return 0
        if control is not None and control.mode() == "high" and fid % 2:
            # degraded: skip every second tick entirely (no draw, no feed)
            fid += 1
            clock.tick(args.fps)
            continue
        if quest is not None:
            tile = quest.tile()
            if tile is None:
                tile = synthetic(fid)
        else:
            tile = tile_from_npy(arr, fid) if arr is not None else synthetic(fid)
        if args.step2:
            # LSB cleared == doubled halved level, and never clips at 255
            tile = tile & 0xFE
        draw(surf, tile, fid, args.solid, args.stairs)
        pygame.display.flip()
        if feed is not None:
            feed.offer(fid, tile)
        if args.dump_every and fid % args.dump_every == 0:
            os.makedirs(args.dump_dir, exist_ok=True)
            pygame.image.save(surf, os.path.join(args.dump_dir, f"d{fid:05d}.png"))
        print(f"{fid},{zlib.crc32(tile.tobytes()) & 0xFFFFFFFF},"
              f"{payload_crc16(tile >> 1, fid)}", flush=True)
        fid += 1
        clock.tick(args.fps)
        if args.hold and not args.quest and fid >= end:
            # keep the frame up indefinitely: a long tick() starves event
            # pumping and GNOME paints an "Is Not Responding" dialog over it
            while True:
                for ev in pygame.event.get():
                    if ev.type == pygame.QUIT:
                        return 0
                clock.tick(30)

    if feed is not None:
        feed.stop()
        print("tile feed sent=%d errors=%d" % (feed.sent, feed.errors), flush=True)
    pygame.quit()


if __name__ == "__main__":
    sys.exit(main())
