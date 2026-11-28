import logging
import math
import time

import cairo  # noqa: F401  (registers the cairo.Context converter used by draw callbacks)
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

from core.slideshow import load_cover

log = logging.getLogger("frameos.widgets")
DAYS = ["M", "T", "W", "T", "F", "S", "S"]


def label(text="", css=None, xalign=0.5):
    lb = Gtk.Label(label=text, xalign=xalign)
    if css:
        lb.get_style_context().add_class(css)
    return lb


class ClockCard(Gtk.Box):
    def __init__(self, cfg):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.cfg = cfg
        self._last = None
        self.time_label = label(css="time")
        self.time_label.set_margin_start(28)
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        right.set_valign(Gtk.Align.CENTER)
        self.day_label = label(css="weekday", xalign=1)
        self.date_label = label(css="date", xalign=1)
        right.pack_start(self.day_label, False, False, 0)
        right.pack_start(self.date_label, False, False, 0)
        right.set_margin_end(28)
        self.pack_start(self.time_label, False, False, 0)
        self.pack_end(right, False, False, 0)
        self.update()

    def update(self):
        now = time.localtime()
        if self.cfg.get("time_format") == "12h":
            t = time.strftime("%I:%M", now).lstrip("0")
        else:
            t = time.strftime("%H:%M", now)
        try:
            d = time.strftime(self.cfg.get("date_format"), now)
        except ValueError:
            d = time.strftime("%d %B %Y", now)
        cur = (t, time.strftime("%A", now), d)
        if cur != self._last:          # only touch labels when text changes
            self._last = cur
            self.time_label.set_text(t)
            self.day_label.set_text(cur[1])
            self.date_label.set_text(d)


class CalendarCard(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.cal = Gtk.Calendar()
        self.cal.set_property("show-week-numbers", False)
        self.cal.set_hexpand(True)
        self.cal.set_vexpand(True)
        self.cal.set_margin_top(8)
        self.cal.set_margin_bottom(8)
        self.cal.set_margin_start(8)
        self.cal.set_margin_end(8)
        self.pack_start(self.cal, True, True, 0)
        self._day = time.localtime().tm_yday

    def update(self):
        t = time.localtime()
        if t.tm_yday != self._day:     # new day: jump back to today
            self._day = t.tm_yday
            self.cal.select_month(t.tm_mon - 1, t.tm_year)
            self.cal.select_day(t.tm_mday)


def rounded_path(cr, w, h, r):
    cr.new_sub_path()
    cr.arc(w - r, r, r, -math.pi / 2, 0)
    cr.arc(w - r, h - r, r, 0, math.pi / 2)
    cr.arc(r, h - r, r, math.pi / 2, math.pi)
    cr.arc(r, r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class PhotoWidget(Gtk.DrawingArea):
    """Slideshow tile. Swipe = previous/next, tap = next. One photo in RAM at a time."""

    def __init__(self, cfg, slides):
        super().__init__()
        self.cfg, self.slides = cfg, slides
        self.pixbuf = None
        self.size = (0, 0)
        self._timer = None
        self._press = None
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.connect("draw", self.on_draw)
        self.connect("size-allocate", self.on_size)
        self.connect("button-press-event", self.on_press)
        self.connect("button-release-event", self.on_release)
        self.schedule()

    def on_size(self, _w, alloc):
        size = (alloc.width, alloc.height)
        if size != self.size and alloc.width > 1:
            self.size = size
            self.load_current()

    def load_current(self):
        path = self.slides.current()
        self.pixbuf = None
        tries = 0
        while path and tries < 5:
            self.pixbuf = load_cover(path, *self.size)
            if self.pixbuf:
                break
            path = self.slides.next()
            tries += 1
        self.queue_draw()

    def advance(self, step):
        self.slides.next() if step > 0 else self.slides.prev()
        self.load_current()
        self.schedule()

    def schedule(self):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add_seconds(self.cfg.get("interval_seconds"), self._on_timer)

    def _on_timer(self):
        self._timer = None
        self.advance(1)
        return False

    def on_draw(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        rounded_path(cr, w, h, 18)
        cr.clip()
        if self.pixbuf:
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf,
                                        (w - self.pixbuf.get_width()) / 2,
                                        (h - self.pixbuf.get_height()) / 2)
            cr.paint()
        else:
            cr.set_source_rgb(0.11, 0.12, 0.15)
            cr.paint()
            cr.select_font_face("Sans")
            cr.set_source_rgb(0.7, 0.72, 0.78)
            for text, size, dy in (("No photos", 24, 0), ("Add to the photos folder", 14, 30)):
                cr.set_font_size(size)
                ext = cr.text_extents(text)
                cr.move_to((w - ext.width) / 2, h / 2 + dy)
                cr.show_text(text)
        return False

    def on_press(self, _w, ev):
        self._press = (ev.x, ev.y)
        return True

    def on_release(self, _w, ev):
        if not self._press:
            return True
        dx, dy = ev.x - self._press[0], ev.y - self._press[1]
        self._press = None
        if abs(dx) > 60 and abs(dx) > 1.5 * abs(dy):
            self.advance(1 if dx < 0 else -1)
        elif abs(dx) < 30 and abs(dy) < 30:
            self.advance(1)
        return True


class AlarmCard(Gtk.Box):
    def __init__(self, cfg, service):
        super().__init__(orientation=Gtk.Orientation.HORIZONTAL, spacing=24)
        self.cfg, self.service = cfg, service

        # time editor: [^][^] / HH:MM / [v][v]
        g = Gtk.Grid(column_spacing=6, row_spacing=6)
        g.set_valign(Gtk.Align.CENTER)
        g.set_margin_start(14)
        self.hour_lb = label(css="altime")
        self.min_lb = label(css="altime")
        g.attach(self._arrow("▲", "alarm_hour", 1, 24), 0, 0, 1, 1)
        g.attach(self._arrow("▲", "alarm_minute", 5, 60), 2, 0, 1, 1)
        g.attach(self.hour_lb, 0, 1, 1, 1)
        g.attach(label(":", "altime"), 1, 1, 1, 1)
        g.attach(self.min_lb, 2, 1, 1, 1)
        g.attach(self._arrow("▼", "alarm_hour", -1, 24), 0, 2, 1, 1)
        g.attach(self._arrow("▼", "alarm_minute", -5, 60), 2, 2, 1, 1)
        self.pack_start(g, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        right.set_valign(Gtk.Align.CENTER)
        right.set_margin_end(14)
        right.pack_start(label("ALARM", "title", 0), False, False, 0)
        self.enable = Gtk.ToggleButton()
        self.enable.set_size_request(-1, 56)
        self.enable.get_style_context().add_class("bigtoggle")
        self.enable.set_active(cfg.get("alarm_enabled"))
        self.enable.connect("toggled", self.on_enable)
        right.pack_start(self.enable, False, False, 0)
        row = Gtk.Box(spacing=6)
        self.day_buttons = []
        for i, d in enumerate(DAYS):
            b = Gtk.ToggleButton(label=d)
            b.set_size_request(50, 50)
            b.set_active(i in cfg.get("alarm_days"))
            b.connect("toggled", self.on_day)
            self.day_buttons.append(b)
            row.pack_start(b, False, False, 0)
        right.pack_start(row, False, False, 0)
        self.next_lb = label(css="date", xalign=0)
        right.pack_start(self.next_lb, False, False, 0)
        right.pack_start(label("Rings only while the tablet is on", "title", 0), False, False, 0)
        self.pack_start(right, True, True, 0)
        self.refresh()

    def _arrow(self, text, key, delta, mod):
        b = Gtk.Button(label=text)
        b.set_size_request(100, 50)
        b.get_style_context().add_class("arrow")
        b.connect("clicked", lambda _b: self._bump(key, delta, mod))
        return b

    def _bump(self, key, delta, mod):
        self.cfg.set(key, (self.cfg.get(key) + delta) % mod)
        self.service.snooze_until = 0.0
        self.refresh()

    def on_enable(self, btn):
        self.cfg.set("alarm_enabled", btn.get_active())
        self.refresh()

    def on_day(self, _b):
        self.cfg.set("alarm_days", [i for i, b in enumerate(self.day_buttons) if b.get_active()])
        self.refresh()

    def refresh(self):
        self.hour_lb.set_text("%02d" % self.cfg.get("alarm_hour"))
        self.min_lb.set_text("%02d" % self.cfg.get("alarm_minute"))
        on = self.cfg.get("alarm_enabled")
        self.enable.set_label("ALARM ON" if on else "ALARM OFF")
        if self.service.snooze_until > time.time():
            text = "Snoozed until " + time.strftime("%H:%M", time.localtime(self.service.snooze_until))
        elif not on:
            text = "Alarm is off"
        else:
            n = self.service.next_time()
            text = "Next: " + n.strftime("%a %H:%M") if n else "Pick at least one day"
        self.next_lb.set_text(text)


def make_tile(icon, title, callback, icon_css="tile-icon"):
    b = Gtk.Button()
    b.get_style_context().add_class("tile")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
    box.set_valign(Gtk.Align.CENTER)
    box.pack_start(label(icon, icon_css), False, False, 0)
    lb = label(title, "tile-title")
    box.pack_start(lb, False, False, 0)
    b.add(box)
    b.connect("clicked", callback)
    b.title_label = lb
    return b
