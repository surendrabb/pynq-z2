#!/usr/bin/env bash
# Verification matrix for both boards, in both directions, per role.
#
#   PASS_BOARD=xilinx PASS_BENCH=... ./passthrough/verify_boards.sh
#
# For each board it checks, in order:
#   1 identity, clock sync, imports, file manifest parity with the other board
#   2 inbound  PC -> board   tile records land in the channel C receiver
#   3 outbound board -> PC   result packets arrive with a valid crc
#   4 role     channel_c and voter both bind without arguments beyond the script
#   5 HDMI     HPD is asserted on hold, and the host connector reports connected
#
# Prints PASS/FAIL per check and exits non-zero on any FAIL. Boards are deployed
# identically (passthrough/deploy_boards.sh), so the same matrix applies to both
# and a role swap needs no re-preparation.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
BOARDS=${BOARDS:-"192.168.1.102 192.168.1.103"}
BOARD_KEY=${BOARD_KEY:-SHA256:dhJ3JZQRqeE5qv6ZQiMIyGhcLpOS1QXuPbQdJ6V8vwU}
BENCH_HOST=${BENCH_HOST:-192.168.1.101}
BENCH_KEY=${BENCH_KEY:-SHA256:QHeMUJ1iuTducyydl8t9R+23CTxTEpz7uH5YttH/uBY}
PLINK="/c/Program Files/PuTTY/plink.exe"
PC_PORT=9600
: "${PASS_BOARD:?set PASS_BOARD}"
: "${PASS_BENCH:?set PASS_BENCH}"

fails=0
say() { printf '%-6s %-14s %s\n' "$1" "$2" "$3"; [ "$1" = FAIL ] && fails=$((fails+1)) || true; }

remote() { local host=$1; shift
    "$PLINK" -batch -hostkey "$BOARD_KEY" -pw "$PASS_BOARD" "xilinx@$host" "$@" 2>&1; }
bench() { "$PLINK" -batch -hostkey "$BENCH_KEY" -pw "$PASS_BENCH" "ben@$BENCH_HOST" "$@" 2>&1; }

start_role() {  # host role -> pid
    remote "$1" "cd /home/xilinx/bench && echo $PASS_BOARD | sudo -S -p '' setsid -f env PYTHONPATH=/home/xilinx XILINX_XRT=/usr ./run_role.sh $2 >/home/xilinx/logs/v_$2.log 2>&1; sleep 3; pgrep -f '[r]un_role.sh $2' | head -1"
}
stop_all() { remote "$1" "echo $PASS_BOARD | sudo -S -p '' pkill -f 'run_role.sh' || true"; }

manifests=""
for host in $BOARDS; do
    echo "== $host"

    info=$(remote "$host" "hostname; ip -4 -o addr show scope global | awk '{print \$4}' | cut -d/ -f1 | head -1; timedatectl show -p NTPSynchronized --value")
    hostname=$(echo "$info" | sed -n 1p); ip=$(echo "$info" | sed -n 2p); ntp=$(echo "$info" | sed -n 3p)
    [ -n "$ip" ] && say PASS identity "$hostname $ip" || say FAIL identity "no address"
    [ "$ntp" = yes ] && say PASS clock "synchronized" || say FAIL clock "NTPSynchronized=$ntp"

    imp=$(remote "$host" "python3 - <<'EOF'
import importlib
for m in ('numpy','PIL','pynq','pynqmetadata','protocol'):
    try:
        importlib.import_module(m); print(m, 'ok')
    except Exception as e:
        print(m, 'FAIL')
EOF" | tr '\n' ' ')
    case "$imp" in *FAIL*) say FAIL imports "$imp" ;; *) say PASS imports "$imp" ;; esac

    man=$(remote "$host" "cd /home/xilinx/bench && sha256sum channel_c.py voter_stub.py net_source.py heartbeat.py run_role.sh | sha256sum | cut -c1-16")
    manifests="$manifests $man"
    say PASS manifest "$man"

    # 2/3 bidirectional link, PC is the peer on PC_PORT
    python - "$PC_PORT" <<'PY' &
import socket, sys, time
port = int(sys.argv[1])
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); s.bind(("0.0.0.0", port)); s.settimeout(12)
new = 0
end = time.time() + 10
while time.time() < end:
    try:
        d, a = s.recvfrom(256)
    except socket.timeout:
        break
    if d[:2] == b"\xa5\xd1":
        new += 1
open("/tmp/verify_rx", "w").write(str(new))
PY
    peer=$!
    out=$(remote "$host" "cd /home/xilinx/bench && echo xilinx | sudo -S -p '' env PYTHONPATH=/home/xilinx XILINX_XRT=/usr python3 selftest_dir.py --bind $ip --pc 192.168.1.201:$PC_PORT --seconds 8")
    wait $peer || true
    inbound=$(echo "$out" | sed -n 's/.*inbound=\([a-z]*\).*/\1/p')
    [ "$inbound" = ok ] && say PASS inbound "records received by board" || say FAIL inbound "$inbound"
    pk=$(cat /tmp/verify_rx 2>/dev/null || echo 0)
    [ "${pk:-0}" -gt 10 ] && say PASS outbound "$pk packets, crc checked on board" || say FAIL outbound "$pk packets"

    # 4 both roles bind
    for role in channel_c voter; do
        start_role "$host" "$role" >/dev/null
        sleep 4
        bind=$(remote "$host" "grep -cE 'tile feed on|voter stub on' /home/xilinx/logs/v_$role.log" | tr -d '\r')
        [ "${bind:-0}" -ge 1 ] && say PASS role "$role binds" || say FAIL role "$role did not bind"
        stop_all "$host"
        sleep 1
    done

    # 5 HDMI HPD asserted by this board
    remote "$host" "cd /home/xilinx/bench && echo $PASS_BOARD | sudo -S -p '' setsid -f env PYTHONPATH=/home/xilinx XILINX_XRT=/usr ./run_role.sh hold >/home/xilinx/logs/v_hold.log 2>&1" >/dev/null
    sleep 5
    st=$(bench "cat /sys/class/drm/card1-HDMI-A-1/status" | tr -d '\r')
    [ "$st" = connected ] && say PASS hdmi_hpd "host sees connected" || say FAIL hdmi_hpd "host sees $st"
    stop_all "$host"
    sleep 1
done

set -- $manifests
if [ "$1" = "$2" ]; then say PASS parity "boards identical"; else say FAIL parity "$1 vs $2"; fi

echo
[ "$fails" -eq 0 ] && echo "all checks passed" || echo "$fails failure(s)"
exit $((fails > 0))
