#!/bin/sh
# Run all tests with the sound going to a temporary silent sink.
cd "$(dirname "$0")" || exit 1
module=$(pactl load-module module-null-sink sink_name=say_reader_test) || exit 1
trap 'pactl unload-module "$module"' EXIT
export PULSE_SINK=say_reader_test
python3 test_phrases.py || exit 1
python3 test_window.py controls & first=$!
python3 test_window.py lifecycle & second=$!
python3 test_headless.py & third=$!
status=0
for job in $first $second $third; do wait $job || status=1; done
exit $status
