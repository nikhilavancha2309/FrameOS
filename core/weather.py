import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

log = logging.getLogger("frameos.weather")

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
IP_LOCATION_URL = "https://ipapi.co/json/"
FALLBACK_LOCATION = "Hyderabad, India"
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
        return float(place["latitude"]), float(place["longitude"])
    except (KeyError, TypeError, ValueError) as exc:
        raise WeatherError("Location service returned invalid coordinates") from exc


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
    return latitude, longitude, name or "Current location"


class WeatherClient:
    def __init__(self, location):
        self.location = location.strip()
        self.coordinates = None
        self.display_location = self.location or None

    def _resolve_coordinates(self):
        if self.location:
            return _resolve_location(self.location), self.location
        try:
            latitude, longitude, name = _detect_current_location()
            return (latitude, longitude), name
        except WeatherError as exc:
            log.warning(
                "Could not detect current location (%s); falling back to %s",
                exc, FALLBACK_LOCATION,
            )
            return _resolve_location(FALLBACK_LOCATION), FALLBACK_LOCATION

    def fetch(self):
        if self.coordinates is None:
            self.coordinates, self.display_location = self._resolve_coordinates()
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
