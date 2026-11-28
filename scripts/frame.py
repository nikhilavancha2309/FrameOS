#!/usr/bin/env python3
import argparse
import getpass
import os
import re
import sys
import tempfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, APP_DIR)

from core.key_store import KeyStoreError, set_key

PHOTO_DIR = os.path.join(APP_DIR, "photos")
MAX_IMAGE_BYTES = 30 * 1024 * 1024
SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MIME_EXTENSIONS = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/pjpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "image/bmp": ".bmp",
    "image/x-ms-bmp": ".bmp",
}


def _read_source(source):
    parsed = urlsplit(source)
    if parsed.scheme in ("http", "https"):
        if not parsed.netloc:
            raise ValueError("Invalid image URL")
        request = Request(source, headers={"User-Agent": "FrameOS/0.2"})
        try:
            with urlopen(request, timeout=20) as response:
                content_type = response.headers.get_content_type().lower()
                length = response.headers.get("Content-Length")
                if length:
                    try:
                        content_length = int(length)
                    except ValueError:
                        content_length = None
                    if content_length is not None and content_length > MAX_IMAGE_BYTES:
                        raise ValueError("Image exceeds the 30 MB download limit")
                data = response.read(MAX_IMAGE_BYTES + 1)
        except (HTTPError, URLError, TimeoutError, OSError) as exc:
            raise ValueError("Could not download image: " + str(exc)) from exc
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds the 30 MB download limit")
        name = Path(unquote(parsed.path)).name
        return name, content_type, data

    if parsed.scheme == "file":
        if parsed.netloc not in ("", "localhost"):
            raise ValueError("Remote file:// hosts are not supported")
        source_path = unquote(parsed.path)
    elif parsed.scheme:
        raise ValueError("Use a local path, file:// URI, or http(s) URL")
    else:
        source_path = source

    source_path = os.path.expanduser(source_path)
    try:
        if not os.path.isfile(source_path):
            raise ValueError("Image file does not exist: " + source_path)
        if os.path.getsize(source_path) > MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds the 30 MB size limit")
        with open(source_path, "rb") as image_file:
            data = image_file.read(MAX_IMAGE_BYTES + 1)
    except OSError as exc:
        raise ValueError("Could not read image: " + str(exc)) from exc
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image exceeds the 30 MB size limit")
    return os.path.basename(source_path), "", data


def _image_filename(name, content_type):
    content_type = content_type.lower()
    if content_type.startswith("image/") and content_type not in MIME_EXTENSIONS:
        raise ValueError("Unsupported image type: " + content_type)
    if content_type and not content_type.startswith("image/") and content_type not in (
            "application/octet-stream", "binary/octet-stream"):
        raise ValueError("URL did not return an image (Content-Type: %s)" % content_type)

    extension = Path(name).suffix.lower()
    mime_extension = MIME_EXTENSIONS.get(content_type, "")
    if extension not in SUPPORTED_EXTENSIONS:
        extension = mime_extension
    elif mime_extension and extension != mime_extension and not (
            mime_extension == ".jpg" and extension == ".jpeg"):
        extension = mime_extension
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError("Unsupported image format; use JPG, PNG, WebP, or BMP")

    stem = Path(name).stem
    stem = re.sub(r"[^A-Za-z0-9._ -]+", "_", stem).strip(" .")[:100]
    return (stem or "photo") + extension


def _write_photo(photo_dir, filename, data):
    os.makedirs(photo_dir, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".frame-", dir=photo_dir)
    try:
        with os.fdopen(fd, "wb") as image_file:
            image_file.write(data)

        stem, extension = os.path.splitext(filename)
        suffix = 1
        while True:
            candidate_name = filename if suffix == 1 else "%s-%d%s" % (
                stem, suffix, extension)
            destination = os.path.join(photo_dir, candidate_name)
            try:
                os.link(temp_path, destination)
                return destination
            except FileExistsError:
                suffix += 1
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)


def add_photo(source, photo_dir=PHOTO_DIR):
    name, content_type, data = _read_source(source)
    filename = _image_filename(name, content_type)
    return _write_photo(photo_dir, filename, data)


def _local_source_path(source):
    parsed = urlsplit(source)
    if parsed.scheme == "file":
        if parsed.netloc not in ("", "localhost"):
            raise ValueError("Remote file:// hosts are not supported")
        return os.path.expanduser(unquote(parsed.path))
    if not parsed.scheme:
        return os.path.expanduser(source)
    return None


def add_folder(source, photo_dir=PHOTO_DIR):
    source_root = os.path.realpath(source)
    destination_root = os.path.realpath(photo_dir)
    common = os.path.commonpath((source_root, destination_root))
    if common in (source_root, destination_root):
        raise ValueError("Source and photos folders must not contain each other")

    files = []

    def raise_walk_error(error):
        raise error

    for root, directories, names in os.walk(source_root, onerror=raise_walk_error):
        directories[:] = sorted(name for name in directories if not name.startswith("."))
        relative_dir = os.path.relpath(root, source_root)
        target_dir = destination_root if relative_dir == "." else os.path.join(
            destination_root, relative_dir)
        for name in sorted(names):
            if name.startswith(".") or Path(name).suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            files.append((os.path.join(root, name), target_dir))

    if not files:
        raise ValueError("No supported images found in folder: " + source)
    return [add_photo(path, target_dir) for path, target_dir in files]


def add_source(source, photo_dir=PHOTO_DIR):
    local_path = _local_source_path(source)
    if local_path and os.path.isdir(local_path):
        return add_folder(local_path, photo_dir)
    return [add_photo(source, photo_dir)]


def build_parser():
    parser = argparse.ArgumentParser(prog="frame", description="FrameOS kiosk controls")
    commands = parser.add_subparsers(dest="command", required=True)

    start = commands.add_parser("start", help="start FrameOS")
    start.add_argument("--window", "--windowed", action="store_true",
                       help="run in a window instead of fullscreen")
    start.add_argument("--debug", action="store_true", help="log debug output")
    commands.add_parser("update", help="stop, pull updates, and restart fullscreen")

    add_pic = commands.add_parser("add-pic", help="copy/download images into photos/")
    add_pic.add_argument(
        "source",
        help="image path, folder, file:// URI, or http(s) image URL",
    )
    add_command = commands.add_parser("add", help="add a key or other FrameOS data")
    add_commands = add_command.add_subparsers(dest="add_command", required=True)
    add_key = add_commands.add_parser("key", help="securely store an API key")
    add_key.add_argument("name", help="uppercase key name, for example HOLIDAY_KEY")
    add_key.add_argument("value", nargs="?", help="API key; omit to enter it securely")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "start":
        launch_args = []
        if args.window:
            launch_args.append("--windowed")
        if args.debug:
            launch_args.append("--debug")
        script = os.path.join(APP_DIR, "scripts", "launch.sh")
        os.execv("/bin/sh", ["/bin/sh", script] + launch_args)
    if args.command == "update":
        script = os.path.join(APP_DIR, "scripts", "update.sh")
        os.execv("/bin/sh", ["/bin/sh", script])
    if args.command == "add":
        value = args.value if args.value is not None else getpass.getpass(
            "%s: " % args.name)
        try:
            set_key(args.name, value)
        except (KeyStoreError, OSError, ValueError) as exc:
            parser.error(str(exc))
        print("Saved %s in the user-only FrameOS key store." % args.name)
        return 0
    try:
        destinations = add_source(args.source)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    if len(destinations) == 1:
        print("Added photo: " + destinations[0])
    else:
        print("Added %d photos from %s" % (len(destinations), args.source))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
