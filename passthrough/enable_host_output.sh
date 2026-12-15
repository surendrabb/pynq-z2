#!/usr/bin/env bash
# Host-side output setup on bench2: enable HDMI-1 at 720p full range, but only
# once the board is actually presenting HPD.
#
#   ./passthrough/enable_host_output.sh
#
# Refuses to run while the connector reads disconnected, because mutter cannot
# enable a connector it cannot see (that is the black-screen trap).
set -eu
CONN=/sys/class/drm/card1-HDMI-A-1

status=$(cat "$CONN/status")
if [ "$status" != "connected" ]; then
    echo "HDMI-1 is '$status' — start the board in 'hold' mode first" >&2
    exit 1
fi

export XDG_RUNTIME_DIR=/run/user/1000
export DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus

gdctl set -L -M HDMI-1 -m 1280x720@60.000 -s 1 -r full -p
sleep 1
echo "enabled=$(cat "$CONN/enabled") dpms=$(cat "$CONN/dpms")"
