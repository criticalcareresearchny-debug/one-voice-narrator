#!/usr/bin/env python3
"""One Voice cloud worker: one authenticated GitHub Actions request -> one MP3.

Security: this runner is intended for controlled personal use, not a public TTS API.
Do not submit confidential scripts through the public repository's workflow inputs.
"""
from __future__ import annotations
import os
import re
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro
from imageio_ffmpeg import get_ffmpeg_exe

VOICES = {
    "af_heart": "en-us", "af_bella": "en-us",
    "am_michael": "en-us", "am_fenrir": "en-us",
    "bf_emma": "en-gb", "bm_george": "en-gb",
    "santa_claus": "en-us",
}
MAX_SCRIPT_CHARS = 50000
SECTION_CHARS = 230
OUT_DIR = Path("cloud-output")


def checked_settings():
    # Read the official workflow_dispatch event file directly. Do not pass
    # narration text through job/step env, which GitHub may print in logs.
    payload_path = os.environ.get("GITHUB_EVENT_PATH", "")
    payload = json.loads(Path(payload_path).read_text()) if payload_path else {}
    inputs = payload.get("inputs") or {}
    if not isinstance(inputs, dict):
        raise ValueError("Invalid workflow event inputs.")
    sample = ("Ho... ho... ho! Well, hello there, my dear friend. "
              "It's Santa Claus, speaking to you from the North Pole. "
              "Have you been very good this year? Ho... ho... ho!")
    raw = inputs.get("text", "")
    if not raw and os.environ.get("GITHUB_EVENT_NAME") == "push":
        raw = sample
    text = str(raw).strip()
    if not text:
        raise ValueError("No narration text was provided.")
    if len(text) > MAX_SCRIPT_CHARS:
        raise ValueError(
            f"Cloud input is limited to {MAX_SCRIPT_CHARS:,} characters per job. "
            "Split longer work into several jobs."
        )
    demo_voice = "santa_claus" if os.environ.get("GITHUB_EVENT_NAME") == "push" else "af_heart"
    voice = str(inputs.get("voice") or demo_voice)
    if voice not in VOICES:
        raise ValueError("Unsupported English narrator.")
    speed = float(inputs.get("speed") or "1.0")
    if not np.isfinite(speed) or not (0.7 <= speed <= 1.5):
        raise ValueError("Speed must be between 0.70 and 1.50.")
    raw_name = str(inputs.get("filename") or "onevoice-narration")[:100]
    name = re.sub(r"[^A-Za-z0-9._-]", "-", raw_name).strip(".-_") or "onevoice-narration"
    return text, voice, speed, name


def segments(text: str, maximum: int = SECTION_CHARS):
    """Keep pronunciation chunks small and preserve paragraph pauses."""
    result: list[tuple[str, float]] = []
    for paragraph in re.split(r"\n\s*\n|\n", text):
        paragraph = re.sub(r"\s+", " ", paragraph).strip()
        if not paragraph:
            continue
        sentences = re.split(r"(?<=[.!?])\s+", paragraph)
        current = ""

        def push(segment: str, pause: float = 0.15):
            if segment:
                result.append((segment, pause))

        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(sentence) <= maximum:
                if current and len(current) + len(sentence) + 1 > maximum:
                    push(current)
                    current = ""
                current = (current + " " + sentence).strip()
                continue
            push(current)
            current = ""
            words = sentence.split()
            group = ""
            for word in words:
                while len(word) > maximum:
                    push(group)
                    group = ""
                    push(word[:maximum])
                    word = word[maximum:]
                if group and len(group) + len(word) + 1 > maximum:
                    push(group)
                    group = ""
                group = (group + " " + word).strip()
            push(group)
        push(current)
        if result:
            line, _ = result[-1]
            result[-1] = (line, 0.38)
    if result:
        line, _ = result[-1]
        result[-1] = (line, 0)
    return result


def santa_style(samples: np.ndarray) -> np.ndarray:
    """Deepen the warm Santa preset without changing the written narration.

    Uses Kokoro's dedicated male am_santa voice (native ID 19), with a
    gentle pitch reduction for an older, more resonant character.
    """
    ratio = 0.94
    if samples.size == 0:
        return samples
    positions = np.minimum(np.arange(int(np.ceil(samples.size / ratio)), dtype=np.float64) * ratio,
                           samples.size - 1)
    shifted = np.interp(positions, np.arange(samples.size), samples).astype(np.float32)
    # Small FIR blend for warmth; preserves consonants and handles short clips.
    padded = np.pad(shifted, (2, 2), mode="edge")
    smooth = (padded[:-4] + 4 * padded[1:-3] + 6 * padded[2:-2] +
              4 * padded[3:-1] + padded[4:]) / 16.0
    return np.clip(0.84 * shifted + 0.16 * smooth, -1.0, 1.0).astype(np.float32)


def run():
    text, voice, speed, filename = checked_settings()
    chunks = segments(text)
    if not chunks:
        raise ValueError("No spoken words found.")
    out = OUT_DIR / f"{filename}.mp3"
    temp = OUT_DIR / "narration-temp.wav"
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # Quantized model and voices downloaded independently by the workflow.
    tts = Kokoro("models/kokoro-v1.0.int8.onnx", "models/voices-v1.0.bin")
    sample_rate = None
    with sf.SoundFile(
        str(temp), mode="w", samplerate=24000, channels=1,
        subtype="PCM_16", format="WAV"
    ) as wav:
        for index, (chunk, pause) in enumerate(chunks, start=1):
            base_voice = "am_santa" if voice == "santa_claus" else voice
            base_speed = max(0.70, min(1.5, speed * 0.84)) if voice == "santa_claus" else speed
            samples, rate = tts.create(chunk, voice=base_voice, speed=base_speed,
                                       lang=VOICES[voice])
            if rate != 24000:
                raise RuntimeError(f"Unexpected Kokoro sample rate: {rate}")
            samples = np.asarray(samples, dtype=np.float32).reshape(-1)
            if samples.size == 0:
                raise RuntimeError("Speech engine generated an empty segment.")
            if voice == "santa_claus":
                samples = santa_style(samples)
            wav.write(samples)
            silence_frames = int(24000 * pause)
            if silence_frames:
                wav.write(np.zeros(silence_frames, dtype=np.float32))
            print(f"Completed {index}/{len(chunks)} sections.", flush=True)

    subprocess.run(
        [get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
         "-i", str(temp), "-codec:a", "libmp3lame", "-b:a", "96k", str(out)],
        check=True,
        timeout=240,
    )
    temp.unlink(missing_ok=True)
    if not out.is_file() or out.stat().st_size < 1000:
        raise RuntimeError("The MP3 encoder produced an empty file.")
    print(f"MP3 created successfully ({out.stat().st_size} bytes)", flush=True)
    # Never print or upload the script itself.


if __name__ == "__main__":
    try:
        run()
    except Exception as exc:
        print(f"One Voice cloud job failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        sys.exit(1)
