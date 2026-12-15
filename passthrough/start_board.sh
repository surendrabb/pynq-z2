#!/usr/bin/env bash
# Run on a board (deployed by passthrough/deploy_remote.sh).
#
#   sudo env PYTHONPATH=/home/xilinx ./start_board.sh hold        # assert HPD, wait for source
#   sudo env PYTHONPATH=/home/xilinx ./start_board.sh passthrough # in -> out for a monitor check
#   sudo env PYTHONPATH=/home/xilinx ./start_board.sh capture     # one frame + PPM dump
#
# 'hold' must run before the host mode is set; 'capture' takes the VDMA, so stop
# 'hold' first.
set -eu
MODE=${1:-hold}
DIR=$(cd "$(dirname "$0")" && pwd)
export PYTHONPATH=/home/xilinx
export XILINX_XRT=/usr

case "$MODE" in
    hold)
        exec python3 "$DIR/hdmi_hpd_hold.py"
        ;;
    passthrough)
        while true; do
            python3 "$DIR/hdmi_passthrough.py" || true
            echo "=== restart ==="
            sleep 1
        done
        ;;
    capture)
        OUT=${2:-/tmp/cap.ppm}
        exec python3 "$DIR/capture_probe.py" --ppm "$OUT"
        ;;
    *)
        echo "usage: $0 {hold|passthrough|capture [ppm]}" >&2
        exit 2
        ;;
esac
