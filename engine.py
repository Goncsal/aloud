"""Playback shared by the window (reader.py) and the Claude Code panel (headless.py)."""
import json
import os
import re
import shutil
import sys
import tempfile

import gi

gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst  # noqa: E402

HERE = os.path.dirname(os.path.realpath(__file__))
PIPER_PYTHON = os.path.join(
    os.path.dirname(os.path.realpath(os.path.expanduser("~/.local/bin/piper"))), "python")
CONFIG = os.path.join(GLib.get_user_config_dir(), "say-reader.json")
SLOWEST, FASTEST, STEP = 0.5, 3.0, 0.1
AHEAD, BEHIND = 8, 40  # phrases of audio kept ready after and before the current one


def make_tmp():
    """A folder for this process's audio, clearing any left by one that was killed."""
    base = tempfile.gettempdir()
    for name in os.listdir(base):
        match = re.fullmatch(r"say-reader-(\d+)-\w+", name)
        if match and not os.path.exists(f"/proc/{match[1]}"):
            shutil.rmtree(os.path.join(base, name), ignore_errors=True)
    return tempfile.mkdtemp(prefix=f"say-reader-{os.getpid()}-")


class Player:
    """Plays one WAV at a time, changing tempo without changing pitch."""

    def __init__(self, on_end, on_error):
        self.on_end, self.on_error = on_end, on_error
        self.rate, self.playing, self.loading, self.loaded = 1.0, False, False, False
        self.pipe = Gst.parse_launch(
            "filesrc name=src ! wavparse ! audioconvert ! scaletempo ! "
            "audioconvert ! audioresample ! pulsesink client-name=say")
        self.bus = self.pipe.get_bus()
        self.bus.add_signal_watch()
        self.bus.connect("message", self._message)

    def load(self, path):
        self.unload()
        self.pipe.get_by_name("src").set_property("location", path)
        self.loading = self.loaded = True
        self.pipe.set_state(Gst.State.PAUSED)

    def unload(self):
        self.pipe.set_state(Gst.State.READY)
        # Drop messages about the previous phrase, such as a late end-of-stream.
        self.bus.set_flushing(True)
        self.bus.set_flushing(False)
        self.loading = self.loaded = False

    def set_playing(self, playing):
        self.playing = playing
        if self.loaded and not self.loading:
            self.pipe.set_state(Gst.State.PLAYING if playing else Gst.State.PAUSED)

    def set_rate(self, rate):
        self.rate = rate
        if self.loaded and not self.loading:
            self._seek(self.position())

    def position(self):
        if not self.loaded:
            return 0
        ok, position = self.pipe.query_position(Gst.Format.TIME)
        return position if ok else 0

    def _seek(self, position):
        self.pipe.seek(self.rate, Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                       Gst.SeekType.SET, position, Gst.SeekType.NONE, 0)

    def _message(self, _bus, message):
        if message.type == Gst.MessageType.ASYNC_DONE and self.loading:
            self.loading = False
            if self.rate != 1.0:
                self._seek(0)
            self.set_playing(self.playing)
        elif message.type == Gst.MessageType.EOS:
            self.on_end()
        elif message.type == Gst.MessageType.ERROR:
            error, detail = message.parse_error()
            print("playback:", error.message, detail, file=sys.stderr, flush=True)
            self.unload()
            self.on_error(f"Playback failed: {error.message}")

    def close(self):
        self.bus.remove_signal_watch()
        self.pipe.set_state(Gst.State.NULL)


class Synth:
    """The Piper worker process, handling one request at a time."""

    def __init__(self, on_reply, on_error):
        self.on_reply, self.on_error = on_reply, on_error
        self.process, self.busy = None, False

    def request(self, **fields):
        try:
            if self.process is None:
                self.process = Gio.Subprocess.new(
                    [PIPER_PYTHON, os.path.join(HERE, "synth.py")],
                    Gio.SubprocessFlags.STDIN_PIPE | Gio.SubprocessFlags.STDOUT_PIPE)
                self.replies = Gio.DataInputStream.new(self.process.get_stdout_pipe())
            stdin = self.process.get_stdin_pipe()
            stdin.write_all((json.dumps(fields) + "\n").encode(), None)
            stdin.flush(None)
        except GLib.Error as error:
            self._lost(error.message)
            return
        self.busy = True
        self.replies.read_line_async(GLib.PRIORITY_DEFAULT, None, self._read, self.process)

    def _read(self, stream, result, process):
        if process is not self.process:
            return
        try:
            line, _length = stream.read_line_finish_utf8(result)
        except GLib.Error:
            line = None
        self.busy = False
        if line is None:
            self._lost("the Piper process stopped")
        else:
            self.on_reply(json.loads(line))

    def _lost(self, reason):
        self.close()
        self.on_error(f"Speech failed: {reason}")

    def close(self):
        if self.process:
            self.process.force_exit()
        self.process, self.busy = None, False


class Reading:
    """A list of phrases being read. Subclasses show it, through the _show methods."""

    def start_reading(self):
        self.items = []          # {"text", "voice", "pause", "wav", "duration", ...}
        self.current = 0
        self.playing = True
        self.finished = False
        self.waiting = False     # the current phrase has no audio yet
        self.error = None
        self.rate_timer = 0
        self.tmp = make_tmp()
        self.speed = self._load_speed()
        self.player = Player(self._phrase_ended, self._failed)
        self.player.rate = self.speed
        self.synth = Synth(self._synthesized, self._failed)
        self.timer = GLib.timeout_add(500, self._tick)

    def stop_reading(self):
        GLib.source_remove(self.timer)
        if self.rate_timer:
            GLib.source_remove(self.rate_timer)
        self._save_speed()
        self.player.close()
        self.synth.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _show_phrase(self):
        """The current phrase changed."""

    def _show_speed(self):
        """The speed changed."""

    def _show_status(self, status, fraction):
        """Called on every change and twice a second."""

    def new_item(self, text, voice, **extra):
        self.items.append({"text": text, "voice": voice, "pause": 0.2,
                           "wav": None, "duration": None, **extra})

    def text_added(self, first):
        """Call after adding items, with the index of the first new one."""
        if first == 0 or self.finished:
            self.playing = True
            self.go_to(first)
        else:
            self._pump()
            self._update()

    # ---- playback

    def go_to(self, index):
        self.finished = False
        self.error = None
        self.current = max(0, min(index, len(self.items) - 1))
        self._start_current()

    def _start_current(self):
        item = self.items[self.current]
        self.player.playing = self.playing
        self.waiting = item["wav"] is None
        if self.waiting:
            self.player.unload()
        else:
            self.player.load(item["wav"])
        self._pump()
        self._show_phrase()
        self._update()

    def _phrase_ended(self):
        if self.current + 1 < len(self.items):
            self.current += 1
            self._start_current()
        else:
            self.finished, self.playing = True, False
            self.player.unload()
            self._show_phrase()
            self._update()

    def play_pause(self):
        if self.finished:
            self.playing = True
            self.go_to(0)
        elif self.error:
            self.playing = True
            self.go_to(self.current)
        else:
            self.playing = not self.playing
            self.player.set_playing(self.playing)
            self._update()

    def next(self):
        if not self.finished and self.current + 1 < len(self.items):
            self.go_to(self.current + 1)

    def previous(self):
        if self.finished:
            self.playing = True
            self.go_to(len(self.items) - 1)
        else:
            restart = self.player.position() > 1.5 * self.speed * Gst.SECOND
            self.go_to(self.current if restart else self.current - 1)

    def set_speed(self, speed):
        speed = round(max(SLOWEST, min(FASTEST, speed)), 1)
        if speed == self.speed:
            return
        self.speed = speed
        self._show_speed()
        # Dragging the slider sends many values; apply only the one it settles on.
        if self.rate_timer:
            GLib.source_remove(self.rate_timer)
        self.rate_timer = GLib.timeout_add(80, self._apply_speed)
        self._update()

    def _apply_speed(self):
        self.rate_timer = 0
        self.player.set_rate(self.speed)
        self._save_speed()
        return GLib.SOURCE_REMOVE

    @staticmethod
    def _load_speed():
        try:
            with open(CONFIG) as f:
                return round(max(SLOWEST, min(FASTEST, float(json.load(f)["speed"]))), 1)
        except (OSError, ValueError, KeyError, TypeError):
            return 1.0

    def _save_speed(self):
        try:
            os.makedirs(os.path.dirname(CONFIG), exist_ok=True)
            with open(CONFIG, "w") as f:
                json.dump({"speed": self.speed}, f)
        except OSError as error:
            print("could not save the speed:", error, file=sys.stderr)

    # ---- synthesis

    def _pump(self):
        """Request the next missing phrase and drop audio that is far away."""
        for index, item in enumerate(self.items):
            if item["wav"] and not -BEHIND <= index - self.current <= AHEAD + BEHIND:
                os.unlink(item["wav"])
                item["wav"] = None
        if self.synth.busy or self.error:
            return
        for index in range(self.current, min(self.current + AHEAD, len(self.items))):
            item = self.items[index]
            if item["wav"] is None:
                self.synth.request(id=index, text=item["text"], voice=item["voice"],
                                   pause=item["pause"], out=self._wav_path(index))
                return

    def _wav_path(self, index):
        return os.path.join(self.tmp, f"{index}.wav")

    def _synthesized(self, reply):
        index = reply["id"]
        item = self.items[index]
        if "error" in reply:
            self._failed(f"Speech failed: {reply['error']}")
            return
        item["duration"] = reply["duration"]
        item["wav"] = self._wav_path(index) if reply["duration"] else ""
        if self.waiting and index == self.current:
            if item["wav"]:
                self._start_current()
            else:
                self._phrase_ended()
        else:
            self._pump()

    def _failed(self, message):
        print(message, file=sys.stderr, flush=True)
        self.error, self.playing = message, False
        self.player.playing = False
        self._update()

    # ---- status

    def _tick(self):
        self._update()
        return GLib.SOURCE_CONTINUE

    def _update(self):
        if not self.items:
            return
        known = [(len(i["text"]), i["duration"]) for i in self.items if i["duration"]]
        per_char = sum(d for _, d in known) / sum(c for c, _ in known) if known else 0.065
        lengths = [i["duration"] or len(i["text"]) * per_char for i in self.items]
        total = sum(lengths)
        done = total if self.finished else min(
            total, sum(lengths[:self.current]) + self.player.position() / Gst.SECOND)
        left = (total - done) / self.speed
        remaining = f"{int(left // 60)}:{int(left % 60):02d} left"
        if self.error:
            status = self.error
        elif self.finished:
            status = "Finished"
        elif not self.playing:
            status = f"Paused · {remaining}"
        elif self.waiting:
            status = "Preparing speech…"
        else:
            status = remaining
        self._show_status(status, done / total if total else 0)
