#!/bin/sh
# Run ON a board (pushed by tools/board_fix.sh), once, before any overlay work.
# Collects the previous boot's evidence, then removes the memory cliff.
set -u
say() { echo "== $*"; }

say logind
systemctl is-active systemd-logind
pgrep -a logind | head -2

say oom-previous-boot
journalctl -b -1 -k --no-pager 2>/dev/null | grep -iE 'oom|out of memory|killed process' | tail -6
journalctl -b -1 -u systemd-logind --no-pager 2>/dev/null | tail -6

say cma-and-mem
grep -E 'CmaTotal|CmaFree|MemAvailable' /proc/meminfo

say swapfile
if [ ! -f /swapfile ]; then
    fallocate -l 1G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=1024 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
fi
swapon /swapfile 2>/dev/null || true
grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab

say services
systemctl disable --now jupyter-notebook 2>/dev/null
systemctl disable --now jupyter 2>/dev/null
systemctl disable --now nginx 2>/dev/null
snap stop surfshark 2>/dev/null || true

say logind-restart
systemctl restart systemd-logind
sleep 2
systemctl is-active systemd-logind

say after
grep -E 'SwapTotal|SwapFree|MemAvailable' /proc/meminfo
