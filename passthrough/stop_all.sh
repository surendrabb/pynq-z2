#!/usr/bin/env bash
# Stop everything the passthrough chain started. Safe to run twice.
# Needs the same PASS_* env vars as deploy_remote.sh.
set -eu

PI_HOST=${PI_HOST:-192.168.1.51}
BENCH_HOST=${BENCH_HOST:-192.168.1.101}
BOARD_HOST=${BOARD_HOST:-192.168.1.103}
PI_KEY=${PI_KEY:-SHA256:NgIMQgEGvhKK8cAQOvg1n3A6DaGGV1M9P6kJ7ywYwYA}
BENCH_KEY=${BENCH_KEY:-SHA256:QHeMUJ1iuTducyydl8t9R+23CTxTEpz7uH5YttH/uBY}
BOARD_KEY=${BOARD_KEY:-SHA256:dhJ3JZQRqeE5qv6ZQiMIyGhcLpOS1QXuPbQdJ6V8vwU}
PLINK="/c/Program Files/PuTTY/plink.exe"

stop() { local host=$1 user=$2 key=$3 pass=$4 cmd=$5
    printf '%s\n' "$pass" | "$PLINK" -batch -hostkey "$key" -pw "$pass" \
        "$user@$host" "$cmd" || true
}

stop "$PI_HOST" ben "$PI_KEY" "${PASS_PI:-}" "pkill -f passthrough_sink.py"
stop "$BENCH_HOST" ben "$BENCH_KEY" "${PASS_BENCH:-}" "pkill -f hdmi_presenter.py"
stop "$BOARD_HOST" xilinx "$BOARD_KEY" "${PASS_BOARD:-}" \
    "echo ${PASS_BOARD:-} | sudo -S -p '' pkill -f hdmi_hpd_hold.py; pkill -f channel_c.py; pkill -f hdmi_passthrough.py"

adb shell am force-stop com.ieee.bench.passthroughstream 2>/dev/null || true
adb reverse --remove-all 2>/dev/null || true
echo "stopped"
