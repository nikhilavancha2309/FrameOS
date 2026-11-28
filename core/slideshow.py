import logging
import math
import os
import random

from gi.repository import GdkPixbuf

log = logging.getLogger("frameos.slideshow")
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}  # webp only works if its pixbuf loader is installed


def load_cover(path, w, h):
    """Load one image scaled to cover w x h (centre-crop happens at draw time).
    Decodes straight to the target size, so big photos never sit in RAM at full size."""
    try:
        info = GdkPixbuf.Pixbuf.get_file_info(path)
        if not info or info[0] is None:
            log.warning("Unreadable image: %s", path)
            return None
        iw, ih = info[1], info[2]
        s = max(w / iw, h / ih)
        tw, th = int(math.ceil(iw * s)), int(math.ceil(ih * s))
        return GdkPixbuf.Pixbuf.new_from_file_at_scale(path, tw, th, False)
    except Exception as e:
        log.warning("Failed to load %s: %s", path, e)
        return None


class Slideshow:
    def __init__(self, cfg):
        self.cfg = cfg
        self.files = []
        self.idx = 0
        self.refresh()

    def refresh(self):
        files = []
        for root, _, names in os.walk(self.cfg.photo_path()):
            for n in names:
                if not n.startswith(".") and os.path.splitext(n)[1].lower() in EXTS:
                    files.append(os.path.join(root, n))
        files.sort()
        if self.cfg.get("shuffle"):
            random.shuffle(files)
        self.files = files
        self.idx = 0
        log.info("Found %d photos", len(files))

    def current(self):
        return self.files[self.idx] if self.files else None

    def next(self):
        self.idx += 1
        if self.idx >= len(self.files):
            self.refresh()  # also picks up newly added photos
        return self.current()

    def prev(self):
        if self.files:
            self.idx = (self.idx - 1) % len(self.files)
        return self.current()
