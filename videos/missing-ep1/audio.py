#!/usr/bin/env python3
"""Synthesized sound design for MISSING - Part 1 -> audio.wav (44.1 kHz stereo).

All times below are GLOBAL video seconds (see TIMELINE in render.py).
"""
import math
import wave

import numpy as np

SR = 44100
DUR = 118.0
N = int(SR * DUR)
rng = np.random.default_rng(5)
t_all = np.arange(N) / SR


def band(x, lo, hi):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    m = np.ones_like(f)
    if lo:
        m *= 1 / (1 + (lo / np.maximum(f, 1)) ** 4)
    if hi:
        m *= 1 / (1 + (f / hi) ** 4)
    return np.fft.irfft(X * m, len(x))


def env_curve(points):
    """piecewise-linear gain over the whole track: [(time, gain), ...]"""
    ts, gs = zip(*points)
    return np.interp(t_all, ts, gs)


def add(buf, sig, at, gain=1.0, pan=0.0):
    i = int(at * SR)
    if i >= N:
        return
    sig = sig[: N - i]
    l = math.cos((pan + 1) * math.pi / 4)
    r = math.sin((pan + 1) * math.pi / 4)
    buf[0, i:i + len(sig)] += sig * gain * l * 1.41
    buf[1, i:i + len(sig)] += sig * gain * r * 1.41


def tt(d):
    return np.arange(int(d * SR)) / SR


out = np.zeros((2, N))

# --- rain bed (stereo, decorrelated)
rain_g = env_curve([(0, 0.0), (0.3, 1.0), (73, 1.0), (73.3, 0.6), (93, 0.6), (93.3, 1.0), (103.4, 1.0),
                    (103.42, 0.0), (103.8, 0.0), (105, 0.35), (DUR, 0.35)])
for ch in range(2):
    n = band(rng.standard_normal(N), 500, 7000)
    n /= np.abs(n).max()
    drops = band((rng.random(N) < 0.0009) * rng.standard_normal(N), 1500, 9000)
    drops /= np.abs(drops).max() + 1e-9
    out[ch] += (n * 0.10 + drops * 0.05) * rain_g

# --- low drone (slowly tightens as midnight gets closer)
drone = (np.sin(2 * math.pi * 55 * t_all) + 0.6 * np.sin(2 * math.pi * 55.4 * t_all)
         + 0.4 * np.sin(2 * math.pi * 82.4 * t_all)) * (0.6 + 0.4 * np.sin(2 * math.pi * 0.11 * t_all))
drone_g = env_curve([(0, 0.05), (20.5, 0.05), (21, 0.09), (35.5, 0.09), (36, 0.13), (43, 0.1), (59, 0.12),
                     (60.5, 0.15), (73, 0.16), (90.8, 0.17), (91, 0.21), (103.4, 0.24), (103.42, 0.0),
                     (104.0, 0.0), (104.5, 0.05), (DUR, 0.05)])
out += drone * drone_g * 0.5


# --- thunder
def thunder(d=4.0, crack=1.0):
    x = tt(d)
    rum = band(rng.standard_normal(len(x)), 20, 260) * np.exp(-x * 1.1) * (1 - np.exp(-x * 20))
    rum /= np.abs(rum).max()
    cr = band(rng.standard_normal(len(x)), 300, 6000) * np.exp(-x * 14)
    cr /= np.abs(cr).max()
    return rum * 0.9 + cr * 0.5 * crack


add(out, thunder(), 2.6, 0.8)
add(out, thunder(2.0, 0.2), 13.0, 0.2, -0.4)
add(out, thunder(2.4, 0.7), 35.85, 0.7)       # photo reveal
add(out, thunder(2.6), 63.0, 1.0)             # watcher reveal


# --- light buzz (flicker)
def buzz(d, seed):
    x = tt(d)
    saw = ((x * 120) % 1.0) * 2 - 1
    gate = (np.random.default_rng(seed).random(int(d * 25) + 1) > 0.35).astype(float)
    g = np.repeat(gate, int(SR / 25) + 1)[: len(x)]
    g = np.convolve(g, np.ones(200) / 200, "same")
    return band(saw, 80, 3000) * g


add(out, buzz(0.4, 1), 1.12, 0.12)
add(out, buzz(0.6, 2), 53.95, 0.14, 0.3)     # stranger blackout
add(out, buzz(1.6, 3), 59.0, 0.16, 0.2)      # streetlight dies


# --- footsteps (wet)
def step(heavy=False):
    x = tt(0.16 if heavy else 0.12)
    s = band(rng.standard_normal(len(x)), 120 if heavy else 200, 1500 if heavy else 2500)
    s *= np.exp(-x * (30 if heavy else 45))
    return s / np.abs(s).max()


tcur = 5.0                                    # Eli walking (story 1..15.4)
while tcur < 19.4:
    add(out, step(), tcur, 0.2, (tcur - 12) / 16)
    tcur += 1 / 1.24
for st in (19.95, 20.25, 39.0, 39.25, 63.35, 63.7):
    add(out, step(), st, 0.22, 0.3)
tcur = 93.2                                   # the watcher walks toward him
while tcur < 98.0:
    add(out, step(True), tcur, 0.35, -0.2)
    tcur += 0.62


# --- stings
def boom(d=2.5, f0=55):
    x = tt(d)
    fr = f0 * (1 + 1.5 * np.exp(-x * 8))
    s = np.sin(2 * math.pi * np.cumsum(fr) / SR) * np.exp(-x * 2.2)
    return s


def dissonance(d=3.0, freqs=(740, 784, 1046.5), trem=7):
    x = tt(d)
    s = sum(np.sin(2 * math.pi * f * x + i) for i, f in enumerate(freqs))
    s *= (0.7 + 0.3 * np.sin(2 * math.pi * trem * x)) * np.minimum(1, x * 3) * np.exp(-x * 0.9)
    return s / len(freqs)


def riser(d=1.0):
    x = tt(d)
    n = band(rng.standard_normal(len(x)), 800, 9000)
    n /= np.abs(n).max()
    return n * (x / d) ** 3


add(out, boom(3.0, 45), 0.05, 0.55)                       # hook hit
add(out, boom(2.5, 50), 4.22, 0.6)                        # title stamp
add(out, dissonance(3.0, (523, 554, 830)), 20.6, 0.10)    # "Wait..."
add(out, boom(2.0, 60), 25.0, 0.35)
add(out, dissonance(4.0), 25.0, 0.09)                     # poster insert
add(out, riser(1.2), 34.6, 0.10)
add(out, boom(2.8, 42), 35.85, 0.55)                      # figure in the photo
add(out, dissonance(3.5, (1175, 1245, 1661), 9), 35.9, 0.07)
add(out, riser(0.5)[::-1].copy(), 38.9, 0.14)             # Eli spins around
add(out, riser(0.9), 53.1, 0.12)
add(out, boom(2.5, 40), 54.45, 0.6)                       # stranger vanishes
add(out, dissonance(3.5, (330, 349, 494)), 54.5, 0.10)
add(out, dissonance(4.0, (1318, 1396, 1975), 11), 68.5, 0.06)  # smile
add(out, boom(2.5, 44), 90.85, 0.55)                      # "It was my voice."
add(out, dissonance(4.0, (311, 330, 466)), 90.9, 0.09)
add(out, boom(3.0, 38), 103.4, 0.75)                      # hard cut


# --- phone: ringtone + vibration while the poster's number calls
def ring_burst(d=1.6):
    x = tt(d)
    tone = np.where((x * 8).astype(int) % 2 == 0, np.sin(2 * math.pi * 880 * x), np.sin(2 * math.pi * 1175 * x))
    return tone * np.minimum(1, (d - x) * 20) * np.minimum(1, x * 50) * 0.5


def vibrate(d=0.7):
    x = tt(d)
    s = np.sign(np.sin(2 * math.pi * 170 * x)) * (np.sin(2 * math.pi * 6 * x) > -0.2)
    return band(s, 100, 1200) * 0.6


rt = 73.4
while rt < 78.8:
    add(out, ring_burst(), rt, 0.10)
    add(out, vibrate(0.9), rt, 0.18)
    rt += 2.4
add(out, vibrate(0.4), 79.1, 0.15)      # missed call
add(out, vibrate(0.4), 80.5, 0.15)      # voicemail
add(out, band(rng.standard_normal(int(0.25 * SR)), 300, 3000) * 0.05, 83.15, 1.0)   # line click


# --- heartbeat
def thump():
    x = tt(0.25)
    return np.sin(2 * math.pi * 52 * x) * np.exp(-x * 22) + 0.4 * np.sin(2 * math.pi * 90 * x) * np.exp(-x * 40)


tb = 93.5
while tb < 103.3:
    k = (tb - 93.5) / 9.8
    bpm = 75 + 70 * k
    add(out, thump(), tb, 0.55 + 0.25 * k)
    add(out, thump(), tb + 0.16, 0.4 + 0.2 * k)
    tb += 60 / bpm

# --- choice screen: whoosh + soft pulses + pad
add(out, riser(0.6)[::-1].copy(), 103.6, 0.15)
x = tt(DUR - 103.8)
pad = (np.sin(2 * math.pi * 110 * x) + np.sin(2 * math.pi * 164.8 * x) * 0.6 + np.sin(2 * math.pi * 130.8 * x) * 0.5)
pad *= np.minimum(1, x / 1.5) * np.minimum(1, (len(x) / SR - x) / 1.0)
add(out, pad, 103.8, 0.05)
pt = 104.1
while pt < DUR - 1.0:
    add(out, thump() * 0.6, pt, 0.35)
    pt += 1 / 1.2

# --- master
out = np.tanh(out * 1.3)
out /= np.abs(out).max() / 0.89

# --- narrator: duck the sound bed under the voice, then mix the voice on top
import os
if os.path.exists("narration.wav"):
    with wave.open("narration.wav", "rb") as w:
        assert w.getframerate() == SR and w.getnchannels() == 2
        v = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2).T / 32768.0
    vv = np.zeros((2, N))
    vv[:, : min(N, v.shape[1])] = v[:, :N]
    env = np.convolve(np.abs(vv[0]), np.ones(4410) / 4410, "same")
    env = np.convolve((env > 0.01).astype(float), np.ones(8820) / 8820, "same")
    out = out * (1 - 0.55 * env) * 0.55 + vv * 1.5
    out = np.tanh(out * 1.2) / np.tanh(1.2)
    out /= np.abs(out).max() / 0.95
fade = np.minimum(1, (DUR - t_all) / 0.8)
out *= fade
pcm = (out.T * 32767).astype(np.int16)
with wave.open("audio.wav", "wb") as w:
    w.setnchannels(2)
    w.setsampwidth(2)
    w.setframerate(SR)
    w.writeframes(pcm.tobytes())
print("wrote audio.wav", DUR, "s")
