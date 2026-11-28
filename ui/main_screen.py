import logging
import shlex
import subprocess
import time

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

from core.alarm import AlarmService, SNOOZE_MIN
from core.slideshow import Slideshow
from core.weather import WeatherClient
from ui.widgets import (
    ClockCard, CalendarCard, PhotoWidget, AlarmCard, WeatherCard, make_tile, label,
)

log = logging.getLogger("frameos.ui")

# Layout for a 768x1024 portrait screen: 12px margins and gaps.
GAP = 12
COL = 366                      # (768 - 3*12) / 2
ROWS = (190, 460, 194)         # 844 + 2*12 + 2*12 = 892
CALENDAR_HEIGHT = 360
TILE_COL = (2 * COL - 2 * GAP) // 4

CSS = b"""
window { background-color: #0d0f14; }
.card { background-color: #1c1f26; border-radius: 18px; }
.time { font-size: 84pt; font-weight: 300; color: #ffffff; }
.weekday { font-size: 30pt; color: #ffffff; }
.date { font-size: 16pt; color: #a8adb8; }
.title { font-size: 11pt; color: #8b91a0; }
.alarm-next { font-size: 18pt; font-weight: 400; color: #ffffff; }
.alarm-time { font-size: 34pt; font-weight: 400; color: #ffffff; }
.altime { font-size: 36pt; color: #ffffff; }
.weather-temp { font-size: 34pt; font-weight: 400; color: #ffffff; }
.weather-location { font-size: 10pt; color: #a8adb8; }
.weather-condition { font-size: 11pt; color: #e6e8ee; }
button { background-image: none; background-color: #2b303b; color: #ffffff; border: none;
         border-radius: 12px; box-shadow: none; text-shadow: none; font-size: 15pt; }
button:checked { background-color: #3b82f6; }
button:active { background-color: #475066; }
.tile { background-color: #1c1f26; border-radius: 18px; }
.tile-icon { font-size: 40pt; color: #ff3b30; }
.tile-icon-grey { font-size: 40pt; color: #8b91a0; }
.tile-title { font-size: 16pt; color: #ffffff; }
.ringbtn { font-size: 26pt; }
.calendar-month { font-size: 14pt; font-weight: bold; color: #ffffff; }
.calendar-nav { font-size: 22pt; }
.calendar-weekday { font-size: 10pt; font-weight: bold; color: #a8adb8; }
.calendar-day { background-color: transparent; font-size: 10pt; padding: 0; min-height: 34px; }
.calendar-day:hover { background-color: #2b303b; }
.calendar-day.calendar-today { border: 1px solid #3b82f6; }
.calendar-day.calendar-selected { background-color: #3b82f6; color: #ffffff; }
.calendar-day.calendar-holiday { border-bottom: 2px solid #f5c451; }
.holiday-heading { font-size: 10pt; font-weight: bold; color: #a8adb8; }
.holiday-row { font-size: 9pt; color: #e6e8ee; }
.holiday-notice { font-size: 9pt; color: #f5c451; }
"""


def card(widget, w, h):
    widget.get_style_context().add_class("card")
    widget.set_size_request(w, h)
    return widget


class MainScreen(Gtk.Window):
    def __init__(self, cfg, fullscreen=True):
        super().__init__(title="FrameOS")
        self.cfg = cfg
        self.kiosk = fullscreen
        self._minute = -1
        self._exit_armed = False

        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.slides = Slideshow(cfg)
        self.alarm = AlarmService(cfg)
        self.clock = ClockCard(cfg)
        self.weather_client = WeatherClient(cfg.get("weather_location"))
        self.calendar = CalendarCard(self.weather_client)
        self.photo = PhotoWidget(cfg, self.slides)
        self.alarm_card = AlarmCard(cfg, self.alarm)
        self.weather = WeatherCard(cfg, self.weather_client)
        self.yt = make_tile("▶", "YouTube", self.on_youtube)
        self.exit_tile = make_tile("⏻", "Desktop", self.on_exit_tile, "tile-icon-grey")

        dash = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=GAP)
        dash.set_valign(Gtk.Align.CENTER)
        for m in ("top", "bottom", "start", "end"):
            getattr(dash, "set_margin_" + m)(GAP)
        dash.pack_start(card(self.clock, 2 * COL + GAP, ROWS[0]), False, False, 0)
        row = Gtk.Box(spacing=GAP)
        self.photo.set_size_request(COL, ROWS[1])
        row.pack_start(self.photo, False, False, 0)
        row.pack_start(card(self.calendar, COL, CALENDAR_HEIGHT), False, False, 0)
        dash.pack_start(row, False, False, 0)
        row = Gtk.Box(spacing=GAP)
        for t in (self.alarm_card, self.weather, self.yt, self.exit_tile):
            t.set_size_request(TILE_COL, ROWS[2])
            row.pack_start(t, False, False, 0)
        dash.pack_start(row, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.add_named(dash, "dash")
        self.stack.add_named(self.build_ring_page(), "ring")
        self.add(self.stack)

        self.connect("key-press-event", self.on_key)
        self.connect("realize", self.on_realize)
        self.set_default_size(768, 1024)
        if fullscreen:
            self.fullscreen()
        GLib.timeout_add_seconds(1, self.tick)

    def build_ring_page(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=30)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        box.pack_start(label("ALARM", "weekday"), False, False, 0)
        self.ring_time = label("", "time")
        box.pack_start(self.ring_time, False, False, 0)
        for text, cb in (("Snooze %d min" % SNOOZE_MIN, self.on_snooze), ("Dismiss", self.on_dismiss)):
            b = Gtk.Button(label=text)
            b.get_style_context().add_class("ringbtn")
            b.set_size_request(560, 130)
            b.connect("clicked", cb)
            box.pack_start(b, False, False, 0)
        return box

    # ---- window ----
    def on_realize(self, _w):
        if self.kiosk:
            cur = Gdk.Cursor.new_for_display(Gdk.Display.get_default(), Gdk.CursorType.BLANK_CURSOR)
            self.get_window().set_cursor(cur)

    def on_key(self, _w, ev):
        if ev.keyval in (Gdk.KEY_Escape, Gdk.KEY_q):
            Gtk.main_quit()

    # ---- once-a-second tick ----
    def tick(self):
        self.clock.update()
        self.calendar.update()
        t = time.localtime()
        if t.tm_min != self._minute:
            self._minute = t.tm_min
            self.alarm_card.refresh()
        ev = self.alarm.tick()
        if ev == "ring":
            self.stack.set_visible_child_name("ring")
            self.present()
        elif ev == "stop":
            self.back_to_dash()
        if self.stack.get_visible_child_name() == "ring":
            self.ring_time.set_text(time.strftime("%H:%M", t))
        return True

    def back_to_dash(self):
        self.stack.set_visible_child_name("dash")
        self.alarm_card.refresh()

    def on_snooze(self, _b):
        self.alarm.snooze()
        self.back_to_dash()

    def on_dismiss(self, _b):
        self.alarm.dismiss()
        self.back_to_dash()

    # ---- tiles ----
    def on_youtube(self, _b):
        try:
            subprocess.Popen(shlex.split(self.cfg.get("youtube_command")),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.iconify()   # FrameOS returns from the taskbar once you close the browser
        except (OSError, ValueError) as e:
            log.error("Cannot launch YouTube command: %s", e)
            self.yt.title_label.set_text("Browser not found")
            GLib.timeout_add_seconds(3, lambda: self.yt.title_label.set_text("YouTube") or False)

    def on_exit_tile(self, _b):
        if self._exit_armed:
            log.info("Exit tile used")
            Gtk.main_quit()
            return
        self._exit_armed = True
        self.exit_tile.title_label.set_text("Tap again to exit")
        GLib.timeout_add_seconds(3, self._disarm)

    def _disarm(self):
        self._exit_armed = False
        self.exit_tile.title_label.set_text("Desktop")
        return False
