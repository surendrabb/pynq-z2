#!/usr/bin/env bash
# Run on the Pi (deployed by passthrough/deploy_remote.sh).
set -eu
PORT=${1:-9200}
mkdir -p /home/ben/passthrough
exec python3 /home/ben/passthrough_sink.py --port "$PORT" \
    --out /home/ben/passthrough --save-every 30
