import datetime
import json
import logging
import os
import re
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

log = logging.getLogger("frameos.holidays")
HOLIDAYS_URL = "https://api.api-ninjas.com/v2/holidays"
CACHE_TTL_SECONDS = 30 * 24 * 60 * 60


class HolidayError(Exception):
    pass


def _parse_holidays(data):
    if not isinstance(data, list):
        raise HolidayError("Holiday service returned invalid data")
    holidays = []
    for item in data:
        if not isinstance(item, dict):
            raise HolidayError("Holiday service returned an invalid holiday")
        name = item.get("name") or item.get("holiday")
        try:
            holiday_date = datetime.date.fromisoformat(item["date"])
        except (KeyError, TypeError, ValueError) as exc:
            raise HolidayError("Holiday service returned an invalid date") from exc
        if not isinstance(name, str) or not name.strip():
            raise HolidayError("Holiday service returned a holiday without a name")
        holidays.append({"name": name.strip(), "date": holiday_date})
    return sorted(holidays, key=lambda holiday: holiday["date"])


def _cache_path(country, year):
    cache_root = os.environ.get("XDG_CACHE_HOME")
    if not cache_root:
        cache_root = os.path.join(os.path.expanduser("~"), ".cache")
    cache_root = os.path.expanduser(cache_root)
    if not os.path.isabs(cache_root):
        cache_root = os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(cache_root, "frameos", "holidays", "%s-%d.json" % (country, year))


class HolidayClient:
    def __init__(self, api_key):
        self.api_key = api_key

    def fetch(self, country, year, force_refresh=False):
        if not isinstance(country, str) or not re.fullmatch(r"[A-Z]{2}", country):
            raise HolidayError("Holiday country must be a two-letter ISO country code")
        if type(year) is not int:
            raise HolidayError("Holiday year must be an integer")
        cached, fresh = self._read_cache(country, year)
        if cached is not None and fresh and not force_refresh:
            return cached

        try:
            holidays = self._fetch_from_api(country, year)
        except HolidayError:
            if cached is not None:
                log.warning("Holiday API failed; using cached %s holidays for %d", country, year)
                return cached
            raise

        try:
            self._write_cache(country, year, holidays)
        except OSError as exc:
            log.warning("Could not cache %s holidays for %d: %s", country, year, exc)
        return holidays

    def _fetch_from_api(self, country, year):
        query = urlencode({
            "country": country,
            "type": "public_holiday",
            "year": year,
        })
        request = Request(
            HOLIDAYS_URL + "?" + query,
            headers={"X-Api-Key": self.api_key, "User-Agent": "FrameOS/0.2"},
        )
        try:
            with urlopen(request, timeout=15) as response:
                data = json.load(response)
        except HTTPError as exc:
            raise HolidayError("Holiday service returned HTTP %d" % exc.code) from exc
        except (URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            raise HolidayError("Holiday service request failed") from exc
        return _parse_holidays(data)

    def _read_cache(self, country, year):
        path = _cache_path(country, year)
        try:
            with open(path, "r", encoding="utf-8") as cache_file:
                data = json.load(cache_file)
        except FileNotFoundError:
            return None, False
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            log.warning("Could not read holiday cache for %s/%d: %s", country, year, exc)
            return None, False
        if not isinstance(data, dict) or data.get("version") != 1:
            log.warning("Ignoring invalid holiday cache for %s/%d", country, year)
            return None, False
        fetched_at = data.get("fetched_at")
        if type(fetched_at) not in (int, float):
            log.warning("Ignoring holiday cache without a timestamp for %s/%d", country, year)
            return None, False
        try:
            holidays = _parse_holidays(data.get("holidays"))
        except HolidayError as exc:
            log.warning("Ignoring invalid holiday cache for %s/%d: %s", country, year, exc)
            return None, False
        age = time.time() - fetched_at
        return holidays, 0 <= age < CACHE_TTL_SECONDS

    def _write_cache(self, country, year, holidays):
        path = _cache_path(country, year)
        directory = os.path.dirname(path)
        os.makedirs(directory, mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)
        data = {
            "version": 1,
            "fetched_at": time.time(),
            "holidays": [
                {"name": holiday["name"], "date": holiday["date"].isoformat()}
                for holiday in holidays
            ],
        }
        descriptor, temporary_path = tempfile.mkstemp(prefix=".holidays-", dir=directory)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as cache_file:
                json.dump(data, cache_file, indent=2)
                cache_file.write("\n")
            os.replace(temporary_path, path)
        finally:
            if os.path.exists(temporary_path):
                os.unlink(temporary_path)
