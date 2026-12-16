#!/usr/bin/env bash
# Wait until a board is actually ready to work: SSH answers, and the board is not
# still booting. Connecting during the boot window is what makes sshd look broken
# (it accepts TCP then stalls before the banner on these 512 MB boards).
#
#   ./passthrough/wait_ready.sh 192.168.1.111 [timeout_s]
#
# Exits 0 when loadavg < 1.0 and MemAvailable > 150 MB, 1 on timeout.
set -u

HOST=${1:?host}
TIMEOUT=${2:-120}
KEY=${BOARD_KEY:-SHA256:dhJ3JZQRqeE5qv6ZQiMIyGhcLpOS1QXuPbQdJ6V8vwU}
PLINK="/c/Program Files/PuTTY/plink.exe"

end=$(( $(date +%s) + TIMEOUT ))
while [ "$(date +%s)" -lt "$end" ]; do
    out=$("$PLINK" -batch -hostkey "$KEY" -pw "${PASS_BOARD:-xilinx}" \
        "xilinx@$HOST" 'cat /proc/loadavg; grep MemAvailable /proc/meminfo' 2>/dev/null) || {
            sleep 3; continue; }
    load=$(echo "$out" | awk 'NR==1 {print $1}')
    avail=$(echo "$out" | awk '/MemAvailable/ {print int($2/1024)}')
    [ -n "${load:-}" ] && [ -n "${avail:-}" ] || { sleep 3; continue; }
    if awk "BEGIN {exit !($load < 1.0 && $avail > 150)}"; then
        echo "ready $HOST load=$load avail=${avail}MB"
        exit 0
    fi
    echo "waiting $HOST load=$load avail=${avail}MB"
    sleep 3
done
echo "not ready after ${TIMEOUT}s: $HOST" >&2
exit 1
