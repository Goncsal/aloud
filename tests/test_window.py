"""End-to-end test: real window, real Piper, real playback.

Run tests/run.sh, which sends the sound to a silent sink.
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import engine  # noqa: E402
import reader  # noqa: E402
from reader import Adw, Gio, GLib, Gst  # noqa: E402

engine.CONFIG = os.path.join(tempfile.mkdtemp(), "config.json")
VOICE = os.path.expanduser("~/.local/share/piper-voices/en_US-lessac-medium.onnx")
TEXT = ("This is the first phrase of the test. Here is the second phrase, which is quite a bit longer than the others, "
        "because the speed measurement needs several seconds of speech to work with, even at triple speed. "
        "Third one.\n\nA new paragraph begins with this. And the last phrase.")
context = GLib.MainContext.default()


def spin(seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        context.iteration(False)
        time.sleep(0.002)


def wait(condition, what, timeout=20):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, f"timed out: {what}"
        spin(0.01)


def check(condition, what):
    assert condition, what
    print("ok  ", what, flush=True)


def helpers(app, w):
    act = lambda name: app.activate_action(name, None)
    position = lambda: w.player.position() / Gst.SECOND
    sounding = lambda: not w.waiting and w.playing and position() > 0.15
    w.add_text(TEXT, VOICE)
    return act, position, sounding


def controls(app, w):
    act, position, sounding = helpers(app, w)
    shown = w.buffer.get_text(*w.buffer.get_bounds(), False)
    check(all(i["text"] == shown[i["start"]:i["end"]] for i in w.items) and len(w.items) == 5,
          "all phrases are on screen from the start")
    wait(sounding, "first sound")
    check(w.current == 0, "starts with the first phrase")

    act("play-pause"); spin(0.3); before = position(); spin(0.7)
    check(position() == before > 0, "pause holds the position")
    act("faster"); spin(0.4)
    check(abs(position() - before) < 0.1 and not w.playing, "speed change while paused stays paused, in place")
    act("play-pause"); spin(0.4)
    check(position() > before, "resumes from the same place")

    for speed in (0.5, 1.0, 2.0, 3.0):
        w.go_to(1); w.set_speed(speed); wait(sounding, "sound"); spin(0.3)
        start, clock = position(), time.monotonic(); spin(0.6)
        measured = (position() - start) / (time.monotonic() - clock)
        check(abs(measured - speed) < 0.2 * speed and w.current == 1, f"plays at {speed}x (measured {measured:.2f})")
    w.set_speed(9); check(w.speed == 3.0, "speed is capped")
    act("normal-speed"); spin(0.3); check(w.speed == 1.0, "speed resets to normal")

    w.go_to(2); act("next"); check(w.current == 3, "next phrase")
    act("previous"); check(w.current == 2, "previous phrase")
    act("play-pause"); act("next"); spin(0.6)
    check(w.current == 3 and position() < 0.05, "skipping while paused stays paused")
    for _ in range(30):
        act("next"); act("previous"); spin(0.01)
    act("play-pause"); wait(sounding, "sound after rapid skipping")
    check(w.current == 3, "survives rapid skipping")

    w.close()


def lifecycle(app, w):
    act, position, sounding = helpers(app, w)
    w.set_speed(3.0)
    wait(lambda: w.finished, "the end")
    check(w.is_visible() and w.heading.get_subtitle() == "Finished" and w.progress.get_fraction() == 1,
          "window stays open when finished")
    spin(1); check(w.is_visible(), "and is still open later")

    w.add_text("Another text arrives. It has two phrases.", VOICE)
    check(len(w.items) == 7 and w.current == 5 and w.playing, "new text is added and starts")
    check(w.buffer.get_text(*w.buffer.get_bounds(), False).startswith(TEXT[:30]), "older text is still there")
    w.add_text("Queued behind.", VOICE)
    check(w.current == 5, "text added while reading waits its turn")
    wait(lambda: w.finished, "the end of the queue")
    act("play-pause"); check(w.current == 0 and w.playing, "play at the end starts over")

    w.synth.close(); w.items[4]["wav"] = None; w.go_to(4)
    wait(sounding, "sound after the worker was stopped"); check(True, "speech worker restarts")
    w.go_to(0); wait(sounding, "sound"); w.items[2]["wav"] = None; w.items[2]["voice"] = "/missing.onnx"
    w.go_to(2); wait(lambda: w.error, "error")
    check(not w.playing and "failed" in w.heading.get_subtitle(), "a failure is shown in the window")
    w.items[2]["voice"] = VOICE
    act("play-pause"); wait(sounding, "sound after retry"); check(w.current == 2, "play retries after a failure")

    w.add_text(" ".join(f"Number {n}." for n in range(150)), VOICE)
    w.go_to(100); w.set_speed(3.0); wait(sounding, "far jump"); spin(3)
    check(100 < w.current and w.items[1]["wav"] is None, "far jump works and old audio is dropped")
    w.go_to(0); wait(sounding, "back to the start"); check(w.current == 0, "dropped audio is made again")

    tmp = w.tmp
    w.close(); spin(0.3)
    check(not os.path.exists(tmp) and json.load(open(engine.CONFIG))["speed"] == 3.0,
          "closing cleans up and remembers the speed")


def main():
    Gst.init(None)
    app = Adw.Application(application_id="io.github.say_reader.test", flags=Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    window = reader.Window(app)
    window.present()
    {"controls": controls, "lifecycle": lifecycle}[sys.argv[1]](app, window)
    print("all passed:", sys.argv[1])


main()
