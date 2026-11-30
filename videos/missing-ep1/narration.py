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
DUR = 118.0
SR = 24000

# Natural narrator: Kokoro's smoothest male voice at its natural pitch.
NARR = dict(voice={"am_michael": 1.0}, speed=0.95)
STRANGER = dict(voice={"am_puck": 1.0}, speed=1.0)
VMAIL = dict(NARR, phone=True)   # voicemail = Eli's own voice through a phone line

# id, spoken text, caption text (None = no caption), start (GLOBAL s), voice cfg, caption opts
LINES = [
    ("whatif", "What if...", None, 0.15, NARR, {}),
    ("hook", "you found your own face... on a missing poster?",
     "...you found *your own face* on a missing poster?", 1.0, NARR, dict(y=1530, size=62)),
    ("time", "Eleven forty-seven P M.", "11:47 PM.", 5.5, NARR, {}),
    ("me", "My name is Eli Marsh. I work nights. I live alone.",
     "My name is Eli Marsh. I work nights. I live alone.", 7.4, NARR, {}),
    ("notice", "If I disappeared tonight... nobody would even notice.",
     "If I disappeared tonight... *nobody* would even notice.", 11.6, NARR, {}),
    ("same", "Same street. Same route. Every night.", "Same street. Same route. Every night.", 15.3, NARR, {}),
    ("tonight", "But tonight... something was different.", "But tonight, something was *different*.", 17.9, NARR, {}),
    ("wait", "Wait...", "Wait...", 20.8, NARR, dict(size=110, hold=2.6)),
    ("face", "That's my face.", "That's *my face*.", 25.4, NARR, {}),
    ("name", "My name.", "My name.", 26.7, NARR, {}),
    ("seen", "Last seen... December first. Midnight.", "Last seen: *December 1st, midnight*.", 27.8, NARR, {}),
    ("closer", "Then I looked closer... at the photo.", "Then I looked closer at the photo.", 30.7, NARR, {}),
    ("here", "It was taken right here. Tonight.", "It was taken *right here*. Tonight.", 33.2, NARR, {}),
    ("behind", "And someone... was standing behind me.", "And someone was standing *behind me*.", 35.6, NARR, {}),
    ("nothing", "Nothing. Just the rain.", "Nothing. Just the rain.", 40.4, NARR, {}),
    ("today", "Today is November thirtieth.", "Today is November 30th.", 43.4, NARR, {}),
    ("thirteen", "That's thirteen minutes from now.", "That's *13 minutes* from now.", 45.6, NARR, {}),
    ("stranger", "Huh... looks just like you, man.", "Huh... looks just like you, man.", 50.4, STRANGER,
     dict(speaker="STRANGER")),
    ("gone", "He was gone. No footsteps. Nothing.", "He was *gone*. No footsteps. Nothing.", 55.2, NARR, {}),
    ("died", "Then the streetlight died.", "Then the streetlight died.", 60.6, NARR, {}),
    ("watching", "Someone was watching me... from the alley.", "Someone was watching me... from the alley.", 64.0, NARR, {}),
    ("follow", "And he wanted me to follow.", "And he wanted me to *follow*.", 69.8, NARR, {}),
    ("rang", "Then my phone rang.", "Then my phone rang.", 73.6, NARR, {}),
    ("number", "It was the number... from the poster.", "It was the number from the *poster*.", 75.3, NARR, {}),
    ("move", "I couldn't move.", "I couldn't move.", 78.2, NARR, {}),
    ("left", "They left a voicemail.", "They left a voicemail.", 80.8, NARR, {}),
    ("vm1", "Eli... it's me. Don't follow him. Whatever he says... don't follow him.",
     "Eli... it's me. *Don't follow him.* Whatever he says... don't follow him.", 83.4, VMAIL,
     dict(speaker="VOICEMAIL", spk="red")),
    ("vm2", "Call me back... before midnight.", "Call me back... before *midnight*.", 88.2, VMAIL,
     dict(speaker="VOICEMAIL", spk="red")),
    ("myvoice", "It was my voice.", "It was *my* voice.", 90.9, NARR, {}),
    ("stepped", "He stepped out of the alley.", "He stepped out of the alley.", 93.6, NARR, {}),
    ("clock", "Eleven fifty-nine.", "11:59 PM.", 96.2, NARR, {}),
    ("minute", "One minute... until I go missing.", "*One minute* until I go missing.", 100.3, NARR, dict(size=64)),
    ("choice1", "What should Eli do?", None, 104.5, NARR, {}),
    ("choice2", "Follow the man in the alley...", None, 106.2, NARR, {}),
    ("choice3", "or call back the voice... that sounds like you.", None, 108.4, NARR, {}),
    ("choice4", "Comment A... or B.", None, 111.8, NARR, {}),
]


def phone_line(x, sr, seed=9):
    """Telephone/voicemail coloring: band-limit, light saturation, faint hiss."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    m = (1 / (1 + (350 / np.maximum(f, 1)) ** 4)) * (1 / (1 + (f / 3200) ** 6))
    y = np.fft.irfft(X * m, len(x))
    y = np.tanh(y * 2.2) / 2.2
    y += np.random.default_rng(seed).standard_normal(len(y)) * 0.004 * (np.abs(y) > 1e-4)
    return y.astype(np.float32)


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
        if cfg.get("phone"):
            a = phone_line(a, SR) * 1.6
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
    # natural: no pitch shifting, just gentle cleanup and light compression
    fx = ("aresample=44100:resampler=soxr,highpass=f=70,"
          "equalizer=f=200:t=q:w=1.0:g=1.5,highshelf=f=8000:g=-2,"
          "acompressor=threshold=-22dB:ratio=2:attack=15:release=250:makeup=2,apad=whole_dur=118")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "narration_dry.wav", "-af", fx,
                    "-ar", "44100", "-t", str(DUR), "narration_eq.wav"], check=True)
    with wave.open("narration_eq.wav", "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16) / 32768.0
    # barely-there small room: short, dry and close (big tails made it sound 'botty')
    irL = reverb_ir(44100, length=0.45, predelay=0.008, seed=3)
    irR = reverb_ir(44100, length=0.45, predelay=0.008, seed=4)
    wet = 0.03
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
