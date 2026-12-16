# Quest passthrough stream — interfaces

Quest 3 RGB passthrough camera → Windows receiver → Pi / bench2 presenter →
PYNQ HDMI capture. This is the *transport* layer only; nothing here decides
what the pixels mean.

```
Quest (Unity) --UDP 9100 (Wi-Fi) or TCP 9100 (USB adb reverse)--> win
                                                         |  (reassemble)
                                                         |--TCP 9200--> pi
                                                         +--TCP 9201--> bench2
```

Legacy shape (Wi-Fi only; see "USB transport" for the wired head):

```
Quest (Unity, UDP 9100) --> win (reassemble, latest.jpg, TCP fan-out)
                                 |--> pi :9200      (passthrough_sink.py -> files)
                                 |--> bench2 :9201  (hdmi_presenter.py --quest)
                                             |
                                             +--> HDMI --> pynq1 channel_c.py
```

## Wire format (Quest → win)

16-bit chunks of one JPEG per frame, 1400 B datagrams, 28-byte little-endian
header: magic `QSF1`, frame id, chunk index/count, payload len, frame bytes,
width, height, send epoch-ms, quality, fps, reserved. A frame is dropped if any
chunk is missing; `latest.jpg` only ever holds a complete frame.

TCP fan-out to the sinks is length-prefixed (`u32` + JPEG), reconstructed
frames only.

## Sender (Quest 3, Horizon OS ≥ 74)

`quest/Streamer` — Unity 6, `com.meta.xr.mrutilitykit` `PassthroughCameraAccess`
(left eye, 1280×720). Config by intent extra, persisted to PlayerPrefs:

```
adb shell am start -n com.ieee.bench.passthroughstream/com.unity3d.player.UnityPlayerGameActivity \
    --es host 192.168.8.7 --ei port 9100 --ei fps 10 --ei quality 75
```

Capture needs `horizonos.permission.HEADSET_CAMERA`; grant it once with
`adb shell pm grant com.ieee.bench.passthroughstream horizonos.permission.HEADSET_CAMERA`.
Build with `-executeMethod Bench.Editor.ProjectSetup.ConfigureAndBuild`.

Guardian/lock-screen dialogs block launches on Horizon OS, so wake and:
`adb shell am broadcast -a com.oculus.vrpowermanager.prox_close`.

Known limits: ~5–6 fps at 720p q75 (encode is on the main thread), so a 10 Hz
tick re-shows a frame. One-way lag carries a fixed ~2 s device/PC clock offset;
use the reported jitter, not the absolute.

## Receiver (win)

```
python win/quest_passthrough_receiver.py --listen 192.168.8.7 --port 9100 \
    --out runs/passthrough/frames --forward 192.168.1.51:9200 192.168.1.101:9201
```

`--save-every N` writes every Nth frame. Forwarding reconnects and drops frames
while a sink is down; it never blocks the receive path.

## USB transport (preferred, built 2026-12-16)

The headset is tethered and the app dials `127.0.0.1`; `adb reverse` carries it
over the cable. No Wi-Fi, no airtime, and the headset charges while streaming.

```
adb reverse tcp:9100 tcp:9100
adb shell pm grant com.ieee.bench.passthroughstream horizonos.permission.HEADSET_CAMERA
adb shell am start -n com.ieee.bench.passthroughstream/com.unity3d.player.UnityPlayerGameActivity     --es transport tcp --es host 127.0.0.1 --ei port 9100 --ei fps 10
python win/quest_passthrough_receiver.py --transport tcp --listen 127.0.0.1 --port 9100     --forward 192.168.1.51:9200 192.168.1.101:9201
```

`win/quest_usb_link.py` (wrapped by `win/start_usb_chain.cmd`) does the arming,
launching and recovery; do not arm the tunnel by hand for a real run.

The record format is unchanged: TCP just concatenates the same chunks, so the
receiver parses both transports with one code path and `channel_c.py` needs no
knowledge of the transport at all.

Traps, all from the field (hand-tracking-streamer, oxrsys, MetalQuestLink):

- **adbd drops reverse mappings** whenever its host connection closes (replug,
  reboot, adbd restart). The supervisor re-arms on a timer and logs it; never
  assume a mapping survives.
- **Horizon OS revokes camera access when the headset comes off.** The app keeps
  reporting `IsPlaying` with a dead image. Detect on the JPEG stream stalling,
  not on any app state, and relaunch — the supervisor does exactly that.
- **Restart after reinstalling the APK**: the old bound socket lingers in
  TIME_WAIT for a few seconds, so the first start can hit `EADDRINUSE`.
- TCP over USB tops out well above our 0.6 Mbit/s, but send is blocking: keep it
  off the render thread's critical path if the encode rate ever rises.

## Decision loop (Pi side, 2026-12-16)

The Pi is the human-side consumer, and it closes the loop instead of only
logging.

```
frames --> pi/scene_monitor.py --(decision)--> presenter --(mode)--> decimation
              |                    |
              |                    +--> collector (UDP 6001, JSONL)
              +--> runs/monitor/scene.csv
```

`pi/scene_monitor.py` computes **ITU-T P.910 §7.8** spatial and temporal
perceptual information — SI is the spatial SD of the Sobel-filtered luma, TI the
spatial SD of the frame-to-frame difference — on a 320×180 grey thumbnail.
Analysis resolution is fixed because P.910 §7.8.6 makes SI/TI
resolution-dependent. The per-second value is the mean over the decision window
(P.910 §7.8.4 recommends the average), classified with hysteresis:

```
static  TI < 0.9
high    SI >= 66.0 or TI >= 3.0     -> presenter decimates the tile feed
low     otherwise
```

Thresholds come from a calibration pass (static dim scene: SI 57.0–57.3,
TI 1.6–2.1, n=60) and the bench median stays `low`. Degradation is immediate,
recovery waits 6 s. `--force high:8` holds a mode to exercise the actuator
without content.

The presenter exposes `--control PORT` (9202) and, in `high`, skips every second
tick: no draw, no feed. The barcode id keeps counting on the ticks that are
drawn, so the far side sees gaps, not errors. **This is the only actuator without
a headset-app rebuild** — the app still receives whatever rate the presenter
sends.

## Pi sink

`pi/passthrough_sink.py` — TCP :9200, `latest.jpg` plus `--save-every`.

## Bench2 presenter

`linux/start_quest_presenter.sh [port] [fps]` runs `hdmi_presenter.py --quest`,
which decodes the forwarded frame, scales it to 48×48, and draws it into the
existing 192×192 tile slot with the barcode, colour strip and `--step2` levels,
so `channel_c.py` needs no change. `--dump-every` keeps composed frames for
inspection.

Prerequisite: `1280x720@60` full range on `HDMI-1` and a seated cable — check
`/sys/class/drm/card1-HDMI-A-1/status` says `connected` before starting.

## Ethernet hedge: channel C without the HDMI receiver (built 2026-12-16)

The Z2 has no HDMI receiver, so the tile is handed to the board over TCP instead
of being displayed and captured. The presenter still drives HDMI for the monitor,
but the channel's input is now a socket; nothing downstream of the tile decoder
changes.

```
win --TCP 9201--> bench2 presenter --TCP 9300--> pynq2 channel_c.py
                        |                              (tile -> model -> packet)
                        +--> HDMI-1 (monitor only, optional)
```

Presenter: `NET_TILE=192.168.1.103:9300 start_quest_presenter.sh` (or
`hdmi_presenter.py --quest --net-tile HOST:PORT`). Board:
`channel_c.py --net 192.168.1.103:9300`. Record framing, the crc convention and
the newest-wins behaviour are in `pynq1/ps/net_source.py` and
`linux/tile_sender.py`; `tests/test_net_tile.py` covers them on loopback.

Paper framing: this channel is *networked*, not *captured*. The 48x48 payload is
built on the presenter, so the path proves transport integrity (crc) and model
timing, but not the HDMI hop. HDMI remains the intended path; this is the one
that is runnable now.

Measured 2026-12-16: 600 tiles, 0 failures after connect (12 starved ticks at
start-up), 6 fps source against a 10 Hz tick.

## Hardware note: DVI, not HDMI

The PYNQ-Z2 has **no HDMI receiver chip**. The `DVI2RGB` IP accepts DVI-format
TMDS only. NVIDIA sources ignore the DVI EDID the board presents and send HDMI
format, so the receiver either never syncs or locks the clock with the data
enable stuck low — reported as `No incoming video signal detected`, sometimes as
`Bus error (core dumped)` on `configure()`.

Fix: put an **HDMI→DVI adapter** (or a DVI cable) on the host side, or an
active/retransmitting HDMI cable. That is the documented workaround for this
class of board, and it also removes the intermittent "worked earlier" behaviour.

Software route tried and exhausted (2026-12-15): DVI-only base EDID with no CEA
extension block installed via `drm.edid_firmware=`, plus
`video=HDMI-A-1:640x480@60D` to force digital output. The EDID loads and the
mode list gains 640x480, but mutter exposes only its single synthesised mode
(`1280x960@60`), and the receiver still times out and dies. `gdctl` also cannot
select 640x480, so mutter overrides the kernel choice.

Revert with:

```
sudo sed -i 's| drm.edid_firmware=HDMI-A-1:edid/640x480.bin video=HDMI-A-1:640x480@60D||' /etc/default/grub
sudo update-grub
```

Conclusion: NVIDIA + Z2 needs an **active** retransmitting element (adapter with
a chip, or an HDMI splitter). A passive barrel only works if the GPU already
frames as DVI from the EDID, which this one does not do reliably.

### What the web says (2026-12-16), and what it settles

- HDMI 1.3a §8.3.3: a source must treat a sink as **DVI** unless the E-EDID has a
  CEA extension carrying an HDMI VSDB (OUI 0x000C03). The board's EDID has no CEA
  block, so a compliant source *should* already send DVI — NVIDIA evidently does
  not, or not reliably.
- Xilinx/PYNQ issue #475 (hasegaw): "DVI2RGB accepts DVI data format only ...
  some sources ignore DDC and transmit in HDMI data format ... DVI2RGB can lock
  the pixel clock but no inputs from HDMI port (**VDE always 0**)." Also: a
  retransmitting splitter is the fix for the clock-sync half, an HDMI→DVI
  converter for the framing half. `hasegaw/PYNQ` branch `edid_for_wiiu` patches
  dvi2rgb to accept HDMI-with-audio — but that is a Vivado rebuild of the
  overlay, i.e. it belongs with the unresolved 2022.1-vs-2024.1 decision.
- Digilent forum 22918 (elodg): spurious VDE in blanking = "non-DVI data being
  sent by the Source"; the decoder only treats the four DVI tokens as blanking,
  so every HDMI guard-band/data-island word decodes as active video.
- `video=...D` (DRM_FORCE_ON_DIGITAL) only forces the connector *on* and, on
  DVI-I, picks the digital encoder (nvidia-drm `__nv_drm_detect_encoder`). It
  does **not** switch the wire protocol.

So: adapter first, patched-IP overlay second, Ethernet path meanwhile.


## Bench bring-up order (matters)

The PYNQ only asserts HPD while its HDMI receiver is initialised, and the
receiver only initialises when a source appears. So the order is fixed:

1. Board: load the base overlay and keep the input retrying (see below). This
   asserts HPD and holds it.
2. Host: confirm `/sys/class/drm/card1-HDMI-A-1/status` is `connected` and the
   EDID reads (vendor `DGL`, product `DigilentDVI-2`, mode 1280x720).
3. Host: `gdctl set -L -M HDMI-1 -m 1280x720@60.000 -r full -p`.
4. Start the presenter, then capture.

If step 2 fails, nothing later can work: mutter has no connector to enable and
the screen stays black.

On the boards `pynq` is a source tree, not an installed package, so every run
needs `PYTHONPATH=/home/xilinx` — without it the script dies instantly with
`ModuleNotFoundError` and looks like a hang. Also discard the first two
`readframe()` results (rule 7) and supervise the process: the VDMA wedges and
core-dumps.

`pynq1/ps/hdmi_passthrough.py` is the monitor test — HDMI IN to HDMI OUT,
retrying forever, for isolating a cable or port without involving the host.

