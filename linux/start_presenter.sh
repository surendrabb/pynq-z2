#!/bin/sh
# Launch the HDMI presenter onto the bench output (HDMI-1 on the 4080) and
# pin the window to that output's origin.
#
# Mutter ignores SDL_VIDEO_WINDOW_POS and re-centres the window on the primary
# display, so the window is moved with xdotool after it maps. The connector is
# kept lit by the kernel cmdline (video=HDMI-A-1:1280x720@60e) because the
# eGPU riser carries no HPD; do not touch gdctl while a run is up or mutter
# drops the output.
#
# Usage: start_presenter.sh [count] [start] [fps]
set -eu

OUT_X=${OUT_X:-3840}
COUNT=${1:-600}
START=${2:-0}
FPS=${3:-60}

DISPLAY=:0
export DISPLAY
XDG_RUNTIME_DIR=/run/user/1000
export XDG_RUNTIME_DIR
XAUTHORITY=$(ls /run/user/1000/.mutter-Xwaylandauth.* | head -1)
export XAUTHORITY
SDL_VIDEODRIVER=x11
export SDL_VIDEODRIVER

python3 "$(dirname "$0")/hdmi_presenter.py" --count "$COUNT" --start "$START" --fps "$FPS" &
pid=$!

for _ in 1 2 3 4 5 6 7 8 9 10; do
    # xdotool search --name finds nothing under this GNOME/XWayland build, so the
    # window id comes from xwininfo instead and the move is by id.
    win=$(xwininfo -root -tree 2>/dev/null | grep -i 'gtsrb-bench' | awk '{print $1}' | head -1)
    [ -n "${win:-}" ] && break
    sleep 0.3
done

if [ -n "${win:-}" ]; then
    xdotool windowmove "$win" "$OUT_X" 0 || true
fi

wait "$pid"
