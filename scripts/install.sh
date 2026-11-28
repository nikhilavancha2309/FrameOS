#!/bin/sh
# Usage: ./scripts/install.sh [--autostart]
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
echo "FrameOS installer"
echo "Architecture: $(uname -m)"

OS="$(uname -s)"
case "$OS" in
    Darwin)
        if ! command -v brew >/dev/null 2>&1; then
            echo "ERROR: Homebrew is required on macOS. Install it from https://brew.sh/"
            exit 1
        fi
        BREW_PREFIX="$(brew --prefix)" || exit 1
        PYTHON="$BREW_PREFIX/bin/python3"
        INSTALL_DEPS="brew install python3 pygobject3 gtk+3"
        if [ ! -x "$PYTHON" ]; then
            echo "ERROR: Homebrew Python is missing. Run: $INSTALL_DEPS"
            exit 1
        fi
        ;;
    Linux)
        if ! command -v python3 >/dev/null 2>&1; then
            echo "ERROR: python3 not found. Run: sudo apt install python3"
            exit 1
        fi
        PYTHON="$(command -v python3)"
        INSTALL_DEPS="sudo apt update && sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0"
        ;;
    *)
        echo "ERROR: Unsupported operating system: $OS"
        exit 1
        ;;
esac

if ! "$PYTHON" - <<'PY'
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf
import cairo
PY
then
    echo "ERROR: GTK3 / PyGObject / cairo bindings missing."
    echo "Install them with: $INSTALL_DEPS"
    exit 1
fi

if [ "$OS" = "Darwin" ]; then
    command -v afplay >/dev/null 2>&1 || echo "WARNING: afplay missing (alarm sound)"
else
    command -v aplay >/dev/null 2>&1 || echo "WARNING: aplay missing (alarm sound): sudo apt install alsa-utils"
fi
mkdir -p "$APP_DIR/photos" "$APP_DIR/data" "$HOME/.local/share/frameos/logs"
chmod +x "$APP_DIR/main.py" "$APP_DIR/scripts/"*.sh
echo "Dependencies OK. Photos folder: $APP_DIR/photos"

if [ "$1" = "--autostart" ]; then
    if [ "$OS" = "Darwin" ]; then
        APP_DIR="$APP_DIR" HOME="$HOME" "$PYTHON" - <<'PY'
import os
import plistlib

app_dir = os.environ["APP_DIR"]
agent_dir = os.path.join(os.environ["HOME"], "Library", "LaunchAgents")
os.makedirs(agent_dir, exist_ok=True)
path = os.path.join(agent_dir, "com.frameos.app.plist")
with open(path, "wb") as plist_file:
    plistlib.dump({
        "Label": "com.frameos.app",
        "ProgramArguments": [os.path.join(app_dir, "scripts", "launch.sh")],
        "RunAtLoad": True,
        "WorkingDirectory": app_dir,
    }, plist_file)
print("Autostart entry created at " + path)
PY
        if [ "$?" -ne 0 ]; then
            echo "ERROR: Could not create the macOS autostart entry."
            exit 1
        fi
    else
        mkdir -p "$HOME/.config/autostart"
        cat > "$HOME/.config/autostart/frameos.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=FrameOS
Exec=$APP_DIR/scripts/launch.sh
Terminal=false
DESK
        echo "Autostart entry created. Disable with: rm ~/.config/autostart/frameos.desktop"
    fi
fi
echo "Done. Test with: $APP_DIR/scripts/launch.sh --windowed --debug"
