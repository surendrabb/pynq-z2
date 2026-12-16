#!/usr/bin/env bash
# Put both boards into the *same* state: identical files, identical layout,
# identical deps, identical time source. Roles are chosen at run time with
# pynq1/ps/run_role.sh, so a board can be swapped between jobs without any
# preparation difference.
#
#   PASS_BOARD=xilinx ./passthrough/deploy_boards.sh
#
# Then on either board:
#   echo xilinx | sudo -S -p '' env PYTHONPATH=/home/xilinx ./run_role.sh channel_c
#
# Prints a manifest per board; compare the two manifest lines to see drift.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
BOARDS=${BOARDS:-"192.168.1.102 192.168.1.103"}
BOARD_KEY=${BOARD_KEY:-SHA256:dhJ3JZQRqeE5qv6ZQiMIyGhcLpOS1QXuPbQdJ6V8vwU}
PSCP="/c/Program Files/PuTTY/pscp.exe"
PLINK="/c/Program Files/PuTTY/plink.exe"
: "${PASS_BOARD:?set PASS_BOARD}"

remote() { local host=$1; shift
    "$PLINK" -batch -hostkey "$BOARD_KEY" -pw "$PASS_BOARD" "xilinx@$host" "$@"; }
copy() { local host=$1 src=$2 dst=$3
    "$PSCP" -batch -hostkey "$BOARD_KEY" -pw "$PASS_BOARD" "$src" "xilinx@$host:$dst"; }

FILES="channel_c.py voter_stub.py net_source.py selftest_dir.py barcode.py decode_tile.py model.py heartbeat.py hdmi_hpd_hold.py hdmi_passthrough.py capture_probe.py run_role.sh"

for host in $BOARDS; do
    echo "== $host"
    remote "$host" "mkdir -p /home/xilinx/bench /home/xilinx/common /home/xilinx/logs"
    for f in $FILES; do
        src="$ROOT/pynq1/ps/$f"
        [ "$f" = heartbeat.py ] && src="$ROOT/common/heartbeat.py"
        copy "$host" "$src" "/home/xilinx/bench/$f"
    done
    copy "$host" "$ROOT/common/protocol.py" "/home/xilinx/common/protocol.py"
    remote "$host" "chmod +x /home/xilinx/bench/run_role.sh"
    remote "$host" "echo '$PASS_BOARD' | sudo -S -p '' sh -c \
        '[ -f /etc/systemd/timesyncd.conf ] && sed -i \"s|^#*NTP=.*|NTP=192.168.1.51|\" /etc/systemd/timesyncd.conf && systemctl restart systemd-timesyncd'"
    sum=$(remote "$host" "cd /home/xilinx/bench && sha256sum $FILES | sha256sum | cut -c1-16" | tr -d '
')
    echo "   fileset $sum"
done

echo
echo "roles: ./run_role.sh {channel_c|voter|hold|passthrough|capture|selftest}"
