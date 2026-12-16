#!/bin/sh
# Vibe session_start hook entry: make sure the voice bridge is up.
# Runs detached so it survives the hook process (Vibe kills background
# children when the hook exits on Linux).
exec setsid "$(dirname "$0")/start.sh" >/dev/null 2>&1 < /dev/null &
exit 0
