#!/bin/sh
set -eu

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1

if [ "$(uname -s)" != "Linux" ]; then
    echo "ERROR: This updater is intended for the Linux tablet."
    exit 1
fi

if ! git -C "$APP_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "ERROR: $APP_DIR is not a Git working tree."
    exit 1
fi

frameos_pids() {
    python3 - "$APP_DIR" <<'PY'
import os
import re
import sys

app_dir = os.path.realpath(sys.argv[1])
for entry in os.scandir("/proc"):
    if not entry.name.isdigit():
        continue
    pid = entry.name
    try:
        if os.readlink(os.path.join(entry.path, "cwd")) != app_dir:
            continue
        with open(os.path.join(entry.path, "cmdline"), "rb") as cmdline_file:
            args = [os.fsdecode(arg) for arg in cmdline_file.read().split(b"\0") if arg]
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        continue
    if len(args) < 2:
        continue
    executable = os.path.basename(args[0])
    if not re.fullmatch(r"python(?:\d+(?:\.\d+)*)?", executable):
        continue
    if args[1] in ("main.py", os.path.join(app_dir, "main.py")):
        print(pid)
PY
}

echo "Checking for a running FrameOS kiosk..."
PIDS="$(frameos_pids)"
if [ -n "$PIDS" ]; then
    echo "Stopping FrameOS..."
    for pid in $PIDS; do
        if kill -0 "$pid" 2>/dev/null; then
            kill -TERM "$pid"
        fi
    done

    attempt=0
    while [ "$attempt" -lt 10 ] && [ -n "$(frameos_pids)" ]; do
        sleep 1
        attempt=$((attempt + 1))
    done
    if [ -n "$(frameos_pids)" ]; then
        echo "ERROR: FrameOS did not stop; refusing to update while it is running."
        exit 1
    fi
fi

echo "Pulling latest code..."
git -C "$APP_DIR" pull --ff-only

echo "Starting FrameOS fullscreen..."
exec "$APP_DIR/scripts/launch.sh"
