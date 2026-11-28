import unittest
import json
import os
import tempfile
from unittest.mock import call, patch

from core.config_manager import ConfigManager
from core.weather import (
    FALLBACK_LOCATION,
    FORECAST_URL,
    GEOCODING_URL,
    IP_LOCATION_URL,
    WeatherClient,
    WeatherError,
    fetch_with_retries,
)


class WeatherClientTests(unittest.TestCase):
    def test_fetch_retries_transient_failures_before_returning_data(self):
        attempts = []
        delays = []
        retries = []

        def fetch():
            attempts.append(True)
            if len(attempts) < 3:
                raise WeatherError("temporary network issue")
            return {"temperature": 21}

        result = fetch_with_retries(
            fetch,
            sleeper=delays.append,
            on_retry=lambda attempt, _error: retries.append(attempt),
        )

        self.assertEqual(result, {"temperature": 21})
        self.assertEqual(len(attempts), 3)
        self.assertEqual(delays, [30, 30])
        self.assertEqual(retries, [1, 2])

    def test_fetch_makes_ten_retries_then_raises(self):
        attempts = []
        delays = []

        def fetch():
            attempts.append(True)
            raise WeatherError("service unavailable")

        with patch("core.weather.log.warning"):
            with self.assertRaisesRegex(WeatherError, "service unavailable"):
                fetch_with_retries(fetch, sleeper=delays.append)

        self.assertEqual(len(attempts), 11)
        self.assertEqual(len(delays), 10)

    def test_fetch_matches_country_and_reuses_resolved_coordinates(self):
        geocoding = {
            "results": [
                {
                    "latitude": 25.39,
                    "longitude": 68.36,
                    "country": "Pakistan",
                    "country_code": "PK",
                },
                {
                    "latitude": 17.39,
                    "longitude": 78.49,
                    "country": "India",
                    "country_code": "IN",
                },
            ]
        }
        forecast = {
            "current": {"temperature_2m": 28.4, "weather_code": 2},
            "daily": {"temperature_2m_max": [32.1], "temperature_2m_min": [24.5]},
        }
        client = WeatherClient("Hyderabad, India")

        with patch("core.weather._get_json", side_effect=[geocoding, forecast, forecast]) as get_json:
            result = client.fetch()
            client.fetch()

        self.assertEqual(result, {
            "temperature": 28,
            "condition": "Partly cloudy",
            "high": 32,
            "low": 24,
            "location": "Hyderabad, India",
        })
        self.assertEqual(get_json.call_args_list[0], call(GEOCODING_URL, {
            "name": "Hyderabad",
            "count": 10,
            "language": "en",
            "format": "json",
        }))
        self.assertEqual(get_json.call_args_list[1].args[0], FORECAST_URL)
        self.assertEqual(get_json.call_args_list[1].args[1]["latitude"], 17.39)
        self.assertEqual(get_json.call_args_list[2].args[0], FORECAST_URL)

    def test_fetch_rejects_city_results_from_another_country(self):
        client = WeatherClient("Hyderabad, India")
        with patch("core.weather._get_json", return_value={
                "results": [{
                    "latitude": 25.39,
                    "longitude": 68.36,
                    "country": "Pakistan",
                    "country_code": "PK",
                }]
        }):
            with self.assertRaisesRegex(WeatherError, "match country"):
                client.fetch()

    def test_fetch_detects_network_location_when_no_city_is_configured(self):
        location = {
            "latitude": 18.52,
            "longitude": 73.86,
            "city": "Pune",
            "country_name": "India",
            "country_code": "IN",
        }
        forecast = {
            "current": {"temperature_2m": 27, "weather_code": 1},
            "daily": {"temperature_2m_max": [31], "temperature_2m_min": [22]},
        }
        client = WeatherClient("")
        with patch("core.weather._get_json", side_effect=[location, forecast]) as get_json:
            result = client.fetch()

        self.assertEqual(get_json.call_args_list[0].args[0], IP_LOCATION_URL)
        self.assertEqual(result["location"], "Pune, India")
        self.assertEqual(result["temperature"], 27)
        self.assertEqual(client.country_code, "IN")

    def test_fetch_falls_back_to_hyderabad_when_location_detection_fails(self):
        geocoding = {
            "results": [{
                "latitude": 17.39,
                "longitude": 78.49,
                "country": "India",
                "country_code": "IN",
            }]
        }
        forecast = {
            "current": {"temperature_2m": 28, "weather_code": 0},
            "daily": {"temperature_2m_max": [33], "temperature_2m_min": [23]},
        }
        with patch("core.weather._get_json", side_effect=[
                WeatherError("network location unavailable"), geocoding, forecast
        ]) as get_json:
            result = WeatherClient("").fetch()

        self.assertEqual(result["location"], FALLBACK_LOCATION)
        self.assertEqual(get_json.call_args_list[1].args[0], GEOCODING_URL)

    def test_old_default_weather_location_migrates_to_auto(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            settings_path = os.path.join(temp_dir, "settings.json")
            with open(settings_path, "w", encoding="utf-8") as settings_file:
                json.dump({"weather_location": FALLBACK_LOCATION}, settings_file)
            config = ConfigManager(settings_path, temp_dir)

        self.assertEqual(config.get("weather_location"), "")


if __name__ == "__main__":
    unittest.main()
