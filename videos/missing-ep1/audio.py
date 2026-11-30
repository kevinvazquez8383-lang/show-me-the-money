#!/usr/bin/env python3
"""Synthesized sound design for MISSING - Part 1 -> audio.wav (44.1 kHz stereo).

Times below are GLOBAL video seconds. Story events (render.py "T") happen at global = T + 1.
"""
import math
import wave

import numpy as np

SR = 44100
DUR = 77.0
N = int(SR * DUR)
rng = np.random.default_rng(5)
t_all = np.arange(N) / SR


def G(story_t):
    return story_t + 1.0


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
rain_g = env_curve([(0, 0.0), (0.3, 1.0), (G(55), 1.0), (G(55.2), 0.6), (G(64.2), 0.6),
                    (G(64.22), 0.0), (G(64.6), 0.0), (G(65.8), 0.35), (DUR, 0.35)])
for ch in range(2):
    n = band(rng.standard_normal(N), 500, 7000)
    n /= np.abs(n).max()
    drops = band((rng.random(N) < 0.0009) * rng.standard_normal(N), 1500, 9000)
    drops /= np.abs(drops).max() + 1e-9
    out[ch] += (n * 0.10 + drops * 0.05) * rain_g

# --- low drone
drone = (np.sin(2 * math.pi * 55 * t_all) + 0.6 * np.sin(2 * math.pi * 55.4 * t_all)
         + 0.4 * np.sin(2 * math.pi * 82.4 * t_all)) * (0.6 + 0.4 * np.sin(2 * math.pi * 0.11 * t_all))
drone_g = env_curve([(0, 0.05), (G(16.5), 0.05), (G(17), 0.09), (G(41), 0.09), (G(42.5), 0.15),
                     (G(55), 0.16), (G(64.2), 0.2), (G(64.22), 0.0), (G(64.8), 0.0), (G(65.3), 0.05), (DUR, 0.05)])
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
add(out, thunder(2.0, 0.2), G(9.0), 0.2, -0.4)
add(out, thunder(2.6), G(45.0), 1.0)


# --- light buzz (flicker)
def buzz(d, seed):
    x = tt(d)
    saw = ((x * 120) % 1.0) * 2 - 1
    gate = (np.random.default_rng(seed).random(int(d * 25) + 1) > 0.35).astype(float)
    g = np.repeat(gate, int(SR / 25) + 1)[: len(x)]
    g = np.convolve(g, np.ones(200) / 200, "same")
    return band(saw, 80, 3000) * g


add(out, buzz(0.4, 1), 1.12, 0.12)
add(out, buzz(0.6, 2), G(35.95), 0.14, 0.3)
add(out, buzz(1.6, 3), G(41.0), 0.16, 0.2)


# --- footsteps (wet)
def step():
    x = tt(0.12)
    s = band(rng.standard_normal(len(x)), 200, 2500) * np.exp(-x * 45)
    return s / np.abs(s).max()


ph_rate = 0.62 * 2  # steps per second
tcur = 4.0
while tcur < 15.4:
    add(out, step(), G(tcur), 0.22, (tcur - 10) / 12)
    tcur += 1 / ph_rate
for st in (15.95, 16.25):
    add(out, step(), G(st), 0.2, 0.3)
for st in (45.35, 45.7):
    add(out, step(), G(st), 0.25, 0.3)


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


add(out, boom(3.0, 45), 0.05, 0.55)                    # hook hit
add(out, boom(2.5, 50), 4.22, 0.6)                     # title stamp
add(out, dissonance(3.0, (523, 554, 830)), G(16.6), 0.10)   # "Wait..."
add(out, boom(2.0, 60), G(21.0), 0.35)
add(out, dissonance(4.0), G(21.0), 0.09)               # poster insert
add(out, riser(0.9), G(35.1), 0.12)
add(out, boom(2.5, 40), G(36.45), 0.6)                 # stranger vanishes
add(out, dissonance(3.5, (330, 349, 494)), G(36.5), 0.10)
add(out, dissonance(4.0, (1318, 1396, 1975), 11), G(50.5), 0.06)  # smile
add(out, boom(3.0, 38), G(64.2), 0.75)                 # hard cut


# --- phone vibration
def vibrate(d=0.7):
    x = tt(d)
    s = np.sign(np.sin(2 * math.pi * 170 * x)) * (np.sin(2 * math.pi * 6 * x) > -0.2)
    return band(s, 100, 1200) * 0.6


add(out, vibrate(), G(57.0), 0.25)


# --- heartbeat
def thump():
    x = tt(0.25)
    return np.sin(2 * math.pi * 52 * x) * np.exp(-x * 22) + 0.4 * np.sin(2 * math.pi * 90 * x) * np.exp(-x * 40)


tb = 55.0
while tb < 64.1:
    k = (tb - 55) / 9.1
    bpm = 75 + 70 * k
    add(out, thump(), G(tb), 0.55 + 0.25 * k)
    add(out, thump(), G(tb + 0.16), 0.4 + 0.2 * k)
    tb += 60 / bpm

# --- choice screen: whoosh + soft pulses + pad
add(out, riser(0.6)[::-1].copy(), G(64.4), 0.15)
x = tt(DUR - G(64.6))
pad = (np.sin(2 * math.pi * 110 * x) + np.sin(2 * math.pi * 164.8 * x) * 0.6 + np.sin(2 * math.pi * 130.8 * x) * 0.5)
pad *= np.minimum(1, x / 1.5) * np.minimum(1, (len(x) / SR - x) / 1.0)
add(out, pad, G(64.6), 0.05)
pt = G(64.9)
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
