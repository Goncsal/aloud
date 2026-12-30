"""The reader without a window, driven over its pipes as the Claude Code panel does."""
import json
import os
import queue
import subprocess
import tempfile
import threading
import time

SAY = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "say")
env = {**os.environ, "XDG_CONFIG_HOME": tempfile.mkdtemp()}
child = subprocess.Popen([SAY, "--headless"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         text=True, env=env)
inbox = queue.Queue()
threading.Thread(target=lambda: [inbox.put(json.loads(line)) for line in child.stdout], daemon=True).start()


def send(cmd, **fields):
    child.stdin.write(json.dumps({"cmd": cmd, **fields}) + "\n")
    child.stdin.flush()


def until(what, condition, timeout=15):
    end = time.monotonic() + timeout
    while True:
        message = inbox.get(timeout=max(0.01, end - time.monotonic()))
        if condition(message):
            print("ok  ", what, flush=True)
            return message


state = lambda **want: lambda m: m["type"] == "state" and all(m[k] == v for k, v in want.items())
send("next")  # nothing to read yet: ignored
send("text", text="# Title\n\nThis is **bold** text. A second phrase.\n\n- one\n- two")
items = until("items sent, without Markdown", lambda m: m["type"] == "items")["items"]
assert [i["text"] for i in items] == ["Title", "This is bold text.", "A second phrase.", "- one", "- two"], items
assert [i["line"] for i in items] == [0, 1, 1, 2, 3]
until("moves on by itself", state(current=1, playing=True))
send("play-pause"); until("pauses", state(playing=False))
send("faster"); until("faster", state(speed=1.1))
send("normal-speed"); until("normal speed", state(speed=1.0))
send("goto", index=3); until("jumps and plays", state(current=3, playing=True))
send("nonsense"); send("goto", index=4); until("survives a bad command", state(current=4))
until("finishes and stays alive", state(finished=True, status="Finished"))
send("text", text="More."); until("reads added text", state(current=5, playing=True))
child.stdin.close()
assert child.wait(5) == 0
print("ok   ends when its input closes\nall passed: headless")
