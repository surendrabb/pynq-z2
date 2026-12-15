#!/usr/bin/env bash
# Launch the Quest app against the receiver (run on the PC).
# extras: host, port, fps, quality, width, height.
set -eu
HOST=${HOST:-192.168.8.7}
PORT=${PORT:-9100}
FPS=${FPS:-10}
PKG=com.ieee.bench.passthroughstream
ACT=$PKG/com.unity3d.player.UnityPlayerGameActivity

adb shell svc power stayon true >/dev/null 2>&1 || true
adb shell settings put secure lockscreen.disabled 1 >/dev/null 2>&1 || true
adb shell input keyevent KEYCODE_WAKEUP >/dev/null 2>&1 || true
adb shell wm dismiss-keyguard >/dev/null 2>&1 || true
# keeps the runtime from sleeping / reclaiming focus while off-head
adb shell am broadcast -a com.oculus.vrpowermanager.prox_close >/dev/null 2>&1 || true

adb shell pm grant "$PKG" horizonos.permission.HEADSET_CAMERA >/dev/null 2>&1 || true

exec adb shell am start -n "$ACT" --es host "$HOST" --ei port "$PORT" --ei fps "$FPS"
