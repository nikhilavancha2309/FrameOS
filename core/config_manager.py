import copy
import json
import logging
import os
import shutil
import sys
import tempfile

log = logging.getLogger("frameos.config")

DEFAULTS = {
    "photo_dir": "photos",        # relative paths are resolved against the app folder
    "interval_seconds": 60,
    "shuffle": True,
    "time_format": "24h",         # "24h" or "12h"
    "date_format": "%d %B %Y",    # strftime format
    "alarms": [],
    "youtube_command": "xdg-open https://www.youtube.com",
    "weather_location": "",
}


def user_settings_path(app_dir):
    config_root = os.environ.get("XDG_CONFIG_HOME")
    if not config_root:
        config_root = os.path.join(os.path.expanduser("~"), ".config")
    config_root = os.path.expanduser(config_root)
    if not os.path.isabs(config_root):
        config_root = os.path.join(os.path.expanduser("~"), ".config")
    config_dir = os.path.join(config_root, "frameos")
    os.makedirs(config_dir, mode=0o700, exist_ok=True)
    os.chmod(config_dir, 0o700)

    path = os.path.join(config_dir, "settings.json")
    legacy_path = os.path.join(app_dir, "data", "settings.json")
    if not os.path.exists(path) and os.path.isfile(legacy_path):
        descriptor, temporary_path = tempfile.mkstemp(
            prefix=".settings-", dir=config_dir)
        try:
            with os.fdopen(descriptor, "wb") as target:
                with open(legacy_path, "rb") as source:
                    shutil.copyfileobj(source, target)
            os.chmod(temporary_path, 0o600)
            if not os.path.exists(path):
                try:
                    os.link(temporary_path, path)
                except FileExistsError:
                    pass
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)
    return path


def normalize_alarms(alarms):
    if not isinstance(alarms, list):
        log.warning("Bad alarms value, using an empty list")
        return []
    normalized = []
    for alarm in alarms:
        if not isinstance(alarm, dict):
            log.warning("Skipping malformed alarm")
            continue
        enabled = alarm.get("enabled", True)
        hour = alarm.get("hour", 7)
        minute = alarm.get("minute", 0)
        days = alarm.get("days", [])
        if type(enabled) is not bool:
            enabled = False
        if type(hour) is not int or not 0 <= hour < 24:
            hour = 7
        if type(minute) is not int or not 0 <= minute < 60:
            minute = 0
        if not isinstance(days, list):
            days = []
        days = sorted({day for day in days if type(day) is int and 0 <= day <= 6})
        normalized.append({
            "enabled": enabled,
            "hour": hour,
            "minute": minute,
            "days": days,
        })
    return normalized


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
            if key == "alarms" and "alarms" not in raw and raw.get("alarm_enabled") is True:
                v = [{
                    "enabled": True,
                    "hour": raw.get("alarm_hour", 7),
                    "minute": raw.get("alarm_minute", 0),
                    "days": raw.get("alarm_days", [0, 1, 2, 3, 4, 5, 6]),
                }]
            if key == "weather_location" and v == "Hyderabad, India":
                v = default
            if type(v) is not type(default):
                log.warning("Bad value for %s, using default", key)
                v = default
            self.data[key] = copy.deepcopy(v)
        d = self.data
        d["interval_seconds"] = max(5, d["interval_seconds"])
        d["alarms"] = normalize_alarms(d["alarms"])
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
