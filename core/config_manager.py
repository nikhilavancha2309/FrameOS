import copy
import json
import logging
import os

log = logging.getLogger("frameos.config")

DEFAULTS = {
    "photo_dir": "photos",        # relative paths are resolved against the app folder
    "interval_seconds": 60,
    "shuffle": True,
    "show_clock": True,
    "show_date": True,
    "time_format": "24h",         # "24h" or "12h"
    "date_format": "%A, %d %B",   # strftime format
    "show_overlay": True,
}


class ConfigManager:
    def __init__(self, path, app_dir):
        self.path = path
        self.app_dir = app_dir
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                raise ValueError("settings root must be an object")
        except FileNotFoundError:
            log.info("No settings file, writing defaults")
            self.save()
            return
        except Exception as e:
            log.warning("Corrupt settings (%s); backing up and using defaults", e)
            try:
                os.replace(self.path, self.path + ".bak")
            except OSError:
                pass
            self.save()
            return
        for key, default in DEFAULTS.items():
            v = raw.get(key, default)
            if type(v) is not type(default):
                log.warning("Bad value for %s, using default", key)
                v = default
            self.data[key] = v
        if self.data["interval_seconds"] < 5:
            self.data["interval_seconds"] = 5
        if self.data["time_format"] not in ("12h", "24h"):
            self.data["time_format"] = DEFAULTS["time_format"]

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except OSError as e:
            log.error("Cannot save settings: %s", e)

    def get(self, key):
        return self.data[key]

    def photo_path(self):
        p = os.path.expanduser(self.data["photo_dir"])
        return p if os.path.isabs(p) else os.path.join(self.app_dir, p)
