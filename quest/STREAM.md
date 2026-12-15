# Quest passthrough stream — interfaces

Quest 3 RGB passthrough camera → Windows receiver → Pi / bench2 presenter →
PYNQ HDMI capture. This is the *transport* layer only; nothing here decides
what the pixels mean.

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

