#!/bin/sh
# Bench wrapper: run the HDMI presenter in Quest mode.
#
# Same window pin as start_presenter.sh, but the tile content comes from the
# forwarded Quest passthrough stream instead of the dataset, and --step2 keeps
# the payload out of the LSB. Runs until killed.
#
# Usage: start_quest_presenter.sh [quest_port] [fps]
# NET_TILE=host:port also feeds the board over TCP (channel C without HDMI).
set -eu

OUT_X=${OUT_X:-0}
PORT=${1:-9201}
FPS=${2:-30}
NET_TILE=${NET_TILE:-}
CONTROL=${CONTROL:-9202}
SIZE=${SIZE:-1280x720}
NPY=${NPY:-}
SRC="--quest --quest-port $PORT"
[ -n "$NPY" ] && SRC="--npy $NPY"

DISPLAY=:0
export DISPLAY
XDG_RUNTIME_DIR=/run/user/1000
export XDG_RUNTIME_DIR
XAUTHORITY=$(ls /run/user/1000/.mutter-Xwaylandauth.* | head -1)
export XAUTHORITY
SDL_VIDEODRIVER=x11
export SDL_VIDEODRIVER

python3 "$(dirname "$0")/hdmi_presenter.py" $SRC \
    --step2 --fps "$FPS" --dump-every 60 --dump-dir /tmp/presenter \
    --control "$CONTROL" --size "$SIZE" ${NET_TILE:+--net-tile "$NET_TILE"} &
pid=$!

for _ in 1 2 3 4 5 6 7 8 9 10; do
    win=$(xwininfo -root -tree 2>/dev/null | grep -i 'gtsrb-bench' | awk '{print $1}' | head -1)
    [ -n "${win:-}" ] && break
    sleep 0.3
done

if [ -n "${win:-}" ]; then
    xdotool windowmove "$win" "$OUT_X" 0 || true
fi

wait "$pid"
