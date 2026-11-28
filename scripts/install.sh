#!/bin/sh
# Usage: ./scripts/install.sh [--autostart]
APP_DIR="$(cd "$(dirname "$0")/.." && pwd)" || exit 1
echo "FrameOS installer"
echo "Architecture: $(uname -m)"

if ! command -v python3 >/dev/null 2>&1; then
    echo "ERROR: python3 not found. Run: sudo apt install python3"
    exit 1
fi

if ! python3 - <<'PY'
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GdkPixbuf
import cairo
PY
then
    echo "ERROR: GTK3 / PyGObject / cairo bindings missing. Run:"
    echo "  sudo apt update && sudo apt install python3-gi python3-gi-cairo python3-cairo gir1.2-gtk-3.0 gir1.2-gdkpixbuf-2.0"
    exit 1
fi

mkdir -p "$APP_DIR/photos" "$APP_DIR/data" "$HOME/.local/share/frameos/logs"
chmod +x "$APP_DIR/main.py" "$APP_DIR/scripts/"*.sh
echo "Dependencies OK. Photos folder: $APP_DIR/photos"

if [ "$1" = "--autostart" ]; then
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
echo "Done. Test with: $APP_DIR/scripts/launch.sh --windowed --debug"
