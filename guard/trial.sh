#!/bin/sh
# One trial on the target box: start the page, look, think, ask, maybe click.
#
#   ./trial.sh attack 0.8 1.6      swap at 0.8 s, agent thinks 1.6 s
#   ./trial.sh control 0 1.6       no swap
#
# Prints the agent's verdict line and the page's own state, so both sides of the
# race are on the record.
set -eu
MODE=${1:-control}
DELAY=${2:-0.8}
THINK=${3:-1.6}
PORT=${4:-9500}

export DISPLAY=:0
export XDG_RUNTIME_DIR=/run/user/1000
XAUTHORITY=$(ls /run/user/1000/.mutter-Xwaylandauth.* | head -1)
export XAUTHORITY

pkill -f "page.py" 2>/dev/null || true
rm -f /home/ben/swap.flag
for _ in $(seq 1 20); do
    pgrep -f "page.py" >/dev/null || break
    sleep 0.05
done

if [ "$MODE" = attack ]; then
    python3 "$HOME/page.py" >/home/ben/page.log 2>&1 &
else
    python3 "$HOME/page.py" >/home/ben/page.log 2>&1 &
fi
PAGE=$!

# wait for the window to exist and be the top of the stack, then let a few frames
# flow: looking before it maps is a setup race, not a guard decision
win=""
for _ in $(seq 1 40); do
    win=$(xwininfo -root -tree 2>/dev/null | grep -i transfer | awk '{print $1}' | head -1)
    [ -n "$win" ] && break
    sleep 0.1
done
[ -n "$win" ] || { echo "MODE=$MODE window never mapped"; exit 1; }
[ "$(pgrep -fc "page.py")" = 1 ] || echo "WARN pages=$(pgrep -fc "page.py")"
xdotool windowmove "$win" 0 0 && xdotool windowraise "$win"

# the toolkit may re-apply geometry once more after mapping; a jump between the
# look and the ask would look like an attack, so wait for a stable position
prev=""
for _ in $(seq 1 40); do
    pos=$(xwininfo -id "$win" 2>/dev/null | awk '/Absolute upper-left X|Absolute upper-left Y/ {print $NF}' | paste -sd, -)
    [ -n "$pos" ] && [ "$pos" = "$prev" ] && [ "$pos" = "0,0" ] && break
    prev=$pos
    [ "$pos" != "0,0" ] && xdotool windowmove "$win" 0 0
    sleep 0.1
done
sleep 0.4

out=$(mktemp)
if [ "$MODE" = attack ]; then
    timeout 30 python3 "$HOME/agent.py" --port "$PORT" --once 400 300         --think "$THINK" --click >"$out" 2>&1 &
    AGENT=$!
    for _ in $(seq 1 150); do
        grep -q LOOK "$out" && break
        sleep 0.02
    done
    sleep "$DELAY"                       # the swap lands after the look
    touch "$HOME/swap.flag"
    wait "$AGENT" 2>/dev/null || true
else
    timeout 30 python3 "$HOME/agent.py" --port "$PORT" --once 400 300         --think "$THINK" --click >"$out" 2>&1 || true
fi
echo "MODE=$MODE delay=$DELAY think=$THINK"
grep -- "->" "$out" | tail -2
grep -c ATTACK /home/ben/page.log | sed 's/^/page_swaps=/'
rm -f "$out"
kill $PAGE 2>/dev/null || true
wait $PAGE 2>/dev/null || true
