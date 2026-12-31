#!/bin/sh
# Installs what `say` needs and links the command into ~/.local/bin.
# Safe to run again. Only the system packages use sudo, and only if some are missing.
set -eu

here=$(cd "$(dirname "$0")" && pwd -P)
bin="$HOME/.local/bin"
voices="$HOME/.local/share/piper-voices"
voice=en_US-lessac-medium

step() { printf '\n==> %s\n' "$*"; }
fail() { printf 'install: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -ne 0 ] || fail "run this as your normal user, not as root"
[ "$(uname -s)" = Linux ] || fail "aloud only works on Linux"

# Prints what is missing; succeeds if nothing is.
system_ready() {
    [ -x /usr/bin/python3 ] || { echo "no /usr/bin/python3"; return 1; }
    command -v paplay >/dev/null || { echo "no paplay"; return 1; }
    problem=$(/usr/bin/python3 - 2>&1 <<'EOF'
import gi
for name, version in (("Gtk", "4.0"), ("Adw", "1"), ("Gst", "1.0")):
    gi.require_version(name, version)
from gi.repository import Adw, GLibUnix, Gst
if (Adw.MAJOR_VERSION, Adw.MINOR_VERSION) < (1, 6):
    raise SystemExit("libadwaita %s is too old, 1.6 or newer is needed" % Adw.VERSION_S)
Gst.init(None)
for name in ("wavparse", "audioconvert", "scaletempo", "audioresample", "pulsesink"):
    if not Gst.ElementFactory.find(name):
        raise SystemExit("no GStreamer element " + name)
EOF
    ) || { printf '%s\n' "$problem" | tail -n 1; return 1; }
}

step "Checking system packages"
if missing=$(system_ready); then
    echo "All present."
else
    echo "Missing: $missing"
    if command -v pacman >/dev/null; then
        set -- pacman -S --needed python python-gobject gtk4 libadwaita gstreamer gst-plugins-base \
            gst-plugins-good libpulse
    elif command -v apt-get >/dev/null; then
        set -- apt-get install python3-gi python3-venv gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-gstreamer-1.0 \
            gstreamer1.0-plugins-base gstreamer1.0-plugins-good pulseaudio-utils
    elif command -v dnf >/dev/null; then
        set -- dnf install python3-gobject gtk4 libadwaita gstreamer1-plugins-base \
            gstreamer1-plugins-good pulseaudio-utils
    else
        fail "install PyGObject, GTK 4, libadwaita 1.6+, GStreamer (base and good plugins) and paplay, then run this again"
    fi
    echo "Running: sudo $*"
    sudo "$@"
    missing=$(system_ready) || fail "still missing: $missing"
fi

mkdir -p "$bin" "$voices"

step "Installing Piper, the speech engine"
if [ -x "$bin/piper" ]; then
    echo "Already at $bin/piper."
elif command -v uv >/dev/null; then
    uv tool install piper-tts
    ln -sfn "$(uv tool dir)/piper-tts/bin/piper" "$bin/piper"
else
    venv="$HOME/.local/share/aloud-piper"
    /usr/bin/python3 -m venv "$venv" || fail "could not create a Python environment (on Debian or Ubuntu: sudo apt install python3-venv)"
    "$venv/bin/pip" install --quiet piper-tts
    ln -sfn "$venv/bin/piper" "$bin/piper"
fi

step "Downloading the English voice (about 60 MB)"
if [ -s "$voices/$voice.onnx" ] && [ -s "$voices/$voice.onnx.json" ]; then
    echo "Already in $voices."
else
    "$(dirname "$(readlink -f "$bin/piper")")/python" -m piper.download_voices "$voice" --download-dir "$voices"
fi

step "Linking the command"
if [ -e "$bin/say" ] && [ ! -L "$bin/say" ]; then
    fail "$bin/say exists and is not a link; move it away and run this again"
fi
ln -sfn "$here/say" "$bin/say"
echo "$bin/say -> $here/say"

step "Done. Try it:"
case ":$PATH:" in
    *":$bin:"*) echo '  say "Hello from aloud"' ;;
    *) echo "  $bin/say \"Hello from aloud\""
       echo "Add $bin to your PATH to type just: say" ;;
esac
if command -v claude >/dev/null; then
    printf '\nFor /aloud in Claude Code:\n  claude plugin marketplace add "%s"\n  claude plugin install aloud@say-reader\n' "$here"
fi
