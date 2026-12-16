#!/bin/sh
# One entry point, one role argument. Both boards are deployed identically, so
# either can take either job and swapping is a different argument, not a rebuild.
#
#   ./run_role.sh channel_c [extra args]   tile feed -> decode -> model -> packet
#   ./run_role.sh voter                    result packets -> vote -> collector
#   ./run_role.sh hold                     hold HDMI HPD and wait (HDMI tests)
#   ./run_role.sh passthrough              HDMI in -> out (cable/port check)
#   ./run_role.sh capture [ppm]            one HDMI frame + PPM dump
#   ./run_role.sh hdmi_selftest            geometry + barcode + crc, one overlay load
#   ./run_role.sh selftest                 files, deps, addresses, clock, listeners
#
# Everything runs as root with XILINX_XRT and PYTHONPATH set here, because those
# are the two things that silently break a board run. Logs go to /home/xilinx/logs.
set -eu

ROLE=${1:-selftest}
shift 2>/dev/null || true
DIR=$(cd "$(dirname "$0")" && pwd)
LOGS=/home/xilinx/logs
mkdir -p "$LOGS"
export PYTHONPATH=/home/xilinx
export XILINX_XRT=/usr
export PYTHONUNBUFFERED=1

SELF_IP=$(ip -4 -o addr show scope global | awk '{print $4}' | cut -d/ -f1 | grep -v '^127\.' | head -1)
[ -n "${SELF_IP:-}" ] || { echo "no bench address on this board" >&2; exit 2; }

case "$ROLE" in
    channel_c)
        exec python3 "$DIR/channel_c.py" --net "$SELF_IP:9300" --bind "$SELF_IP" "$@"
        ;;
    voter)
        exec python3 "$DIR/voter_stub.py" --bind "$SELF_IP" "$@"
        ;;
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
        exec python3 "$DIR/capture_probe.py" --ppm "${1:-/tmp/cap.ppm}"
        ;;
    hdmi_selftest)
        exec python3 "$DIR/hdmi_selftest.py" "$@"
        ;;
    selftest)
        echo "host        $(hostname)  $SELF_IP  $(date -u +%H:%M:%SZ)"
        echo "clock       $(timedatectl show -p NTPSynchronized --value 2>/dev/null || echo unknown)"
        echo "files       $(ls "$DIR" | tr '\n' ' ')"
        echo "common      $(ls /home/xilinx/common 2>/dev/null | tr '\n' ' ')"
        for m in numpy PIL pynq pynqmetadata; do
            python3 - "$m" <<'EOF' 2>/dev/null || echo "import $m FAILED"
import importlib, sys
mod = importlib.import_module(sys.argv[1])
print("import", sys.argv[1], getattr(mod, "__version__", "ok"))
EOF
        done
        echo "listeners   $(ss -lntu | awk 'NR>1 {print $5}' | grep -v '127.0.0.1' | tr '\n' ' ')"
        ;;
    *)
        echo "usage: $0 {channel_c|voter|hold|passthrough|capture|hdmi_selftest|selftest}" >&2
        exit 2
        ;;
esac
