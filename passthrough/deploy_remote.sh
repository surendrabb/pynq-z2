#!/usr/bin/env bash
# Copy and configure every node for the passthrough chain.
#
#   PASS_PI=<pw> PASS_BENCH=<pw> PASS_BOARD=<pw> ./passthrough/deploy_remote.sh
#
# Idempotent: rewrites the deployed copies, makes the launchers executable and,
# with --start, brings the sinks up. Host keys are passed with -hostkey (PuTTY)
# so nothing prompts.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
START=${1:-}

PI_HOST=${PI_HOST:-192.168.1.51}
BENCH_HOST=${BENCH_HOST:-192.168.1.101}
BOARD_HOST=${BOARD_HOST:-192.168.1.103}

PI_USER=${PI_USER:-ben}
BENCH_USER=${BENCH_USER:-ben}
BOARD_USER=${BOARD_USER:-xilinx}

PI_KEY=${PI_KEY:-SHA256:NgIMQgEGvhKK8cAQOvg1n3A6DaGGV1M9P6kJ7ywYwYA}
BENCH_KEY=${BENCH_KEY:-SHA256:QHeMUJ1iuTducyydl8t9R+23CTxTEpz7uH5YttH/uBY}
BOARD_KEY=${BOARD_KEY:-SHA256:dhJ3JZQRqeE5qv6ZQiMIyGhcLpOS1QXuPbQdJ6V8vwU}

PSCP="/c/Program Files/PuTTY/pscp.exe"
PLINK="/c/Program Files/PuTTY/plink.exe"

: "${PASS_PI:?set PASS_PI}"
: "${PASS_BENCH:?set PASS_BENCH}"
: "${PASS_BOARD:?set PASS_BOARD}"

remote() {  # host user key pass cmd...
    local host=$1 user=$2 key=$3 pass=$4; shift 4
    printf '%s\n' "$pass" | "$PLINK" -batch -hostkey "$key" -pw "$pass" \
        "$user@$host" "$@"
}

copy() {    # host user key pass src dst
    local host=$1 user=$2 key=$3 pass=$4 src=$5 dst=$6
    "$PSCP" -batch -hostkey "$key" -pw "$pass" "$src" "$user@$host:$dst"
}

echo "== pi ($PI_HOST)"
remote "$PI_HOST" "$PI_USER" "$PI_KEY" "$PASS_PI" "mkdir -p /home/$PI_USER/passthrough"
copy "$PI_HOST" "$PI_USER" "$PI_KEY" "$PASS_PI" "$ROOT/pi/passthrough_sink.py" \
    "/home/$PI_USER/passthrough_sink.py"
copy "$PI_HOST" "$PI_USER" "$PI_KEY" "$PASS_PI" "$ROOT/passthrough/start_pi.sh" \
    "/home/$PI_USER/start_pi.sh"
remote "$PI_HOST" "$PI_USER" "$PI_KEY" "$PASS_PI" "chmod +x /home/$PI_USER/start_pi.sh"

echo "== bench2 ($BENCH_HOST)"
copy "$BENCH_HOST" "$BENCH_USER" "$BENCH_KEY" "$PASS_BENCH" "$ROOT/linux/hdmi_presenter.py" \
    "/home/$BENCH_USER/hdmi_presenter.py"
copy "$BENCH_HOST" "$BENCH_USER" "$BENCH_KEY" "$PASS_BENCH" "$ROOT/linux/start_quest_presenter.sh" \
    "/home/$BENCH_USER/start_quest_presenter.sh"
copy "$BENCH_HOST" "$BENCH_USER" "$BENCH_KEY" "$PASS_BENCH" "$ROOT/passthrough/start_presenter.sh" \
    "/home/$BENCH_USER/start_presenter.sh"
remote "$BENCH_HOST" "$BENCH_USER" "$BENCH_KEY" "$PASS_BENCH" \
    "chmod +x /home/$BENCH_USER/start_presenter.sh /home/$BENCH_USER/start_quest_presenter.sh"

echo "== board ($BOARD_HOST)"
remote "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" "$PASS_BOARD" "mkdir -p /home/$BOARD_USER/bench"

# Bitstream: push ours when present, otherwise report what the board already has
# so the live build is identifiable in the log.
BIT_SRC=$(ls "$ROOT/pynq1/bitstream/"*.bit 2>/dev/null | head -1 || true)
if [ -n "$BIT_SRC" ]; then
    copy "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" "$PASS_BOARD" "$BIT_SRC" \
        "/home/$BOARD_USER/bench/base.bit"
    remote "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" "$PASS_BOARD" \
        "echo $PASS_BOARD | sudo -S -p '' cp /home/$BOARD_USER/bench/base.bit /home/xilinx/pynq/overlays/base/base.bit"
    echo "   bitstream pushed: $(basename "$BIT_SRC")"
else
    remote "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" "$PASS_BOARD" \
        "echo -n '   board bitstream: '; sha256sum /home/xilinx/pynq/overlays/base/base.bit 2>/dev/null || echo MISSING"
fi

for f in hdmi_hpd_hold.py hdmi_passthrough.py capture_probe.py; do
    copy "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" "$PASS_BOARD" "$ROOT/pynq1/ps/$f" \
        "/home/$BOARD_USER/bench/$f"
done
copy "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" "$PASS_BOARD" "$ROOT/passthrough/start_board.sh" \
    "/home/$BOARD_USER/bench/start_board.sh"
remote "$BOARD_HOST" "$BOARD_USER" "$BOARD_KEY" "$PASS_BOARD" \
    "chmod +x /home/$BOARD_USER/bench/start_board.sh"

if [ "$START" = "--start" ]; then
    echo "== starting sinks"
    remote "$PI_HOST" "$PI_USER" "$PI_KEY" "$PASS_PI" \
        "cd /home/$PI_USER && setsid -f ./start_pi.sh >/home/$PI_USER/sink.log 2>&1"
    remote "$BENCH_HOST" "$BENCH_USER" "$BENCH_KEY" "$PASS_BENCH" \
        "cd /home/$BENCH_USER && OUT_X=0 setsid -f ./start_presenter.sh >/home/$BENCH_USER/presenter.log 2>&1"
fi

echo "deployed. bring-up order: board 'hold' -> host mode -> presenter -> quest -> capture"
