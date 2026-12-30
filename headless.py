#!/usr/bin/python3
"""The reader without a window, driven by JSON lines. Used by the Claude Code panel.

In:  {"cmd": "text", "text": MARKDOWN} | {"cmd": "goto", "index": N}
     {"cmd": "play-pause" | "next" | "previous" | "slower" | "faster" | "normal-speed"}
Out: {"type": "items", "items": [{"text", "line", "gap"}]}   after new text
     {"type": "state", "current", "playing", "finished", "status", "speed", "fraction"}
Ends when its input closes.
"""
import json
import os
import signal
import sys

from gi.repository import GioUnix

from engine import STEP, Gio, GLib, Gst, Reading
import phrases

VOICE = os.environ.get("SAY_VOICE") or os.path.expanduser(
    "~/.local/share/piper-voices/en_US-lessac-medium.onnx")


class Headless(Reading):
    def __init__(self, loop):
        self.loop, self.sent, self.lines = loop, None, 0
        self.start_reading()
        self.input = Gio.DataInputStream.new(GioUnix.InputStream.new(0, False))
        self._listen()

    def _listen(self):
        self.input.read_line_async(GLib.PRIORITY_DEFAULT, None, self._line)

    def _line(self, stream, result):
        line, _length = stream.read_line_finish_utf8(result)
        if line is None:
            self.loop.quit()
            return
        try:
            self._run(json.loads(line))
        except (ValueError, KeyError) as error:
            print("bad command:", error, file=sys.stderr, flush=True)
        self._listen()

    def _run(self, message):
        command = message["cmd"]
        if command == "text":
            self.add_text(message["text"])
        elif self.items:
            {"goto": lambda: self._jump(int(message["index"])),
             "play-pause": self.play_pause, "next": self.next, "previous": self.previous,
             "slower": lambda: self.set_speed(self.speed - STEP),
             "faster": lambda: self.set_speed(self.speed + STEP),
             "normal-speed": lambda: self.set_speed(1.0)}[command]()

    def _jump(self, index):
        self.playing = True
        self.go_to(index)

    def add_text(self, markdown):
        first = len(self.items)
        for line in phrases.split(phrases.clean(markdown)):
            for phrase in line["phrases"]:
                self.new_item(phrase, VOICE, line=self.lines, gap=line["paragraph"])
            self.items[-1]["pause"] = 0.45
            self.lines += 1
        self._send({"type": "items", "items": [
            {key: item[key] for key in ("text", "line", "gap")} for item in self.items]})
        if len(self.items) > first:
            self.text_added(first)

    def _show_status(self, status, fraction):
        state = {"type": "state", "current": self.current, "playing": self.playing,
                 "finished": self.finished, "status": status, "speed": self.speed,
                 "fraction": round(fraction, 3)}
        # The bar alone moves too often to be worth a redraw.
        if self.sent is None or {**state, "fraction": 0} != {**self.sent, "fraction": 0}:
            self.sent = state
            self._send(state)

    @staticmethod
    def _send(message):
        try:
            print(json.dumps(message), flush=True)
        except BrokenPipeError:
            os._exit(0)


if __name__ == "__main__":
    Gst.init(None)
    main = GLib.MainLoop()
    signal.signal(signal.SIGTERM, lambda *_: main.quit())
    reader = Headless(main)
    main.run()
    reader.stop_reading()
