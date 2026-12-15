# Build Spec — Cross-Vendor Diverse-Redundant Inference with FPGA Voter and XR Alerts

Target: ICIICE 2027 paper (deadline 27 Dec 2026). This file is the build spec for coding agents (opencode / Claude Code). One repo, one folder per node, one shared protocol.

## 0. Bench

Bench network (switch): **192.168.1.0/24**. Internet (router 192.168.8.1, Wi-Fi): 192.168.8.0/24, not on the switch.

| Node | Hardware / OS | Switch IP (use this) | Login | Wi-Fi IP (installs only) | Role |
|---|---|---|---|---|---|
| `pi` | Raspberry Pi 5 | 192.168.1.51 (eth0) | `ben` | 192.168.8.24 | Time server, orchestrator, fault scheduler, log collector |
| `linux` | RTX 4080 SUPER, Linux | 192.168.1.200 (enp1s0) | `ben` | 192.168.8.34 | Channel A (CUDA), model training |
| `bench2` | RTX 4070, Linux | 192.168.1.101 (enp3s0/enp4s0) | `ben` | 192.168.8.19 | **HDMI frame presenter** (plain slot; the 4080's eGPU riser mangles levels) |
| `win` | R9700 32 GB, Windows | 192.168.1.201 (I226-V #2) | — | 192.168.8.7 | Channel B (AMD PyTorch on Windows), Quest relay, adb manager |
| `quest` | Meta Quest 3, USB 2 to `win` | no IP (adb reverse) | — | — | Channel D (Unity Inference Engine) + XR alert panel |
| `pynq1` | PYNQ-Z2, MAC 00-00-05-6b-03-93 | 192.168.1.102 | `xilinx` | — | Channel C: HDMI-in capture + INT8 HLS CNN |
| `pynq2` | PYNQ-Z2, MAC 00-00-05-6b-03-fd | 192.168.1.103 | `xilinx` | — | HLS voter + deadline watchdog + safe-state LEDs |

Cables: 5× Ethernet to switch; USB 2 `win`↔`quest`; HDMI `bench2` (192.168.1.101) → `pynq1` (192.168.1.102) HDMI IN (720p60).

Board identity is assigned by what is physically wired, verified 2026-12-14: the HDMI cable is on the board at `192.168.1.102`, so that board is `pynq1`. Do not renumber the boards without moving the cable.

**Interface rule (important):** `pi`, `linux` and `win` each also have a Wi-Fi address on 192.168.8.0/24. Every script must use the 192.168.1.x addresses from `config.yaml` and **bind its sockets to the node's 192.168.1.x address** (never `0.0.0.0` for senders, never hostnames that may resolve to Wi-Fi). Otherwise traffic can silently go over Wi-Fi and add Wi-Fi latency to the timings. `healthcheck.py` must verify, on each node, that the route to every other bench IP uses the wired interface (`ip route get <ip>` on Linux/Pi, `Find-NetRoute -RemoteIPAddress <ip>` on Windows). Optionally turn Wi-Fi off during campaign runs.

Quest ports: `adb reverse` already in use on 55504–55511 and 34999 (leave them alone). The Channel D app uses **TCP 8765** (`adb reverse tcp:8765 tcp:8765`).

## 1. Repo layout

```
repo/
  common/        protocol, config, clock helpers (Python + C header + C#)
  models/        training, export, datasets (runs on linux)
  linux/         channel_a server, hdmi_presenter
  win/           channel_b server, quest_relay, adb_manager
  quest/         Unity project (Channel D + alert panel)
  pynq1/         vivado/, hls/tinycnn/, ps/channel_c.py
  pynq2/         vivado/, hls/voter/, ps/voter_host.py
  pi/            orchestrator, fault_scheduler, collector, healthcheck
  analysis/      metrics + plots for the paper
  config.yaml    IPs, ports, rates, tolerances, seeds
```

## 2. Shared modules (`common/`)

### 2.1 `config.yaml`
IPs and ports, tick rate (start 10 Hz, raise to 20 Hz if all channels keep up), voter deadline (start 150 ms), per-pair tolerances τ (filled by Phase 3), run seed.

Ports:
- UDP 6000 — `pynq2` voter input (all channel result packets)
- UDP 6001 — `pi` collector (verdicts + raw records)
- UDP 6002 — `win` relay (verdicts to forward to Quest)
- UDP 5000 — tick broadcast from `pi` (frame_id to process)
- TCP 7000 — control port on each node (start/stop/fault commands, JSON lines)
- TCP 8765 — Quest ↔ `win` relay (through `adb reverse tcp:8765 tcp:8765`)

Destinations: voter = 192.168.1.103, collector = 192.168.1.51, relay = 192.168.1.201. Tick broadcast goes to 192.168.1.255 from the Pi's eth0 only.

### 2.2 Result packet (binary, little-endian, 40 bytes)
| Field | Type | Notes |
|---|---|---|
| magic | u16 | 0xD1A5 |
| version | u8 | 1 |
| channel_id | u8 | A=1, B=2, C=3, D=4 |
| frame_id | u32 | from tick |
| t_send_ns | u64 | CLOCK_REALTIME, chrony-synced |
| status | u8 | 0 ok, bit0 = fault-injected (ground truth, for logs only; voter ignores it) |
| k | u8 | 5 |
| class_ids | u8[5] | GTSRB has 43 classes |
| logits_q | i16[5] | logit × 256, saturated |
| pad | u8[3] | spec originally said `u8[2]`, which totals 39; the 3rd byte makes the table and the wire 40 |
| crc32 | u32 | over all previous bytes |

Implement the same struct in: Python (`common/protocol.py`), C header (`common/protocol.h`, for PYNQ PS/HLS), C# (`quest/Assets/Scripts/Protocol.cs`). Unit test: round-trip encode/decode identical across all three.

### 2.3 Verdict packet (from voter)
`magic, frame_id u32, state u8 (0 OK, 1 DEGRADED, 2 SAFE_STOP), agree_mask u8 (6 pair bits), suspect_channel u8 (0 none), present_mask u8 (4 bits), t_decide_ns u64, pl_cycles u32, crc32`.

### 2.4 Tick packet
`frame_id u32, t_tick_ns u64, run_id u16` — broadcast by `pi`.

### 2.5 Control messages (TCP 7000, JSON lines)
`{"cmd":"start","run_id":..,"precision":"fp32|fp16","seed":..}`, `{"cmd":"stop"}`, `{"cmd":"fault","frame_id":..,"type":..,"params":{..}}`, `{"cmd":"status"}` → reply with health JSON.

## 3. `models/` (runs on `linux`)

1. `prepare_dataset.py` — GTSRB train/test, resize to 48×48 RGB, save **pre-processed uint8 arrays** (`test_u8.npy`, labels). All channels load this same file. Do not decode JPEGs per channel; decoder differences would contaminate the cross-vendor comparison.
2. `train_resnet18.py` — ResNet-18 adapted to 48×48, 43 classes. Save `resnet18_gtsrb.pt` + `resnet18_gtsrb.onnx` (opset ≥ 17, static shape 1×3×48×48).
3. `train_tinycnn.py` — FPGA model: conv3×3(3→16)+ReLU+maxpool → conv(16→32)+ReLU+maxpool → conv(32→64)+ReLU+maxpool → FC(64·6·6→43). Quantization-aware or post-training INT8 (per-tensor weights, power-of-two scales for easy HLS shifts).
4. `export_int8.py` — writes `pynq1/hls/tinycnn/weights.h` + a **bit-exact Python reference** (`tinycnn_ref.py`) used to verify HLS csim output.
5. Normalization constants fixed in `config.yaml`, applied identically everywhere.

Accept: ResNet-18 test accuracy reported; tinycnn INT8 accuracy reported; ref model matches HLS csim bit-exactly on 1,000 images.

## 4. `linux/`

### 4.1 `channel_a.py` (CUDA)
- Startup: `torch.backends.cudnn.allow_tf32=False`, `torch.backends.cuda.matmul.allow_tf32=False`, `cudnn.deterministic=True`, `cudnn.benchmark=False`. Log torch/CUDA/cuDNN/driver versions.
- Loop: receive tick → take image `frame_id % N` from `test_u8.npy` → infer → top-5 → packet → UDP to `192.168.1.103:6000` (and a copy to `192.168.1.51:6001`).
- Precision FP32 or FP16 (from start command).
- Fault hooks (shared module `common/faults.py`, used by A and B):
  - `weight_bitflip(layer, index, bit)` — flip, run one frame, restore.
  - `act_bitflip(layer, index, bit)` — forward hook on one frame.
  - `systematic_op(layer, kind)` — persistent perturbation on this backend only (e.g. add rounding bias / truncate mantissa in one conv output) for a window of frames.
  - `delay(ms)`, `drop`, `stale` (resend previous frame's result) — at the packet layer.
- Local CSV log per frame.

### 4.2 `hdmi_presenter.py`
- Fullscreen-window on the HDMI output at 1280×720@60 set via `gdctl` (`xrandr` cannot under Wayland). Run on `bench2` (.101), **not** on the riser-bound 4080. RGB, **full range**, dithering off, pixel values arrive unchanged.
- On tick: draw the 48×48 image scaled ×4 (nearest neighbour) at a fixed tile position (e.g. x=64,y=64, 192×192), plus a 32-bit frame_id barcode (32 blocks of 8×8 px, black/white) above the tile and a fixed 4-colour reference strip.
- **The LSB is cleared on the wire (`--step2`, i.e. draw `tile & 0xFE`).** The link delivers ±1 LSB jitter on ~0.6 % of pixels; clearing the LSB moves the payload out of it, so 7 bits per channel are hard-exact. Do not commit an 8-bit payload to the wire, and do not use `tile*2` clipped — it saturates above 127.
- `make_surface` indexes `[x][y]`, so the tile must be `swapaxes`-d before `blit` or every tile goes out transposed.
- Keep the window a `NOFRAME` surface pinned to the output origin after mapping; `pygame.FULLSCREEN` under XWayland produces a wrong scanout. Hold a frame with `--hold` (event-pumping), not a long `clock.tick`, or GNOME paints an "Is Not Responding" dialog over the frame.
- Accept: `pynq1` decodes the frame_id and recovers the 48×48 image bit-exactly after block-mean decode (see 7.3) for 1,000 consecutive frames. Decoded values are 7-bit, compared against `reference >> 1`.

## 5. `win/`

### 5.1 `channel_b.py`
Same code as `channel_a.py` (shared module), device = AMD GPU via AMD PyTorch on Windows. Log ROCm/PyTorch/driver versions. Windows Firewall: allow UDP 5000/6002 in, TCP 7000/8765.

### 5.2 `quest_relay.py`
- TCP server on 127.0.0.1:8765 (reached by the Quest through `adb reverse`).
- Quest → relay: result packets (framed with a 2-byte length) → forward as UDP to `192.168.1.103:6000` and copy to `192.168.1.51:6001`.
- Relay → Quest: ticks (from UDP 5000), verdicts (from UDP 6002), clock-sync pings.
- Clock-sync: NTP-style ping/pong over the TCP link so the Quest can compute its offset to the (synced) Windows clock; log offset and RTT every 10 s.

### 5.3 `adb_manager.py`
On start and on every USB reconnect: `adb devices` check → `adb reverse tcp:8765 tcp:8765` → `adb shell am broadcast -a com.oculus.vrpowermanager.prox_close` → `adb shell am start -n <package>/<activity>` → poll `adb shell dumpsys battery` every 60 s; send `stop` to the orchestrator if battery < 20%.

## 6. `quest/` (Unity 6, Android, Meta XR SDK / OpenXR, Unity Inference Engine)

Scripts:
1. `NetClient.cs` — TCP to 127.0.0.1:8765, length-framed, reconnect loop.
2. `DatasetStore.cs` — loads `test_u8.npy` from StreamingAssets.
3. `InferenceRunner.cs` — loads `resnet18_gtsrb.onnx`, GPU compute backend, FP16 where the backend uses it (log actual precision); same normalization as Python.
4. `Packetizer.cs` — builds the 40-byte packet (`Protocol.cs`).
5. `FaultHooks.cs` — on command: delay, drop, stale, forged result (wrong class with plausible logits).
6. `AlertPanel.cs` — world-locked panel: big state colour (OK / DEGRADED / SAFE_STOP), suspect channel name, top-1 of each channel, frame latency. Panel colour change happens in the same frame the verdict arrives.
7. `DisplayLogger.cs` — for each verdict shown, log frame_id, receive time, and the display time of the frame that first shows it (OpenXR predicted display time if exposed by the plugin, else render-loop timestamp), converted with the clock-sync offset. Pull log by `adb pull` after each run.
8. `ClockSync.cs` — handles relay ping/pong.

Settings: no boundary/guardian dependence, head pose not used, target 72 Hz to leave GPU headroom for inference.

Accept: 10 min run with no dropped ticks at 10 Hz; OVR Metrics frame-time log captured.

## 7. `pynq1/` — Channel C

### 7.1 Vivado design
HDMI input chain (dvi2rgb → video-in-to-AXI4-Stream → VDMA to DDR, as in the PYNQ base overlay) + HLS IP `tinycnn` (AXI-Lite control, AXI master to read the 48×48×3 input buffer and write 43 int32 logits) + AXI-Lite fault register block. Clock 100 MHz first.

### 7.2 HLS `tinycnn`
- INT8 weights in BRAM, INT32 accumulate, shift-requantize per layer, ReLU, maxpool.
- `fault_ctrl` register: write (layer, index, bit) → flips one weight bit until cleared.
- Report latency (cycles) and LUT/FF/DSP/BRAM.
- Accept: csim + cosim bit-exact vs `tinycnn_ref.py`.

### 7.3 `ps/channel_c.py`
Loop: read latest HDMI frame → **locate the tile by offset search** (the capture sits a few px off the nominal (64,64) and the offset varies, so never hard-code it) → decode barcode frame_id → crop 192×192 tile → **average each 4×4 block, halve, round** (this cancels the link's ±1 LSB jitter; a single-sample `>>1` gives only ~99.3 % and raw bytes never match) → compare against the expected checksum of `reference >> 1` (log mismatch) → run `tinycnn` → top-5 from 43 logits → packet (logits scaled) → UDP `192.168.1.103:6000` + copy `192.168.1.51:6001`. Control port 7000 for faults.
Discard the first two `readframe()` results after `start()`: one VDMA pool buffer is stale.

Note: Channel C is a different (smaller) model, so the voter uses its **label only**, not its logits.

## 8. `pynq2/` — Voter

### 8.1 Vivado design
Zynq PS + HLS IP `voter` (AXI-Lite in/out) + AXI GPIO to the 4 user LEDs and RGB LEDs + a free-running 64-bit cycle counter (AXI-Lite readable) for PL timing.

### 8.2 HLS `voter`
Inputs per frame: for each channel {present, top1, logit of own top-1, logit of each other channel's top-1 if in its top-5, arrival offset}. Config registers: τ for the 3 logit pairs (A-B, A-D, B-D), mode (1oo2-same-GPU, 1oo2 A-B, 2oo3 A-B-C, 2oo4 all), deadline.

Logic:
1. Missing channel at deadline → faulty.
2. Pair (i,j) agrees if top-1 equal AND (for logit pairs) |z_i − z_j| ≤ τ_ij on that class. Pairs with C: top-1 equal only.
3. Majority top-1 among present channels under the selected mode.
4. State: OK = all present agree; DEGRADED = majority exists, one channel outvoted (suspect = that channel); SAFE_STOP = no majority or fewer than the mode's minimum channels.
5. Output state, agree_mask, suspect, pl_cycles.

Accept: HLS testbench with a table of ≥ 50 hand-made cases (all states, ties, missing channels) passes.

### 8.3 `ps/voter_host.py` (C extension or tight Python loop)
UDP receive on 6000 → CRC check → group by frame_id → when all 4 present or deadline expires → write record to PL → read verdict → LEDs (green OK, amber DEGRADED, red SAFE_STOP) → send verdict to `192.168.1.51:6001` and `192.168.1.201:6002`. Log PS receive-to-verdict time and PL cycles separately (report both in the paper).

## 9. `pi/` — Raspberry Pi 5

1. `chrony` server config (allow 192.168.1.0/24, serve on 192.168.1.51); clients on all nodes. `healthcheck.py` checks offsets < 1 ms (Windows looser; log it).
2. `orchestrator.py` — reads `runs/*.yaml` (run_id, precision, mode, rate, frame count, fault plan), sends `start` to all nodes, broadcasts ticks at the set rate, sends `stop`, pulls logs (scp from nodes, `adb pull` via `win`).
3. `fault_scheduler.py` — seeded generator: picks frames, target channel, fault type and parameters; sends each `fault` command ≥ 1 s ahead; writes ground-truth CSV.
   Fault mix: transient weight/activation bit flips (A, B), BRAM weight bit flip (C), systematic op (A or B only), delay > deadline, drop, stale, forged (D).
4. `collector.py` — UDP 6001 → append raw records + verdicts to Parquet per run.
5. `healthcheck.py` — ping all, chrony offsets, each node's `status`, `adb devices` via `win`, one HDMI frame decoded on `pynq1`.

## 10. `analysis/` (run on `linux`)

1. Normal divergence: per-pair |Δlogit| distributions (no-fault runs, FP32 and FP16) → τ at 99.99th percentile → write back to `config.yaml`.
2. Coverage vs mode: detection rate per fault type for 1oo2-same-GPU (two runs on A), 1oo2 A-B, 2oo3, 2oo4.
3. Alarm budget: false alarms per operator-hour vs τ scale; mark the operating point at ≤ 1 alarm / 10 min (EEMUA 191 benchmark).
4. Fault-to-alert latency CDF (injection frame tick → verdict → Quest display time), per fault type.
5. Attribution confusion matrix (true faulty channel vs suspect_channel).
6. Voter cost table (PL cycles, PS time, resources) and Quest frame-time impact (OVR Metrics).
Output: PDF/PNG figures + CSV tables ready for the paper.

## 11. Build order (14 days)

1. Day 1–2: `common/`, `config.yaml`, chrony, healthcheck; static IPs.
2. Day 3–4: `models/`; channels A and B with logs; Phase-3 no-fault runs → τ.
3. Day 5–6: `hdmi_presenter` + `pynq1` capture + `tinycnn` HLS.
4. Day 7–8: `pynq2` voter HLS + host; end-to-end A+B+C.
5. Day 9: Quest app + relay + adb manager; end-to-end A+B+C+D.
6. Day 10–11: overnight fault campaigns.
7. Day 12–13: analysis + writing.
8. Day 14: submit.

Fallbacks: Quest late → display-only, 3 channels. `tinycnn` late → Channel C on Pi CPU, keep FPGA voter.
