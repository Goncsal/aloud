# aloud

![Typing "say < story.txt" opens a window that highlights each phrase as it is spoken](docs/demo.gif)

*[The same demo with sound](docs/demo.mp4)*

Reads text through the speakers, offline, with [Piper](https://github.com/OHF-Voice/piper1-gpl) text-to-speech. It
has two parts:

- **`say`**, a command for Linux that opens a window with the text, highlights the phrase being spoken and offers
  playback controls.
- **`/aloud`**, a Claude Code plugin that puts the same player in a pane of the command-line interface.

## Features

- Pause, step by phrase, click any phrase to read from there
- Speed from 0.5× to 3× without changing pitch, remembered between runs
- Markdown is cleaned up before reading
- Calling `say` again while the window is open adds the new text below the old
- Nothing is sent over the network to produce speech

## Installation

```sh
git clone https://github.com/Goncsal/aloud.git ~/.local/share/aloud && ~/.local/share/aloud/install.sh
```

Then try it:

```sh
say "Hello"
```

The [installer](install.sh) adds the missing system packages with `pacman`, `apt` or `dnf` (this is the only step that
uses `sudo`), installs Piper, downloads the English voice (about 60 MB) and links `say` into `~/.local/bin`, which must
be in your `PATH`. Keep the folder: the command and the plugin run from it.

For `/aloud` in Claude Code, also run:

```sh
claude plugin marketplace add ~/.local/share/aloud && claude plugin install aloud@say-reader
```

### Dependencies

You need Linux with a graphical session and PulseAudio or PipeWire (`pipewire-pulse`).

| Dependency | Used for |
|---|---|
| Python 3 at `/usr/bin/python3`, with PyGObject | Running `say` |
| GTK 4 and libadwaita 1.6 or newer | The window |
| GStreamer with the base and good plugins | Playback and speed |
| `paplay` | `say --no-window` |
| [Piper](https://github.com/OHF-Voice/piper1-gpl) | Speech; includes its own espeak-ng, so you don't install espeak |
| Claude Code with plugin support for panes | Only `/aloud` (developed with version 2.1.358) |

libadwaita 1.6 rules out older releases such as Ubuntu 24.04; Debian 13 is new enough. The installer has been tested on
Arch Linux; the `apt` and `dnf` package lists have not been tried yet.

<details>
<summary>Manual installation</summary>

1. Install the system packages. On Arch Linux:

   ```sh
   sudo pacman -S python-gobject gtk4 libadwaita gstreamer gst-plugins-base gst-plugins-good libpulse uv
   ```

2. Install Piper. `say` expects it at `~/.local/bin/piper`, which is where [uv](https://docs.astral.sh/uv/) puts it by
   default.

   ```sh
   uv tool install piper-tts
   ```

3. Download the English voice into the folder `say` looks in:

   ```sh
   mkdir -p ~/.local/share/piper-voices
   "$(uv tool dir)/piper-tts/bin/python" -m piper.download_voices en_US-lessac-medium \
       --download-dir ~/.local/share/piper-voices
   ```

4. From the cloned folder, link the command. The plugin needs it at exactly this path.

   ```sh
   mkdir -p ~/.local/bin
   ln -sf "$PWD/say" ~/.local/bin/say
   ```

</details>

## Using `say`

```sh
say "some text"
say < file.txt
say --no-window "text"     # only play the sound, and wait until it ends
```

With a window, the command returns as soon as the window has the text.

| Control | Key |
|---|---|
| Pause / play (starts over once finished) | Space |
| Previous / next phrase | ← / → |
| Slower / faster | ↓ / ↑ |
| Normal speed | 0 |
| Close | Ctrl+W |

## Using `/aloud`

- `/aloud explain how DNS works` asks Claude and reads the answer when it is complete.
- `/aloud` alone reads Claude's last answer.

While the pane has the keyboard: `p` pause/play, `b` / `n` previous/next phrase, `-` / `+` speed, `x` close. Esc
returns to the prompt; click the pane to go back. Clicking a phrase reads from there.

## Configuration

| What | How |
|---|---|
| Another Piper voice | Download it as in step 3 of the manual installation and set `SAY_VOICE=/path/to/voice.onnx` |
| Speed | Change it in the player; stored in `~/.config/say-reader.json` |
| Error log of the window | `~/.cache/say-reader.log` |

## Tests

```sh
python3 tests/test_phrases.py   # text splitting and cleaning; no sound, no window
tests/run.sh                    # everything in Python: opens windows, sound goes to a temporary silent sink
claude plugin test claude-mod   # the plugin
```

`tests/run.sh` needs a graphical session, `pactl`, Piper and the voice.

After changing the plugin, raise its version in `claude-mod/.claude-plugin/plugin.json` and run
`claude plugin update aloud@say-reader`.

### Type definitions for editing the plugin

`claude-mod/tsconfig.json` refers to type definitions in `claude-mod/.claude-plugin/types/`. They belong to Claude
Code and are not in this repository. Claude Code writes them when it loads the plugin from a folder you own, for
example with `claude --plugin-dir ./claude-mod`.

## Project layout

| Path | Content |
|---|---|
| `install.sh` | The installer |
| `say` | The command |
| `reader.py` | The GTK window |
| `headless.py` | The same player without a window, used by the plugin |
| `engine.py` | Playback and speech queue shared by both |
| `synth.py` | Worker that runs Piper and keeps the voice loaded |
| `phrases.py` | Markdown cleaning and splitting into phrases |
| `claude-mod/` | The Claude Code plugin |
| `.claude-plugin/marketplace.json` | Lets Claude Code install the plugin from this folder |
| `tests/` | Tests |
| `docs/` | The demo recording |

## Known limitations

- Linux only.
- The default voice is English; other languages need another voice through `SAY_VOICE`, and the phrase splitting
  is tuned to English.
- Code blocks are not read.
- The plugin reads the text in the same Piper voice as `say`.

## License

[MIT](LICENSE). Piper is a separate program under the GPL-3.0, and voices have their own licenses.
