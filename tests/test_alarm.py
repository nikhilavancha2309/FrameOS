import datetime
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from core.alarm import AlarmService
from core.config_manager import ConfigManager


class AlarmConfigTests(unittest.TestCase):
    def test_new_config_starts_with_no_alarms(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            config = ConfigManager(os.path.join(temp_dir, "settings.json"), temp_dir)

        self.assertEqual(config.get("alarms"), [])

    def test_migrates_existing_single_alarm_without_losing_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings_path = os.path.join(temp_dir, "settings.json")
            with open(settings_path, "w", encoding="utf-8") as settings_file:
                json.dump({
                    "alarm_enabled": True,
                    "alarm_hour": 0,
                    "alarm_minute": 45,
                    "alarm_days": [6],
                }, settings_file)
            config = ConfigManager(settings_path, temp_dir)

        self.assertEqual(config.get("alarms"), [{
            "enabled": True,
            "hour": 0,
            "minute": 45,
            "days": [6],
        }])


class AlarmServiceTests(unittest.TestCase):
    def test_next_time_selects_earliest_enabled_alarm(self):
        alarms = [
            {"enabled": True, "hour": 7, "minute": 0, "days": list(range(7))},
            {"enabled": True, "hour": 13, "minute": 0, "days": [0]},
            {"enabled": True, "hour": 6, "minute": 0, "days": [1]},
            {"enabled": False, "hour": 12, "minute": 30, "days": [0]},
        ]
        expected = datetime.datetime(2025, 1, 6, 13, 0)
        now = datetime.datetime(2025, 1, 6, 12, 0)

        class Config:
            def get(self, _key):
                return alarms

        with patch("core.alarm.ensure_sound", return_value="alarm.wav"):
            service = AlarmService(Config())
        with patch("core.alarm.datetime.datetime") as datetime_class:
            datetime_class.now.return_value = now
            next_time = service.next_time()

        self.assertEqual(next_time, expected)


if __name__ == "__main__":
    unittest.main()
