"""Piper worker. Reads JSON requests on stdin, writes one WAV each, replies on stdout.

Runs under Piper's own Python so the voice model is loaded once and stays warm.
"""
import json
import os
import sys
import wave

try:
    from piper_tts import PiperVoice
except ImportError:
    from piper import PiperVoice

voices = {}
replies = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)  # anything a library prints must not corrupt the replies

for line in sys.stdin:
    request = json.loads(line)
    reply = {"id": request["id"]}
    try:
        path = request["voice"]
        if path not in voices:
            voices[path] = PiperVoice.load(path)
        rate, channels, width, audio = 22050, 1, 2, b""
        for chunk in voices[path].synthesize(request["text"]):
            rate, channels, width = chunk.sample_rate, chunk.sample_channels, chunk.sample_width
            audio += chunk.audio_int16_bytes
        frames = len(audio) // (width * channels)
        if frames:
            silence = int(rate * request["pause"])
            with wave.open(request["out"], "wb") as out:
                out.setnchannels(channels)
                out.setsampwidth(width)
                out.setframerate(rate)
                out.writeframes(audio + bytes(silence * width * channels))
            frames += silence
        reply["duration"] = frames / rate
    except Exception as error:
        reply["error"] = f"{type(error).__name__}: {error}"
    replies.write(json.dumps(reply) + "\n")
    replies.flush()
