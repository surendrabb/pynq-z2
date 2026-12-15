# Handoff — Quest passthrough stream (2026-12-15)

Read `quest/STREAM.md` and `passthrough/README.md` first; they carry the
protocol and the bring-up order. This file is state, not design.

## What works, verified

- Quest 3 (Horizon OS v210, `192.168.8.35`) runs `com.ieee.bench.passthroughstream`
  and streams 1280×720 JPEG at ~6 fps over UDP 9100 with 0 dropped frames.
- PC receiver reassembles, keeps `latest.jpg`, and forwards over the bench NIC to
  the Pi sink (`9200`) and the bench2 presenter (`9201`).
- Pi receives and writes frames: verified, 1800+ frames, valid JPEGs.
- Bench2 composites them into the 192×192 tile slot with the barcode and colour
  strip; composed frames verified visually in `/tmp/presenter` dumps.
- `.101` enables HDMI-1 at a mode and drives it once HPD is present.

## What does not work

`pynq1`/`pynq2` HDMI **in** never locks against `.101` (RTX 4070, native HDMI).
`configure()` times out after ~40 s with `No incoming video signal detected` and
the process often dies with `Bus error`. Root cause: the Z2 has **no HDMI
receiver chip** — `dvi2rgb` is a DVI-only core, and NVIDIA frames as HDMI.

Software was exhausted: DVI-only 128-byte base EDID (no CEA block) installed via
`drm.edid_firmware`, plus `video=HDMI-A-1:640x480@60D`. EDID loads and 640x480
reaches the DRM mode list, but mutter exposes only its single synthesised mode
(`1280x960@60`) and refuses 640x480 via `gdctl`, so the forced mode never
survives. Still no lock.

## Current bench state

- `.101` boots with the EDID override and `video=...D`; revert commands are in
  `quest/STREAM.md`.
- `pynq2` (`.103`) has the cable and the bench scripts in `/home/xilinx/bench`,
  because `pynq1`'s HDMI IN is suspect (HPD never reached `.101` from it; worked
  instantly on `pynq2`). Roles are defined by the cable — decide whether to keep
  `pynq2` as channel C or move back after the adapter arrives.
- Board processes wedge after a few attempts; power-cycle, don't retry.
- The Quest app and the PC receiver may still be running; `passthrough/stop_all.sh`
  stops everything.

## Next actions

1. **Hardware (in progress):** powered HDMI splitter bought. Wire GPU → splitter
   IN, OUT1 → board HDMI IN, OUT2 → monitor, power the splitter. Then the usual
   order: board `hold` → `enable_host_output.sh` → presenter → `start_quest.sh`
   → board `capture`, and this time expect a lock.
2. **Ethernet hedge (agreed, not started):** PS-side receive into a CMA buffer
   that `channel_c.py` reads, removing HDMI IN entirely. Roughly: TCP/UDP server
   on the board, decode or take raw 48×48 payload, write into the contiguous
   numpy/CMA buffer, reuse the existing decode + model + packet path. Keeps the
   channel networked rather than captured — note that for the paper's framing.
3. Only after a real decode: fault hooks (drop/stale/delay), `adb_manager.py`
   wiring, `config.yaml` entries, `collector.py` records.

## Traps that cost time today

- `pynq` is a source tree: every board run needs `PYTHONPATH=/home/xilinx`.
- Order matters: HPD (board) before mode (host), else mutter has no connector.
- Guardian dialog, lock screen and sleep all block launches; use
  `com.oculus.vrpowermanager.prox_close` and dismiss the keyguard.
- Forwarder must retry each sink independently (fixed) — one live sink masked a
  dead one and starved the presenter.
- `.101` host keys: `SHA256:QHeMUJ1iuTducyydl8t9R+23CTxTEpz7uH5YttH/uBY`,
  boards share `SHA256:dhJ3JZQRqeE5qv6ZQiMIyGhcLpOS1QXuPbQdJ6V8vwU`.

## Honest status for the paper

Every hop is proven except the board capture. The 720p→48×48 downscale is not
bit-exact like the HDMI presenter path, so the metric for this channel is decode
success rate, not CRC equality. Stream rate is 6 fps against a 10 Hz tick —
~40 % repeated frames; run at 6–7 Hz or record the repeats.
