#!/bin/sh
# Start the Vibe voice bridge in the background, logging to bridge.log.
# Exits silently if something already listens on the health endpoint.
BRIDGE_DIR="$(cd "$(dirname "$0")" && pwd)"
LOG="$BRIDGE_DIR/bridge.log"
PIDFILE="$BRIDGE_DIR/bridge.pid"

if curl -sf -m 2 "http://127.0.0.1:${VOICE_BRIDGE_PORT:-8766}/health" >/dev/null 2>&1; then
    exit 0
fi

if [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; then
    exit 0  # a bridge process exists but has not bound the port yet
fi

cd "$BRIDGE_DIR" || exit 1
nohup uv run --quiet --with aiohttp python "$BRIDGE_DIR/vibe_voice_bridge.py" \
    >>"$LOG" 2>&1 &
echo $! >"$PIDFILE"
