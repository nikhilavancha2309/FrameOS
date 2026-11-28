#!/bin/sh
# Usage: ./scripts/install.sh [--autostart]
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
echo "FrameOS installer"
echo "Architecture: $(uname -m)"

OS="$(uname -s)"
gtk_bindings_ok() {
    [ -n "$PYTHON" ] && [ -x "$PYTHON" ] || return 1
    "$PYTHON" - <<'PY'
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf
import cairo
PY
}

apt_install() {
    if [ "$(id -u)" -eq 0 ]; then
        apt-get update && apt-get install -y "$@"
    else
        command -v sudo >/dev/null 2>&1 || return 1
        sudo apt-get update && sudo apt-get install -y "$@"
    fi
}

case "$OS" in
    Darwin)
        if ! command -v brew >/dev/null 2>&1; then
            echo "ERROR: Homebrew is required on macOS. Install it from https://brew.sh/"
            exit 1
        fi
        BREW_PREFIX="$(brew --prefix)" || exit 1
        PYTHON="$BREW_PREFIX/bin/python3"
        if ! gtk_bindings_ok; then
            echo "Installing Python and GTK dependencies with Homebrew..."
            if ! brew install python3 pygobject3 gtk+3; then
                echo "ERROR: Homebrew could not install FrameOS dependencies."
                exit 1
            fi
            BREW_PREFIX="$(brew --prefix)" || exit 1
            PYTHON="$BREW_PREFIX/bin/python3"
        fi
        ;;
    Linux)
        if [ -x /usr/bin/python3 ]; then
            PYTHON=/usr/bin/python3
        else
            PYTHON="$(command -v python3 2>/dev/null || true)"
        fi
        if ! gtk_bindings_ok; then
            if ! command -v apt-get >/dev/null 2>&1; then
                echo "ERROR: GTK dependencies are missing and apt-get is unavailable."
                exit 1
            fi
            echo "Installing GTK and runtime dependencies with apt..."
            if ! apt_install python3 python3-gi python3-gi-cairo python3-cairo \
                    gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0 alsa-utils x11-xserver-utils; then
                echo "ERROR: apt could not install FrameOS dependencies."
                exit 1
            fi
            if [ -x /usr/bin/python3 ]; then
                PYTHON=/usr/bin/python3
            else
                PYTHON="$(command -v python3 2>/dev/null || true)"
            fi
        fi
        ;;
    *)
        echo "ERROR: Unsupported operating system: $OS"
        exit 1
        ;;
esac

if ! gtk_bindings_ok; then
    echo "ERROR: GTK3 / PyGObject / cairo bindings are still missing for $PYTHON."
    exit 1
fi

if [ "$OS" = "Darwin" ]; then
    command -v afplay >/dev/null 2>&1 || echo "WARNING: afplay missing (alarm sound)"
else
    if ! command -v aplay >/dev/null 2>&1 || ! command -v xset >/dev/null 2>&1; then
        echo "Installing audio and display utilities with apt..."
        if ! apt_install alsa-utils x11-xserver-utils; then
            echo "ERROR: apt could not install FrameOS runtime utilities."
            exit 1
        fi
    fi
fi

BIN_DIR="$HOME/.local/bin"
mkdir -p "$APP_DIR/photos" "$APP_DIR/data" "$HOME/.local/share/frameos/logs" "$BIN_DIR" || exit 1
chmod +x "$APP_DIR/main.py" "$APP_DIR/scripts/"*.sh || exit 1

if ! APP_DIR="$APP_DIR" BIN_DIR="$BIN_DIR" PYTHON="$PYTHON" "$PYTHON" - <<'PY'
import os
import shlex
import sys
import tempfile

app_dir = os.environ["APP_DIR"]
bin_dir = os.environ["BIN_DIR"]
python = os.environ["PYTHON"]
command_path = os.path.join(bin_dir, "frame")
entrypoint = os.path.join(app_dir, "scripts", "frame.py")

if os.path.exists(command_path):
    try:
        with open(command_path, "r", encoding="utf-8") as command_file:
            is_frameos_command = "# FrameOS CLI wrapper" in command_file.read()
    except (OSError, UnicodeError):
        is_frameos_command = False
    if not is_frameos_command:
        print("ERROR: Refusing to overwrite existing command: " + command_path, file=sys.stderr)
        sys.exit(1)

wrapper = (
    "#!/bin/sh\n"
    "# FrameOS CLI wrapper\n"
    "exec " + shlex.quote(python) + " " + shlex.quote(entrypoint) + ' "$@"\n'
)
fd, temp_path = tempfile.mkstemp(prefix=".frame-", dir=bin_dir, text=True)
try:
    with os.fdopen(fd, "w", encoding="utf-8") as command_file:
        command_file.write(wrapper)
    os.chmod(temp_path, 0o755)
    os.replace(temp_path, command_path)
except OSError:
    try:
        os.unlink(temp_path)
    except FileNotFoundError:
        pass
    raise
print("Installed command: " + command_path)
PY
then
    echo "ERROR: Could not install the frame command."
    exit 1
fi

ensure_path_entry() {
    RC_FILE="$1"
    if [ -f "$RC_FILE" ] && grep -Fq "# FrameOS command path" "$RC_FILE"; then
        return 0
    fi
    printf '\n# FrameOS command path\ncase ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) PATH="$HOME/.local/bin:$PATH" ;; esac\nexport PATH\n' >> "$RC_FILE"
}

case "${SHELL##*/}" in
    bash)
        if [ -f "$HOME/.bash_profile" ]; then
            ensure_path_entry "$HOME/.bash_profile" || exit 1
        else
            ensure_path_entry "$HOME/.profile" || exit 1
        fi
        ensure_path_entry "$HOME/.bashrc" || exit 1
        ;;
    zsh)
        ensure_path_entry "$HOME/.zprofile" || exit 1
        ensure_path_entry "$HOME/.zshrc" || exit 1
        ;;
    fish)
        FISH_CONFIG="$HOME/.config/fish/config.fish"
        mkdir -p "$(dirname "$FISH_CONFIG")" || exit 1
        if [ ! -f "$FISH_CONFIG" ] || ! grep -Fq "# FrameOS command path" "$FISH_CONFIG"; then
            printf '\n# FrameOS command path\nfish_add_path "$HOME/.local/bin"\n' >> "$FISH_CONFIG" || exit 1
        fi
        ;;
    *)
        ensure_path_entry "$HOME/.profile" || exit 1
        ;;
esac

echo "Dependencies OK. Photos folder: $APP_DIR/photos"

if [ "${1:-}" = "--autostart" ]; then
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

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) echo "Open a new terminal or run: export PATH=\"$BIN_DIR:\$PATH\"" ;;
esac
echo "Try: frame start --window  (windowed) or frame start  (fullscreen)"
