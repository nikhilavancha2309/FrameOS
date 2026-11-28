import json
import os
import stat
import tempfile
import unittest
from unittest.mock import patch

from core.config_manager import user_settings_path


class UserSettingsPathTests(unittest.TestCase):
    def test_migrates_repository_settings_without_modifying_them(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_dir = os.path.join(temp_dir, "app")
            data_dir = os.path.join(app_dir, "data")
            os.makedirs(data_dir)
            legacy_path = os.path.join(data_dir, "settings.json")
            with open(legacy_path, "w", encoding="utf-8") as settings_file:
                json.dump({"weather_location": "Pune, India"}, settings_file)
            config_root = os.path.join(temp_dir, "config")
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": config_root}):
                settings_path = user_settings_path(app_dir)

            with open(settings_path, "r", encoding="utf-8") as settings_file:
                migrated = json.load(settings_file)
            with open(legacy_path, "r", encoding="utf-8") as settings_file:
                legacy = json.load(settings_file)

            self.assertEqual(migrated, legacy)
            self.assertEqual(
                stat.S_IMODE(os.stat(settings_path).st_mode),
                0o600,
            )

    def test_keeps_existing_user_settings_on_migration(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_dir = os.path.join(temp_dir, "app")
            data_dir = os.path.join(app_dir, "data")
            os.makedirs(data_dir)
            with open(
                os.path.join(data_dir, "settings.json"), "w", encoding="utf-8"
            ) as settings_file:
                json.dump({"weather_location": "Legacy"}, settings_file)
            config_root = os.path.join(temp_dir, "config")
            config_dir = os.path.join(config_root, "frameos")
            os.makedirs(config_dir)
            settings_path = os.path.join(config_dir, "settings.json")
            with open(settings_path, "w", encoding="utf-8") as settings_file:
                json.dump({"weather_location": "Current"}, settings_file)

            with patch.dict(os.environ, {"XDG_CONFIG_HOME": config_root}):
                self.assertEqual(user_settings_path(app_dir), settings_path)
            with open(settings_path, "r", encoding="utf-8") as settings_file:
                self.assertEqual(
                    json.load(settings_file)["weather_location"], "Current"
                )

    def test_returns_user_settings_path_when_no_legacy_file_exists(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            app_dir = os.path.join(temp_dir, "app")
            os.makedirs(app_dir)
            config_root = os.path.join(temp_dir, "config")
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": config_root}):
                settings_path = user_settings_path(app_dir)

            self.assertEqual(
                settings_path,
                os.path.join(config_root, "frameos", "settings.json"),
            )
            self.assertFalse(os.path.exists(settings_path))


if __name__ == "__main__":
    unittest.main()
