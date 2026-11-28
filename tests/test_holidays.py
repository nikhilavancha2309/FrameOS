import io
import json
import os
import tempfile
import unittest
from urllib.error import URLError
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from core.holidays import HOLIDAYS_URL, HolidayClient


class HolidayClientTests(unittest.TestCase):
    def test_fetch_sends_country_and_api_key_and_sorts_holidays(self):
        response_data = [
            {"name": "Second Holiday", "date": "2026-12-25"},
            {"name": "First Holiday", "date": "2026-01-01"},
        ]
        response = io.BytesIO(json.dumps(response_data).encode("utf-8"))
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(os.environ, {"XDG_CACHE_HOME": temp_dir}), \
                 patch("core.holidays.urlopen", return_value=response) as urlopen:
                holidays = HolidayClient("private-key").fetch("US", 2026)

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("X-api-key"), "private-key")
        self.assertEqual(urlsplit(request.full_url).path, urlsplit(HOLIDAYS_URL).path)
        self.assertEqual(parse_qs(urlsplit(request.full_url).query), {
            "country": ["US"],
            "type": ["public_holiday"],
            "year": ["2026"],
        })
        self.assertEqual(
            [holiday["name"] for holiday in holidays],
            ["First Holiday", "Second Holiday"],
        )

    def test_persists_response_and_force_refreshes_cache(self):
        response_data = [{"name": "New Year", "date": "2026-01-01"}]
        responses = [
            io.BytesIO(json.dumps(response_data).encode("utf-8")),
            io.BytesIO(json.dumps([{
                "name": "Updated New Year",
                "date": "2026-01-01",
            }]).encode("utf-8")),
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(os.environ, {"XDG_CACHE_HOME": temp_dir}), \
                 patch("core.holidays.urlopen", side_effect=responses) as urlopen:
                first = HolidayClient("key").fetch("IN", 2026)
                cached = HolidayClient("key").fetch("IN", 2026)
                refreshed = HolidayClient("key").fetch("IN", 2026, force_refresh=True)

            self.assertTrue(os.path.isfile(
                os.path.join(temp_dir, "frameos", "holidays", "IN-2026.json")))

        self.assertEqual(first[0]["name"], "New Year")
        self.assertEqual(cached, first)
        self.assertEqual(refreshed[0]["name"], "Updated New Year")
        self.assertEqual(urlopen.call_count, 2)

    def test_uses_stale_cache_when_refresh_fails(self):
        response_data = [{"name": "New Year", "date": "2026-01-01"}]
        response = io.BytesIO(json.dumps(response_data).encode("utf-8"))
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.dict(os.environ, {"XDG_CACHE_HOME": temp_dir}), \
                 patch("core.holidays.urlopen", return_value=response):
                cached = HolidayClient("key").fetch("IN", 2026)
            cache_path = os.path.join(temp_dir, "frameos", "holidays", "IN-2026.json")
            with open(cache_path, "r", encoding="utf-8") as cache_file:
                cache_data = json.load(cache_file)
            cache_data["fetched_at"] = 0
            with open(cache_path, "w", encoding="utf-8") as cache_file:
                json.dump(cache_data, cache_file)

            with patch.dict(os.environ, {"XDG_CACHE_HOME": temp_dir}), \
                 patch("core.holidays.urlopen", side_effect=URLError("offline")):
                result = HolidayClient("key").fetch("IN", 2026)

        self.assertEqual(result, cached)


if __name__ == "__main__":
    unittest.main()
