#!/usr/bin/env bash
# Run on bench2 (deployed by passthrough/deploy_remote.sh).
# Restarts the presenter in quest mode; expects HDMI-1 already enabled at 720p.
set -eu
PORT=${1:-9201}
FPS=${2:-30}

pkill -f hdmi_presenter.py 2>/dev/null || true
sleep 1

cd /home/ben
OUT_X=0 exec ./start_quest_presenter.sh "$PORT" "$FPS"
