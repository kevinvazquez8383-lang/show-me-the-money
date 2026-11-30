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

NARR = dict(voice="am_onyx", speed=0.85)
STRANGER = dict(voice="am_michael", speed=0.95)

# id, spoken text, caption text (None = no caption), start (GLOBAL s), voice cfg, caption opts
LINES = [
    ("whatif", "What if...", None, 0.15, NARR, {}),
    ("hook", "you found your own face... on a missing poster?",
     "...you found *your own face* on a missing poster?", 0.95, dict(NARR, speed=0.9), dict(y=1530, size=62)),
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


def main():
    k = Kokoro(os.path.join(KDIR, "model.onnx"), os.path.join(KDIR, "voices.npz"))
    track = np.zeros(int(DUR * SR), dtype=np.float32)
    meta = []
    prev_end = 0.0
    for lid, spoken, cap, start, cfg, opts in LINES:
        a, sr = k.create(spoken, voice=cfg["voice"], speed=cfg["speed"], lang="en-us")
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
        meta.append(dict(id=lid, text=cap, start=start, dur=round(dur, 3), voice=cfg["voice"], **opts))
        print(f"{lid:10s} {start:6.2f} -> {start + dur:6.2f}  ({dur:.2f}s)")
    track /= max(1e-6, np.abs(track).max()) / 0.9
    pcm = (track * 32767).astype(np.int16)
    with wave.open("narration_dry.wav", "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    # dark & calm FX: ~1.3 semitone pitch drop (tempo preserved), low warmth, gentle
    # compression, subtle short room reverb.
    fx = ("asetrate=24000*0.93,aresample=44100,atempo=1.0753,"
          "equalizer=f=140:t=q:w=1.0:g=3,equalizer=f=3500:t=q:w=1.5:g=-2,highpass=f=60,"
          "acompressor=threshold=-20dB:ratio=3:attack=10:release=200,"
          "aecho=0.85:0.6:45|95|160:0.22|0.14|0.08,"
          "pan=stereo|c0=c0|c1=c0,apad=whole_dur=77")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", "narration_dry.wav", "-af", fx,
                    "-ar", "44100", "-t", str(DUR), "narration.wav"], check=True)
    with open("narration.json", "w") as f:
        json.dump(meta, f, indent=1)
    print("wrote narration.wav, narration.json")


if __name__ == "__main__":
    main()
