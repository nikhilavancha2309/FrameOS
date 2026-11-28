import copy
import json
import logging
import os
import sys

log = logging.getLogger("frameos.config")

DEFAULTS = {
    "photo_dir": "photos",        # relative paths are resolved against the app folder
    "interval_seconds": 60,
    "shuffle": True,
    "time_format": "24h",         # "24h" or "12h"
    "date_format": "%d %B %Y",    # strftime format
    "alarm_enabled": False,
    "alarm_hour": 7,
    "alarm_minute": 0,
    "alarm_days": [0, 1, 2, 3, 4, 5, 6],   # 0 = Monday
    "youtube_command": "xdg-open https://www.youtube.com",
    "weather_location": "",
}


class ConfigManager:
    def __init__(self, path, app_dir):
        self.path = path
        self.app_dir = app_dir
        self.defaults = copy.deepcopy(DEFAULTS)
        if sys.platform == "darwin":
            self.defaults["youtube_command"] = "open https://www.youtube.com"
        self.data = copy.deepcopy(self.defaults)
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
        for key, default in self.defaults.items():
            v = raw.get(key, default)
            if key == "weather_location" and v == "Hyderabad, India":
                v = default
            if type(v) is not type(default):
                log.warning("Bad value for %s, using default", key)
                v = default
            self.data[key] = copy.deepcopy(v)
        d = self.data
        d["interval_seconds"] = max(5, d["interval_seconds"])
        d["alarm_hour"] %= 24
        d["alarm_minute"] %= 60
        d["alarm_days"] = sorted({x for x in d["alarm_days"] if type(x) is int and 0 <= x <= 6})
        if d["time_format"] not in ("12h", "24h"):
            d["time_format"] = self.defaults["time_format"]

    def save(self):
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
        except OSError as e:
            log.error("Cannot save settings: %s", e)

    def get(self, key):
        return self.data[key]

    def set(self, key, value):
        self.data[key] = value
        self.save()

    def photo_path(self):
        p = os.path.expanduser(self.data["photo_dir"])
        return p if os.path.isabs(p) else os.path.join(self.app_dir, p)
