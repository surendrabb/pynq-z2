# Handoff — Quest passthrough stream (2026-12-15)

Read `quest/STREAM.md` and `passthrough/README.md` first; they carry the
protocol and the bring-up order. This file is state, not design.

## What works, verified

- **USB head (2026-12-16):** app dials 127.0.0.1 over `adb reverse tcp:9100`,
  frames arrive at 6 fps, chain runs end to end, stall recovery verified by
  force-stop. `win/start_usb_chain.cmd` is the launcher; `.101` and `.103`
  unchanged. Wi-Fi UDP remains the fallback.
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
Re-verified 2026-12-16 with the fake-EDID hack reverted: connector enabled, 720p
and 1080p full range, still `No incoming video signal detected`.
`configure()` times out after ~40 s with `No incoming video signal detected` and
the process often dies with `Bus error`. Root cause: the Z2 has **no HDMI
receiver chip** — `dvi2rgb` is a DVI-only core, and NVIDIA frames as HDMI.

Channel C is therefore served over Ethernet now (see `quest/STREAM.md`) and gated
at 1000/1000. Hardware and IP-level options are in "Next actions".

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

1. **Ethernet path: DONE and gated** (2026-12-16). Presenter `--net-tile` →
   board `channel_c.py --net`; 1000/1000 tiles, 0 faults. See `quest/STREAM.md`.
   Nothing further needed here except the fault hooks.
2. **Hardware:** splitter arrives 17 Dec. Wire GPU → splitter IN, OUT1 → board
   IN, OUT2 → monitor. Order: board `hold` → connector `enabled` → mode 720p
   full → presenter → `capture`. The splitter fixes the clock-sync half only;
   DVI framing still needs the HDMI→DVI adapter (HDMI 1.3a §8.3.3, PYNQ #475).
   Read the frontend status GPIO to tell "clock but no VDE" from "no clock".
3. Second software option if the adapter is slow: `hasegaw/PYNQ`
   `edid_for_wiiu` patches dvi2rgb to accept HDMI — needs the Vivado rebuild
   decision made first.
4. Fault hooks (drop/stale/delay), `adb_manager.py` wiring, `collector.py`
   records, and board clock sync to the Pi (board currently thinks it is 2022).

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
