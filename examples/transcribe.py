#!/usr/bin/env python3
"""Transcribe a meeting recording (MP4) using faster-whisper on CPU.

Why the monkeypatch: recent PyAV releases removed the `metadata_errors`
kwarg that faster-whisper's audio loader passes, which breaks decoding.
We convert to 16 kHz mono WAV with ffmpeg and decode it with the stdlib
wave module instead. The patch must land on the attribute bound inside
faster_whisper.transcribe (it imports the function at module load time).

Usage: python transcribe.py <input.mp4> <output.txt>

Dependencies:
  pip install --user --break-system-packages faster-whisper
  ffmpeg on PATH
"""
import subprocess
import sys
import wave

import numpy as np
import faster_whisper.transcribe as ft


def decode_audio_patch(input_file, sampling_rate=16000):
    with wave.open(str(input_file), "rb") as w:
        fr = w.getframerate()
        ch = w.getnchannels()
        raw = w.readframes(w.getnframes())
    data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    if fr != sampling_rate:
        idx = (np.arange(int(len(data) * sampling_rate / fr)) * fr / sampling_rate).astype(np.int64)
        data = data[idx]
    return data


def main():
    if len(sys.argv) != 3:
        sys.exit("usage: transcribe.py <input.mp4> <output.txt>")
    src, out = sys.argv[1], sys.argv[2]
    wav = out.rsplit(".", 1)[0] + ".wav"

    subprocess.run(
        ["ffmpeg", "-y", "-i", src, "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", wav],
        check=True, capture_output=True,
    )

    ft.decode_audio = decode_audio_patch

    from faster_whisper import WhisperModel
    model = WhisperModel("small", device="cpu", compute_type="int8")
    segments, info = model.transcribe(wav, language="en", vad_filter=True)

    with open(out, "w") as f:
        for s in segments:
            f.write(f"[{s.start:.0f}-{s.end:.0f}] {s.text.strip()}\n")
    print(f"transcribed {info.duration:.0f}s -> {out}")


if __name__ == "__main__":
    main()
