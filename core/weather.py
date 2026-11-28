import json
import logging
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

log = logging.getLogger("frameos.weather")

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
IP_LOCATION_URL = "https://ipapi.co/json/"
FALLBACK_LOCATION = "Hyderabad, India"
WEATHER_RETRIES = 10
WEATHER_RETRY_DELAY_SECONDS = 30
WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Rime fog",
    51: "Light drizzle",
    53: "Drizzle",
    55: "Heavy drizzle",
    56: "Freezing drizzle",
    57: "Heavy freezing drizzle",
    61: "Light rain",
    63: "Rain",
    65: "Heavy rain",
    66: "Freezing rain",
    67: "Heavy freezing rain",
    71: "Light snow",
    73: "Snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Light showers",
    81: "Rain showers",
    82: "Heavy showers",
    85: "Snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with hail",
    99: "Heavy thunderstorm with hail",
}


class WeatherError(Exception):
    pass


def fetch_with_retries(fetch, retries=WEATHER_RETRIES,
                       retry_delay=WEATHER_RETRY_DELAY_SECONDS, sleeper=None,
                       on_retry=None):
    if sleeper is None:
        sleeper = time.sleep
    for attempt in range(retries + 1):
        try:
            return fetch()
        except WeatherError as exc:
            if attempt == retries:
                log.warning("Weather update failed after %d attempts: %s", attempt + 1, exc)
                raise
            log.info(
                "Weather request failed (%d/%d); retrying in %d seconds: %s",
                attempt + 1, retries + 1, retry_delay, exc,
            )
            if on_retry is not None:
                on_retry(attempt + 1, exc)
            sleeper(retry_delay)


def _get_json(url, params):
    query = "?" + urlencode(params) if params else ""
    request = Request(
        url + query,
        headers={"User-Agent": "FrameOS/0.2"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            data = json.load(response)
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise WeatherError("Weather service request failed") from exc
    if not isinstance(data, dict):
        raise WeatherError("Weather service returned invalid data")
    if data.get("error"):
        raise WeatherError(data.get("reason", "Weather service returned an error"))
    return data


def _resolve_location(location):
    city, separator, country = location.partition(",")
    params = {
        "name": city.strip(),
        "count": 10,
        "language": "en",
        "format": "json",
    }
    results = _get_json(GEOCODING_URL, params).get("results") or []
    if not isinstance(results, list):
        raise WeatherError("Location service returned invalid results")
    if not results:
        raise WeatherError("Location not found: " + location)

    if separator:
        target_country = country.strip().casefold()
        results = [
            item for item in results
            if isinstance(item, dict) and target_country in (
                str(item.get("country", "")).casefold(),
                str(item.get("country_code", "")).casefold(),
            )
        ]
        if not results:
            raise WeatherError("Could not match country for location: " + location)

    place = results[0]
    try:
        latitude = float(place["latitude"])
        longitude = float(place["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise WeatherError("Location service returned invalid coordinates") from exc
    country_code = str(place.get("country_code") or "").upper() or None
    return latitude, longitude, country_code


def _detect_current_location():
    place = _get_json(IP_LOCATION_URL, {})
    try:
        latitude = float(place["latitude"])
        longitude = float(place["longitude"])
        name = ", ".join(
            value for value in (place.get("city"), place.get("country_name")) if value
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise WeatherError("IP location service returned invalid data") from exc
    country_code = str(place.get("country_code") or "").upper() or None
    return latitude, longitude, name or "Current location", country_code


class WeatherClient:
    def __init__(self, location):
        self.location = location.strip()
        self.coordinates = None
        self.display_location = self.location or None
        self.country_code = None
        self._location_lock = threading.Lock()

    def _resolve_coordinates(self):
        if self.location:
            latitude, longitude, country_code = _resolve_location(self.location)
            return (latitude, longitude), self.location, country_code
        try:
            latitude, longitude, name, country_code = _detect_current_location()
            return (latitude, longitude), name, country_code
        except WeatherError as exc:
            log.warning(
                "Could not detect current location (%s); falling back to %s",
                exc, FALLBACK_LOCATION,
            )
            latitude, longitude, country_code = _resolve_location(FALLBACK_LOCATION)
            return (latitude, longitude), FALLBACK_LOCATION, country_code or "IN"

    def resolve_location(self):
        with self._location_lock:
            if self.coordinates is None:
                (
                    self.coordinates,
                    self.display_location,
                    self.country_code,
                ) = self._resolve_coordinates()
            return self.country_code or "IN"

    def fetch(self):
        self.resolve_location()
        latitude, longitude = self.coordinates
        data = _get_json(FORECAST_URL, {
            "latitude": latitude,
            "longitude": longitude,
            "current": "temperature_2m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min",
            "temperature_unit": "celsius",
            "timezone": "auto",
            "forecast_days": 1,
        })
        try:
            current = data["current"]
            daily = data["daily"]
            code = int(current["weather_code"])
            return {
                "temperature": round(float(current["temperature_2m"])),
                "condition": WEATHER_CODES.get(code, "Current conditions"),
                "high": round(float(daily["temperature_2m_max"][0])),
                "low": round(float(daily["temperature_2m_min"][0])),
                "location": self.display_location,
            }
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise WeatherError("Weather service returned incomplete forecast data") from exc
