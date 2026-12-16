#!/usr/bin/env bash
# Bench helpers, so the commands live here instead of in the chat.
#
#   tools/board.sh wait  192.168.1.111        block until the board can work
#   tools/board.sh run   192.168.1.111 role [args]   one role, RESULT lines only
#   tools/board.sh put   192.168.1.111 file...       copy files to /home/xilinx/bench
#   tools/board.sh get   192.168.1.111 remote local  pull a file
#   tools/board.sh reboot 192.168.1.111       sync + reboot -f (power-cycle-safe)
#   tools/board.sh prep  192.168.1.111        zram swap + free RAM before a run
#   tools/board.sh hdmi  192.168.1.111        detached self-test, self-reboot, read log
#   tools/board.sh shell 192.168.1.111 'cmd' arbitrary command
#
# Board addresses: pynq1=192.168.1.111, pynq2=192.168.1.112.
# Password defaults to xilinx; override with PASS_BOARD.
set -u

KEY=${BOARD_KEY:-SHA256:dhJ3JZQRqeE5qv6ZQiMIyGhcLpOS1QXuPbQdJ6V8vwU}
PASS=${PASS_BOARD:-xilinx}
PLINK="/c/Program Files/PuTTY/plink.exe"
PSCP="/c/Program Files/PuTTY/pscp.exe"

cmd=${1:?"usage: board.sh {wait|run|put|get|reboot|shell} host ..."}
host=${2:?"no host given"}

remote() { "$PLINK" -batch -hostkey "$KEY" -pw "$PASS" "xilinx@$host" "$@"; }

case "$cmd" in
    wait)
        # loadavg < 1 and > 150 MB available keeps sshd alive through the boot
        for _ in $(seq 1 40); do
            out=$(remote 'cat /proc/loadavg; grep MemAvailable /proc/meminfo' 2>/dev/null)
            load=$(echo "$out" | awk 'NR==1 {print $1}')
            avail=$(echo "$out" | awk '/MemAvailable/ {print int($2/1024)}')
            if [ -n "${load:-}" ] && [ -n "${avail:-}" ] && \
               awk "BEGIN {exit !($load < 1.0 && $avail > 150)}"; then
                echo "ready $host load=$load avail=${avail}MB"
                exit 0
            fi
            sleep 3
        done
        echo "not ready: $host" >&2
        exit 1
        ;;
    run)
        role=${3:?"no role given"}
        shift 3
        remote "cd /home/xilinx/bench && echo $PASS | sudo -S -p '' env PYTHONPATH=/home/xilinx XILINX_XRT=/usr timeout ${RUN_TIMEOUT:-120} ./run_role.sh $role $* 2>&1 | grep -E 'RESULT|Traceback|Error|error'"
        ;;
    put)
        shift 2
        for f in "$@"; do
            "$PSCP" -batch -hostkey "$KEY" -pw "$PASS" "$f" "xilinx@$host:/home/xilinx/bench/" >/dev/null
        done
        ;;
    get)
        "$PSCP" -batch -hostkey "$KEY" -pw "$PASS" "xilinx@$host:$3" "$4" >/dev/null
        ;;
    prep)
        # overlay work on a 512 MB board pushes sshd's fork to failure; give it
        # swap and reclaim Jupyter instead of letting the daemon wedge
        remote "echo $PASS | sudo -S -p '' sh -c '
            modprobe zram 2>/dev/null || true
            [ -e /dev/zram0 ] && { zramctl /dev/zram0 -s 192M 2>/dev/null || true; swapon /dev/zram0 2>/dev/null || true; }
            systemctl stop jupyter-notebook 2>/dev/null || systemctl stop jupyter 2>/dev/null || true
            sysctl -qw vm.swappiness=100 vm.min_free_kbytes=16384' " >/dev/null 2>&1
        remote 'grep -E "SwapTotal|MemAvailable" /proc/meminfo'
        ;;
    hdmi)
        # overlay work wedges auth on these boards, so: start detached, let the
        # board reboot itself, and read the log after the next clean boot
        remote "cd /home/xilinx/bench && echo $PASS | sudo -S -p '' setsid -f sh -c 'env PYTHONPATH=/home/xilinx XILINX_XRT=/usr ./run_role.sh hdmi_selftest > /home/xilinx/logs/st.log 2>&1; sync; echo xilinx | sudo -S -p \"\" reboot -f'" >/dev/null 2>&1
        echo "started on $host, waiting for the run + reboot"
        sleep "${HDMI_WAIT:-150}"
        for _ in $(seq 1 20); do
            remote 'echo up' >/dev/null 2>&1 && break
            sleep 6
        done
        remote "grep -E 'RESULT|Traceback|Error' /home/xilinx/logs/st.log"
        ;;
    reboot)
        remote 'sync; echo xilinx | sudo -S -p "" reboot -f' >/dev/null 2>&1 || true
        ;;
    shell)
        remote "$3"
        ;;
    *)
        echo "unknown command $cmd" >&2
        exit 2
        ;;
esac
