import calendar as calendar_module
import datetime
import logging
import math
import threading
import time

import cairo  # noqa: F401  (registers the cairo.Context converter used by draw callbacks)
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

from core.holidays import HolidayClient, HolidayError
from core.key_store import KeyStoreError, get_key
from core.slideshow import load_cover
from core.weather import WeatherClient, WeatherError, fetch_with_retries

log = logging.getLogger("frameos.widgets")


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
    WEEKDAYS = ("S", "M", "T", "W", "T", "F", "S")

    def __init__(self, weather_client):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.weather_client = weather_client
        self.visible_month = datetime.date.today().replace(day=1)
        self.selected_date = datetime.date.today()
        self._today = self.selected_date
        self.holidays_by_year = {}
        self._loading_years = set()
        self._holiday_errors = set()
        self._key_notice_dismissed = False
        self.set_spacing(6)
        for side in ("start", "end"):
            getattr(self, "set_margin_" + side)(8)
        self.set_margin_top(8)
        self.set_margin_bottom(8)

        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.previous_button = Gtk.Button(label="‹")
        self.next_button = Gtk.Button(label="›")
        for button in (self.previous_button, self.next_button):
            button.set_size_request(42, 38)
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.get_style_context().add_class("calendar-nav")
        self.previous_button.connect("clicked", self._change_month, -1)
        self.next_button.connect("clicked", self._change_month, 1)
        self.month_label = label(css="calendar-month")
        header.pack_start(self.previous_button, False, False, 0)
        header.pack_start(self.month_label, True, True, 0)
        header.pack_end(self.next_button, False, False, 0)
        self.pack_start(header, False, False, 0)

        weekdays = Gtk.Grid()
        weekdays.set_column_homogeneous(True)
        for column, day in enumerate(self.WEEKDAYS):
            weekdays.attach(label(day, "calendar-weekday"), column, 0, 1, 1)
        self.pack_start(weekdays, False, False, 0)

        self.day_grid = Gtk.Grid(column_spacing=2, row_spacing=2)
        self.day_grid.set_column_homogeneous(True)
        self.day_grid.set_row_homogeneous(True)
        self.pack_start(self.day_grid, False, False, 0)

        holidays_header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        holidays_header.pack_start(label("HOLIDAYS", "holiday-heading", 0),
                                   True, True, 0)
        refresh_holidays = Gtk.Button(label="↻")
        refresh_holidays.set_relief(Gtk.ReliefStyle.NONE)
        refresh_holidays.set_size_request(36, 30)
        refresh_holidays.connect("clicked", self._refresh_holidays)
        holidays_header.pack_end(refresh_holidays, False, False, 0)
        self.pack_start(holidays_header, False, False, 0)
        self.holiday_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        holiday_scroll = Gtk.ScrolledWindow()
        holiday_scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        holiday_scroll.set_min_content_height(80)
        holiday_scroll.add(self.holiday_list)
        self.pack_start(holiday_scroll, True, True, 0)

        try:
            self.api_key = get_key("HOLIDAY_KEY")
            self.key_store_error = None
        except KeyStoreError as exc:
            self.api_key = None
            self.key_store_error = str(exc)

        self._render_month()
        self._load_holidays(self.visible_month.year)

    def update(self):
        today = datetime.date.today()
        if today != self._today:
            previous_today = self._today
            if self.visible_month == previous_today.replace(day=1):
                self.visible_month = today.replace(day=1)
            if self.selected_date == previous_today:
                self.selected_date = today
            self._today = today
            self._render_month()
            self._load_holidays(self.visible_month.year)

    def _change_month(self, _button, delta):
        index = self.visible_month.year * 12 + self.visible_month.month - 1 + delta
        year, month = divmod(index, 12)
        self.visible_month = datetime.date(year, month + 1, 1)
        self._render_month()
        self._load_holidays(year)

    def _render_month(self):
        self.month_label.set_text(self.visible_month.strftime("%B %Y"))
        for child in self.day_grid.get_children():
            self.day_grid.remove(child)

        first_weekday = (self.visible_month.weekday() + 1) % 7
        days_in_month = calendar_module.monthrange(
            self.visible_month.year, self.visible_month.month)[1]
        holidays = {
            holiday["date"] for holiday in self.holidays_by_year.get(
                self.visible_month.year, [])
        }
        for index in range(42):
            day = index - first_weekday + 1
            row, column = divmod(index, 7)
            if not 1 <= day <= days_in_month:
                self.day_grid.attach(Gtk.Label(), column, row, 1, 1)
                continue
            date = self.visible_month.replace(day=day)
            button = Gtk.Button(label=str(day))
            button.set_relief(Gtk.ReliefStyle.NONE)
            button.set_size_request(-1, 34)
            button.get_style_context().add_class("calendar-day")
            if date == self._today:
                button.get_style_context().add_class("calendar-today")
            if date in holidays:
                button.get_style_context().add_class("calendar-holiday")
            if date == self.selected_date:
                button.get_style_context().add_class("calendar-selected")
            button.connect("clicked", self._select_date, date)
            self.day_grid.attach(button, column, row, 1, 1)
        self.day_grid.show_all()
        self._render_holidays()

    def _select_date(self, _button, date):
        self.selected_date = date
        self._render_month()

    def _load_holidays(self, year, force_refresh=False):
        if self.key_store_error:
            self._holiday_errors.add(year)
            self._render_holidays()
            return
        if not self.api_key:
            self._render_holidays()
            return
        if year in self.holidays_by_year or year in self._loading_years:
            self._render_holidays()
            return
        self._loading_years.add(year)
        self._holiday_errors.discard(year)
        self._render_holidays()
        threading.Thread(
            target=self._fetch_holidays,
            args=(year, self.api_key, force_refresh),
            name="frameos-holidays",
            daemon=True,
        ).start()

    def _refresh_holidays(self, _button):
        self._key_notice_dismissed = False
        try:
            self.api_key = get_key("HOLIDAY_KEY")
            self.key_store_error = None
        except KeyStoreError as exc:
            self.api_key = None
            self.key_store_error = str(exc)
        year = self.visible_month.year
        self.holidays_by_year.pop(year, None)
        self._holiday_errors.discard(year)
        self._load_holidays(year, force_refresh=True)

    def _fetch_holidays(self, year, api_key, force_refresh):
        try:
            try:
                country = self.weather_client.resolve_location()
            except WeatherError as exc:
                log.warning("Could not resolve holiday country (%s); using India", exc)
                country = "IN"
            holidays = HolidayClient(api_key).fetch(
                country, year, force_refresh=force_refresh)
        except HolidayError as exc:
            log.warning("Holiday update failed: %s", exc)
            GLib.idle_add(self._holiday_load_failed, year)
            return
        GLib.idle_add(self._holiday_load_succeeded, year, holidays)

    def _holiday_load_succeeded(self, year, holidays):
        self._loading_years.discard(year)
        self.holidays_by_year[year] = holidays
        self._render_month()
        return False

    def _holiday_load_failed(self, year):
        self._loading_years.discard(year)
        self._holiday_errors.add(year)
        self._render_holidays()
        return False

    def _show_key_notice(self, message):
        if self._key_notice_dismissed:
            return
        notice = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        text = Gtk.Label(label=message, xalign=0)
        text.set_line_wrap(True)
        text.get_style_context().add_class("holiday-notice")
        close = Gtk.Button(label="×")
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.connect("clicked", self._dismiss_key_notice, notice)
        notice.pack_start(text, True, True, 0)
        notice.pack_end(close, False, False, 0)
        self.holiday_list.pack_start(notice, False, False, 0)

    def _dismiss_key_notice(self, _button, notice):
        self._key_notice_dismissed = True
        self.holiday_list.remove(notice)

    def _render_holidays(self):
        for child in self.holiday_list.get_children():
            self.holiday_list.remove(child)
        year = self.visible_month.year
        if self.key_store_error:
            self._show_key_notice("Cannot read FrameOS key store.")
            self.holiday_list.show_all()
            return
        if not self.api_key:
            self._show_key_notice(
                "HOLIDAY_KEY is missing. Run: frame add key HOLIDAY_KEY")
            self.holiday_list.show_all()
            return
        if year in self._loading_years:
            self.holiday_list.pack_start(label("Loading holidays…", "holiday-row", 0),
                                         False, False, 0)
        elif year in self._holiday_errors:
            self.holiday_list.pack_start(label("Could not load holidays.", "holiday-row", 0),
                                         False, False, 0)
        elif year in self.holidays_by_year:
            holidays = [
                holiday for holiday in self.holidays_by_year[year]
                if holiday["date"].month == self.visible_month.month
            ]
            if not holidays:
                self.holiday_list.pack_start(
                    label("No public holidays this month.", "holiday-row", 0),
                    False, False, 0)
            for holiday in holidays:
                holiday_date = holiday["date"]
                date_text = "%s %d" % (holiday_date.strftime("%b"), holiday_date.day)
                self.holiday_list.pack_start(
                    label("%s  ·  %s" % (date_text, holiday["name"]), "holiday-row", 0),
                    False, False, 0)
        else:
            self.holiday_list.pack_start(label("Loading holidays…", "holiday-row", 0),
                                         False, False, 0)
        self.holiday_list.show_all()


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
    def __init__(self, cfg, client=None):
        super().__init__()
        self.client = client or WeatherClient(cfg.get("weather_location"))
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
            weather = fetch_with_retries(
                self.client.fetch,
                on_retry=lambda _attempt, _error: GLib.idle_add(self._show_retrying),
            )
        except WeatherError as exc:
            log.debug("Weather update exhausted retries: %s", exc)
            GLib.idle_add(self._show_error)
            return
        GLib.idle_add(self._show_weather, weather)

    def _show_retrying(self):
        if not self._has_data:
            self.condition.set_text("Retrying…")
        return False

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
        if not self._has_data:
            self.condition.set_text("Weather unavailable")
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
