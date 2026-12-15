#!/usr/bin/env bash
# PC receiver for the Quest passthrough stream.
# Wraps win/quest_passthrough_receiver.py with the bench addresses baked in.
set -eu

ROOT=$(cd "$(dirname "$0")/.." && pwd)
LISTEN=${LISTEN:-192.168.8.7}
PORT=${PORT:-9100}
OUT=${OUT:-runs/passthrough/frames}
SAVE_EVERY=${SAVE_EVERY:-300}

# Sinks: Pi files, bench2 presenter. Drop one by clearing the var.
PI_SINK=${PI_SINK-192.168.1.51:9200}
BENCH_SINK=${BENCH_SINK-192.168.1.101:9201}

forwards=()
[ -n "$PI_SINK" ] && forwards+=("$PI_SINK")
[ -n "$BENCH_SINK" ] && forwards+=("$BENCH_SINK")

cd "$ROOT"
exec python win/quest_passthrough_receiver.py \
    --listen "$LISTEN" --port "$PORT" \
    --out "$OUT" --save-every "$SAVE_EVERY" \
    --forward "${forwards[@]}"
