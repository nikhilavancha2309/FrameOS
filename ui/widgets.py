import logging
import math
import threading
import time

import cairo  # noqa: F401  (registers the cairo.Context converter used by draw callbacks)
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

from core.slideshow import load_cover
from core.weather import WeatherClient, WeatherError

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
        self.cal.set_vexpand(False)
        self.cal.set_margin_top(8)
        self.cal.set_margin_bottom(8)
        self.cal.set_margin_start(8)
        self.cal.set_margin_end(8)
        self.pack_start(self.cal, False, False, 0)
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


class AlarmCard(Gtk.Button):
    def __init__(self, cfg, service):
        super().__init__()
        self.cfg, self.service = cfg, service
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.get_style_context().add_class("tile")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.set_valign(Gtk.Align.CENTER)
        box.pack_start(label("ALARM", "title"), False, False, 0)
        self.next_lb = label(css="alarm-next")
        box.pack_start(self.next_lb, False, False, 0)
        self.detail_lb = label(css="title")
        box.pack_start(self.detail_lb, False, False, 0)
        self.add(box)
        self.connect("clicked", self.open_settings)
        self.refresh()

    def open_settings(self, _button):
        dialog = Gtk.Dialog(
            title="Alarms",
            transient_for=self.get_toplevel(),
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.set_default_size(680, 620)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)

        content = dialog.get_content_area()
        content.set_spacing(12)
        for side in ("start", "end"):
            getattr(content, "set_margin_" + side)(24)
        content.set_margin_top(24)
        content.set_margin_bottom(20)

        alarms = [{
            "enabled": alarm["enabled"],
            "hour": alarm["hour"],
            "minute": alarm["minute"],
            "days": list(alarm["days"]),
        } for alarm in self.cfg.get("alarms")]
        alarm_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_min_content_height(300)
        scroll.add(alarm_list)
        content.pack_start(scroll, True, True, 0)

        def on_enabled_toggled(button, index):
            alarms[index]["enabled"] = button.get_active()

        def edit_alarm(index):
            edited = self._edit_alarm(dialog, alarms[index])
            if edited is not None:
                alarms[index] = edited
                render_alarms()

        def remove_alarm(index):
            alarms.pop(index)
            render_alarms()

        def add_alarm(_button):
            edited = self._edit_alarm(dialog)
            if edited is not None:
                alarms.append(edited)
                render_alarms()

        def render_alarms():
            for child in alarm_list.get_children():
                alarm_list.remove(child)
            if not alarms:
                alarm_list.pack_start(
                    label("No alarms yet. Add one to get started.", "title"),
                    True, True, 0)
            for index, alarm in enumerate(alarms):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
                row.get_style_context().add_class("card")
                row.set_margin_start(6)
                row.set_margin_end(6)
                row.set_margin_top(3)
                row.set_margin_bottom(3)

                enabled = Gtk.CheckButton()
                enabled.set_active(alarm["enabled"])
                enabled.set_size_request(48, 56)
                enabled.connect("toggled", on_enabled_toggled, index)
                row.pack_start(enabled, False, False, 0)

                details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                details.set_valign(Gtk.Align.CENTER)
                details.pack_start(
                    label("%02d:%02d" % (alarm["hour"], alarm["minute"]), "alarm-next", 0),
                    False, False, 0)
                details.pack_start(label(self._days_text(alarm["days"]), "title", 0),
                                   False, False, 0)
                row.pack_start(details, True, True, 0)

                edit = Gtk.Button(label="Edit")
                edit.connect("clicked", lambda _button, i=index: edit_alarm(i))
                row.pack_start(edit, False, False, 0)
                remove = Gtk.Button(label="Remove")
                remove.connect("clicked", lambda _button, i=index: remove_alarm(i))
                row.pack_start(remove, False, False, 0)
                alarm_list.pack_start(row, False, False, 0)
            alarm_list.show_all()

        render_alarms()
        add_button = Gtk.Button(label="Add alarm")
        add_button.set_size_request(-1, 56)
        add_button.connect("clicked", add_alarm)
        content.pack_start(add_button, False, False, 0)

        dialog.show_all()
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            self.cfg.set("alarms", alarms)
            self.service.snooze_until = 0.0
            self.refresh()
        dialog.destroy()

    def _edit_alarm(self, parent, existing=None):
        alarm = existing or {
            "enabled": True,
            "hour": 7,
            "minute": 0,
            "days": list(range(7)),
        }
        values = {"hour": alarm["hour"], "minute": alarm["minute"]}
        dialog = Gtk.Dialog(
            title="Edit alarm" if existing else "Add alarm",
            transient_for=parent,
            flags=Gtk.DialogFlags.MODAL,
        )
        dialog.set_default_size(620, 520)
        dialog.add_button("Cancel", Gtk.ResponseType.CANCEL)
        dialog.add_button("Save", Gtk.ResponseType.OK)
        dialog.set_default_response(Gtk.ResponseType.OK)

        content = dialog.get_content_area()
        content.set_spacing(20)
        for side in ("start", "end"):
            getattr(content, "set_margin_" + side)(24)
        content.set_margin_top(24)
        content.set_margin_bottom(20)
        time_grid = Gtk.Grid(column_spacing=32)
        time_labels = {}

        def adjust(_button, key, delta, modulus):
            values[key] = (values[key] + delta) % modulus
            time_labels[key].set_text("%02d" % values[key])

        for column, (key, title, step, modulus) in enumerate((
                ("hour", "Hour", 1, 24),
                ("minute", "Minute", 5, 60))):
            control = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            control.pack_start(label(title, "title"), False, False, 0)
            buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            down = Gtk.Button(label="−")
            down.set_size_request(72, 64)
            down.connect("clicked", adjust, key, -step, modulus)
            value = label("%02d" % values[key], "alarm-time")
            time_labels[key] = value
            up = Gtk.Button(label="+")
            up.set_size_request(72, 64)
            up.connect("clicked", adjust, key, step, modulus)
            buttons.pack_start(down, False, False, 0)
            buttons.pack_start(value, True, True, 0)
            buttons.pack_start(up, False, False, 0)
            control.pack_start(buttons, False, False, 0)
            time_grid.attach(control, column, 0, 1, 1)
        content.pack_start(time_grid, False, False, 0)
        content.pack_start(label("Repeat", "title", 0), False, False, 0)

        days = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        day_buttons = []
        for index, day in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
            button = Gtk.ToggleButton(label=day)
            button.set_size_request(68, 60)
            button.set_active(index in alarm["days"])
            day_buttons.append(button)
            days.pack_start(button, True, True, 0)
        content.pack_start(days, False, False, 0)
        dialog.show_all()
        response = dialog.run()
        result = None
        if response == Gtk.ResponseType.OK:
            result = {
                "enabled": alarm["enabled"],
                "hour": values["hour"],
                "minute": values["minute"],
                "days": [i for i, button in enumerate(day_buttons) if button.get_active()],
            }
        dialog.destroy()
        return result

    @staticmethod
    def _days_text(days):
        if len(days) == 7:
            return "Every day"
        if not days:
            return "No days selected"
        names = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
        return " ".join(names[day] for day in days)

    def refresh(self):
        if self.service.snooze_until > time.time():
            self.next_lb.set_text("Snoozed")
            self.detail_lb.set_text(
                "Until " + time.strftime("%H:%M", time.localtime(self.service.snooze_until)))
            return
        active = [
            alarm for alarm in self.cfg.get("alarms")
            if alarm["enabled"] and alarm["days"]
        ]
        if not active:
            self.next_lb.set_text("No alarms")
            self.detail_lb.set_text("Tap to add")
            return
        next_time = self.service.next_time()
        self.next_lb.set_text(next_time.strftime("%a %H:%M") if next_time else "No upcoming")
        self.detail_lb.set_text("%d active" % len(active))


class WeatherCard(Gtk.Button):
    def __init__(self, cfg):
        super().__init__()
        self.client = WeatherClient(cfg.get("weather_location"))
        self._loading = False
        self._has_data = False
        self.get_style_context().add_class("tile")
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.set_tooltip_text("Tap to refresh weather")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        box.set_valign(Gtk.Align.CENTER)
        box.pack_start(label("WEATHER", "title"), False, False, 0)
        self.location = label(
            cfg.get("weather_location") or "Detecting location…",
            "weather-location",
        )
        box.pack_start(self.location, False, False, 0)
        self.temperature = label("--°", "weather-temp")
        box.pack_start(self.temperature, False, False, 0)
        self.condition = label("Loading", "weather-condition")
        box.pack_start(self.condition, False, False, 0)
        self.range = label("", "title")
        box.pack_start(self.range, False, False, 0)
        box.pack_start(label("Open-Meteo", "weather-source"), False, False, 0)
        self.add(box)

        self.connect("clicked", self._request_update)
        GLib.timeout_add_seconds(30 * 60, self._refresh_periodically)
        self._request_update()

    def _request_update(self, _button=None):
        if self._loading:
            return
        self._loading = True
        if not self._has_data:
            self.condition.set_text("Loading…")
        threading.Thread(target=self._fetch, name="frameos-weather", daemon=True).start()

    def _refresh_periodically(self):
        self._request_update()
        return True

    def _fetch(self):
        try:
            weather = self.client.fetch()
        except WeatherError as exc:
            log.warning("Weather update failed: %s", exc)
            GLib.idle_add(self._show_error)
            return
        GLib.idle_add(self._show_weather, weather)

    def _show_weather(self, weather):
        self._loading = False
        self._has_data = True
        self.location.set_text(weather["location"])
        self.temperature.set_text("%d°" % weather["temperature"])
        self.condition.set_text(weather["condition"])
        self.range.set_text("H %d°   L %d°" % (weather["high"], weather["low"]))
        return False

    def _show_error(self):
        self._loading = False
        if not self._has_data and not self.client.location:
            self.location.set_text("Location unavailable")
        self.condition.set_text("Offline" if self._has_data else "Weather unavailable")
        return False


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
