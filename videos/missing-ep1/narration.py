#!/usr/bin/env python3
"""Narrator + character voices for MISSING - Part 1 (Kokoro TTS, offline after model download).

Writes:
  narration.wav   - full-length (77 s) voice track, 44.1 kHz stereo, with "dark & calm" FX
  narration.json  - per-line timing (GLOBAL seconds) used by render.py for caption sync

Model files (download once from huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX):
  $KOKORO_DIR/model.onnx, $KOKORO_DIR/voices.npz  (npz of voices/*.bin reshaped to (-1,1,256))
"""
import json
import os
import subprocess
import wave

import numpy as np
from kokoro_onnx import Kokoro

KDIR = os.environ.get("KOKORO_DIR", "kokoro")
DUR = 77.0
SR = 24000

# Narrator = smooth blend of Kokoro's best-rated male voices (michael: warm/smooth, fenrir: deeper).
NARR = dict(voice={"am_michael": 0.6, "am_fenrir": 0.4}, speed=0.9)
STRANGER = dict(voice={"am_puck": 1.0}, speed=1.0)

# id, spoken text, caption text (None = no caption), start (GLOBAL s), voice cfg, caption opts
LINES = [
    ("whatif", "What if...", None, 0.15, NARR, {}),
    ("hook", "you found your own face... on a missing poster?",
     "...you found *your own face* on a missing poster?", 0.95, NARR, dict(y=1530, size=62)),
    ("walk", "Eleven forty-seven P M. Walking home in the rain.", "11:47 PM. Walking home in the rain.", 5.5, NARR, {}),
    ("same", "Same street. Same route. Every night.", "Same street. Same route. Every night.", 10.0, NARR, {}),
    ("tonight", "But tonight... something was different.", "But tonight, something was *different*.", 13.9, NARR, {}),
    ("wait", "Wait...", "Wait...", 17.6, NARR, dict(size=110, hold=3.0)),
    ("name", "That's my name.", "That's *my* name.", 22.6, NARR, {}),
    ("seen", "Last seen... December first. Midnight.", "Last seen: *December 1st, midnight*.", 24.3, NARR, {}),
    ("today", "Today is November thirtieth.", "Today is November 30th.", 27.7, NARR, {}),
    ("thirteen", "That's thirteen minutes from now.", "That's *13 minutes* from now.", 30.6, NARR, {}),
    ("stranger", "Huh... looks just like you, man.", "Huh... looks just like you, man.", 33.4, STRANGER,
     dict(speaker="STRANGER")),
    ("gone", "He was gone. No footsteps. Nothing.", "He was *gone*. No footsteps. Nothing.", 38.2, NARR, {}),
    ("died", "Then the streetlight died.", "Then the streetlight died.", 43.6, NARR, {}),
    ("watching", "Someone was watching me... from the alley.", "Someone was watching me... from the alley.", 47.0, NARR, {}),
    ("follow", "And he wanted me to follow.", "And he wanted me to *follow*.", 52.8, NARR, {}),
    ("clock", "Eleven fifty-nine.", "11:59 PM.", 56.3, NARR, {}),
    ("called", "And the number on the poster... just called me.",
     "...and the number on the poster just *called me*.", 58.7, NARR, {}),
    ("minute", "One minute... until I go missing.", "*One minute* until I go missing.", 62.2, NARR, dict(size=64)),
    ("choice1", "What should Eli do?", None, 66.0, NARR, {}),
    ("choice2", "Follow the figure... or call the number.", None, 67.9, NARR, {}),
    ("choice3", "Comment A... or B.", None, 71.3, NARR, {}),
]


def style(voices, mix):
    return sum(voices[name] * w for name, w in mix.items()).astype(np.float32)


def reverb_ir(sr, length=1.4, predelay=0.018, seed=3):
    """Smooth synthetic room: decaying filtered noise (no metallic echoes)."""
    rng = np.random.default_rng(seed)
    n = int(length * sr)
    t = np.arange(n) / sr
    ir = rng.standard_normal(n) * np.exp(-t * 4.2)
    # darken the tail progressively (one-pole lowpass with rising coefficient via FFT blend)
    X = np.fft.rfft(ir)
    f = np.fft.rfftfreq(n, 1 / sr)
    ir = np.fft.irfft(X / (1 + (f / 4500) ** 2), n)
    ir = np.concatenate([np.zeros(int(predelay * sr)), ir])
    return ir / np.sqrt((ir ** 2).sum())


def fft_convolve(x, h):
    n = len(x) + len(h) - 1
    m = 1 << (n - 1).bit_length()
    return np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(h, m), m)[: len(x)]


def main():
    k = Kokoro(os.path.join(KDIR, "model.onnx"), os.path.join(KDIR, "voices.npz"))
    voices = np.load(os.path.join(KDIR, "voices.npz"))
    track = np.zeros(int(DUR * SR), dtype=np.float32)
    meta = []
    prev_end = 0.0
    for lid, spoken, cap, start, cfg, opts in LINES:
        a, sr = k.create(spoken, voice=style(voices, cfg["voice"]), speed=cfg["speed"], lang="en-us")
        assert sr == SR
        # trim leading/trailing silence
        nz = np.where(np.abs(a) > 0.01)[0]
        a = a[max(0, nz[0] - 240): nz[-1] + 2400]
        dur = len(a) / SR
        if start < prev_end:
            print(f"WARNING overlap: {lid} starts {start:.2f} < prev end {prev_end:.2f}")
        i = int(start * SR)
        track[i:i + len(a)] += a[: len(track) - i]
        prev_end = start + dur
        meta.append(dict(id=lid, text=cap, start=start, dur=round(dur, 3),
                         voice="+".join(cfg["voice"]), **opts))
        print(f"{lid:10s} {start:6.2f} -> {start + dur:6.2f}  ({dur:.2f}s)")
    track /= max(1e-6, np.abs(track).max()) / 0.9
    pcm = (track * 32767).astype(np.int16)
    with wave.open("narration_dry.wav", "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    # smooth & intimate: no pitch shifting (it caused the choppy/robotic sound), gentle warmth,
    # soften harsh highs, light compression, then a soft natural reverb.
    # deeper: high-quality Rubber Band pitch shift (~-2 semitones, smooth transients, laminar
    # phase, shifted formants for a bigger chest voice). smoother: bass/chest lift, darker highs.
    fx = ("aresample=44100:resampler=soxr,"
          "rubberband=pitch=0.89:transients=smooth:detector=soft:phase=laminar:"
          "pitchq=quality:smoothing=on:formant=shifted,"
          "highpass=f=55,lowshelf=f=140:g=4,equalizer=f=320:t=q:w=1.2:g=-1.5,"
          "equalizer=f=3000:t=q:w=1.5:g=-2,highshelf=f=7500:g=-5,"
          "acompressor=threshold=-24dB:ratio=2:attack=20:release=300:makeup=2,apad=whole_dur=77")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "narration_dry.wav", "-af", fx,
                    "-ar", "44100", "-t", str(DUR), "narration_eq.wav"], check=True)
    with wave.open("narration_eq.wav", "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16) / 32768.0
    # barely-there small room: short, dry and close (big tails made it sound 'botty')
    irL = reverb_ir(44100, length=0.45, predelay=0.008, seed=3)
    irR = reverb_ir(44100, length=0.45, predelay=0.008, seed=4)
    wet = 0.05
    L = x + wet * fft_convolve(x, irL)
    R = x + wet * fft_convolve(x, irR)
    st = np.stack([L, R], 1)
    st /= np.abs(st).max() / 0.9
    with wave.open("narration.wav", "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(44100)
        w.writeframes((st * 32767).astype(np.int16).tobytes())
    with open("narration.json", "w") as f:
        json.dump(meta, f, indent=1)
    print("wrote narration.wav, narration.json")


if __name__ == "__main__":
    main()
