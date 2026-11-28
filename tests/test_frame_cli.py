import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from scripts.frame import APP_DIR, add_photo, add_source, main
from core.key_store import get_key


class MockHeaders:
    def __init__(self, content_type, content_length=None):
        self.content_type = content_type
        self.content_length = content_length

    def get_content_type(self):
        return self.content_type

    def get(self, name):
        return self.content_length if name == "Content-Length" else None


class MockResponse(io.BytesIO):
    def __init__(self, data, content_type, content_length=None):
        super().__init__(data)
        self.headers = MockHeaders(content_type, content_length)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


class AddPhotoTests(unittest.TestCase):
    def test_copies_local_image_and_avoids_overwriting(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "holiday.JPG")
            photo_dir = os.path.join(temp_dir, "photos")
            with open(source, "wb") as image_file:
                image_file.write(b"image-data")

            first = add_photo(source, photo_dir)
            second = add_photo(source, photo_dir)

            self.assertEqual(os.path.basename(first), "holiday.jpg")
            self.assertEqual(os.path.basename(second), "holiday-2.jpg")
            with open(first, "rb") as image_file:
                self.assertEqual(image_file.read(), b"image-data")

    def test_accepts_local_file_uri(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = os.path.join(temp_dir, "my photo.png")
            photo_dir = os.path.join(temp_dir, "photos")
            with open(source, "wb") as image_file:
                image_file.write(b"png-data")

            destination = add_photo("file://" + source.replace(" ", "%20"), photo_dir)

            self.assertEqual(os.path.basename(destination), "my photo.png")

    def test_recursively_adds_supported_folder_images_and_preserves_subfolders(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_dir = os.path.join(temp_dir, "incoming")
            photos_dir = os.path.join(temp_dir, "photos")
            nested_dir = os.path.join(source_dir, "holiday")
            os.makedirs(nested_dir)
            os.makedirs(os.path.join(source_dir, ".hidden"))
            for path in (
                    os.path.join(source_dir, "front.jpg"),
                    os.path.join(nested_dir, "beach.png"),
                    os.path.join(source_dir, ".hidden", "private.jpg"),
                    os.path.join(source_dir, "notes.txt")):
                with open(path, "wb") as image_file:
                    image_file.write(b"image-data")

            destinations = add_source(source_dir, photos_dir)

            relative_paths = {
                os.path.relpath(path, os.path.realpath(photos_dir))
                for path in destinations
            }
            self.assertEqual(relative_paths, {"front.jpg", os.path.join("holiday", "beach.png")})

    def test_rejects_source_folder_that_contains_photos_destination(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source_dir = os.path.join(temp_dir, "FrameOS")
            photos_dir = os.path.join(source_dir, "photos")
            os.makedirs(photos_dir)
            with self.assertRaisesRegex(ValueError, "must not contain each other"):
                add_source(source_dir, photos_dir)

    def test_downloads_url_without_filename_using_image_content_type(self):
        with tempfile.TemporaryDirectory() as photo_dir:
            response = MockResponse(b"png-data", "image/png", "8")
            with patch("scripts.frame.urlopen", return_value=response):
                destination = add_photo("https://example.test/image", photo_dir)

            self.assertEqual(os.path.basename(destination), "image.png")
            with open(destination, "rb") as image_file:
                self.assertEqual(image_file.read(), b"png-data")

    def test_rejects_non_image_download(self):
        with tempfile.TemporaryDirectory() as photo_dir:
            response = MockResponse(b"<html>", "text/html", "6")
            with patch("scripts.frame.urlopen", return_value=response):
                with self.assertRaisesRegex(ValueError, "did not return an image"):
                    add_photo("https://example.test/photo.jpg", photo_dir)


class FrameCommandTests(unittest.TestCase):
    def test_window_alias_starts_windowed(self):
        with patch("scripts.frame.os.execv", side_effect=RuntimeError("exec called")) as execv:
            with self.assertRaisesRegex(RuntimeError, "exec called"):
                main(["start", "--window"])

        executable, args = execv.call_args.args
        self.assertEqual(executable, "/bin/sh")
        self.assertEqual(args, [
            "/bin/sh",
            os.path.join(APP_DIR, "scripts", "launch.sh"),
            "--windowed",
        ])

    def test_add_key_prompts_and_stores_without_printing_the_secret(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = StringIO()
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": temp_dir}), \
                 patch("scripts.frame.getpass.getpass", return_value="private-value"), \
                 redirect_stdout(output):
                result = main(["add", "key", "HOLIDAY_KEY"])
                stored_key = get_key("HOLIDAY_KEY")

        self.assertEqual(result, 0)
        self.assertEqual(stored_key, "private-value")
        self.assertNotIn("private-value", output.getvalue())


if __name__ == "__main__":
    unittest.main()
