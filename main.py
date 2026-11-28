#!/usr/bin/env python3
"""FrameOS v0.1 entry point."""
import argparse
import logging
import os
import sys
from logging.handlers import RotatingFileHandler

APP_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk

from core.config_manager import ConfigManager, user_settings_path
from ui.main_screen import MainScreen

log = logging.getLogger("frameos")


def setup_logging(debug):
    d = os.path.expanduser("~/.local/share/frameos/logs")
    os.makedirs(d, exist_ok=True)
    h = RotatingFileHandler(os.path.join(d, "frameos.log"), maxBytes=200000, backupCount=2)
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handlers = [h] + ([logging.StreamHandler()] if debug else [])
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO, handlers=handlers)

    def hook(t, v, tb):
        log.critical("Unhandled exception", exc_info=(t, v, tb))
    sys.excepthook = hook


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--debug", action="store_true", help="verbose logging to terminal too")
    p.add_argument("--windowed", action="store_true", help="do not go fullscreen")
    a = p.parse_args()
    setup_logging(a.debug)
    log.info("Starting FrameOS")
    cfg = ConfigManager(user_settings_path(APP_DIR), APP_DIR)
    try:
        os.makedirs(cfg.photo_path(), exist_ok=True)
    except OSError as e:
        log.warning("Cannot create photo dir: %s", e)
    win = MainScreen(cfg, fullscreen=not a.windowed)
    win.connect("destroy", Gtk.main_quit)
    win.show_all()
    Gtk.main()
    log.info("FrameOS exited")
    return 0


if __name__ == "__main__":
    sys.exit(main())
