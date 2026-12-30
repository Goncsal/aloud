#!/usr/bin/python3
"""The reading window. Started by `say`; one instance collects all texts."""
import json
import os
import signal
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gst", "1.0")
from gi.repository import Adw, Gdk, Gio, GLib, GLibUnix, Gst, Gtk  # noqa: E402

import phrases  # noqa: E402
from engine import FASTEST, SLOWEST, STEP, Reading  # noqa: E402

APP_ID = "io.github.say_reader"
CSS = """
.reading { font-size: 17px; background: transparent; }
.reading text { background: transparent; }
.speed { font-feature-settings: "tnum"; min-width: 3.2em; font-weight: 600; }
"""


class Window(Adw.ApplicationWindow, Reading):
    def __init__(self, app):
        super().__init__(application=app, title="Reading aloud",
                         default_width=720, default_height=560)
        self.follow_after = 0    # don't auto-scroll until then; the user is scrolling
        self.start_reading()
        self._build()
        self._actions(app)
        self.connect("close-request", self._closed)

    # ---- layout

    def _build(self):
        self.heading = Adw.WindowTitle(title="Reading aloud")
        header = Adw.HeaderBar(title_widget=self.heading)

        self.view = Gtk.TextView(
            editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD_CHAR,
            left_margin=28, right_margin=28, top_margin=20, bottom_margin=120,
            pixels_inside_wrap=5, pixels_below_lines=5)
        self.view.add_css_class("reading")
        self.buffer = self.view.get_buffer()
        self.tags = {name: self.buffer.create_tag(name) for name in ("spoken", "current")}
        self.buffer.create_tag("paragraph", pixels_above_lines=14)
        self.buffer.create_tag("divider", justification=Gtk.Justification.CENTER,
                               pixels_above_lines=18, foreground="#888888")
        style = Adw.StyleManager.get_default()
        style.connect("notify::dark", self._recolor)
        style.connect("notify::accent-color-rgba", self._recolor)
        self._recolor(style)
        # The text view claims clicks for selecting text, which cancels other gestures
        # on release. So note where the press was and watch the raw release event.
        self.pressed_at = None
        press = Gtk.GestureClick(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        press.connect("pressed", lambda _g, _n, x, y: setattr(self, "pressed_at", (x, y)))
        self.view.add_controller(press)
        release = Gtk.EventControllerLegacy(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        release.connect("event", self._released)
        self.view.add_controller(release)

        self.scroller = Gtk.ScrolledWindow(child=self.view, vexpand=True,
                                           hscrollbar_policy=Gtk.PolicyType.NEVER)
        wheel = Gtk.EventControllerScroll(flags=Gtk.EventControllerScrollFlags.VERTICAL)
        wheel.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        wheel.connect("scroll", self._scrolled)
        self.scroller.add_controller(wheel)

        self.progress = Gtk.ProgressBar()
        self.progress.add_css_class("osd")

        def button(icon, action, tip, *classes):
            widget = Gtk.Button(icon_name=icon, action_name=action, tooltip_text=tip,
                                valign=Gtk.Align.CENTER, focus_on_click=False)
            for name in classes:
                widget.add_css_class(name)
            return widget

        self.play_button = button("media-playback-pause-symbolic", "app.play-pause",
                                  "Pause (Space)", "circular", "suggested-action")
        self.play_button.set_size_request(44, 44)
        self.scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, SLOWEST, FASTEST, STEP)
        self.scale.set_hexpand(True)
        self.scale.set_size_request(110, -1)
        self.scale.set_tooltip_text("Speech speed")
        self.scale.add_mark(1.0, Gtk.PositionType.BOTTOM, None)
        self.scale.set_value(self.speed)
        self.scale.connect("value-changed", lambda s: self.set_speed(s.get_value()))
        self.speed_label = Gtk.Label(label=f"{self.speed:.1f}×")
        self.speed_label.add_css_class("speed")
        separator = Gtk.Separator(margin_start=8, margin_end=8)

        controls = Gtk.Box(spacing=6, halign=Gtk.Align.FILL, margin_start=14, margin_end=14,
                           margin_top=8, margin_bottom=8)
        for widget in (
                button("media-skip-backward-symbolic", "app.previous", "Previous phrase (←)", "flat"),
                self.play_button,
                button("media-skip-forward-symbolic", "app.next", "Next phrase (→)", "flat"),
                separator,
                button("list-remove-symbolic", "app.slower", "Slower (↓)", "flat"),
                self.scale,
                button("list-add-symbolic", "app.faster", "Faster (↑)", "flat"),
                self.speed_label):
            controls.append(widget)

        layout = Adw.ToolbarView(content=self.scroller,
                                 bottom_bar_style=Adw.ToolbarStyle.RAISED)
        layout.add_top_bar(header)
        layout.add_bottom_bar(self.progress)
        layout.add_bottom_bar(controls)
        self.set_content(layout)

        # In a narrow tile the slider gives way; the − and + buttons remain.
        self.set_size_request(270, 200)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 460px"))
        for widget, name, value in (
                (self.scale, "visible", False), (separator, "visible", False),
                (controls, "spacing", 2), (controls, "halign", Gtk.Align.CENTER),
                (controls, "margin-start", 4), (controls, "margin-end", 4),
                (self.view, "left-margin", 16), (self.view, "right-margin", 16)):
            narrow.add_setter(widget, name, value)
        self.add_breakpoint(narrow)
        self.set_focus(self.play_button)

    def _recolor(self, style, _property=None):
        dark = style.get_dark()
        accent = style.get_accent_color_rgba()
        accent.alpha = 0.38 if dark else 0.25
        self.tags["current"].set_property("background-rgba", accent)
        dim = Gdk.RGBA()
        dim.parse("rgba(255,255,255,0.50)" if dark else "rgba(0,0,0,0.50)")
        self.tags["spoken"].set_property("foreground-rgba", dim)

    def _actions(self, app):
        for name, handler, keys in (
                ("play-pause", self.play_pause, ["space", "k"]),
                ("previous", self.previous, ["Left"]),
                ("next", self.next, ["Right"]),
                ("slower", lambda: self.set_speed(self.speed - STEP), ["Down", "minus", "KP_Subtract"]),
                ("faster", lambda: self.set_speed(self.speed + STEP), ["Up", "plus", "KP_Add"]),
                ("normal-speed", lambda: self.set_speed(1.0), ["0"]),
                ("close", self.close, ["<Control>w", "<Control>q"])):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda _a, _p, run=handler: run())
            app.add_action(action)
            app.set_accels_for_action(f"app.{name}", keys)

    # ---- text

    def add_text(self, text, voice):
        end = self.buffer.get_end_iter
        first = len(self.items)
        if first:
            self.buffer.insert(end(), "\n")
            self.buffer.insert_with_tags_by_name(end(), "• • •", "divider")
        for line in phrases.split(text):
            if self.buffer.get_char_count():
                self.buffer.insert(end(), "\n")
            line_start = self.buffer.get_char_count()
            for n, phrase in enumerate(line["phrases"]):
                if n:
                    self.buffer.insert(end(), " ")
                start = self.buffer.get_char_count()
                self.buffer.insert(end(), phrase)
                self.new_item(phrase, voice, start=start, end=self.buffer.get_char_count())
            self.items[-1]["pause"] = 0.45
            if line["paragraph"] and line_start:
                self.buffer.apply_tag_by_name(
                    "paragraph", self.buffer.get_iter_at_offset(line_start), end())
        self.text_added(first)

    def _show_phrase(self):
        at = self.buffer.get_iter_at_offset
        begin, end = self.buffer.get_bounds()
        for tag in self.tags.values():
            self.buffer.remove_tag(tag, begin, end)
        if self.finished:
            self.buffer.apply_tag(self.tags["spoken"], begin, end)
            return
        item = self.items[self.current]
        self.buffer.apply_tag(self.tags["spoken"], begin, at(item["start"]))
        self.buffer.apply_tag(self.tags["current"], at(item["start"]), at(item["end"]))
        if time.monotonic() >= self.follow_after:
            GLib.idle_add(self._scroll_to_current)

    def _scroll_to_current(self):
        start = self.buffer.get_iter_at_offset(self.items[self.current]["start"])
        self.buffer.move_mark(self.buffer.get_insert(), start)
        self.buffer.move_mark(self.buffer.get_selection_bound(), start)
        self.view.scroll_to_mark(self.buffer.get_insert(), 0, True, 0, 0.3)
        return GLib.SOURCE_REMOVE

    def _scrolled(self, *_args):
        self.follow_after = time.monotonic() + 6
        return False

    def _released(self, controller, _event):
        event = controller.get_current_event()  # PyGObject passes None as the argument
        if event and event.get_event_type() == Gdk.EventType.BUTTON_RELEASE and self.pressed_at:
            GLib.idle_add(self._clicked, *self.pressed_at)
            self.pressed_at = None
        return False

    def _clicked(self, x, y):
        if self.buffer.get_has_selection():  # the user was selecting text to copy
            return
        _over, where = self.view.get_iter_at_location(
            *self.view.window_to_buffer_coords(Gtk.TextWindowType.WIDGET, int(x), int(y)))
        offset = where.get_offset()
        for index, item in enumerate(self.items):
            if item["start"] <= offset < item["end"]:
                self.playing = True
                self.go_to(index)
                return

    # ---- status

    def _show_speed(self):
        self.scale.set_value(self.speed)
        self.speed_label.set_label(f"{self.speed:.1f}×")

    def _show_status(self, status, fraction):
        self.progress.set_fraction(fraction)
        self.heading.set_subtitle(status)
        icon, tip = (("media-playback-pause-symbolic", "Pause (Space)") if self.playing else
                     ("view-refresh-symbolic", "Read again (Space)") if self.finished else
                     ("media-playback-start-symbolic", "Play (Space)"))
        if self.play_button.get_icon_name() != icon:
            self.play_button.set_icon_name(icon)
            self.play_button.set_tooltip_text(tip)

    def _closed(self, _window):
        self.stop_reading()
        return False


class App(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.window = None
        GLibUnix.signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, self._terminate)

    def _terminate(self):
        if self.window:
            self.window.close()
        else:
            self.quit()
        return GLib.SOURCE_REMOVE

    def do_command_line(self, command):
        path = command.get_arguments()[1]
        with open(path) as f:
            job = json.load(f)
        if self.window is None:
            css = Gtk.CssProvider()
            css.load_from_string(CSS)
            Gtk.StyleContext.add_provider_for_display(
                Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            self.window = Window(self)
            self.window.connect("destroy", lambda _w: setattr(self, "window", None))
            self.window.present()
        self.window.add_text(job["text"], job["voice"])
        os.unlink(path)
        return 0


if __name__ == "__main__":
    Gst.init(None)
    GLib.set_application_name("Reading aloud")
    sys.exit(App().run(sys.argv))
