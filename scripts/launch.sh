#!/bin/sh
# Starts FrameOS. Errors go to ~/.local/share/frameos/logs/launch.err
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
LOG_DIR="$HOME/.local/share/frameos/logs"
mkdir -p "$LOG_DIR"
cd "$APP_DIR" || exit 1
case "$(uname -s)" in
    Darwin)
        if command -v brew >/dev/null 2>&1; then
            PYTHON="$(brew --prefix)/bin/python3"
        else
            PYTHON="$(command -v python3)"
        fi
        ;;
    *)
        # Keep the screen awake while FrameOS runs.
        xset s off -dpms s noblank 2>/dev/null
        if [ -x /usr/bin/python3 ]; then
            PYTHON=/usr/bin/python3
        else
            PYTHON="$(command -v python3)"
        fi
        ;;
esac
exec "$PYTHON" main.py "$@" 2>>"$LOG_DIR/launch.err"
