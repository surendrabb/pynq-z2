# Capture path — test log

Test record for the GPU → `pynq1` HDMI path. Every result here was produced by
the scripts in this repo (`linux/hdmi_presenter.py`, `linux/start_presenter.sh`,
`pynq1/ps/capture_probe.py`) on the bench addresses, 2026-12-14.

Board identity: `.102` = `pynq1` (capture), `.103` = `pynq2` (voter). The cable
is on `.102`; `.103` reports no signal, which is correct.

## Operating rules discovered the hard way

1. Wayland, so modes go through `gdctl`, never `xrandr`.
2. The eGPU riser carries **no HPD** (DDC does work, which is why EDID reads
   succeed and the compositor reports a mode while nothing is transmitted).
   The connector is held on by the kernel cmdline `video=HDMI-A-1:1280x720@60e`.
3. The connector is lit **at boot**. Touching `gdctl` mid-run drops it to
   `disabled` and it will not come back without a reboot, so display config is
   set once, immediately after the host boots, and then left alone.
4. Mutter ignores `SDL_VIDEO_WINDOW_POS` and re-centres the window on the 4K
   primary. `start_presenter.sh` moves the window with `xdotool` after it maps;
   without that it lands at `+1280+720` inside the primary.
5. Root + `XILINX_XRT=/usr` are mandatory on the board (`/dev/mem`), and
   `sys.setrecursionlimit(20000)` is needed to get past metadata pickling.
6. The board is fragile across repeated overlay loads: `Segmentation fault`,
   then `Bus error`, until it is rebooted. Reboot between probe batches.

## Tests and results

| # | Test | Result |
|---|---|---|
| 1 | Sink EDID on `HDMI-A-1` | Reads `DigilentDVI-2`, preferred 1280×720@60 at 74.25 MHz; byte 0x14 = 0xA1 → 8 bpc, RGB 4:4:4 |
| 2 | Capture on `.103` | `LookupError: No incoming video signal detected` |
| 3 | Capture on `.102` | Locks 1280×720, reads `(720,1280,3)` |
| 4 | `nvidia-smi display_active`, before cmdline force | `Disabled` — GPU not scanning out |
| 5 | After `video=HDMI-A-1:1280x720@60e` + reboot | connector `enabled`, `display_active` `Enabled`, mode 1280×720@60 |
| 6 | Window placement via `SDL_VIDEO_WINDOW_POS` alone | Ignored; window lands mid-primary (`+1280+720`) |
| 7 | Window placement via `xdotool windowmove` | Reliable, `+3840+0` |
| 8 | Captured content vs drawn content | Geometry correct: barcode blocks measure exactly 8 px, tile at (64,64), strip at y=272 |
| 9 | Brightness of known levels (255 / 128 white / grey / red / green) | 70 / 36 / 70 / 68 — a uniform ≈×0.27 attenuation |
| 10 | Same solid frame captured twice | CRCs differ; per-pixel diff max 1, 26.9 % of pixels differ → temporal dither |
| 11 | Solid 252 (6-bit representable), two captures | mean 62.4 both, CRCs differ |
| 12 | Solid 248, two captures | mean 61.4 both, but spatial spread 53–71 (≈10 levels), `value>>1` mode = 31 in both |
| 13 | `PIXEL_BGR` instead of `PIXEL_RGB` | Same attenuation, so not a colour-space issue |

## What the numbers say

- The path transports data and the geometry is exact, so addressing, VDMA and
  cropping all work.
- Everything arrives at roughly **one quarter** of its transmitted level
  (255 → ~63), with **±9 per-pixel spatial noise** that is temporally stable to
  about ±1.
- EDID declares 8 bpc and nvidia-drm exposes no `max bpc` property, so the
  attenuation is not a negotiated 6-bit mode.
- Consequence: exact 8-bit payload cannot be recovered as things stand. Level
  sets survive (`>>1` round-trips), individual LSBs do not.

## Likely cause and next test

A quarter-level, noise-carrying capture with correct timing is the signature of
**marginal TMDS signal integrity** on the receive side — the eGPU riser and the
current cable are the two suspects, and the riser already fails HPD and trains
at Gen1 ×4 against Gen4 ×16.

Next, in order:

1. Short, thick HDMI cable direct from the 4080 to `pynq1`, no adapter.
2. Re-run tests 9–12; if the mean returns to ~255 and the spread collapses, it
   was the cable.
3. If it persists, tap the same GPU output into a normal monitor and compare —
   dim there too means the driver/riser, normal there means the Z2 input PHY.
4. Provisional payload plan if the noise stays: quantise the test frames to the
   stable level set and compare on decoded levels rather than raw bytes.

---

# 2026-12-15 — second source box, defect isolated

The 4080/riser suspect was split from the sink with a second, ordinary source:
the `win` bench PC was replaced as presenter by `192.168.1.101` (RTX 4070, plain
PCIe slot, Ubuntu 26.04 GNOME/Wayland, no eGPU riser). That board is a diagnostic
presenter only; Channel A compute stays on `.200`.

## Result

**The defect does not reproduce on the 4070.** The same patterns arrive at full
scale and full depth, and the payload is byte-exact:

| # | Test | Result |
|---|---|---|
| 14 | `video=` force needed? | No — `display_active: Enabled` on a bare slot |
| 15 | 16-band stairs, 1280×720 | means 0.0, 17.0, 34.0 … 238.2, 254.8; steps 16.56–17.16; monotonic; max_sd 6.05 |
| 16 | 16-band stairs, 1920×1080 | identical ramp; max_sd **0.27** |
| 17 | Mode ladder: 640×480, 800×600, 1024×768, 1280×1024 | rejected by the compositor — only 720p60 and 1080p60 are on offer (the EDID's two DTDs) |
| 18 | Tile at 720p, 3 runs | 100 % exact, max 0 |
| 19 | Tile at 1080p, 4 runs | 100 % exact, max 0 |
| 20 | Capture-to-capture, static screen | 78.5 % exact, max 1 → **temporal** LSB jitter, not a fixed pattern |
| 21 | Source-side double screenshot, static | 100.000 % identical → jitter is in the link, not the compositor |

So the quarter-level attenuation belongs to the 4080 eGPU path. Sink, cable and
Z2 input PHY are all exonerated, and 1080p60 works here despite the Z2 being
officially 720p-only.

## Residual defect and the rule that absorbs it

The link delivers ±1 LSB on ≈0.6 % of pixels, biased upward (signed mean +0.16).
Raw byte equality therefore always fails. Three rules make it exact without any
tolerance:

1. **Clear the LSB on the wire** (`--step2`, i.e. draw `tile & 0xFE`). That is
   the same as doubling the halved level and, unlike `tile*2` clipped, never
   saturates above 127 (clipping cost exactly the upper half: 50.2 % exact,
   max 128). Payload becomes 7 bit and the LSB carries no information; the
   decoder's output is the halved value, so the reference is compared as
   `reference >> 1`.
2. **Locate the tile, do not trust the nominal coordinate.** The capture can sit
   a few px off (64,64) and the offset changed between runs (0,0 in one, 1,3 in
   another), so the decoder must search. Then **average each 4×4 block** and
   round to the nearest level. The tile is nearest-neighbour ×4, so a block is
   one source pixel: the average dilutes the jitter 4× and is insensitive to the
   residual misplacement.
3. **Discard the first reads after `start()`** — one VDMA pool buffer is never
   refreshed and returns a stale frame. The library documents this; it is
   mandatory here.

With a single sample and plain `>>1` the same frames give 99.3–99.8 %; with rules
1–3 they give **100 %, max 0**, repeatably (9/9 runs).

| # | Test | Result |
|---|---|---|
| 22 | First `--step2` build used `tile*2` clipped at 254 | 50.2 % exact, max 128 — everything above 127 saturated. Fixed to `tile & 0xFE` (same as doubling the halved level, no clipping). |
| 23 | Final chain: `--step2` presenter + locate + block mean, 2 runs | **100 % exact, max 0**, tile found at (64,64) |

Note the decoder's output is the halved value, so the reference is compared as
`reference >> 1`; comparing against `reference & 0xFE` is wrong by a factor of two.

## Presenter defects fixed this session

- `make_surface` indexes `[x][y]`, the tile is `[row][col]` → every tile was
  blitted transposed. Square tiles hid it; mean error 82 levels. Fixed with
  `swapaxes` before the blit.
- Window landed at `+0+42` under the GNOME top bar, so the tile was never at
  (64,64). `xdotool search --name` finds nothing on this build; the id is taken
  from `xwininfo` and the move is by id. Window is pinned to +0+0 at the mode
  size.
- A multi-minute `clock.tick` starved event handling and GNOME painted an
  "Is Not Responding" dialog across the middle. `--hold` now pumps events at
  30 Hz instead.
- `pygame.FULLSCREEN` under XWayland did **not** give a clean scanout — it must
  stay a windowed `NOFRAME` surface moved to +0+0.

## Still open

- 4080 record: the cable has to move back to `.200`, which reboots and needs
  `video=HDMI-A-1:1280x720@60e` to light the connector, then the same stairs
  should show the ~63/255 attenuation. Not yet re-run.
- Z2→Z2 loopback (`tests/hdmi_loopback.py`) as an independent sink check.
- The 1,000-frame gate still has to be run with a moving frame id + barcode.

---

# 2026-12-16 — HDMI blocked, channel C gate run over Ethernet

Splitter had not arrived and the DVI adapter is not here either, so this is the
networked path from `quest/STREAM.md` (presenter → board TCP 9300), not the HDMI
hop. Pulling the fake-EDID hack first: `.101` was reverted to a clean cmdline,
rebooted, and sees the board's own EDID with 1280x720 native.

| # | Test | Result |
|---|---|---|
| 24 | `.101` clean boot, direct cable | EDID `DGL DigilentDVI-2`, 720p60 native, connector `enabled`, `dpms On` |
| 25 | Board `hold` against that, 720p and 1080p, after two board power-cycles | `No incoming video signal detected` on every attempt, 3+ each rate — the splitter-less HDMI path is still dead, so the defect is not the old EDID hack |
| 26 | `DPMS Off` / `enabled: disabled` after an idle period | Padding a run with the output off costs the whole run; `idle-delay`, screensaver and sleep-inactive are now disabled on `.101` |
| 27 | Tile feed loopback framing (`tests/test_net_tile.py`) | 17/17 checks: length, magic, crc convention, newest-wins, bad-crc stored-and-detected, reconnect |
| 28 | Live chain, 600 tiles, quest source connected | 600 ok, 0 crc faults, 12 starved ticks before the sender connected |
| 29 | **Gate, 1,000 tiles at 10 Hz, moving ids** | **1000/1000 ok, 0 bad, 0 repeats, 0 starved** |

| 30 | **Unattended overnight endurance, same chain** | 8.6 h, **303,330 tiles ok, 0 crc faults, 0 repeats, 1 connect / 0 disconnect**, 1,947 starved ticks (0.64 %) |

Notes:

- Starved ticks before the first tile are warm-up, not faults; the channel now
  reports them only once a feed has started (same idea as HDMI rule 3).
- Test 30 was run cold: nobody touched the bench for 8.6 h, the Quest app stayed
  foregrounded at 89 % battery, and the feed never dropped. 0.64 % starved ticks
  is scheduler/socket latency, not content loss — no ticks were lost to it and
  none produced a wrong payload.
- Board clock was unsynced (showed 2022-10-26). Fixed the same session:
  `systemd-timesyncd` now points at the Pi (`.51`), `System clock synchronized:
  yes`. Both boards need the same for Phase 2.
- HDMI test order stands unchanged once the adapter lands: `hold`, connector
  `enabled`, mode at 720p full, `--step2` presenter, `tile_blockmean.py`.
  VDE-always-0 vs no-clock is now worth reading from the status GPIO, because
  that separates framing from signal integrity (see `quest/STREAM.md`).

## USB head (same session)

| # | Test | Result |
|---|---|---|
| 31 | `adb reverse tcp:9100` + TCP receiver on loopback, app launched with `transport tcp` | frames arrive, 1280x720 q75, 6 fps, forwarder to `.101` connected |
| 32 | Board consumption over that head | `tiles_ok` climbing, 0 crc faults |
| 33 | `adb reverse` raw round trip (12 B through a loopback listener) | delivered — the tunnel is sound, not just "connected" |
| 34 | Force-stop the app mid-run | supervisor detected the stall, relaunched, stream resumed; first build's stall timer was broken (monotonic vs epoch) and was fixed |
| 35 | RNDIS/USB tethering instead of adb reverse | `svc usb setFunctions` is a no-op on Horizon OS, `sys.usb.config` needs root → not used; also `adb reverse` is TCP-only, so UDP needs the app change anyway |

Paper note: this removes Wi-Fi from the timing path, which is a stronger claim
than "over Wi-Fi". It does not add HDMI.

## Decision loop (same session)

| # | Test | Result |
|---|---|---|
| 36 | Estimate SI/TI per P.910 on the live feed, 60 samples | SI 57.0–57.3, TI 1.6–2.1 on a static dim scene; tight enough to set thresholds, so median stays `low` |
| 37 | `--force high:8` -> presenter actuator | `mode=high` reaches the presenter, presenter decimates (presenter fids step by 2) |
| 38 | Board sees the decimated feed | tile rate halves, ids gap, **no crc faults** from gapping |
| 39 | Collector receives decisions | JSONL lines with si/ti/mode + src, one per second |
| 40 | Presenter restart during a feed | board re-accepts (`feed replaced`), resumes; before the accept fix a new connection queued behind the dead one and the channel starved 130 s |
| 41 | Half-open socket (peer stopped reading) | sender watchdog reconnects in ~2 s; keepalive set on both ends |

Two presenter/board defects found by this loop and fixed: single-threaded accept
queued behind a dead socket (now replaced, with a reader thread per connection),
and no send-progress watchdog in the tile sender (now 2 s, plus TCP keepalive).

Metrics note: P.910 SI/TI are resolution-dependent (§7.8.6), so 320×180 is fixed
for every run and stated with the numbers.

## 2026-12-17 — HDMI path verified end to end (800x600)

| # | Test | Result |
|---|---|---|
| 42 | Barcode locate versus the white frame line | The line faked a perfect guard score and the 3-px search step landed 5 px off, reading the guard row as the id; now both guards score at every integer offset and the plateau centre is taken |
| 43 | Tile alignment | 2 px off the 4 px block grid on its own; now anchored to the barcode offset, which moves with the frame |
| 44 | Presenter crc reference | Drew the crc over the doubled payload while the receiver recomputed over the halved one; log and barcode now both use the halved tile |
| 45 | Reference-driven self-test, `pynq2`, 8 frames | **PASS: payload 0/6912 bad, crc equal, guard runs 8 px, fid stable** |
| 46 | Cursor over the tile | 52-55 blocks corrupted regardless of content; `unclutter -idle 0.2` removes it, blocks then measure std 0.00 |

Operational notes learned here: launch the presenter under `screen` on `.101`
(a plain SSH-launched process dies with the session), `DISPLAY=:0` plus the
mutter Xwayland auth file are required for `xdotool`/`xwininfo`, and the
presenter must be moved with `xdotool` since `SDL_VIDEO_WINDOW_POS` is ignored.

## 2026-12-17 — guard loop closed (paper 1)

Witness on `pynq1` signs the live HDMI; guardian on `pynq2` approves or refuses;
the agent looks only through signed tiles and clicks with `xdotool`.

| # | Test | Result |
|---|---|---|
| 47 | Guard logic, offline | 13/13: changed tile caught, changed point far away ignored, forged crop refused, unknown/stale evidence refused |
| 48 | Control trial (no attack), 5 runs | **GO 5/5**, 0 changed cells |
| 49 | Attack trial (button swapped after the look), 5 runs at 0.05-1.4 s | **NO-GO 5/5**, 3 changed cells, swap confirmed in the page log |
| 50 | Setup races found and removed | window not yet mapped, window still settling after `windowmove`, previous page overlapping, attack timer firing before the look |

The guard refuses for the right reason (adjacent tiles differ), not by timeout:
the point is carried in every request and only a 3x3 tile area is compared.
