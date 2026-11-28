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

if [ -n "$(git -C "$APP_DIR" diff --name-only --diff-filter=U)" ]; then
    echo "ERROR: Git has unresolved conflicts; resolve them before updating."
    exit 1
fi

REBASE_MERGE="$(git -C "$APP_DIR" rev-parse --git-path rebase-merge)"
REBASE_APPLY="$(git -C "$APP_DIR" rev-parse --git-path rebase-apply)"
case "$REBASE_MERGE" in
    /*) ;;
    *) REBASE_MERGE="$APP_DIR/$REBASE_MERGE" ;;
esac
case "$REBASE_APPLY" in
    /*) ;;
    *) REBASE_APPLY="$APP_DIR/$REBASE_APPLY" ;;
esac

if git -C "$APP_DIR" rev-parse --quiet --verify MERGE_HEAD >/dev/null 2>&1 ||
    git -C "$APP_DIR" rev-parse --quiet --verify CHERRY_PICK_HEAD >/dev/null 2>&1 ||
    git -C "$APP_DIR" rev-parse --quiet --verify REVERT_HEAD >/dev/null 2>&1 ||
    [ -d "$REBASE_MERGE" ] ||
    [ -d "$REBASE_APPLY" ]; then
    echo "ERROR: A Git merge or rebase is in progress; finish or abort it before updating."
    exit 1
fi

if ! git -C "$APP_DIR" diff --cached --quiet -- data/settings.json; then
    echo "ERROR: data/settings.json has staged changes."
    echo "Commit or unstage them before updating; no files were changed."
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

SETTINGS_FILE="$APP_DIR/data/settings.json"
CONFIG_ROOT="${XDG_CONFIG_HOME:-$HOME/.config}"
case "$CONFIG_ROOT" in
    /*) ;;
    *) CONFIG_ROOT="$HOME/.config" ;;
esac
USER_CONFIG_DIR="$CONFIG_ROOT/frameos"
USER_SETTINGS="$USER_CONFIG_DIR/settings.json"
BACKUP_DIR="$HOME/.local/share/frameos"
mkdir -p "$BACKUP_DIR"
SETTINGS_BACKUP="$(mktemp "$BACKUP_DIR/settings-update.XXXXXX")"
SETTINGS_ORIGINAL_EXISTS=0
SETTINGS_RESET=0
UPDATE_SUCCEEDED=0
TEMP_USER_SETTINGS=""
TEMP_TRACKED_SETTINGS=""

cleanup_update() {
    result=$?
    trap - EXIT HUP INT TERM
    if [ -n "$TEMP_USER_SETTINGS" ]; then
        rm -f "$TEMP_USER_SETTINGS"
    fi
    if [ -n "$TEMP_TRACKED_SETTINGS" ]; then
        rm -f "$TEMP_TRACKED_SETTINGS"
    fi
    if [ "$UPDATE_SUCCEEDED" -ne 1 ] && [ "$SETTINGS_RESET" -eq 1 ]; then
        if [ "$SETTINGS_ORIGINAL_EXISTS" -eq 1 ]; then
            if ! cp -p "$SETTINGS_BACKUP" "$SETTINGS_FILE"; then
                echo "ERROR: Could not restore local settings."
                echo "Backup remains at $SETTINGS_BACKUP"
                exit 1
            fi
        else
            if ! rm -f "$SETTINGS_FILE"; then
                echo "ERROR: Could not remove the temporary tracked settings file."
                echo "Backup remains at $SETTINGS_BACKUP"
                exit 1
            fi
        fi
    fi
    rm -f "$SETTINGS_BACKUP"
    exit "$result"
}
trap cleanup_update EXIT
trap 'exit 1' HUP INT TERM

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

if [ -e "$SETTINGS_FILE" ]; then
    SETTINGS_ORIGINAL_EXISTS=1
    cp -p "$SETTINGS_FILE" "$SETTINGS_BACKUP"
    chmod 600 "$SETTINGS_BACKUP"
fi

if [ -e "$SETTINGS_FILE" ] && [ ! -e "$USER_SETTINGS" ]; then
    mkdir -p "$USER_CONFIG_DIR"
    chmod 700 "$USER_CONFIG_DIR"
    TEMP_USER_SETTINGS="$(mktemp "$USER_CONFIG_DIR/.settings.XXXXXX")"
    cp "$SETTINGS_FILE" "$TEMP_USER_SETTINGS"
    chmod 600 "$TEMP_USER_SETTINGS"
    if [ ! -e "$USER_SETTINGS" ]; then
        mv "$TEMP_USER_SETTINGS" "$USER_SETTINGS"
    else
        rm -f "$TEMP_USER_SETTINGS"
    fi
    TEMP_USER_SETTINGS=""
fi

if git -C "$APP_DIR" ls-files --error-unmatch -- data/settings.json >/dev/null 2>&1; then
    if ! git -C "$APP_DIR" diff --quiet HEAD -- data/settings.json; then
        TEMP_TRACKED_SETTINGS="$(mktemp "$APP_DIR/data/.settings.XXXXXX")"
        if ! git -C "$APP_DIR" show HEAD:data/settings.json > "$TEMP_TRACKED_SETTINGS"; then
            echo "ERROR: Could not prepare the tracked settings file for update."
            exit 1
        fi
        mv "$TEMP_TRACKED_SETTINGS" "$SETTINGS_FILE"
        TEMP_TRACKED_SETTINGS=""
        SETTINGS_RESET=1
    fi
elif [ -e "$SETTINGS_FILE" ]; then
    rm -f "$SETTINGS_FILE"
    SETTINGS_RESET=1
fi

echo "Pulling latest code..."
git -C "$APP_DIR" pull --ff-only
UPDATE_SUCCEEDED=1
rm -f "$SETTINGS_BACKUP"
trap - EXIT HUP INT TERM

echo "Starting FrameOS fullscreen..."
exec "$APP_DIR/scripts/launch.sh"
