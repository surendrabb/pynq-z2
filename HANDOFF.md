# Session handoff

Written 2026-12-15 (day 2 of 14; deadline 27 Dec 2026). Read this before touching the bench. Everything below is current state, not aspiration.

## Where things live

All code, docs and results stay inside `D:\IEEE\paper\1` — that is the repo. Remote copies are deployed by `scp` only; the folder is the source of truth.

**Quest passthrough stream: read `HANDOFF-quest-passthrough.md` first. Channel C is currently served over Ethernet, not HDMI — the Z2 has no receiver chip and NVIDIA frames as HDMI; an HDMI→DVI adapter is the missing part (see `quest/STREAM.md`).**

```
BUILD_SPEC.md            the spec (IPs, protocol, phases, acceptance tests)
PROGRESS-2026-12-14.md   what was fixed and how
tests/CAPTURE-TESTS.md   numbered capture test log, results, interpretation
linux/                   presenter + launcher (runs on .200)
pynq1/ps/                capture probe (runs on .102)
common/ models/ win/ quest/ pynq2/ pi/ analysis/ runs/   skeleton, empty
```

## Bench

| Node | Address | Login | Role |
|---|---|---|---|
| pi (Pi 5) | 192.168.1.51 | ben / apple | time server, orchestrator, fault scheduler, collector |
| linux (4080 SUPER, eGPU) | 192.168.1.200 | ben / Test@123 (sudo) | Channel A, HDMI presenter |
| **bench2 (4070, plain slot)** | **192.168.1.101** (Wi-Fi 192.168.8.19) | ben / Test@123 (sudo) | **HDMI presenter — use this, not `.200`** |
| win (R9700) | 192.168.1.201 | — | Channel B, Quest relay |
| pynq1 | 192.168.1.102 | xilinx / xilinx (sudo) | Channel C — **the HDMI cable is here** |
| pynq2 | 192.168.1.103 | xilinx / xilinx (sudo) | voter |
| quest | USB only, `adb reverse` | — | Channel D |

Board hostnames were set to `pynq1`/`pynq2` to match the cable.

## Fixed late in session (was blocking all bench SSH)

This PC (`.201`) had four `/32` host routes for `.101/.102/.200/.201` pointing at the **Wi-Fi gateway** with metric 30, which beat the on-link `/24` (metric 281), so bench traffic left over Wi-Fi and mostly died. Deleted those routes and set the wired NIC `Ethernet 2` interface metric to 10. `.200` and `.102` now answer in ~0–40 ms. If a VPN (Surfshark/WireGuard) is started again it may re-add `/32`s — recheck `route print -4` whenever the bench goes unreachable.

## Completed, with evidence

**Bench network.** Pi was unreachable because its wired profile used DHCP on an isolated switch with no DHCP server; it sat in `activating` and flushed neighbour state. Set to `manual` + `never-default`; stable since, 30/30 pings, Wi-Fi kept as default route for installs.

**Time.** `chrony` installed on the Pi, `allow 192.168.1.0/24`, `local stratum 10`, `systemd-timesyncd` disabled, synced to an upstream stratum-2 (`^*`). `chronyc tracking` reports stratum 10, zero offset. Not yet verified by a client.

**Dataset.** GTSRB in `~/datasets/gtsrb` on `.200`; all three md5s match torchvision's pins (`513f3c79…`, `c7e4e632…`, `fe31e9c9…`). Not extracted, no splits built.

**PYNQ Python.** Image shipped without pynq's runtime deps. Installed offline on both boards, user and system site: pydantic 1.10.15, typing_extensions, pynqutils, pynqmetadata **0.1.1**, tqdm, IPython 8.30 + 14 deps, exceptiongroup. `import pynq` OK as root on both.

**HDMI source.** Connector `HDMI-A-1` forced on by kernel cmdline `video=HDMI-A-1:1280x720@60e`; `display_active` now `Enabled`. RGB range full. Presenter intends 1280×720@60 with a 192×192 nearest-neighbour tile at (64,64), 32-block barcode above, 4-colour strip below, `frame_id,crc32` on stdout.

**Capture.** Overlay loads, HDMI input locks 1280×720 on `.102`, frames arrive with correct geometry (barcode blocks measure exactly 8 px). Probe in `pynq1/ps/capture_probe.py` reports tile CRC, marker, max and mean, optional PPM dump.

## Open defects

1. **4080 eGPU HDMI path attenuates levels to ≈¼ (255 → ~63) with σ≈3.2.** Not negotiated depth: EDID says 8 bpc, nvidia-drm exposes no `max bpc`. A cable change did **not** help. Established 2026-12-15 by driving the same patterns from a plain-slot 4070 (`.101`), where the full 0–255 ramp arrives intact and tiles decode byte-exact — so it is the riser, not the sink, cable or Z2 PHY. **Present from `.101`, not `.200`.**
2. **Residual link jitter ±1 LSB** on ~0.6 % of pixels, upward-biased and temporal (static-screen capture-to-capture agreement only 78.5 %). Absorbed exactly, never tolerated: presenter sends doubled even levels (`--step2`), decoder averages each 4×4 block and rounds to the nearest level, and the first frames after `start()` are discarded. 100 % exact, max 0, 7/7 runs at 720p and 1080p.
3. **1000-frame gate** — passed 1000/1000 over the Ethernet tile feed (2026-12-16); the HDMI variant still waits on the adapter.

## Operating rules (hard-won)

0. **Use the internet.** Research every blocker (vendor forums, kernel docs, DVI2RGB/Digilent threads, NVIDIA driver docs) before concluding something is hardware-only, and record what was found and tried in the docs — with the outcome. Never rebuild a wheel the web already broke.
1. Wayland — modes via `gdctl`, never `xrandr`.
2. On `.200` only: the connector is lit **at boot only**. Any `gdctl` call after that drops it to `disabled` and only a host reboot restores it. On `.101` the connector survives repeated `gdctl` calls, so mode can be changed at will.
3. Mutter ignores `SDL_VIDEO_WINDOW_POS`; the window must be moved after it maps (`start_presenter.sh` does this). `xdotool search --name` returns nothing on `.101`'s GNOME build — take the id from `xwininfo -root -tree`. `pygame.FULLSCREEN` under XWayland gives a correct window geometry but a wrong scanout; use a windowed `NOFRAME` surface pinned to +0+0.
4. On the boards: root + `XILINX_XRT=/usr` are mandatory, and `sys.setrecursionlimit(20000)` is required before import or metadata pickling dies.
5. Board is fragile across repeated overlay loads — `Segmentation fault` then `Bus error` until rebooted. Reboot between probe batches.
6. `pynqmetadata` **must stay at 0.1.1**; 0.2.0 breaks base-overlay parsing. All board wheels must be `py3-none-any` — the boards are 32-bit `armv7l`.
7. `readframe` keeps one pool buffer that is never refreshed; discard the first two reads after `start()` or you compare against a stale frame.

## Reproduce a capture run

```
# 1. .101: set the mode once, then presenter on the bench output (fullscreen -------------
#    window pinned to +0+0). --step2 is mandatory: it puts no payload in the LSB.
scp linux/hdmi_presenter.py linux/start_presenter.sh ben@192.168.1.101:/home/ben/
ssh ben@192.168.1.101 'export XDG_RUNTIME_DIR=/run/user/1000 \
    DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus; \
    gdctl set -L -M HDMI-1 -m 1280x720@60.000 -s 1 -r full -p'
ssh ben@192.168.1.101 'cd ~ && OUT_X=0 setsid ./start_presenter.sh 40000 0'
# 2. board: capture (tile_blockmean.py / band_ladder.py in tests/)
scp tests/tile_blockmean.py xilinx@192.168.1.102:/tmp/
ssh xilinx@192.168.1.102 "echo xilinx | sudo -S -p '' sh -c 'XILINX_XRT=/usr timeout 90 python3 /tmp/tile_blockmean.py /tmp/ref7.npy'"
```

## Next actions, in order

1. Move the HDMI cable back to `.200`, reboot it, re-set 720p full-range, run `--stairs`, capture with `tests/band_ladder.py` → record the ~63/255 attenuation as the riser's evidence.
2. Z2→Z2 loopback with `tests/hdmi_loopback.py` (cable out→in) as an independent sink check.
3. Barcode decode in `pynq1/ps`, then the 1000-frame gate using the rule set in `tests/CAPTURE-TESTS.md` (doubled levels, block mean, warm-up discard).
4. `common/protocol.py` + `.h` + `.cs` with the 39-vs-40-byte fix.
5. Still absent: model training, Channels A/B/D, HLS, voter, orchestrator, analysis, paper text.

## Unresolved decisions

- Vivado/Vitis **2022.1** (matches the PYNQ 3.0.1 image) versus reflash to v3.1.1 + 2024.1. Only needed before building custom overlays.
- Whether the paper keeps "bit-exact" or moves to "level-exact".
- Repo root: `D:\IEEE\paper\1` is now used for everything; the empty `D:\IEEE\papers\1` should be deleted.
