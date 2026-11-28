import os
import stat
import tempfile
import unittest
from unittest.mock import patch

from core.key_store import get_key, set_key


class KeyStoreTests(unittest.TestCase):
    def test_stores_and_reads_key_with_restricted_permissions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": temp_dir}):
                set_key("HOLIDAY_KEY", "secret-value")
                self.assertEqual(get_key("HOLIDAY_KEY"), "secret-value")

            key_path = os.path.join(temp_dir, "frameos", "keys.json")
            directory_mode = stat.S_IMODE(os.stat(os.path.dirname(key_path)).st_mode)
            file_mode = stat.S_IMODE(os.stat(key_path).st_mode)
            self.assertEqual(directory_mode, 0o700)
            self.assertEqual(file_mode, 0o600)

    def test_missing_key_returns_none(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": temp_dir}):
                self.assertIsNone(get_key("HOLIDAY_KEY"))


if __name__ == "__main__":
    unittest.main()
