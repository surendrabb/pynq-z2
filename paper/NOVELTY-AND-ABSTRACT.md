# Novelty position, abstract sentence, contribution bullets

Written 2026-12-16 against the *built* system, not the aspiration. Everything
claimed here runs today.

## What the contribution is, precisely

A wired, wearable-to-edge-cluster sensing path in which a Quest 3 passthrough
camera feeds a heterogeneous edge cluster over USB (`adb reverse`) and bench
Ethernet, with explicit recovery for the two failure modes that make this link
look random (Horizon camera revocation on dismount, `adbd` dropping reverse
mappings when its host connection closes), and a Pi-side decision stage that
rates scene complexity on the incoming frames and degrades the pipeline when the
scene gets hard.

Novelty is **integration + reliability + closed loop**, not a new model:

| Element | Why it is not the default |
|---|---|
| Wired head, no airtime | Quest camera demos are Wi-Fi/WebRTC; removing airtime from the timing path is a cleaner, more reproducible claim than wireless streaming numbers. |
| Documented recovery | Both failure modes are real, both are handled and tested by force-stop / replug, both are written down. Most demos silently die instead. |
| Scene-complexity decision on the Pi | Uses ITU-T P.910 SI/TI, not a hand-waved "load", and acts on the result by degrading the feed. Turns transport into a cognitive-load-aware front end. |
| Wearable sensor into a multi-FPGA edge cluster | Past the headset's own compute and past pure cloud, into a bench cluster with a Pi and two PYNQs. |

Honest scope: channel C currently runs over the network, not HDMI capture (the
Z2 has no receiver chip; the DVI adapter is on order). The 6 fps source rate is
functional, not a performance claim.

## Abstract sentence

> A Quest 3 passthrough camera feeds a heterogeneous edge cluster over a fully
> wired USB-and-Ethernet path, with explicit recovery for headset camera
> revocation and reverse-tunnel loss, while a Raspberry Pi rates scene
> complexity on ITU-T P.910 spatial and temporal information and degrades the
> feed under load — keeping wireless airtime out of the timing path entirely.

## Contribution bullets

1. **Wired wearable-to-edge path.** USB `adb reverse` plus switched Ethernet
   carries 1280×720 passthrough at ~6 fps into the cluster with no wireless hop;
   the transport is integrity-checked per record (crc32) and gated at 1000/1000
   frames, with a 303k-frame overnight run and zero integrity faults.
2. **Failure-mode recovery as a first-class component.** Camera access is
   revoked by Horizon OS on dismount while the app still reports the camera as
   playing, and `adbd` drops reverse mappings on host disconnect. A supervisor
   detects both from the data stream (stall, tunnel presence) and recovers;
   both behaviours are documented with reproductions.
3. **Cognitive-load-aware adaptation.** ITU-T P.910 §7.8 SI/TI are computed on
   the Pi at a fixed analysis resolution, classified with hysteresis against
   bench-calibrated thresholds, and the decision is acted on by decimating the
   tile feed — the loop is closed, not merely logged.
4. **Measured, not asserted.** Every hop has a test record in
   `tests/CAPTURE-TESTS.md`, including the ones that failed, and the numbers the
   paper would cite are the same numbers used to accept the build.

## What to keep out of the claim

- Bit-exact HDMI capture (blocked on the adapter; the current path is
  level-exact at best and the tile is built upstream).
- Dual-PYNQ parallelism (only one board carries C today; the voter board is
  running the capture role because that is where the cable is).
- Anything about model accuracy: the channel still uses the stub model.
