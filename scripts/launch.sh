#!/bin/sh
# Starts FrameOS. Errors go to ~/.local/share/frameos/logs/launch.err
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
LOG_DIR="$HOME/.local/share/frameos/logs"
mkdir -p "$LOG_DIR"
cd "$APP_DIR" || exit 1
# keep the screen awake while FrameOS runs
xset s off -dpms s noblank 2>/dev/null
exec python3 main.py "$@" 2>>"$LOG_DIR/launch.err"
