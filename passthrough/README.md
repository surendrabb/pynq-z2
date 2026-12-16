# passthrough — thin launchers for the Quest stream chain

One script per node, in bring-up order. These only wrap the real code, so
nothing diverges: the canonical files stay where they belong
(`win/`, `pi/`, `linux/`, `pynq1/ps/`, `quest/Streamer`).

Topology — two transports at the head, pick one:

```
Quest --UDP 9100 over Wi-Fi-----------> PC --TCP 9200--> pi (scene monitor)
Quest --USB adb reverse tcp:9100------> PC --TCP 9201--> bench2 presenter
                                                          |--TCP 9300--> pynq2 channel_c
                                                          +--HDMI--> (dead until the DVI adapter)
```

The USB head is the default for bench runs: no airtime, no Wi-Fi in the timing
path, and the headset charges. Use `win/start_usb_chain.cmd` for it; the
Wi-Fi path stays as the fallback.

## 1. Deploy (PC, once per change)

```
PASS_PI=apple PASS_BENCH=Test@123 PASS_BOARD=xilinx ./passthrough/deploy_remote.sh
```

Copies the sink, presenter, probe and HPD-hold script to the three nodes and
makes the launchers executable. Add `--start` to also bring the sinks up.

## 2. PC receiver

Wired (preferred) — arms `adb reverse tcp:9100`, launches the app against
`127.0.0.1`, re-arms the tunnel and relaunches on stalls:

```
win/start_usb_chain.cmd
```

Wireless fallback — binds 192.168.8.7:9100:

```
python win\quest_passthrough_receiver.py --listen 192.168.8.7 --port 9100 ^
    --forward 192.168.1.51:9200 192.168.1.101:9201
```

Either way it forwards to both sinks. Leave it running.

The Pi side of 9200 is `pi/scene_monitor.py` (complexity -> decision ->
presenter control), not the old file sink; start the collector first so
decisions are recorded:

```
python3 pi/collector.py --out runs/collector &
python3 pi/scene_monitor.py &
```

The presenter must run with `--control 9202` for the actuator half to do
anything (`start_quest_presenter.sh` sets it by default).

## 3. Pi sink (on the Pi)

```
./passthrough/start_pi.sh
```

## 4. Board HPD hold (on the board, must be first)

```
echo xilinx | sudo -S -p '' env PYTHONPATH=/home/xilinx ./passthrough/start_board.sh hold
```

The board only asserts HPD from the receiver init, and the host only enables
its output when HPD is present. Start this before touching the mode.

## 5. Presenter (on bench2)

```
./passthrough/start_presenter.sh
```

Writes composed frames to `/tmp/presenter` for inspection.

## 6. Host mode (on bench2)

```
gdctl set -L -M HDMI-1 -m 1280x720@60.000 -s 1 -r full -p
```

Only after `cat /sys/class/drm/card1-HDMI-A-1/status` says `connected`.

## 7. Quest app

```
adb shell am broadcast -a com.oculus.vrpowermanager.prox_close
adb shell am start -n com.ieee.bench.passthroughstream/com.unity3d.player.UnityPlayerGameActivity \
    --es host 192.168.8.7 --ei port 9100 --ei fps 10
```

## 8. Capture (on the board, presenter must be running)

```
echo xilinx | sudo -S -p '' env PYTHONPATH=/home/xilinx ./passthrough/start_board.sh capture
```

Stops nothing else; it takes the VDMA, so stop the HPD-hold process first.

## Notes

- `pynq` is a source tree on the boards: `PYTHONPATH=/home/xilinx` is mandatory.
- Both boards share a host key; the same `HostKey` value covers `.102` and `.103`.
- Lag columns carry a fixed ~2 s Quest/PC clock offset — use jitter, not the
  absolute.
- Bitstream: drop a `.bit` in `pynq1/bitstream/` and deploy pushes it as the
  board's base overlay; with none present the deploy logs the live checksum
  instead. See that folder's README.
- The boards wedge on repeated capture (segfault, then off the network). If SSH
  stops answering, power-cycle before continuing; don't probe a wedged board.
- **The Z2 has no HDMI receiver chip**: `DVI2RGB` takes DVI-format TMDS only, so
  an NVIDIA source can fail to lock or core-dump `configure()`. Use an
  HDMI→DVI adapter on the host side. Symptom when missing: `No incoming video
  signal detected`, or a `Bus error`.
