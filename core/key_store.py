import json
import os
import re
import tempfile
from pathlib import Path


class KeyStoreError(Exception):
    pass


def _key_path():
    config_root = os.environ.get("XDG_CONFIG_HOME")
    if not config_root:
        config_root = os.path.join(os.path.expanduser("~"), ".config")
    config_root = os.path.expanduser(config_root)
    if not os.path.isabs(config_root):
        config_root = os.path.join(os.path.expanduser("~"), ".config")
    return Path(config_root) / "frameos" / "keys.json"


def _validate_name(name):
    if not isinstance(name, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
        raise ValueError("Key names must use uppercase letters, digits, and underscores")


def get_key(name):
    _validate_name(name)
    path = _key_path()
    try:
        with path.open("r", encoding="utf-8") as keys_file:
            data = json.load(keys_file)
    except FileNotFoundError:
        return None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise KeyStoreError("Cannot read FrameOS key store") from exc
    if not isinstance(data, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in data.items()):
        raise KeyStoreError("FrameOS key store has an invalid format")
    value = data.get(name)
    return value if value and value.strip() else None


def set_key(name, value):
    _validate_name(name)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("API key cannot be empty")

    path = _key_path()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    try:
        with path.open("r", encoding="utf-8") as keys_file:
            data = json.load(keys_file)
    except FileNotFoundError:
        data = {}
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise KeyStoreError("Cannot read FrameOS key store") from exc
    if not isinstance(data, dict) or any(
            not isinstance(key, str) or not isinstance(saved, str)
            for key, saved in data.items()):
        raise KeyStoreError("FrameOS key store has an invalid format")

    data[name] = value.strip()
    descriptor, temporary_path = tempfile.mkstemp(prefix=".keys-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as keys_file:
            json.dump(data, keys_file, indent=2)
            keys_file.write("\n")
        os.replace(temporary_path, path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)
