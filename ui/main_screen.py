import logging
import time

import cairo
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gtk, Gdk, GLib

from core.slideshow import Slideshow, load_cover

log = logging.getLogger("frameos.ui")

CSS = b"""
.time { font-size: 80pt; font-weight: 300; color: #ffffff;
        text-shadow: 0 2px 8px rgba(0,0,0,0.8); }
.date { font-size: 20pt; color: #f0f0f0;
        text-shadow: 0 1px 6px rgba(0,0,0,0.8); }
"""
SWIPE_PX = 80      # horizontal travel that counts as a swipe
TAP_PX = 30        # max movement that still counts as a tap
HOLD_MS = 1500     # hold in top-left corner to exit to desktop
CORNER_PX = 150


class MainScreen(Gtk.Window):
    def __init__(self, cfg, fullscreen=True):
        super().__init__(title="FrameOS")
        self.cfg = cfg
        self.kiosk = fullscreen
        self.show_overlay = cfg.get("show_overlay")
        self.slides = Slideshow(cfg)
        self.pixbuf = None
        self.size = (0, 0)
        self._timer = None
        self._press = None
        self._last_text = ("", "")

        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

        self.area = Gtk.DrawingArea()
        self.area.connect("draw", self.on_draw)
        self.area.connect("size-allocate", self.on_size)
        overlay = Gtk.Overlay()
        overlay.add(self.area)

        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.box.set_halign(Gtk.Align.START)
        self.box.set_valign(Gtk.Align.END)
        self.box.set_margin_start(40)
        self.box.set_margin_bottom(30)
        self.time_label = Gtk.Label(xalign=0)
        self.date_label = Gtk.Label(xalign=0)
        self.time_label.get_style_context().add_class("time")
        self.date_label.get_style_context().add_class("date")
        for lbl, key in ((self.time_label, "show_clock"), (self.date_label, "show_date")):
            lbl.set_no_show_all(True)
            lbl.set_visible(cfg.get(key))
            self.box.pack_start(lbl, False, False, 0)
        self.box.set_no_show_all(True)
        self.box.set_visible(self.show_overlay)
        overlay.add_overlay(self.box)

        ebox = Gtk.EventBox()
        ebox.add(overlay)
        ebox.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        ebox.connect("button-press-event", self.on_press)
        ebox.connect("button-release-event", self.on_release)
        self.add(ebox)

        self.connect("key-press-event", self.on_key)
        self.connect("realize", self.on_realize)
        self.set_default_size(1280, 800)
        if fullscreen:
            self.fullscreen()

        self.update_clock()
        GLib.timeout_add_seconds(1, self.update_clock)
        self.schedule()

    # ---- window / cursor ----
    def on_realize(self, _w):
        if self.kiosk:
            cur = Gdk.Cursor.new_for_display(Gdk.Display.get_default(), Gdk.CursorType.BLANK_CURSOR)
            self.get_window().set_cursor(cur)

    def on_key(self, _w, ev):
        if ev.keyval in (Gdk.KEY_Escape, Gdk.KEY_q):
            Gtk.main_quit()

    # ---- photos ----
    def on_size(self, _a, alloc):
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
        self.area.queue_draw()

    def advance(self, step):
        if step > 0:
            self.slides.next()
        else:
            self.slides.prev()
        self.load_current()
        self.schedule()

    def schedule(self):
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add_seconds(self.cfg.get("interval_seconds"), self.on_timer)

    def on_timer(self):
        self._timer = None
        self.advance(1)
        return False

    def on_draw(self, area, cr):
        w, h = area.get_allocated_width(), area.get_allocated_height()
        if self.pixbuf:
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf,
                                        (w - self.pixbuf.get_width()) / 2,
                                        (h - self.pixbuf.get_height()) / 2)
            cr.paint()
            if self.show_overlay:
                g = cairo.LinearGradient(0, h * 0.55, 0, h)
                g.add_color_stop_rgba(0, 0, 0, 0, 0)
                g.add_color_stop_rgba(1, 0, 0, 0, 0.65)
                cr.set_source(g)
                cr.rectangle(0, h * 0.55, w, h * 0.45)
                cr.fill()
        else:
            cr.set_source_rgb(0.08, 0.08, 0.10)
            cr.paint()
            cr.select_font_face("Sans")
            for text, size, dy in (("No photos found", 30, 0),
                                   ("Add photos to the photos folder", 18, 40)):
                cr.set_font_size(size)
                cr.set_source_rgb(0.85, 0.85, 0.85)
                ext = cr.text_extents(text)
                cr.move_to((w - ext.width) / 2, h / 2 + dy)
                cr.show_text(text)
        return False

    # ---- clock ----
    def update_clock(self):
        now = time.localtime()
        if self.cfg.get("time_format") == "12h":
            t = time.strftime("%I:%M %p", now).lstrip("0")
        else:
            t = time.strftime("%H:%M", now)
        try:
            d = time.strftime(self.cfg.get("date_format"), now)
        except ValueError:
            d = time.strftime("%A, %d %B", now)
        if (t, d) != self._last_text:   # only touch the labels when text changes
            self._last_text = (t, d)
            self.time_label.set_text(t)
            self.date_label.set_text(d)
        return True

    # ---- touch ----
    def on_press(self, _w, ev):
        self._press = (ev.x, ev.y, ev.time)
        return True

    def on_release(self, _w, ev):
        if not self._press:
            return True
        x0, y0, t0 = self._press
        self._press = None
        dx, dy, dt = ev.x - x0, ev.y - y0, ev.time - t0
        if abs(dx) > SWIPE_PX and abs(dx) > 1.5 * abs(dy):
            self.advance(1 if dx < 0 else -1)
        elif abs(dx) < TAP_PX and abs(dy) < TAP_PX:
            if x0 < CORNER_PX and y0 < CORNER_PX and dt > HOLD_MS:
                log.info("Maintenance exit gesture")
                Gtk.main_quit()
            else:
                self.show_overlay = not self.show_overlay
                self.box.set_visible(self.show_overlay)
                self.area.queue_draw()
        return True
