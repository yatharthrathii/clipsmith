"""Procedural SFX + ambient bed (numpy -> WAV). Koi stock/library file nahi, isliye license ka jhanjhat nahi.

    python -m studio.sfxgen <story-slug>      -> stories/<slug>/06-sfx-music/*.wav + licenses.json

Naam script me [SFX naam at v=vol] se use hote hain. Sab 22050 Hz mono 16-bit, peak ~ -3 dB.
"""
from __future__ import annotations

import json
import math
import struct
import sys
import wave
from pathlib import Path

import numpy as np

SR = 22050
R = np.random.default_rng(11)


def _t(sec: float) -> np.ndarray:
    return np.arange(int(SR * sec)) / SR


def _env(n: int, a: float = 0.005, r: float = 0.1, hold: float = 1.0) -> np.ndarray:
    """Attack/release envelope (seconds) over n samples."""
    e = np.ones(n)
    na, nr = int(a * SR), int(r * SR)
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e * hold


def _bandpass(x: np.ndarray, lo: float, hi: float) -> np.ndarray:
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    mask = ((f >= lo) & (f <= hi)).astype(float)
    # soft edges
    k = max(1, int(len(f) * 0.01))
    mask = np.convolve(mask, np.ones(k) / k, mode="same")
    return np.fft.irfft(X * mask, n=len(x))


def _noise(sec: float) -> np.ndarray:
    return R.standard_normal(int(SR * sec))


def _norm(x: np.ndarray, peak: float = 0.7) -> np.ndarray:
    m = np.max(np.abs(x)) or 1.0
    return x / m * peak


def _saw(freq: np.ndarray | float, t: np.ndarray, harmonics: int = 12) -> np.ndarray:
    if np.isscalar(freq):
        ph = 2 * np.pi * freq * t
    else:
        ph = 2 * np.pi * np.cumsum(freq) / SR
    out = np.zeros_like(t)
    for k in range(1, harmonics + 1):
        out += np.sin(k * ph) / k
    return out


# ---------------------------------------------------------------- sounds
def power_click() -> np.ndarray:
    t = _t(0.45)
    click = _bandpass(_noise(0.45), 1500, 7000) * np.exp(-t * 90)
    thump = np.sin(2 * np.pi * 110 * t * np.exp(-t * 3)) * np.exp(-t * 14)
    return _norm(click * 0.8 + thump * 1.0)


def relay_trip() -> np.ndarray:
    t = _t(0.3)
    a = _bandpass(_noise(0.3), 900, 6000) * np.exp(-t * 70)
    b = np.roll(_bandpass(_noise(0.3), 600, 4000) * np.exp(-t * 60), int(0.05 * SR)) * 0.7
    return _norm(a + b)


def power_down() -> np.ndarray:
    t = _t(1.6)
    f = 100 * np.exp(-t * 1.6)                      # hum pitch girta hai
    hum = _saw(f, t, 8) * np.exp(-t * 1.8)
    hiss = _bandpass(_noise(1.6), 2000, 8000) * np.exp(-t * 4) * 0.25
    click = _bandpass(_noise(1.6), 1500, 6000) * np.exp(-t * 80) * 0.8
    return _norm(hum + hiss + click)


def power_up() -> np.ndarray:
    t = _t(2.2)
    f = 35 + 65 * (1 - np.exp(-t * 2.2))            # hum chadhta hai 35 -> 100 Hz
    hum = _saw(f, t, 10) * np.minimum(1, t * 2.5)
    surge = _bandpass(_noise(2.2), 800, 6000) * np.exp(-((t - 0.55) ** 2) / 0.02) * 0.9
    click = np.roll(_bandpass(_noise(2.2), 1500, 7000) * np.exp(-t * 80), int(0.5 * SR)) * 0.7
    return _norm((hum * 0.6 + surge + click) * _env(len(t), 0.01, 0.4))


def cine_rise() -> np.ndarray:
    t = _t(3.2)
    sweep = _noise(3.2)
    X = np.fft.rfft(sweep)
    f = np.fft.rfftfreq(len(sweep), 1 / SR)
    X *= (f < 3000)
    sweep = np.fft.irfft(X, n=len(sweep)) * (t / 3.2) ** 2.2
    low = np.sin(2 * np.pi * 48 * t) * (t / 3.2) ** 2
    out = sweep * 0.7 + low * 0.5
    out[-int(0.05 * SR):] *= np.linspace(1, 0, int(0.05 * SR))   # cut
    return _norm(out)


def city_amb() -> np.ndarray:
    sec = 9.0
    n = int(SR * sec)
    rumble = _bandpass(np.cumsum(_noise(sec)), 30, 400)
    air = _bandpass(_noise(sec), 400, 2500) * 0.12
    out = _norm(rumble) * 0.8 + _norm(air) * 0.3
    for _ in range(4):                               # door ke horn
        st = int(R.uniform(0.5, sec - 1.0) * SR)
        d = int(R.uniform(0.25, 0.5) * SR)
        tt = np.arange(d) / SR
        tone = (np.sin(2 * np.pi * R.choice([380, 440, 520]) * tt) + 0.6 * np.sin(2 * np.pi * R.choice([600, 660]) * tt))
        out[st:st + d] += tone * _env(d, 0.02, 0.08) * 0.08
    return _norm(out * _env(n, 0.4, 0.8))


def horn() -> np.ndarray:
    t = _t(0.55)
    tone = _saw(415, t, 6) + 0.7 * _saw(520, t, 6)
    return _norm(tone * _env(len(t), 0.02, 0.12))


def monitor_beep() -> np.ndarray:
    sec = 4.0
    out = np.zeros(int(SR * sec))
    d = int(0.07 * SR)
    tt = np.arange(d) / SR
    beep = np.sin(2 * np.pi * 1000 * tt) * _env(d, 0.004, 0.03)
    for k in range(5):
        st = int(k * 0.85 * SR)
        out[st:st + d] += beep
    return _norm(out)


def generator() -> np.ndarray:
    sec = 6.5
    t = _t(sec)
    chug = 0.65 + 0.35 * np.sin(2 * np.pi * 13 * t)
    eng = _saw(52, t, 14) * chug
    noise = _bandpass(_noise(sec), 300, 2200) * 0.15 * chug
    return _norm((eng + noise) * _env(len(t), 0.6, 0.8))


def train_amb() -> np.ndarray:
    sec = 5.5
    t = _t(sec)
    rumble = _norm(_bandpass(np.cumsum(_noise(sec)), 25, 300))
    out = rumble * 0.6
    d = int(0.05 * SR)
    for k in range(7):
        for off in (0.0, 0.14):
            st = int((0.3 + k * 0.72 + off) * SR)
            if st + d < len(out):
                out[st:st + d] += _bandpass(_noise(0.05), 800, 5000) * _env(d, 0.002, 0.03) * 0.5
    return _norm(out * _env(len(t), 0.3, 0.6))


def train_brake() -> np.ndarray:
    t = _t(1.7)
    f = 2600 * np.exp(-t * 0.25)
    squeal = np.sin(2 * np.pi * np.cumsum(f) / SR) * (0.6 + 0.4 * np.sin(2 * np.pi * 9 * t))
    metal = _bandpass(_noise(1.7), 1500, 6000) * 0.3
    return _norm((squeal + metal) * _env(len(t), 0.1, 0.5) * np.exp(-t * 0.9))


def bg_drone() -> np.ndarray:
    sec = 90.0
    t = _t(sec)
    pad = np.zeros_like(t)
    for f, a in ((55.0, 1.0), (55.3, 0.5), (82.4, 0.6), (110.0, 0.35), (164.8, 0.2)):
        pad += a * np.sin(2 * np.pi * f * t + R.uniform(0, 6))
    lfo = 0.75 + 0.25 * np.sin(2 * np.pi * 0.06 * t)
    air = _bandpass(_noise(sec), 500, 3000) * 0.05 * (0.6 + 0.4 * np.sin(2 * np.pi * 0.035 * t + 1))
    out = pad * lfo * 0.5 + air
    return _norm(out * _env(len(t), 1.5, 2.5), peak=0.5)


def _clank(t: np.ndarray, f0: float, decay: float, amp: float = 1.0) -> np.ndarray:
    """Ek metallic hit: inharmonic partials (steel) + chhota noise burst."""
    out = np.zeros_like(t)
    for k, (ratio, w) in enumerate(((1.0, 1.0), (1.47, 0.6), (2.09, 0.45), (2.56, 0.3), (3.31, 0.2))):
        out += w * np.sin(2 * np.pi * f0 * ratio * t) * np.exp(-t * decay * (1 + 0.35 * k))
    nz = _bandpass(_noise((len(t) + 2) / SR), 2500, 9000)[: len(t)]
    out += nz * np.exp(-t * 120) * 0.9
    return out * amp


def rivet_hammer() -> np.ndarray:
    """Riveting gun: 4 tez metallic hits (~0.22 s gap) + halka ring."""
    sec = 1.6
    t = _t(sec)
    out = np.zeros_like(t)
    for i in range(4):
        st = int((0.05 + i * 0.22) * SR)
        seg = _t(sec - (0.05 + i * 0.22))
        hit = _clank(seg, 1850 - i * 60, 26, 1.0 - i * 0.08)
        out[st:st + len(hit)] += hit[: len(out) - st]
    return _norm(out)


def metal_slide() -> np.ndarray:
    """Garam rivet hole me: chhoti hiss + ek dull clink."""
    t = _t(0.9)
    hiss = _bandpass(_noise(0.9), 3000, 9000) * np.exp(-t * 6) * 0.5
    clink = np.roll(_clank(t, 1200, 30, 0.7), int(0.35 * SR))
    return _norm(hiss + clink)


def steel_ring() -> np.ndarray:
    """Bada steel member: lambi resonant ring (truss reveal)."""
    t = _t(2.4)
    out = np.zeros_like(t)
    for ratio, w in ((1.0, 1.0), (1.59, 0.5), (2.14, 0.35), (2.98, 0.2)):
        out += w * np.sin(2 * np.pi * 220 * ratio * t) * np.exp(-t * (1.6 + ratio))
    out += _bandpass(_noise(2.4), 1500, 6000) * np.exp(-t * 40) * 0.4
    return _norm(out)


def river_amb() -> np.ndarray:
    """Nadi + hawa: low rumble + halki lehrein (loop ~8 s)."""
    sec = 8.0
    t = _t(sec)
    wind = _bandpass(_noise(sec), 120, 900) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.13 * t))
    lap = _bandpass(_noise(sec), 900, 3500) * (0.3 + 0.7 * np.clip(np.sin(2 * np.pi * 0.45 * t), 0, 1) ** 3) * 0.5
    return _norm((wind + lap) * _env(len(t), 0.4, 0.6), 0.5)


def whoosh() -> np.ndarray:
    """Camera move / reveal: short filtered sweep."""
    t = _t(0.8)
    x = _noise(0.8)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= np.exp(-((f - 1200) ** 2) / (2 * 700 ** 2))
    x = np.fft.irfft(X, n=len(x)) * np.exp(-((t - 0.3) ** 2) / 0.03)
    return _norm(x)


# ---------------------------------------------------------------- data centre
def server_amb() -> np.ndarray:
    """Server hall: broadband fan noise + halki blade whine (loop ~8 s)."""
    sec = 8.0
    t = _t(sec)
    fans = _bandpass(_noise(sec), 180, 3200) * (0.9 + 0.1 * np.sin(2 * np.pi * 0.21 * t))
    whine = 0.08 * np.sin(2 * np.pi * 2350 * t) + 0.05 * np.sin(2 * np.pi * 1180 * t + 1.0)
    whine *= 0.7 + 0.3 * np.sin(2 * np.pi * 0.33 * t)
    return _norm((_norm(fans) * 0.8 + whine) * _env(len(t), 0.5, 0.7), 0.5)


def key_taps() -> np.ndarray:
    """Phone screen pe typing: 7 halke taps, thoda alag gap."""
    sec = 1.4
    out = np.zeros(int(SR * sec))
    d = int(0.05 * SR)
    for k in range(7):
        st = int((0.05 + k * 0.17 + R.uniform(-0.02, 0.02)) * SR)
        tap = _bandpass(_noise(0.05), 1800, 6500) * _env(d, 0.001, 0.03) * R.uniform(0.6, 1.0)
        out[st:st + d] += tap[: len(out) - st]
    return _norm(out, 0.55)


def ui_blip() -> np.ndarray:
    """Label aane ka chhota soft blip (do tones)."""
    t = _t(0.22)
    a = np.sin(2 * np.pi * 880 * t) * np.exp(-t * 28)
    b = np.roll(np.sin(2 * np.pi * 1320 * t) * np.exp(-t * 30), int(0.07 * SR)) * 0.7
    return _norm((a + b) * _env(len(t), 0.002, 0.05), 0.5)


def connector_click() -> np.ndarray:
    """Fibre connector port me: plastic latch, do stage ka click."""
    t = _t(0.35)
    a = _bandpass(_noise(0.35), 2500, 9000) * np.exp(-t * 110)
    b = np.roll(_bandpass(_noise(0.35), 1200, 5000) * np.exp(-t * 80), int(0.06 * SR)) * 0.9
    body = np.sin(2 * np.pi * 420 * t) * np.exp(-t * 45) * 0.3
    return _norm(a + b + body)


def transformer_hum() -> np.ndarray:
    """Substation: 100 Hz hum (50 Hz mains ka double) + harmonics + halki corona hiss (loop ~6 s)."""
    sec = 6.0
    t = _t(sec)
    hum = np.zeros_like(t)
    for f, a in ((100.0, 1.0), (200.0, 0.45), (300.0, 0.25), (400.0, 0.12)):
        hum += a * np.sin(2 * np.pi * f * t + R.uniform(0, 6))
    hum *= 0.85 + 0.15 * np.sin(2 * np.pi * 0.4 * t)
    hiss = _bandpass(_noise(sec), 3000, 9000) * 0.06
    return _norm((hum * 0.6 + hiss) * _env(len(t), 0.4, 0.7), 0.5)


def coolant_flow() -> np.ndarray:
    """Paani / coolant pipe me: filtered noise + halka gurgle (loop ~6 s)."""
    sec = 6.0
    t = _t(sec)
    flow = _bandpass(_noise(sec), 250, 1600) * (0.8 + 0.2 * np.sin(2 * np.pi * 0.9 * t))
    gurgle = _bandpass(_noise(sec), 500, 900) * (np.clip(np.sin(2 * np.pi * 1.7 * t + 0.5), 0, 1) ** 4) * 0.6
    return _norm((flow + gurgle) * _env(len(t), 0.4, 0.6), 0.5)


def air_rush() -> np.ndarray:
    """Rack exhaust ki hawa: sweep upar (airflow reveal)."""
    sec = 3.0
    t = _t(sec)
    x = _noise(sec)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= np.exp(-((f - 700) ** 2) / (2 * 500 ** 2))
    x = np.fft.irfft(X, n=len(x)) * (0.3 + 0.7 * np.sin(np.pi * t / sec) ** 1.5)
    return _norm(x * _env(len(t), 0.3, 0.6), 0.55)


def cine_impact() -> np.ndarray:
    """Bada reveal: controlled low thump + sub + chhoti tail (koi explosion nahi)."""
    t = _t(2.4)
    f = 70 * np.exp(-t * 2.5) + 38
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2)
    thud = _bandpass(_noise(2.4), 60, 400) * np.exp(-t * 18) * 0.8
    tail = _bandpass(_noise(2.4), 300, 1500) * np.exp(-t * 4) * 0.12
    return _norm((sub + thud + tail) * _env(len(t), 0.003, 0.5))


# ---------------------------------------------------------------- Gaganyaan (space / re-entry / parachutes / sea)
def space_amb() -> np.ndarray:
    """Subjective space ambience: bahut halka low drone + airy shimmer (loop ~10 s)."""
    sec = 10.0
    t = _t(sec)
    low = 0.5 * np.sin(2 * np.pi * 42 * t) + 0.3 * np.sin(2 * np.pi * 63 * t + 0.7)
    low *= 0.8 + 0.2 * np.sin(2 * np.pi * 0.07 * t)
    air = _bandpass(_noise(sec), 1800, 5200) * (0.08 + 0.05 * np.sin(2 * np.pi * 0.11 * t))
    return _norm((_norm(low) * 0.7 + _norm(air) * 0.25) * _env(len(t), 0.8, 1.0), 0.45)


def space_bed() -> np.ndarray:
    """BG pad 90 s: do soft chords (A min -> F maj), bahut dheere swell; narration ke neeche."""
    sec = 90.0
    t = _t(sec)
    out = np.zeros_like(t)
    chords = [(110.0, 130.81, 164.81, 220.0), (87.31, 110.0, 130.81, 174.61)]
    for i, ch in enumerate(chords):
        g = 0.5 + 0.5 * np.sin(2 * np.pi * t / 24.0 + (0 if i == 0 else np.pi))
        g = g ** 2
        for f0 in ch:
            tone = np.sin(2 * np.pi * f0 * t) + 0.35 * np.sin(2 * np.pi * f0 * 2.0 * t + 0.3) + 0.12 * np.sin(2 * np.pi * f0 * 3.0 * t)
            tone *= 1.0 + 0.04 * np.sin(2 * np.pi * 0.21 * t + f0)
            out += tone * g
    air = _bandpass(_noise(sec), 300, 1400) * 0.05
    return _norm((_norm(out) + air) * _env(len(t), 3.0, 4.0), 0.5)


def mech_release() -> np.ndarray:
    """Separation: precise latch release (double metallic click) + chhota spring ping."""
    t = _t(0.7)
    c1 = _bandpass(_noise(0.7), 1200, 6000) * np.exp(-t * 120)
    c2 = _bandpass(_noise(0.7), 900, 5000) * np.exp(-np.clip(t - 0.09, 0, None) * 110) * (t > 0.09)
    ping = np.sin(2 * np.pi * 2900 * t) * np.exp(-t * 28) * 0.25 * (t > 0.09)
    return _norm((c1 + c2 * 0.8 + ping) * _env(len(t), 0.001, 0.2))


def sep_thump() -> np.ndarray:
    """Modules alag: subtle low-frequency transition, koi dhamaka nahi."""
    t = _t(2.0)
    f = 60 * np.exp(-t * 2.0) + 34
    sub = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 1.6)
    body = _bandpass(_noise(2.0), 80, 500) * np.exp(-t * 9) * 0.5
    return _norm((sub + body) * _env(len(t), 0.004, 0.6), 0.6)


def reentry_rumble() -> np.ndarray:
    """Re-entry: 9 s building low rumble + hiss (plasma), peak ~70%, phir thoda settle."""
    sec = 9.0
    t = _t(sec)
    curve = np.clip(t / 5.5, 0, 1) ** 1.6
    curve = np.where(t > 7.0, 1.0 - (t - 7.0) / 2.0 * 0.35, curve)
    rumble = _bandpass(np.cumsum(_noise(sec)), 25, 220)
    rumble = _norm(rumble) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.9 * t) ** 2)
    hiss = _bandpass(_noise(sec), 900, 4200) * 0.25 * (0.7 + 0.3 * np.sin(2 * np.pi * 1.7 * t))
    return _norm((rumble + hiss) * curve * _env(len(t), 0.5, 1.2), 0.6)


def mortar_pop() -> np.ndarray:
    """Parachute mortar: short compressed thump + crack (chhota, gun jaisa nahi)."""
    t = _t(0.5)
    crack = _bandpass(_noise(0.5), 600, 3500) * np.exp(-t * 70)
    thump = _bandpass(_noise(0.5), 70, 350) * np.exp(-t * 22) * 1.2
    sub = np.sin(2 * np.pi * 90 * t) * np.exp(-t * 18) * 0.5
    return _norm((crack + thump + sub) * _env(len(t), 0.001, 0.15))


def chute_deploy() -> np.ndarray:
    """Lines nikalna + fabric flutter: zipper-like hiss + flaps (1.6 s)."""
    sec = 1.6
    t = _t(sec)
    hiss = _bandpass(_noise(sec), 1500, 6000) * np.exp(-t * 2.2) * 0.5
    flaps = np.zeros_like(t)
    for k in range(9):
        st = int((0.15 + k * 0.13 + R.uniform(-0.03, 0.03)) * SR)
        d = int(0.06 * SR)
        if st + d < len(t):
            flaps[st:st + d] += _bandpass(_noise(0.06), 200, 1800) * _env(d, 0.004, 0.03) * (0.9 - k * 0.07)
    return _norm((hiss + flaps) * _env(len(t), 0.01, 0.3), 0.6)


def canopy_fill() -> np.ndarray:
    """Bada canopy bharna: ek whump (low) + fabric snap + hawa ka tail (2.2 s)."""
    sec = 2.2
    t = _t(sec)
    whump = _bandpass(_noise(sec), 50, 300) * np.exp(-np.clip(t - 0.25, 0, None) * 7) * (t > 0.25) * 1.3
    rise = _bandpass(_noise(sec), 400, 2500) * np.clip(t / 0.3, 0, 1) * np.exp(-t * 3.5) * 0.5
    snap = _bandpass(_noise(sec), 700, 3000) * np.exp(-np.clip(t - 0.3, 0, None) * 60) * (t > 0.3) * 0.5
    tail = _bandpass(_noise(sec), 250, 1200) * np.exp(-np.clip(t - 0.4, 0, None) * 1.8) * (t > 0.4) * 0.2
    return _norm((whump + rise + snap + tail) * _env(len(t), 0.01, 0.5), 0.65)


def descent_wind() -> np.ndarray:
    """Parachute ke neeche hawa: soft broadband wind (loop ~8 s)."""
    sec = 8.0
    t = _t(sec)
    w = _bandpass(_noise(sec), 150, 1100) * (0.65 + 0.35 * np.sin(2 * np.pi * 0.17 * t) * np.sin(2 * np.pi * 0.29 * t + 1))
    return _norm(w * _env(len(t), 0.6, 0.8), 0.45)


def splash() -> np.ndarray:
    """Splashdown: thump (paani) + spray hiss + chhote drops; 2.4 s, bomb jaisa nahi."""
    sec = 2.4
    t = _t(sec)
    thump = _bandpass(_noise(sec), 60, 420) * np.exp(-t * 10) * 1.1
    spray = _bandpass(_noise(sec), 1200, 7000) * np.clip(t / 0.08, 0, 1) * np.exp(-t * 2.6) * 0.6
    body = _bandpass(_noise(sec), 300, 1500) * np.exp(-t * 4) * 0.4
    drops = np.zeros_like(t)
    for _ in range(14):
        st = int(R.uniform(0.35, 1.6) * SR)
        d = int(R.uniform(0.02, 0.05) * SR)
        if st + d < len(t):
            drops[st:st + d] += _bandpass(R.standard_normal(d), 900, 4000) * _env(d, 0.002, 0.02) * R.uniform(0.15, 0.35)
    return _norm((thump + spray + body + drops) * _env(len(t), 0.002, 0.5), 0.7)


def ocean_amb() -> np.ndarray:
    """Khula samundar: lehrein (slow swells) + halki hawa (loop ~10 s)."""
    sec = 10.0
    t = _t(sec)
    swell = _bandpass(_noise(sec), 120, 900) * (0.35 + 0.65 * np.clip(np.sin(2 * np.pi * 0.16 * t), 0, 1) ** 2)
    swell2 = _bandpass(_noise(sec), 300, 2200) * (0.2 + 0.8 * np.clip(np.sin(2 * np.pi * 0.11 * t + 2.0), 0, 1) ** 3) * 0.6
    wind = _bandpass(_noise(sec), 200, 700) * 0.25
    return _norm((swell + swell2 + wind) * _env(len(t), 0.6, 0.9), 0.5)

# ---------------------------------------------------------------- petrol nozzle
def forecourt_amb() -> np.ndarray:
    """Petrol pump forecourt: bahut halki outdoor hawa + dispenser ka pump hum (loop ~10 s), koi traffic nahi."""
    sec = 10.0
    t = _t(sec)
    air = _bandpass(_noise(sec), 150, 1400) * (0.5 + 0.3 * np.sin(2 * np.pi * 0.09 * t)) * 0.5
    hum = (np.sin(2 * np.pi * 100 * t) + 0.35 * np.sin(2 * np.pi * 200 * t) + 0.15 * np.sin(2 * np.pi * 300 * t)) * 0.18
    motor = _bandpass(_noise(sec), 400, 1600) * (0.6 + 0.4 * np.sin(2 * np.pi * 24 * t)) * 0.12
    return _norm((air + hum + motor) * _env(len(t), 0.5, 0.8), 0.4)


def fuel_flow() -> np.ndarray:
    """Spout se petrol: pipe ke andar liquid ka restrained flow (loop ~6 s), waterfall nahi."""
    sec = 6.0
    t = _t(sec)
    body = _bandpass(_noise(sec), 250, 1800) * (0.7 + 0.3 * np.sin(2 * np.pi * 1.3 * t) * np.sin(2 * np.pi * 0.7 * t + 1))
    gurgle = _bandpass(_noise(sec), 900, 3200) * (0.3 + 0.7 * np.clip(np.sin(2 * np.pi * 2.1 * t), 0, 1) ** 3) * 0.35
    return _norm((body + gurgle) * _env(len(t), 0.3, 0.5), 0.45)


def nozzle_click() -> np.ndarray:
    """Automatic shutoff ka asli click: ek sharp metallic latch + body ka chhota thud, 0.4 s."""
    t = _t(0.4)
    latch = _bandpass(_noise(0.4), 1800, 7500) * np.exp(-t * 160)
    body = _clank(t, 900, 60, 0.55)
    thud = _bandpass(_noise(0.4), 120, 600) * np.exp(-np.clip(t - 0.012, 0, None) * 55) * (t > 0.012) * 0.8
    return _norm((latch + body + thud) * _env(len(t), 0.0005, 0.12))


def air_hiss() -> np.ndarray:
    """Sensing passage me hawa: bahut halki, narrow hiss jo dheere aati hai (2.2 s)."""
    sec = 2.2
    t = _t(sec)
    h = _bandpass(_noise(sec), 2500, 7000) * np.clip(t / 0.5, 0, 1) * np.exp(-np.clip(t - 1.2, 0, None) * 2.5)
    return _norm(h * _env(len(t), 0.05, 0.5), 0.35)


def liquid_rise() -> np.ndarray:
    """Filler neck me level upar: soft liquid swell + chhota gurgle (2.5 s)."""
    sec = 2.5
    t = _t(sec)
    swell = _bandpass(_noise(sec), 300, 1500) * np.clip(t / 1.2, 0, 1) * 0.6
    g = _bandpass(_noise(sec), 700, 2600) * (0.3 + 0.7 * np.clip(np.sin(2 * np.pi * 3.0 * t), 0, 1) ** 4) * 0.4
    return _norm((swell + g) * _env(len(t), 0.1, 0.7), 0.4)


def diaphragm_move() -> np.ndarray:
    """Rubber diaphragm + spring: soft creak-less movement, halki spring compress (0.7 s)."""
    t = _t(0.7)
    move = _bandpass(_noise(0.7), 200, 900) * np.exp(-t * 7) * 0.7
    spring = np.sin(2 * np.pi * 1400 * t) * np.exp(-t * 20) * 0.12 * (t > 0.15)
    return _norm((move + spring) * _env(len(t), 0.02, 0.25), 0.5)


def latch_release() -> np.ndarray:
    """Chhota latch: balls andar, plunger neeche: do tiny metallic ticks (0.35 s)."""
    t = _t(0.35)
    a = _bandpass(_noise(0.35), 2000, 7000) * np.exp(-t * 180)
    b = _bandpass(_noise(0.35), 1200, 5000) * np.exp(-np.clip(t - 0.07, 0, None) * 120) * (t > 0.07) * 0.8
    return _norm((a + b) * _env(len(t), 0.0005, 0.12), 0.6)


def valve_close() -> np.ndarray:
    """Main valve seat pe: short clean seat thud + metallic tail (0.5 s)."""
    t = _t(0.5)
    seat = _bandpass(_noise(0.5), 150, 700) * np.exp(-t * 45) * 1.2
    tail = _clank(t, 1500, 40, 0.5)
    return _norm((seat + tail) * _env(len(t), 0.0005, 0.15), 0.7)


def splash_small() -> np.ndarray:
    """Filler neck me chhota splash: short liquid slap + 4 drops (0.9 s), bada nahi."""
    sec = 0.9
    t = _t(sec)
    slap = _bandpass(_noise(sec), 400, 2500) * np.exp(-t * 18)
    drops = np.zeros_like(t)
    for _ in range(4):
        st = int(R.uniform(0.15, 0.6) * SR)
        d = int(R.uniform(0.02, 0.04) * SR)
        if st + d < len(t):
            drops[st:st + d] += _bandpass(R.standard_normal(d), 1200, 4500) * _env(d, 0.002, 0.02) * 0.3
    return _norm((slap + drops) * _env(len(t), 0.002, 0.3), 0.5)


def assemble_set() -> np.ndarray:
    """Exploded parts wapas apni jagah: 4 soft metallic settles (1.4 s)."""
    sec = 1.4
    t = _t(sec)
    out = np.zeros_like(t)
    for i, f0 in enumerate((1400, 1100, 1700, 900)):
        st = int((0.05 + i * 0.3) * SR)
        seg = _t(sec - (0.05 + i * 0.3))
        hit = _clank(seg, f0, 45, 0.5)
        out[st:st + len(hit)] += hit[: len(out) - st]
    return _norm(out * _env(len(t), 0.001, 0.3), 0.5)

# ---------------------------------------------------------------- EV overnight
def ev_traffic() -> np.ndarray:
    """EV sheher: tyre/road noise + halki motor whine (inverter ~ 1-3 kHz sweep) + door ka traffic bed (loop ~10 s)."""
    sec = 10.0
    t = _t(sec)
    road = _bandpass(_noise(sec), 120, 1200) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.21 * t)) * 0.55
    bed = _bandpass(_noise(sec), 60, 400) * 0.35
    whine = np.zeros_like(t)
    for k in range(4):
        st, en = 1.0 + k * 2.3, 1.0 + k * 2.3 + 1.6
        seg = (t > st) & (t < en)
        u = np.clip((t - st) / (en - st), 0, 1)
        f = 900 + 1800 * u
        ph = 2 * np.pi * np.cumsum(f) / SR
        whine += np.sin(ph) * seg * np.sin(np.pi * u) * 0.08
    return _norm((road + bed + whine) * _env(len(t), 0.5, 0.8), 0.45)


def connector_latch() -> np.ndarray:
    """CCS/Type-2 connector port me: plastic slide + firm latch click + chhota relay tick (0.9 s)."""
    t = _t(0.9)
    slide = _bandpass(_noise(0.9), 400, 2500) * np.exp(-t * 14) * 0.5
    click = _bandpass(_noise(0.9), 1500, 6000) * np.exp(-np.clip(t - 0.22, 0, None) * 150) * (t > 0.22)
    relay = _bandpass(_noise(0.9), 2000, 5000) * np.exp(-np.clip(t - 0.62, 0, None) * 220) * (t > 0.62) * 0.5
    thud = _bandpass(_noise(0.9), 120, 500) * np.exp(-np.clip(t - 0.22, 0, None) * 50) * (t > 0.22) * 0.6
    return _norm((slide + click + relay + thud) * _env(len(t), 0.002, 0.15), 0.65)


def garage_amb() -> np.ndarray:
    """Basement parking: halka room tone + ventilation fan hum + door ki echo (loop ~8 s)."""
    sec = 8.0
    t = _t(sec)
    fan = (np.sin(2 * np.pi * 48 * t) + 0.4 * np.sin(2 * np.pi * 96 * t)) * 0.12
    tone = _bandpass(_noise(sec), 90, 700) * 0.4
    hiss = _bandpass(_noise(sec), 1500, 4000) * 0.08
    return _norm((fan + tone + hiss) * _env(len(t), 0.5, 0.7), 0.4)


def workshop_amb() -> np.ndarray:
    """Battery workshop: clean room tone + fume hood air + halki fluorescent buzz (loop ~8 s)."""
    sec = 8.0
    t = _t(sec)
    air = _bandpass(_noise(sec), 300, 1800) * 0.4
    buzz = np.sin(2 * np.pi * 100 * t) * 0.05 + np.sin(2 * np.pi * 200 * t) * 0.02
    return _norm((air + buzz) * _env(len(t), 0.5, 0.7), 0.35)


def rooftop_amb() -> np.ndarray:
    """Indian ghar ki chhat, din: halki hawa + door ka mohalla (bahut dheema) + ek-do door ki chidiya (loop ~10 s)."""
    sec = 10.0
    t = _t(sec)
    wind = _bandpass(_noise(sec), 120, 900) * (0.45 + 0.35 * np.sin(2 * np.pi * 0.13 * t) + 0.2 * np.sin(2 * np.pi * 0.31 * t + 1)) * 0.5
    far = _bandpass(_noise(sec), 200, 1500) * 0.12
    out = wind + far
    for st in (2.4, 6.9):
        d = int(0.35 * SR)
        tt = np.arange(d) / SR
        chirp = np.sin(2 * np.pi * (2600 + 900 * np.sin(2 * np.pi * 9 * tt)) * tt) * _env(d, 0.01, 0.1) * 0.03
        s = int(st * SR)
        out[s:s + d] += chirp
    return _norm(out * _env(len(t), 0.5, 0.8), 0.4)


def optic_shift() -> np.ndarray:
    """Restrained optical transition: narm filtered swell + halka glass-like tone (0.9 s), koi whoosh nahi."""
    t = _t(0.9)
    swell = _bandpass(_noise(0.9), 500, 2500) * np.sin(np.pi * np.clip(t / 0.9, 0, 1)) ** 2 * 0.5
    tone = (np.sin(2 * np.pi * 1760 * t) * 0.5 + np.sin(2 * np.pi * 2640 * t) * 0.25) * np.exp(-t * 6) * 0.25
    return _norm((swell + tone) * _env(len(t), 0.05, 0.3), 0.45)


def photon_tick() -> np.ndarray:
    """Photon absorb hone ka chhota sa soft cue: ek narm high ping + halka thump (0.3 s)."""
    t = _t(0.3)
    ping = np.sin(2 * np.pi * 2093 * t) * np.exp(-t * 26) * 0.6
    thump = np.sin(2 * np.pi * 180 * t) * np.exp(-t * 40) * 0.5
    return _norm((ping + thump) * _env(len(t), 0.002, 0.08), 0.45)


def carrier_reveal() -> np.ndarray:
    """Charge carriers alag hone ka cue: do narm tones alag disha me khulte hain (0.8 s)."""
    t = _t(0.8)
    up = np.sin(2 * np.pi * (660 + 440 * t / 0.8) * t) * np.exp(-t * 4) * 0.5
    dn = np.sin(2 * np.pi * (440 - 180 * t / 0.8) * t) * np.exp(-t * 4) * 0.5
    return _norm((up + dn) * _env(len(t), 0.01, 0.25), 0.4)


def inverter_hum() -> np.ndarray:
    """Rooftop inverter: chhota fan + halka 100 Hz hum + switching whine bahut dheemi (loop ~6 s)."""
    sec = 6.0
    t = _t(sec)
    fan = _bandpass(_noise(sec), 300, 2200) * 0.3
    hum = (np.sin(2 * np.pi * 100 * t) + 0.3 * np.sin(2 * np.pi * 200 * t)) * 0.12
    whine = np.sin(2 * np.pi * 4200 * t) * 0.015
    return _norm((fan + hum + whine) * _env(len(t), 0.5, 0.7), 0.35)


def soft_resolve() -> np.ndarray:
    """Ending ka chhota musical resolution: narm major chord pad (3.5 s) jo dheere se khatam ho, koi bass drop nahi."""
    t = _t(3.5)
    out = np.zeros_like(t)
    for f, a in ((196.0, 0.5), (246.9, 0.4), (293.7, 0.4), (392.0, 0.3), (587.3, 0.15)):
        out += a * np.sin(2 * np.pi * f * t + R.uniform(0, 6)) * (1 + 0.05 * np.sin(2 * np.pi * 5.5 * t))
    out *= np.exp(-t * 0.9)
    return _norm(out * _env(len(t), 0.3, 1.2), 0.4)


# ---------------------------------------------------------------- geyser
def bathroom_amb() -> np.ndarray:
    """Band bathroom, subah: halka room tone + exhaust fan hum + 3 paani ki boondein (loop ~10 s)."""
    sec = 10.0
    t = _t(sec)
    room = _bandpass(_noise(sec), 150, 1200) * 0.18
    fan = (np.sin(2 * np.pi * 48 * t) * 0.5 + np.sin(2 * np.pi * 96 * t) * 0.25) * 0.08 * (1 + 0.1 * np.sin(2 * np.pi * 0.7 * t))
    fan_air = _bandpass(_noise(sec), 400, 2600) * 0.12
    out = room + fan + fan_air
    for st in (1.7, 4.9, 8.2):
        d = int(0.18 * SR)
        tt = np.arange(d) / SR
        drip = np.sin(2 * np.pi * (1900 - 900 * tt / 0.18) * tt) * np.exp(-tt * 28) * 0.22
        s = int(st * SR)
        out[s:s + d] += drip
    return _norm(out * _env(len(t), 0.5, 0.8), 0.38)


def relay_click() -> np.ndarray:
    """Thermostat ka chhota, sookha click (0.25 s): ek sharp tick + bahut halka body thud."""
    t = _t(0.25)
    tick = _bandpass(_noise(0.25), 2200, 9000) * np.exp(-t * 120)
    thud = np.sin(2 * np.pi * 240 * t) * np.exp(-t * 60) * 0.35
    return _norm((tick + thud) * _env(len(t), 0.001, 0.08), 0.6)


def element_hum() -> np.ndarray:
    """Heating rod on: 100 Hz hum + paani garam hone ki halki simmer (loop ~6 s), ubaal nahi."""
    sec = 6.0
    t = _t(sec)
    hum = (np.sin(2 * np.pi * 100 * t) + 0.35 * np.sin(2 * np.pi * 200 * t) + 0.1 * np.sin(2 * np.pi * 300 * t)) * 0.14
    simmer = _bandpass(_noise(sec), 900, 4000) * (0.08 + 0.05 * np.sin(2 * np.pi * 0.4 * t))
    return _norm((hum + simmer) * _env(len(t), 0.6, 0.8), 0.35)


def contact_buzz() -> np.ndarray:
    """Chipka hua contact: 1.1 s ka patla electric buzz + 2 chhoti sparks."""
    t = _t(1.1)
    buzz = _saw(100.0, t, 20) * 0.25 * (0.6 + 0.4 * np.sin(2 * np.pi * 7 * t))
    hiss = _bandpass(_noise(1.1), 3000, 9000) * 0.08
    out = buzz + hiss
    for st in (0.15, 0.62):
        d = int(0.05 * SR)
        s = int(st * SR)
        out[s:s + d] += _bandpass(_noise(0.05), 2500, 10000) * np.exp(-np.arange(d) / SR * 150) * 0.9
    return _norm(out * _env(len(t), 0.02, 0.3), 0.45)


def gauge_tick() -> np.ndarray:
    """Gauge ki sui ek step aage: ek chhota mechanical tick (0.12 s)."""
    t = _t(0.12)
    tick = _bandpass(_noise(0.12), 1500, 6000) * np.exp(-t * 160)
    body = np.sin(2 * np.pi * 620 * t) * np.exp(-t * 90) * 0.4
    return _norm((tick + body) * _env(len(t), 0.001, 0.05), 0.5)


def low_drone() -> np.ndarray:
    """Tension bed: bahut neecha drone (55 Hz + detuned) jo 8 s me dheere upar aata hai, koi beat nahi."""
    sec = 8.0
    t = _t(sec)
    out = np.sin(2 * np.pi * 55 * t) * 0.5 + np.sin(2 * np.pi * 55.6 * t) * 0.4 + np.sin(2 * np.pi * 110 * t) * 0.15
    out *= 0.5 + 0.5 * np.clip(t / sec, 0, 1)
    return _norm(out * _env(len(t), 0.8, 1.2), 0.32)


def metal_creak() -> np.ndarray:
    """Tank ki deewar stress me: lamba metallic groan (1.4 s), pitch halka neeche, chhoti grainy texture."""
    t = _t(1.4)
    f = 180 - 40 * t / 1.4
    ph = 2 * np.pi * np.cumsum(f) / SR
    groan = (np.sin(ph) + 0.5 * np.sin(2.01 * ph) + 0.3 * np.sin(3.1 * ph)) * 0.3
    grain = _bandpass(_noise(1.4), 600, 3000) * (0.2 + 0.2 * np.abs(np.sin(2 * np.pi * 23 * t))) * 0.35
    return _norm((groan + grain) * _env(len(t), 0.08, 0.5), 0.45)


def heartbeat_low() -> np.ndarray:
    """Bahut dheemi heartbeat jaisi do thumps har 1.1 s (loop ~6.6 s), sub-bass, kam volume."""
    sec = 6.6
    t = _t(sec)
    out = np.zeros_like(t)
    for k in range(6):
        for off, a in ((0.0, 1.0), (0.22, 0.6)):
            s = int((k * 1.1 + off) * SR)
            d = int(0.3 * SR)
            tt = np.arange(d) / SR
            out[s:s + d] += np.sin(2 * np.pi * (60 - 20 * tt / 0.3) * tt) * np.exp(-tt * 14) * a
    return _norm(out, 0.4)


def steam_hiss() -> np.ndarray:
    """Valve se chhoti si bhaap ki leak: patli hiss jo 1.8 s me aati aur bandh hoti hai."""
    t = _t(1.8)
    hiss = _bandpass(_noise(1.8), 2500, 9000) * np.sin(np.pi * np.clip(t / 1.8, 0, 1)) ** 1.5
    return _norm(hiss * _env(len(t), 0.1, 0.4), 0.38)


def bass_drop() -> np.ndarray:
    """Gauge red: ek controlled sub drop (1.6 s), 90 -> 35 Hz, koi crash nahi."""
    t = _t(1.6)
    f = 90 * np.exp(-t * 1.2) + 30
    ph = 2 * np.pi * np.cumsum(f) / SR
    out = np.sin(ph) * np.exp(-t * 1.6) + np.sin(ph * 0.5) * 0.3 * np.exp(-t * 2.0)
    return _norm(out * _env(len(t), 0.01, 0.5), 0.5)


def rupture_boom() -> np.ndarray:
    """Tank fat-ta hai, deewar ke peeche se: muffled low boom (2.2 s), sub + chhota metallic crack, high end kata hua."""
    t = _t(2.2)
    sub = np.sin(2 * np.pi * (48 * np.exp(-t * 0.9) + 28) * t) * np.exp(-t * 2.2)
    body = _bandpass(_noise(2.2), 60, 500) * np.exp(-t * 5) * 1.2
    crack = _bandpass(_noise(2.2), 800, 2600) * np.exp(-t * 40) * 0.5
    return _norm((sub * 1.2 + body + crack) * _env(len(t), 0.002, 0.8), 0.7)


def steam_roar() -> np.ndarray:
    """Bhaap ka dhamaka: broadband roar jo 0.1 s me aata hai, 3 s me dheere dheere pressure chhodta hai."""
    t = _t(3.2)
    roar = _bandpass(_noise(3.2), 300, 7000) * np.exp(-t * 1.1) * (1 + 0.3 * np.sin(2 * np.pi * 9 * t) * np.exp(-t * 2))
    low = _bandpass(_noise(3.2), 80, 400) * np.exp(-t * 1.6) * 0.8
    return _norm((roar + low) * _env(len(t), 0.08, 1.0), 0.55)


def tile_clatter() -> np.ndarray:
    """2-3 tiles girti hain: ceramic clinks + ek toot-ne ka sharp crack (1.2 s)."""
    t = _t(1.2)
    out = np.zeros_like(t)
    for st, f0, a in ((0.0, 2300, 0.9), (0.18, 1900, 0.7), (0.31, 2600, 0.6), (0.52, 1500, 0.5), (0.7, 2100, 0.35)):
        s = int(st * SR)
        d = int(0.25 * SR)
        tt = np.arange(d) / SR
        out[s:s + d] += (np.sin(2 * np.pi * f0 * tt) + 0.5 * np.sin(2 * np.pi * f0 * 2.76 * tt)) * np.exp(-tt * 30) * a
        out[s:s + d] += _bandpass(_noise(0.25), 2000, 9000) * np.exp(-tt * 70) * a * 0.6
    return _norm(out * _env(len(t), 0.001, 0.2), 0.5)


def gas_hiss() -> np.ndarray:
    """LPG/gas ki bahut halki hiss, lagataar (loop ~5 s), narrow band, dar wali nahi."""
    sec = 5.0
    t = _t(sec)
    hiss = _bandpass(_noise(sec), 3500, 8000) * (0.8 + 0.2 * np.sin(2 * np.pi * 0.6 * t))
    return _norm(hiss * _env(len(t), 0.4, 0.6), 0.3)


def electric_buzz() -> np.ndarray:
    """Galat earthing ka current: 50 Hz buzz + harmonics + halki crackle (1.6 s)."""
    t = _t(1.6)
    buzz = _saw(50.0, t, 24) * 0.25
    crackle = _bandpass(_noise(1.6), 1500, 7000) * (R.random(len(t)) > 0.985) * 0.6
    return _norm((buzz + crackle) * _env(len(t), 0.03, 0.4), 0.42)


# ----------------------------------------------------------------------------- glass (laminated vs tempered)
def roadside_amb() -> np.ndarray:
    """Indian sadak ka kinara: halka traffic bed + ek door se guzarti gaadi + hawa (loop ~8 s). Horn nahi."""
    sec = 8.0
    t = _t(sec)
    bed = _bandpass(_noise(sec), 60, 500) * 0.35
    wind = _bandpass(_noise(sec), 300, 1800) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.11 * t)) * 0.12
    # ek gaadi pass: band-limited noise ka swell 2.5..5.5 s, pitch thoda upar-neeche (doppler feel)
    g = np.exp(-((t - 4.0) / 0.9) ** 2)
    car = (_bandpass(_noise(sec), 150, 900) * (1 - 0.5 * g) + _bandpass(_noise(sec), 300, 1400) * g) * g * 0.45
    return _norm(bed + wind + car, 0.5)


def lab_amb() -> np.ndarray:
    """Testing lab room tone: HVAC hum + broadband hiss, bahut halka (loop ~8 s)."""
    sec = 8.0
    t = _t(sec)
    hum = (np.sin(2 * np.pi * 120 * t) * 0.5 + np.sin(2 * np.pi * 240 * t) * 0.25) * 0.15
    hiss = _bandpass(_noise(sec), 400, 3000) * 0.12
    return _norm(hum + hiss, 0.4)


def _tick(t: np.ndarray, at: float, f: float, dur: float, amp: float) -> np.ndarray:
    """Ek chhota glass tick: narrow ring + noise burst at `at`."""
    tt = np.clip(t - at, 0, None)
    on = (t >= at).astype(float)
    return on * (np.sin(2 * np.pi * f * tt) * np.exp(-tt / dur) * 0.7 + _bandpass(_noise(len(t) / SR), f * 0.7, f * 1.8) * np.exp(-tt / (dur * 0.5)) * 0.5) * amp


def glass_crack() -> np.ndarray:
    """Laminated glass ka crack phailna: ek dabi hui shuruaat, phir 1.2 s tak chhoti-chhoti crackles (restrained, koi explosion nahi)."""
    sec = 1.6
    t = _t(sec)
    rng = np.random.default_rng(31)
    x = _bandpass(_noise(sec), 900, 4500) * np.exp(-t * 18) * 0.8          # pehla snap
    for i in range(22):
        at = 0.04 + 1.1 * (i / 22) ** 1.4 + rng.uniform(0, 0.03)
        x += _tick(t, at, rng.uniform(2200, 6500), rng.uniform(0.01, 0.03), rng.uniform(0.15, 0.45) * (1 - i / 30))
    return _norm(x * _env(len(t), 0.002, 0.3), 0.55)


def impact_soft() -> np.ndarray:
    """Controlled lab impact: ek dabi hui thud (0.3 s), bomb nahi."""
    t = _t(0.35)
    th = _bandpass(_noise(0.35), 80, 500) * np.exp(-t * 40)
    kn = np.sin(2 * np.pi * 140 * t) * np.exp(-t * 60) * 0.5
    return _norm((th + kn) * _env(len(t), 0.001, 0.1), 0.6)


def glass_shatter() -> np.ndarray:
    """Tempered glass: sharp initial break + bahut saare halke chhote fragment ticks jo 1.8 s me settle hote hain."""
    sec = 2.2
    t = _t(sec)
    rng = np.random.default_rng(7)
    x = _bandpass(_noise(sec), 1500, 9000) * np.exp(-t * 30) * 1.0           # break
    x += _bandpass(_noise(sec), 300, 1500) * np.exp(-t * 25) * 0.5
    for i in range(140):
        at = 0.02 + rng.uniform(0, 1.0) ** 0.6 * 1.7
        amp = (0.5 if at < 0.3 else 0.25) * rng.uniform(0.4, 1.0) * (1 - at / 2.4)
        x += _tick(t, at, rng.uniform(3000, 9000), rng.uniform(0.004, 0.015), amp * 0.5)
    return _norm(x * _env(len(t), 0.001, 0.4), 0.7)


def fragments_settle() -> np.ndarray:
    """Tukde girke rukte hain: bikhre hue halke ticks, 1.4 s me khatam."""
    sec = 1.6
    t = _t(sec)
    rng = np.random.default_rng(11)
    x = np.zeros_like(t)
    for i in range(60):
        at = rng.uniform(0, 1.3) ** 0.8
        x += _tick(t, at, rng.uniform(2500, 7000), rng.uniform(0.004, 0.012), rng.uniform(0.1, 0.35) * (1 - at / 1.6))
    return _norm(x * _env(len(t), 0.01, 0.3), 0.4)


def layer_slide() -> np.ndarray:
    """Glass layers alag/wapas: soft filtered sweep + halki glass resonance (0.9 s)."""
    sec = 0.9
    t = _t(sec)
    w = np.sin(np.pi * t / sec)
    sw = (_bandpass(_noise(sec), 400, 1200) * (1 - w) + _bandpass(_noise(sec), 2200, 3800) * w) * w * 0.5
    ring = np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 6) * 0.08
    return _norm((sw + ring) * _env(len(t), 0.05, 0.25), 0.35)


def scale_shift() -> np.ndarray:
    """Macro -> micro transition: subtle low swell + airy top, koi laser nahi (1.0 s)."""
    sec = 1.0
    t = _t(sec)
    low = np.sin(2 * np.pi * 70 * t) * np.sin(np.pi * t / sec) * 0.35
    air = _bandpass(_noise(sec), 2000, 6000) * np.sin(np.pi * t / sec) ** 2 * 0.2
    return _norm((low + air) * _env(len(t), 0.1, 0.3), 0.35)


def heat_air() -> np.ndarray:
    """Tempering: furnace ka dabaa hua roar phir quench ki hawa ka blast (2.0 s)."""
    sec = 2.0
    t = _t(sec)
    furnace = _bandpass(_noise(sec), 80, 400) * np.clip(1 - t / 1.0, 0, 1) * 0.5
    blast = _bandpass(_noise(sec), 500, 4000) * np.clip((t - 0.9) / 0.15, 0, 1) * np.exp(-np.clip(t - 1.1, 0, None) * 2.2) * 0.6
    return _norm((furnace + blast) * _env(len(t), 0.05, 0.3), 0.45)


# ---------------------------------------------------------------- anar (Diwali)

def diwali_amb() -> np.ndarray:
    """Diwali raat ka aangan (8 s): halki hawa + jheengur + door se random patakhe (muffled pops), koi bheed nahi."""
    sec = 8.0
    t = _t(sec)
    rng = np.random.default_rng(8)
    bed = _bandpass(_noise(sec), 120, 900) * 0.25
    cricket = np.sin(2 * np.pi * 4200 * t) * (0.5 + 0.5 * np.sign(np.sin(2 * np.pi * 14 * t))) * 0.02
    cricket *= (0.6 + 0.4 * np.sin(2 * np.pi * 0.3 * t))
    pops = np.zeros_like(t)
    for _ in range(9):
        at = rng.uniform(0.3, sec - 0.5)
        i = int(at * SR)
        n = int(0.35 * SR)
        tt = t[:n]
        pop = _bandpass(_noise(0.35), 80, 600) * np.exp(-tt * 14) * rng.uniform(0.15, 0.45)
        pops[i:i + n] += pop[: len(pops[i:i + n])]
    return _norm((bed + cricket + pops) * _env(len(t), 0.4, 0.8), 0.4)


def fuse_sizzle() -> np.ndarray:
    """Baati jalti hai (1.3 s): crackly high hiss, random sparks, ant me chhoti si phunk."""
    sec = 1.3
    t = _t(sec)
    rng = np.random.default_rng(3)
    hiss = _bandpass(_noise(sec), 3000, 11000) * (0.5 + 0.5 * rng.random(len(t)) ** 6)
    crack = _bandpass(_noise(sec), 1500, 6000) * (rng.random(len(t)) > 0.995) * 3
    return _norm((hiss * 0.7 + crack) * _env(len(t), 0.05, 0.25), 0.4)


def fountain_sparkle() -> np.ndarray:
    """Anar ka fountain (4 s): broadband roar + tez crackle, 0.3 s me chadhta hai, aakhir me dheere girta hai."""
    sec = 4.0
    t = _t(sec)
    rng = np.random.default_rng(5)
    shape = np.clip(t / 0.3, 0, 1) * np.clip((sec - t) / 1.2, 0, 1)
    roar = _bandpass(_noise(sec), 400, 6000) * shape
    crack = _bandpass(_noise(sec), 2000, 9000) * (rng.random(len(t)) > 0.985) * 2.5 * shape
    low = _bandpass(_noise(sec), 90, 350) * shape * 0.5
    return _norm((roar + crack + low) * _env(len(t), 0.05, 0.6), 0.5)


def spark_crackle() -> np.ndarray:
    """Macro me ek-ek chingari (0.9 s): chhote tez clicks jo high band me hain."""
    sec = 0.9
    t = _t(sec)
    rng = np.random.default_rng(11)
    out = np.zeros_like(t)
    for _ in range(14):
        i = int(rng.uniform(0.02, sec - 0.08) * SR)
        n = int(0.05 * SR)
        tt = t[:n]
        out[i:i + n] += _bandpass(_noise(0.05), 2500, 10000) * np.exp(-tt * 90) * rng.uniform(0.3, 1.0)
    return _norm(out, 0.35)


def pressure_rise() -> np.ndarray:
    """Dabav chadhta hai (2.4 s): low tone 70 -> 160 Hz + tightening hiss, aakhir me ruk-ta hai (burst alag SFX)."""
    sec = 2.4
    t = _t(sec)
    f = 70 + 90 * (t / sec) ** 1.6
    ph = 2 * np.pi * np.cumsum(f) / SR
    tone = (np.sin(ph) + 0.35 * np.sin(2 * ph)) * (0.3 + 0.7 * t / sec)
    hiss = _bandpass(_noise(sec), 1500, 5000) * (t / sec) ** 2 * 0.5
    return _norm((tone + hiss) * _env(len(t), 0.2, 0.08), 0.45)


def clay_burst() -> np.ndarray:
    """Mitti ka khol fat-ta hai (1.8 s): tez crack + chhota boom + tukde girte (ceramic clatter), khuli hawa."""
    sec = 1.8
    t = _t(sec)
    rng = np.random.default_rng(21)
    crack = _bandpass(_noise(sec), 1200, 7000) * np.exp(-t * 45) * 1.4
    boom = np.sin(2 * np.pi * (70 * np.exp(-t * 2.5) + 40) * t) * np.exp(-t * 6) * 1.1
    body = _bandpass(_noise(sec), 150, 900) * np.exp(-t * 9) * 0.9
    clat = np.zeros_like(t)
    for _ in range(10):
        i = int(rng.uniform(0.25, 1.4) * SR)
        n = int(0.08 * SR)
        tt = t[:n]
        clat[i:i + n] += np.sin(2 * np.pi * rng.uniform(1800, 3600) * tt) * np.exp(-tt * 60) * rng.uniform(0.1, 0.3)
    return _norm((crack + boom + body + clat) * _env(len(t), 0.002, 0.5), 0.72)


def water_jet() -> np.ndarray:
    """Pipe pe angootha (1.2 s): paani ki patli tez dhaar, hiss jo thoda upar jaata hai."""
    sec = 1.2
    t = _t(sec)
    lo = 900 + 600 * np.clip(t / 0.4, 0, 1)
    out = np.zeros_like(t)
    n = len(t)
    step = int(0.1 * SR)
    for i in range(0, n, step):
        seg = _bandpass(_noise(0.1), float(lo[i]), float(lo[i]) * 4)
        out[i:i + step] += seg[: len(out[i:i + step])]
    return _norm(out * _env(len(t), 0.08, 0.3), 0.38)


# ---------------------------------------------------------------- rocket + chakri
def rocket_launch() -> np.ndarray:
    """Chhota Diwali rocket chhoot-ta hai (1.6 s): tez hiss whoosh jo upar jaate hi door hota hai (pitch neeche, level kam), koi blast nahi."""
    sec = 1.6
    t = _t(sec)
    rng = np.random.default_rng(31)
    shape = np.clip(t / 0.06, 0, 1) * np.exp(-t * 2.2)
    hiss = _bandpass(_noise(sec), 900, 7000) * shape
    # doppler-ish: band thoda neeche shift as it goes away
    low = _bandpass(_noise(sec), 250, 900) * np.exp(-t * 1.4) * 0.6
    crack = _bandpass(_noise(sec), 2500, 8000) * (rng.random(len(t)) > 0.992) * 1.5 * np.exp(-t * 3)
    return _norm((hiss + low + crack) * _env(len(t), 0.02, 0.5), 0.5)


def chakri_whirr() -> np.ndarray:
    """Chakri zameen pe ghoomti hai (3 s): tez crackle + ghoomne ki wobble (6-9 Hz AM) + sparkle hiss."""
    sec = 3.0
    t = _t(sec)
    rng = np.random.default_rng(32)
    spin = 0.65 + 0.35 * np.sin(2 * np.pi * (7.0 + 1.5 * t / sec) * t)
    hiss = _bandpass(_noise(sec), 1800, 9000) * spin
    crack = _bandpass(_noise(sec), 2500, 8000) * (rng.random(len(t)) > 0.987) * 2.2
    body = _bandpass(_noise(sec), 300, 1200) * 0.35 * spin
    return _norm((hiss + crack + body) * _env(len(t), 0.1, 0.5), 0.45)


def sim_accent() -> np.ndarray:
    """Simulation shuru: narm synthetic swell (1.2 s), halka sa shimmer, koi impact nahi."""
    t = _t(1.2)
    out = np.zeros_like(t)
    for f, a in ((220.0, 0.5), (330.0, 0.35), (440.0, 0.3), (660.0, 0.15)):
        out += a * np.sin(2 * np.pi * f * t) * (1 + 0.08 * np.sin(2 * np.pi * 6.0 * t))
    out *= np.sin(np.pi * np.clip(t / 1.2, 0, 1)) ** 1.5
    shimmer = _bandpass(_noise(1.2), 5000, 9000) * np.exp(-t * 4) * 0.12
    return _norm((out + shimmer) * _env(len(t), 0.05, 0.3), 0.35)


def spin_cue() -> np.ndarray:
    """Rotation shuru hone ka cue (0.9 s): chhoti chadhti hui tick-series + soft tone, understated."""
    sec = 0.9
    t = _t(sec)
    ticks = np.zeros_like(t)
    for i in range(7):
        at = 0.05 + i * 0.1 * (1 - 0.3 * i / 7)
        n = int(0.03 * SR)
        j = int(at * SR)
        tt = t[:n]
        ticks[j:j + n] += np.sin(2 * np.pi * (900 + 120 * i) * tt) * np.exp(-tt * 120) * 0.5
    f = 160 + 120 * (t / sec) ** 2
    ph = 2 * np.pi * np.cumsum(f) / SR
    tone = np.sin(ph) * 0.25 * (t / sec)
    return _norm((ticks + tone) * _env(len(t), 0.01, 0.2), 0.35)


def tonal_rise() -> np.ndarray:
    """Motion badalne pe restrained tonal rise (2.6 s): do sine 110 -> 180 Hz, halki air, koi bass drop/impact nahi."""
    sec = 2.6
    t = _t(sec)
    f = 110 + 70 * (t / sec) ** 1.3
    ph = 2 * np.pi * np.cumsum(f) / SR
    tone = (np.sin(ph) + 0.3 * np.sin(1.5 * ph)) * (0.25 + 0.75 * t / sec)
    air = _bandpass(_noise(sec), 800, 3000) * (t / sec) ** 2 * 0.25
    return _norm((tone + air) * _env(len(t), 0.3, 0.5), 0.38)


def label_tick() -> np.ndarray:
    """Label aane pe chhoti si soft tick (0.18 s), subtle."""
    t = _t(0.18)
    x = np.sin(2 * np.pi * 1400 * t) * np.exp(-t * 45) + 0.4 * np.sin(2 * np.pi * 2100 * t) * np.exp(-t * 70)
    return _norm(x * _env(len(t), 0.002, 0.05), 0.3)


def night_wind() -> np.ndarray:
    """Khuli raat ki halki hawa (6 s): low noise bed jo dheere se saans leta hai, loop-able."""
    sec = 6.0
    t = _t(sec)
    bed = _bandpass(_noise(sec), 80, 600) * (0.6 + 0.4 * np.sin(2 * np.pi * 0.17 * t + 1.0))
    hi = _bandpass(_noise(sec), 600, 2500) * 0.12 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.23 * t))
    return _norm((bed + hi) * _env(len(t), 0.5, 0.8), 0.35)



# ----------------------------------------------------------------------------- bullet train x Mumbai local
def station_amb() -> np.ndarray:
    """Terminus platform (8 s): hall ki goonj + door ki bheed + kabootar + ek announcement chime."""
    sec = 8.0
    t = _t(sec)
    hall = _bandpass(np.cumsum(_noise(sec)), 60, 500)
    air = _bandpass(_noise(sec), 500, 3000) * 0.1 * (0.7 + 0.3 * np.sin(2 * np.pi * 0.11 * t))
    out = _norm(hall) * 0.55 + _norm(air) * 0.3
    for _ in range(14):                                 # door ki aawazein (muffled voices)
        st = int(R.uniform(0.2, sec - 0.6) * SR)
        d = int(R.uniform(0.12, 0.35) * SR)
        tt = np.arange(d) / SR
        f0 = R.uniform(150, 320)
        v = _saw(f0 * (1 + 0.08 * np.sin(2 * np.pi * 5 * tt)), tt, 5)
        out[st:st + d] += _bandpass(v, 200, 1200) * _env(d, 0.03, 0.08) * 0.05
    for k, f in enumerate((880.0, 1108.7)):              # 2-note chime
        st = int((1.6 + k * 0.45) * SR)
        d = int(0.6 * SR)
        tt = np.arange(d) / SR
        out[st:st + d] += np.sin(2 * np.pi * f * tt) * np.exp(-tt * 4) * 0.12
    for _ in range(5):                                  # kabootar ke pankh
        st = int(R.uniform(0.5, sec - 0.5) * SR)
        d = int(0.22 * SR)
        tt = np.arange(d) / SR
        out[st:st + d] += _bandpass(_noise(0.22), 900, 4000) * (0.5 + 0.5 * np.sin(2 * np.pi * 18 * tt)) * _env(d, 0.01, 0.06) * 0.08
    return _norm(out * _env(len(t), 0.5, 0.9), 0.5)


def hs_whoosh() -> np.ndarray:
    """High-speed train pass-by (2.6 s): doppler-ish filtered noise swell + neeche ka rumble."""
    sec = 2.6
    t = _t(sec)
    swell = np.exp(-((t - 1.1) / 0.45) ** 2)
    n = _noise(sec)
    X = np.fft.rfft(n)
    f = np.fft.rfftfreq(len(n), 1 / SR)
    X *= np.exp(-f / 2600.0)
    air = np.fft.irfft(X, n=len(n)) * swell
    rum = _bandpass(np.cumsum(_noise(sec)), 30, 220)
    rum = _norm(rum) * swell * 0.6
    tone = np.sin(2 * np.pi * np.cumsum(620 * (1.0 - 0.3 * (t / sec))) / SR) * swell * 0.08
    return _norm((_norm(air) + rum + tone) * _env(len(t), 0.05, 0.3))


def emu_horn() -> np.ndarray:
    """Mumbai local jaisa do-sur ka air horn (1.1 s)."""
    t = _t(1.1)
    a = _saw(392.0, t, 8) + 0.8 * _saw(466.2, t, 8)
    vib = 1.0 + 0.012 * np.sin(2 * np.pi * 6.5 * t)
    a = a * vib
    body = _bandpass(a, 150, 4000)
    breath = _bandpass(_noise(1.1), 800, 3500) * 0.08
    return _norm((body + breath) * _env(len(t), 0.04, 0.25), 0.6)


def pantograph_zap() -> np.ndarray:
    """Pantograph tar ko chhoota hai: chhota electric crackle + hum ka chhota tail (0.7 s)."""
    sec = 0.7
    t = _t(sec)
    crack = _bandpass(_noise(sec), 2000, 9000) * np.exp(-t * 28)
    for k in range(6):
        st = int(R.uniform(0.0, 0.18) * SR)
        d = int(0.012 * SR)
        crack[st:st + d] += _bandpass(_noise(0.012), 3000, 10000) * 1.5
    hum = (np.sin(2 * np.pi * 100 * t) + 0.5 * np.sin(2 * np.pi * 200 * t)) * np.exp(-t * 3.5) * 0.25
    return _norm((crack + hum) * _env(len(t), 0.002, 0.2), 0.6)


def wheel_drop() -> np.ndarray:
    """Bhaari bogie patri ke beech girti hai: thud + steel ring + gitti ka chhoti si barsaat (1.4 s)."""
    sec = 1.4
    t = _t(sec)
    thud = np.sin(2 * np.pi * np.cumsum(70 * np.exp(-t * 6)) / SR) * np.exp(-t * 7) * 1.2
    ring = _clank(t, 410.0, 5.0, 0.35) + _clank(t, 1230.0, 9.0, 0.15)
    gravel = np.zeros_like(t)
    for _ in range(40):
        st = int(R.uniform(0.05, 0.9) * SR)
        d = int(0.01 * SR)
        gravel[st:st + d] += _bandpass(_noise(0.01), 1500, 7000) * R.uniform(0.1, 0.35)
    gravel *= np.exp(-t * 2.5)
    return _norm((thud + ring + gravel) * _env(len(t), 0.002, 0.3))


def crowd_murmur() -> np.ndarray:
    """Platform ki bheed (7 s): bahut saari dabi aawazein + kadam + door ki seeti."""
    sec = 7.0
    t = _t(sec)
    out = _bandpass(_noise(sec), 150, 900) * 0.3
    for _ in range(60):
        st = int(R.uniform(0.0, sec - 0.4) * SR)
        d = int(R.uniform(0.08, 0.3) * SR)
        tt = np.arange(d) / SR
        f0 = R.uniform(120, 360)
        v = _saw(f0 * (1 + 0.1 * np.sin(2 * np.pi * R.uniform(3, 7) * tt)), tt, 5)
        out[st:st + d] += _bandpass(v, 200, 1500) * _env(d, 0.02, 0.06) * 0.06
    for _ in range(24):                                 # kadam
        st = int(R.uniform(0.0, sec - 0.1) * SR)
        d = int(0.05 * SR)
        out[st:st + d] += _bandpass(_noise(0.05), 100, 600) * _env(d, 0.002, 0.04) * 0.25
    st = int(3.1 * SR)
    d = int(0.35 * SR)
    tt = np.arange(d) / SR
    out[st:st + d] += np.sin(2 * np.pi * 2300 * tt) * (0.6 + 0.4 * np.sin(2 * np.pi * 30 * tt)) * _env(d, 0.01, 0.1) * 0.07
    return _norm(out * _env(len(t), 0.4, 0.8), 0.5)


def door_hiss() -> np.ndarray:
    """Pneumatic door: hiss + rubber seal ka thap (0.9 s)."""
    sec = 0.9
    t = _t(sec)
    hiss = _bandpass(_noise(sec), 1500, 7000) * np.exp(-t * 4) * 0.8
    thap = np.sin(2 * np.pi * np.cumsum(160 * np.exp(-t * 9)) / SR) * np.exp(-(t - 0.62) ** 2 * 900) * 0.9
    return _norm((hiss + thap) * _env(len(t), 0.01, 0.15), 0.55)



# ----------------------------------------------------------------------------- (Vande Bharat brake fail)
def pa_chime() -> np.ndarray:
    """Station announcement se pehle ka 3-note chime, halka reverb (1.6 s)."""
    sec = 1.6
    t = _t(sec)
    out = np.zeros_like(t)
    for i, f in enumerate((659.3, 830.6, 987.8)):
        st = int(i * 0.28 * SR)
        tt = t[: len(t) - st]
        tone = (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(2 * np.pi * 2 * f * tt)) * np.exp(-tt * 3.0)
        out[st:] += tone * 0.5
    tail = _bandpass(_noise(sec), 1500, 5000) * 0.03 * np.exp(-t * 2)
    return _norm((out + tail) * _env(len(t), 0.005, 0.4), 0.5)


def vb_horn() -> np.ndarray:
    """Semi high-speed trainset ka lamba do-sur ka horn, thoda door (1.6 s)."""
    sec = 1.6
    t = _t(sec)
    a = _saw(349.2, t, 10) + 0.7 * _saw(440.0, t, 10)
    a *= 1.0 + 0.01 * np.sin(2 * np.pi * 5.5 * t)
    body = _bandpass(a, 120, 3500)
    breath = _bandpass(_noise(sec), 600, 3000) * 0.06
    return _norm((body + breath) * _env(len(t), 0.06, 0.35), 0.55)


def air_dump() -> np.ndarray:
    """Brake pipe toot-ti hai: bada, tez hawa ka blast + dheere khatam hota hiss (2.0 s)."""
    sec = 2.0
    t = _t(sec)
    blast = _bandpass(_noise(sec), 300, 9000) * np.exp(-t * 2.2)
    pop = np.sin(2 * np.pi * np.cumsum(90 * np.exp(-t * 20)) / SR) * np.exp(-t * 30) * 0.8
    tail = _bandpass(_noise(sec), 2000, 7000) * 0.25 * np.exp(-np.clip(t - 0.6, 0, None) * 1.5) * (t > 0.3)
    return _norm((blast + pop + tail) * _env(len(t), 0.002, 0.4), 0.8)


def brake_clamp() -> np.ndarray:
    """Brake cylinder piston bahar aata hai, pad disc pe: chhota thunk + metal snap (0.5 s)."""
    sec = 0.5
    t = _t(sec)
    thunk = np.sin(2 * np.pi * np.cumsum(140 * np.exp(-t * 12)) / SR) * np.exp(-t * 18)
    snap = _clank(t, 1800.0, 25.0, 0.3) + _clank(t, 760.0, 14.0, 0.25)
    hiss = _bandpass(_noise(sec), 3000, 8000) * 0.12 * np.exp(-t * 9)
    return _norm((thunk + snap + hiss) * _env(len(t), 0.002, 0.15), 0.65)


def brake_squeal() -> np.ndarray:
    """Disc brake ki lambi squeal + dheere kam hota rumble (3.2 s)."""
    sec = 3.2
    t = _t(sec)
    f = 2400.0 + 180.0 * np.sin(2 * np.pi * 0.7 * t)
    sq = np.sin(2 * np.pi * np.cumsum(f) / SR) * (0.5 + 0.5 * np.sin(2 * np.pi * 3.0 * t) ** 2) * 0.35
    sq *= np.clip(1.0 - t / 2.9, 0, 1)
    rumble = _bandpass(_noise(sec), 60, 400) * 0.7 * np.clip(1.0 - t / 3.0, 0, 1)
    grit = _bandpass(_noise(sec), 1000, 4000) * 0.15 * np.clip(1.0 - t / 2.5, 0, 1)
    return _norm((sq + rumble + grit) * _env(len(t), 0.05, 0.5), 0.6)


def brake_release() -> np.ndarray:
    """Hawa khatam, pad disc se hat-te hain: soft clunk + chhoti exhale (0.9 s)."""
    sec = 0.9
    t = _t(sec)
    clunk = np.sin(2 * np.pi * np.cumsum(110 * np.exp(-t * 10)) / SR) * np.exp(-t * 14) * 0.9
    exhale = _bandpass(_noise(sec), 800, 4000) * 0.25 * np.exp(-t * 4) * (t > 0.05)
    ring = _clank(t, 520.0, 8.0, 0.15)
    return _norm((clunk + exhale + ring) * _env(len(t), 0.003, 0.3), 0.6)


def wagon_clank() -> np.ndarray:
    """Maalgaadi ke couplers ka jhatka: bhaari metal clank jo rake ke saath doori me guzarta hai (1.3 s)."""
    sec = 1.3
    t = _t(sec)
    out = np.zeros_like(t)
    for i in range(5):
        st = int(i * 0.17 * SR)
        n = len(t) - st
        tt = t[:n]
        seg = (_clank(tt, 310.0 * R.uniform(0.9, 1.1), 7.0, 0.5) + _clank(tt, 1150.0 * R.uniform(0.9, 1.1), 15.0, 0.2)) * (0.9 ** i)
        n = min(n, len(seg))
        out[st:st + n] += seg[:n]
    low = np.sin(2 * np.pi * np.cumsum(55 * np.exp(-t * 4)) / SR) * np.exp(-t * 5) * 0.6
    return _norm((out + low) * _env(len(t), 0.002, 0.3), 0.7)


# ----------------------------------------------------------------------------- CNG auto cylinder fire
def fire_crackle() -> np.ndarray:
    """Gaadi me aag (loop ~6 s): dabi hui low roar jo saans leti hai + random lakdi-jaise crackle pops, koi dhamaka nahi."""
    sec = 6.0
    t = _t(sec)
    rng = np.random.default_rng(21)
    breath = 0.7 + 0.3 * np.sin(2 * np.pi * 0.35 * t) * np.sin(2 * np.pi * 0.9 * t + 1.1)
    roar = _bandpass(_noise(sec), 90, 650) * breath
    mid = _bandpass(_noise(sec), 600, 2500) * (0.5 + 0.5 * rng.random(len(t)) ** 4) * 0.35
    pops = np.zeros_like(t)
    for _ in range(38):
        st = int(rng.uniform(0.0, sec - 0.05) * SR)
        d = int(rng.uniform(0.008, 0.03) * SR)
        pops[st:st + d] += (_bandpass(_noise(0.05), 1500, 7000)[:d] * _env(d, 0.001, 0.006))[:d] * rng.uniform(0.5, 1.6)
    return _norm((_norm(roar) * 0.8 + mid + pops * 0.6) * _env(len(t), 0.4, 0.8), 0.5)


def gas_jet() -> np.ndarray:
    """PRD se gas ki tez dhaar + jet flame (4 s): 0.08 s me aata hai, high-pressure hiss + flame roar, halka flutter, aakhir me thoda girta hai."""
    sec = 4.0
    t = _t(sec)
    shape = np.clip(t / 0.08, 0, 1) * (1.0 - 0.35 * np.clip((t - 2.6) / 1.4, 0, 1))
    flutter = 1.0 + 0.12 * np.sin(2 * np.pi * 11.0 * t) * np.sin(2 * np.pi * 2.3 * t)
    hiss = _bandpass(_noise(sec), 900, 9000) * shape * flutter
    roar = _bandpass(_noise(sec), 150, 800) * shape * 0.7
    rng = np.random.default_rng(23)
    crack = _bandpass(_noise(sec), 2000, 8000) * (rng.random(len(t)) > 0.994) * 2.0 * shape
    return _norm((_norm(hiss) + roar + crack * 0.5) * _env(len(t), 0.02, 0.5), 0.55)


def fuse_melt() -> np.ndarray:
    """Valve ka thermal fuse pighalta hai (0.9 s): halki metallic tick, narm 'plop' aur hiss ki shuruaat."""
    sec = 0.9
    t = _t(sec)
    tick = _clank(t, 1850.0, 14.0, 0.25)
    plop = np.sin(2 * np.pi * np.cumsum(240 * np.exp(-t * 10)) / SR) * np.exp(-(t - 0.18) ** 2 * 600) * 0.6
    hiss = _bandpass(_noise(sec), 1500, 7000) * np.clip((t - 0.25) / 0.3, 0, 1) * 0.5
    return _norm((tick + plop + hiss) * _env(len(t), 0.005, 0.2), 0.5)


def cng_blast() -> np.ndarray:
    """Cylinder fat-ta hai, khuli sadak (2.6 s): tez crack + sub boom + body + steel ring ka tail + girte tukde; restrained peak."""
    sec = 2.6
    t = _t(sec)
    crack = _bandpass(_noise(sec), 600, 9000) * np.exp(-t * 55) * 1.6
    sub = np.sin(2 * np.pi * np.cumsum(60 * np.exp(-t * 1.4) + 30) / SR) * np.exp(-t * 2.0) * 1.1
    body = _bandpass(_noise(sec), 70, 600) * np.exp(-t * 4.0) * 1.1
    ring = _clank(t, 520.0, 3.5, 0.3) + _clank(t, 1410.0, 6.0, 0.15)
    rng = np.random.default_rng(29)
    debris = np.zeros_like(t)
    for _ in range(18):
        st = int(rng.uniform(0.5, sec - 0.1) * SR)
        d = int(0.04 * SR)
        debris[st:st + d] += (_bandpass(_noise(0.04), 1200, 6000)[:d] * _env(d, 0.002, 0.02))[:d] * rng.uniform(0.1, 0.35)
    return _norm((crack + sub + body + ring + debris) * _env(len(t), 0.001, 0.9), 0.7)



# ----------------------------------------------------------------------------- GPS satellites band
def sat_ping() -> np.ndarray:
    """Satellite ka signal ping (0.5 s): do narm sine blips (1.2 kHz -> 1.6 kHz) halke reverb tail ke saath, radar-jaisa par soft."""
    sec = 0.5
    t = _t(sec)
    a = np.sin(2 * np.pi * 1200 * t) * np.exp(-t * 18)
    b = np.sin(2 * np.pi * 1600 * (t - 0.12)) * np.exp(-(t - 0.12) * 18) * (t > 0.12)
    tail = _bandpass(_noise(sec), 900, 2500) * np.exp(-t * 9) * 0.12
    return _norm((a + b * 0.8 + tail) * _env(len(t), 0.002, 0.3), 0.4)


def signal_loss() -> np.ndarray:
    """Signal gaya (1.1 s): girta hua tone (900 -> 180 Hz) + halki static jo kat jaati hai, aakhir me chhota thud."""
    sec = 1.1
    t = _t(sec)
    f = 900 * np.exp(-t * 2.2) + 180
    tone = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.5)
    static = _bandpass(_noise(sec), 2000, 7000) * (t < 0.55) * np.exp(-t * 3) * 0.5
    thud = np.sin(2 * np.pi * 70 * t) * np.exp(-(t - 0.6) ** 2 * 400) * 0.6 * (t > 0.55)
    return _norm((tone + static + thud) * _env(len(t), 0.005, 0.3), 0.45)


def clock_tick() -> np.ndarray:
    """Atomic clock ki tick (0.35 s): ek saaf, sookhi click (3 kHz) + bahut halki 10 Hz-jaisi pulse-train tail (chhote ticks)."""
    sec = 0.35
    t = _t(sec)
    click = _bandpass(_noise(sec), 2500, 6000) * np.exp(-t * 90) * 1.2
    body = np.sin(2 * np.pi * 1800 * t) * np.exp(-t * 60) * 0.5
    micro = np.zeros_like(t)
    n4 = int(0.004 * SR)
    for k in range(1, 5):
        st = int(0.06 * k * SR)
        if st + n4 <= len(t):
            micro[st:st + n4] += np.exp(-np.arange(n4) / (0.0015 * SR)) * (0.25 / k)
    micro = _bandpass(micro, 3000, 8000)
    return _norm((click + body + micro) * _env(len(t), 0.001, 0.1), 0.45)


def desync_warble() -> np.ndarray:
    """Towers ki ghadi behakti hai (3.5 s): do-teen sine tones jo ek saath shuru hoke dheere-dheere detune hote hain (beating),
    aakhir me halki distortion/static."""
    sec = 3.5
    t = _t(sec)
    base = 440.0
    drift = t / sec
    x = np.zeros_like(t)
    for k, d in enumerate((0.0, 1.0, -1.6)):
        f = base * (1 + 0.012 * d * drift ** 1.5)
        x += np.sin(2 * np.pi * np.cumsum(f) / SR + k) / 3
    static = _bandpass(_noise(sec), 1500, 6000) * np.clip((t - 2.2) / 1.3, 0, 1) ** 2 * 0.35
    return _norm((x * (0.5 + 0.5 * np.clip(t / 0.3, 0, 1)) + static) * _env(len(t), 0.05, 0.6), 0.4)



# ----------------------------------------------------------------------------- Taj Mahal
def quake_rumble() -> np.ndarray:
    """Bhookamp (3.0 s): gehra low-frequency rumble (18-60 Hz) jo badhta hai, upar halki patthar ki kharkharahat, aakhir me dheere khatam."""
    sec = 3.0
    t = _t(sec)
    lowf = 22 + 14 * np.sin(2 * np.pi * 0.7 * t) + 8 * np.sin(2 * np.pi * 1.9 * t + 1.0)
    rum = np.sin(2 * np.pi * np.cumsum(lowf) / SR) * 0.8
    rum += _bandpass(_noise(sec), 25, 90) * 1.6
    grit = _bandpass(_noise(sec), 400, 2200) * 0.18 * (0.5 + 0.5 * np.sin(2 * np.pi * 7 * t) ** 2)
    sw = np.clip(t / 0.6, 0, 1) * (1.0 - 0.6 * np.clip((t - 2.0) / 1.0, 0, 1))
    return _norm((rum + grit) * sw * _env(len(t), 0.05, 0.8), 0.55)


def stone_crack() -> np.ndarray:
    """Patthar ki daraar (0.9 s): tez sookhi crack (3 cluster) + halki kankar girne ki tail."""
    sec = 0.9
    t = _t(sec)
    x = np.zeros_like(t)
    for at, amp in ((0.02, 1.0), (0.11, 0.7), (0.19, 0.5), (0.31, 0.35)):
        seg = (t >= at) & (t < at + 0.05)
        x[seg] += _bandpass(_noise(sec), 1200, 6000)[seg] * amp * np.exp(-(t[seg] - at) * 90)
    body = np.sin(2 * np.pi * 140 * t) * np.exp(-t * 14) * 0.5
    pebbles = _bandpass(_noise(sec), 2500, 7000) * np.clip((t - 0.3) / 0.2, 0, 1) * np.exp(-(t - 0.3) * 6) * 0.25
    return _norm((x + body + pebbles) * _env(len(t), 0.001, 0.25), 0.5)


def stone_impact() -> np.ndarray:
    """Minar zameen pe gira (2.2 s): bhaari thud (40-70 Hz) + dhool/malba ki lambi tail."""
    sec = 2.2
    t = _t(sec)
    thud = np.sin(2 * np.pi * (60 * np.exp(-t * 3) + 35) * t) * np.exp(-t * 4.5) * 1.2
    body = _bandpass(_noise(sec), 50, 220) * np.exp(-t * 5) * 1.4
    debris = _bandpass(_noise(sec), 500, 4000) * np.clip((t - 0.05) / 0.1, 0, 1) * np.exp(-(t - 0.05) * 2.2) * 0.4
    debris *= 0.6 + 0.4 * np.sin(2 * np.pi * 11 * t) ** 2
    return _norm((thud + body + debris) * _env(len(t), 0.002, 0.6), 0.6)


def flood_rush() -> np.ndarray:
    """Baadh ka gadla paani (4.0 s): bhaari behta hua paani, lehron ka uthna-girna, kinare pe chhote splash."""
    sec = 4.0
    t = _t(sec)
    flow = _bandpass(_noise(sec), 80, 900) * (0.75 + 0.25 * np.sin(2 * np.pi * 0.45 * t))
    hiss = _bandpass(_noise(sec), 1500, 6000) * 0.25 * (0.6 + 0.4 * np.sin(2 * np.pi * 0.9 * t + 0.8) ** 2)
    sp = np.zeros_like(t)
    for at in (0.6, 1.4, 2.1, 2.9, 3.5):
        seg = (t >= at) & (t < at + 0.25)
        sp[seg] += _bandpass(_noise(sec), 900, 5000)[seg] * np.exp(-(t[seg] - at) * 14) * 0.5
    return _norm((flow + hiss + sp) * _env(len(t), 0.2, 0.8), 0.5)


def insect_swarm() -> np.ndarray:
    """Keedon ka jhund (3.2 s): bahut saare patle bhinbhinahat tones (300-700 Hz, har ek alag vibrato) jo milke cloud bante hain."""
    sec = 3.2
    t = _t(sec)
    x = np.zeros_like(t)
    rng = np.random.default_rng(14)
    for k in range(28):
        f0 = rng.uniform(280, 720)
        vib = rng.uniform(3, 9)
        f = f0 * (1 + 0.04 * np.sin(2 * np.pi * vib * t + rng.uniform(0, 6.28)))
        amp = 0.5 + 0.5 * np.sin(2 * np.pi * rng.uniform(0.2, 0.8) * t + rng.uniform(0, 6.28))
        x += np.sin(2 * np.pi * np.cumsum(f) / SR) * amp / 28
    x += _bandpass(_noise(sec), 2000, 5000) * 0.06
    sw = np.clip(t / 0.8, 0, 1)
    return _norm(x * sw * _env(len(t), 0.1, 0.7), 0.4)


def brush_scrub() -> np.ndarray:
    """Marble pe brush ragadna (2.4 s): 6 aage-peeche strokes, har stroke chhota noise burst (1-5 kHz) halki pitch sweep ke saath."""
    sec = 2.4
    t = _t(sec)
    x = np.zeros_like(t)
    for k in range(6):
        at = 0.1 + k * 0.38
        seg = (t >= at) & (t < at + 0.3)
        env = np.sin(np.pi * np.clip((t[seg] - at) / 0.3, 0, 1)) ** 1.5
        x[seg] += _bandpass(_noise(sec), 900 + 300 * (k % 2), 5200)[seg] * env * 0.9
    return _norm(x * _env(len(t), 0.01, 0.2), 0.42)


def calendar_flip() -> np.ndarray:
    """Calendar ke panne tez palat-te hain (1.6 s): 15 chhote paper flicks jo tez hote jaate hain, aakhir me ek halka thump."""
    sec = 1.6
    t = _t(sec)
    x = np.zeros_like(t)
    at = 0.05
    gap = 0.16
    k = 0
    while at < 1.3 and k < 20:
        seg = (t >= at) & (t < at + 0.05)
        x[seg] += _bandpass(_noise(sec), 1800, 7000)[seg] * np.exp(-(t[seg] - at) * 120) * 0.8
        at += gap
        gap = max(0.05, gap * 0.86)
        k += 1
    thump = np.sin(2 * np.pi * 110 * t) * np.exp(-(t - 1.35) * 25) * (t > 1.35) * 0.5
    return _norm((x + thump) * _env(len(t), 0.002, 0.2), 0.42)




def steel_groan() -> np.ndarray:
    """Bada steel pier buckle hota hua (2.6 s): bahut neecha metallic groan (90->55 Hz) + rivet pops + lamba sustain."""
    sec = 2.6
    t = _t(sec)
    f = 90 - 35 * np.clip(t / 2.0, 0, 1)
    ph = 2 * np.pi * np.cumsum(f) / SR
    groan = (np.sin(ph) + 0.6 * np.sin(2.02 * ph) + 0.35 * np.sin(3.07 * ph) + 0.2 * np.sin(4.9 * ph)) * 0.32
    grain = _bandpass(_noise(sec), 300, 2400) * (0.15 + 0.25 * np.abs(np.sin(2 * np.pi * 17 * t))) * 0.3
    pops = np.zeros_like(t)
    rng = np.random.default_rng(7)
    for tp in sorted(rng.uniform(0.3, 2.3, 9)):
        i = int(tp * SR)
        n = int(0.05 * SR)
        pops[i:i + n] += _bandpass(_noise(0.05), 900, 5000)[:n] * np.exp(-np.linspace(0, 6, n)) * 0.6
    sw = np.clip(t / 0.4, 0, 1)
    return _norm((groan + grain + pops) * sw * _env(len(t), 0.05, 0.7), 0.55)


def girder_crash() -> np.ndarray:
    """Pier gorge me gira (3.0 s): bhaari steel impact (40-90 Hz) + metallic ring + malba/patthar ki tail + door ki goonj."""
    sec = 3.0
    t = _t(sec)
    thud = np.sin(2 * np.pi * (75 * np.exp(-t * 2.5) + 38) * t) * np.exp(-t * 3.5) * 1.3
    body = _bandpass(_noise(sec), 45, 260) * np.exp(-t * 4) * 1.5
    ring = (np.sin(2 * np.pi * 410 * t) + 0.5 * np.sin(2 * np.pi * 623 * t)) * np.exp(-t * 2.2) * 0.25
    debris = _bandpass(_noise(sec), 400, 3500) * np.clip((t - 0.08) / 0.12, 0, 1) * np.exp(-(t - 0.08) * 1.6) * 0.45
    debris *= 0.6 + 0.4 * np.sin(2 * np.pi * 9 * t) ** 2
    echo = np.zeros_like(t)
    d = int(0.42 * SR)
    echo[d:] = (thud + body)[:-d] * 0.35
    return _norm((thud + body + ring + debris + echo) * _env(len(t), 0.002, 0.8), 0.62)


def wind_howl() -> np.ndarray:
    """Gorge me tez hawa (6 s): broadband wind jo badhti hai + oonchi seeti (whistle) + gusts."""
    sec = 6.0
    t = _t(sec)
    base = _bandpass(_noise(sec), 120, 1400) * (0.5 + 0.5 * np.clip(t / 2.5, 0, 1))
    gust = 0.55 + 0.45 * np.sin(2 * np.pi * 0.31 * t) * np.sin(2 * np.pi * 0.53 * t + 0.7)
    whistle = np.sin(2 * np.pi * (640 + 180 * np.sin(2 * np.pi * 0.23 * t)) * t) * (0.04 + 0.05 * np.clip((t - 1.5) / 2.0, 0, 1))
    whistle *= 0.5 + 0.5 * np.sin(2 * np.pi * 0.41 * t + 2.0) ** 2
    return _norm((base * gust + whistle) * _env(len(t), 0.3, 1.2), 0.5)

def roof_wind() -> np.ndarray:
    """Chalti train ki chhat pe hawa (loop 8 s): broadband headwind + halki flutter (kapde) + door ka rail rumble."""
    sec = 8.0
    t = _t(sec)
    wind = _bandpass(_noise(sec), 90, 1600) * (0.7 + 0.3 * np.sin(2 * np.pi * 0.23 * t) * np.sin(2 * np.pi * 0.37 * t + 0.4))
    flutter = _bandpass(_noise(sec), 1200, 3800) * (0.5 + 0.5 * np.sin(2 * np.pi * 9.5 * t) ** 4) * 0.22
    rumble = _norm(_bandpass(np.cumsum(_noise(sec)), 25, 160)) * 0.25
    return _norm((wind + flutter + rumble) * _env(len(t), 0.5, 0.8), 0.5)


def land_thud() -> np.ndarray:
    """Insaan chhat/zameen pe utra (0.6 s): do dabe hue thud (paon) + sheet metal ka halka ring."""
    sec = 0.6
    t = _t(sec)
    out = np.zeros_like(t)
    for at, amp in ((0.0, 1.0), (0.07, 0.7)):
        tt = np.clip(t - at, 0, None)
        out += np.sin(2 * np.pi * (85 * np.exp(-tt * 9) + 45) * tt) * np.exp(-tt * 18) * amp * (t >= at)
    ring = np.sin(2 * np.pi * 420 * t) * np.exp(-t * 14) * 0.12 + np.sin(2 * np.pi * 1130 * t) * np.exp(-t * 22) * 0.05
    body = _bandpass(_noise(sec), 120, 900) * np.exp(-t * 20) * 0.5
    return _norm((out + ring + body) * _env(len(t), 0.002, 0.25), 0.6)


def fan_whirr() -> np.ndarray:
    """Ceiling fan full speed: motor hum 100 Hz + harmonics, blade-pass 19 Hz (380 rpm x 3 blade) hawa ka whoosh, 8 s."""
    sec = 8.0
    t = _t(sec)
    hum = 0.25 * np.sin(2 * np.pi * 100 * t) + 0.12 * np.sin(2 * np.pi * 200 * t) + 0.05 * np.sin(2 * np.pi * 300 * t)
    bp = 0.55 + 0.45 * np.sin(2 * np.pi * 19 * t)
    air = _bandpass(_noise(sec), 90, 900) * bp * 0.9
    hiss = _bandpass(_noise(sec), 1500, 5000) * 0.08
    wob = 1 + 0.06 * np.sin(2 * np.pi * 0.7 * t)
    return _norm((hum * 0.5 + air + hiss) * wob * _env(len(t), 0.3, 0.4), 0.5)


def bolt_rattle() -> np.ndarray:
    """Dheela nut-bolt clamp me khadkhadata: chhote metallic tick, tez hote hue, 1.1 s."""
    sec = 1.1
    t = _t(sec)
    out = np.zeros_like(t)
    for k, t0 in enumerate((0.02, 0.16, 0.27, 0.37, 0.45, 0.52, 0.58, 0.64, 0.69, 0.74, 0.79, 0.84)):
        i = int(t0 * SR)
        out[i:] += _clank(t[: len(t) - i], 2100 + 140 * (k % 3), 70, 0.5 + 0.04 * k)
    return _norm(out * _env(len(t), 0.002, 0.2), 0.5)


def metal_snap() -> np.ndarray:
    """Rod/bolt ka tootna: tez crack + steel ring + neecha thump, 0.45 s."""
    t = _t(0.45)
    crack = _bandpass(_noise(0.45), 2500, 9000) * np.exp(-t * 220)
    ring = _clank(t, 1300, 45, 0.7)
    low = _bandpass(_noise(0.45), 90, 400) * np.exp(-t * 30) * 0.6
    return _norm((crack * 1.2 + ring + low) * _env(len(t), 0.0005, 0.15), 0.7)


def blade_twang() -> np.ndarray:
    """Patli chaadar wali blade ka takra ke mudna: wobble wali sheet-metal twang + hit + thud, 0.9 s."""
    sec = 0.9
    t = _t(sec)
    f = 420 * (1 - 0.25 * np.exp(-t * 9))
    ph = 2 * np.pi * np.cumsum(f) / SR
    sheet = (np.sin(ph) + 0.6 * np.sin(2.37 * ph) + 0.4 * np.sin(3.9 * ph)) * np.exp(-t * 7)
    hit = _bandpass(_noise(sec), 700, 6000) * np.exp(-t * 60)
    thud = _bandpass(_noise(sec), 80, 300) * np.exp(-t * 25) * 0.8
    return _norm((sheet * 0.6 + hit + thud) * _env(len(t), 0.001, 0.3), 0.65)


def night_room_amb() -> np.ndarray:
    """Raat ka kamra: halka room tone + khidki ke bahar jheengur, 9 s."""
    sec = 9.0
    t = _t(sec)
    tone = _bandpass(_noise(sec), 60, 300) * 0.25
    chirp = np.sin(2 * np.pi * 4300 * t) * (np.sin(2 * np.pi * 38 * t) > 0.2) * (np.sin(2 * np.pi * 1.7 * t) > 0.1) * 0.10
    chirp2 = np.sin(2 * np.pi * 3650 * t) * (np.sin(2 * np.pi * 31 * t + 1) > 0.3) * (np.sin(2 * np.pi * 1.1 * t + 2) > 0.3) * 0.06
    return _norm((tone + chirp + chirp2) * _env(len(t), 0.5, 0.6), 0.35)


def lift_hum() -> np.ndarray:
    """Chalti lift ka cabin: motor/VFD ki halki goonj 120 Hz + rail pe roller ki sarsarahat + ventilation, 8 s."""
    sec = 8.0
    t = _t(sec)
    hum = 0.22 * np.sin(2 * np.pi * 120 * t) + 0.10 * np.sin(2 * np.pi * 240 * t) + 0.05 * np.sin(2 * np.pi * 480 * t + 0.6 * np.sin(2 * np.pi * 3 * t))
    roll = _bandpass(_noise(sec), 180, 900) * (0.55 + 0.45 * np.sin(2 * np.pi * 2.3 * t)) * 0.35
    vent = _bandpass(_noise(sec), 1200, 4000) * 0.07
    return _norm((hum + roll + vent) * _env(len(t), 0.4, 0.5), 0.4)


def lift_ding() -> np.ndarray:
    """Lift ke manzil pe pahunchne ki do-sur ghanti, 1.2 s."""
    sec = 1.2
    t = _t(sec)
    out = np.zeros_like(t)
    for t0, f in ((0.0, 830.6), (0.28, 659.3)):
        i = int(t0 * SR)
        tt = t[: len(t) - i]
        out[i:] += (np.sin(2 * np.pi * f * tt) + 0.35 * np.sin(2 * np.pi * 2 * f * tt) + 0.12 * np.sin(2 * np.pi * 3.01 * f * tt)) * np.exp(-tt * 4.5)
    return _norm(out * _env(len(t), 0.002, 0.25), 0.5)


def cable_snap() -> np.ndarray:
    """Steel ke taar ka tootna: tez crack + taar ki girti hui twang (whip) + shaft me goonj, 1.3 s."""
    sec = 1.3
    t = _t(sec)
    crack = _bandpass(_noise(sec), 2000, 9500) * np.exp(-t * 160) * 1.3
    f = 950 * np.exp(-t * 2.6) + 140
    ph = 2 * np.pi * np.cumsum(f) / SR
    twang = (np.sin(ph) + 0.5 * np.sin(2.01 * ph) + 0.3 * np.sin(3.3 * ph)) * np.exp(-t * 4.2) * 0.8
    whip = _bandpass(_noise(sec), 500, 3000) * np.exp(-((t - 0.16) ** 2) / 0.004) * 0.7
    boom = _bandpass(_noise(sec), 50, 220) * np.exp(-t * 6) * 0.9
    return _norm((crack + twang + whip + boom) * _env(len(t), 0.0005, 0.3), 0.75)


def governor_spin() -> np.ndarray:
    """Overspeed governor: ghoomti pulley ki tez hoti whirr, phir vazan bahar khulne ka 'clack', 1.6 s."""
    sec = 1.6
    t = _t(sec)
    f = 90 + 520 * (t / sec) ** 1.6
    ph = 2 * np.pi * np.cumsum(f) / SR
    whirr = (np.sin(ph) + 0.4 * np.sin(2 * ph) + 0.2 * np.sin(3 * ph)) * (0.3 + 0.7 * t / sec)
    air = _bandpass(_noise(sec), 600, 3500) * (t / sec) ** 2 * 0.5
    out = (whirr * 0.5 + air) * (t < 1.32)
    i = int(1.32 * SR)
    out[i:] += _clank(t[: len(t) - i], 1700, 38, 1.4)
    return _norm(out * _env(len(t), 0.05, 0.12), 0.65)


def prop_plane() -> np.ndarray:
    """Do-engine propeller plane paas aata hua (1945 wala shot): 85 Hz engine + propeller ki thartharahat, awaaz badhti hui, 3.2 s."""
    sec = 3.2
    t = _t(sec)
    f = 82 * (1 + 0.10 * t / sec)
    ph = 2 * np.pi * np.cumsum(f) / SR
    eng = sum(w * np.sin(k * ph + 0.3 * k) for k, w in ((1, 1.0), (2, 0.7), (3, 0.45), (4, 0.3), (6, 0.15)))
    eng2 = sum(w * np.sin(k * ph * 1.013) for k, w in ((1, 0.8), (2, 0.5), (3, 0.3)))
    prop = _bandpass(_noise(sec), 200, 1800) * (0.6 + 0.4 * np.sin(2 * np.pi * 27 * t)) * 0.6
    gain = 0.12 + 0.88 * (t / sec) ** 2.2
    return _norm((eng + eng2 + prop) * gain * _env(len(t), 0.1, 0.08), 0.7)


def arc_crack() -> np.ndarray:
    """11 kV ka taar gaadi pe girte hi arc: tez crack + 100 Hz buzz ki sizzle + chingari ki chatak, 1.6 s."""
    sec = 1.6
    t = _t(sec)
    crack = _bandpass(_noise(sec), 1500, 9000) * np.exp(-t * 90) * 1.5
    buzz = (np.sign(np.sin(2 * np.pi * 100 * t)) * 0.5 + 0.5 * np.sin(2 * np.pi * 300 * t)) * np.exp(-t * 2.2) * 0.5
    siz = _bandpass(_noise(sec), 2500, 8000) * (0.5 + 0.5 * np.abs(np.sin(2 * np.pi * 100 * t))) * np.exp(-t * 2.0) * 0.6
    rng = np.random.default_rng(19)
    pops = np.zeros_like(t)
    for t0 in rng.uniform(0.05, 1.3, 14):
        i = int(t0 * SR)
        pops[i:] += _bandpass(_noise(sec), 3000, 9000)[: len(t) - i] * np.exp(-t[: len(t) - i] * 120) * 0.5
    boom = _bandpass(_noise(sec), 40, 160) * np.exp(-t * 9) * 0.8
    return _norm((crack + buzz + siz + pops + boom) * _env(len(t), 0.0005, 0.25), 0.75)


def car_door() -> np.ndarray:
    """Car ka darwaza khulne ka latch click + halka creak, 0.9 s."""
    sec = 0.9
    t = _t(sec)
    click = _clank(t, 2600, 70, 0.9) + _clank(t, 900, 45, 0.5)
    i = int(0.12 * SR)
    creak = np.zeros_like(t)
    f = 420 + 60 * np.sin(2 * np.pi * 7 * t[: len(t) - i])
    creak[i:] = _saw(f, t[: len(t) - i], 8) * np.exp(-t[: len(t) - i] * 5) * 0.12
    thump = _bandpass(_noise(sec), 60, 240) * np.exp(-t * 18) * 0.7
    return _norm((click + creak + thump) * _env(len(t), 0.001, 0.2), 0.55)


def foot_shuffle() -> np.ndarray:
    """Joote ghiste hue (shuffle) sadak pe: 6 chhote ghisne, 2.4 s."""
    sec = 2.4
    t = _t(sec)
    out = np.zeros_like(t)
    for k in range(6):
        t0 = 0.1 + k * 0.38
        i = int(t0 * SR)
        n = int(0.26 * SR)
        seg = _bandpass(_noise(0.26), 700, 5000) * np.hanning(n) * (0.8 + 0.2 * (k % 2))
        out[i : i + n] += seg[: max(0, min(n, len(t) - i))]
    return _norm(out * _env(len(t), 0.02, 0.2), 0.5)


def phone_dial() -> np.ndarray:
    """Phone pe call lagane ke 3 dial beeps + ek ring-back tone, 2.2 s."""
    sec = 2.2
    t = _t(sec)
    out = np.zeros_like(t)
    for k, (f1, f2) in enumerate(((697, 1209), (770, 1336), (852, 1477))):
        i = int(k * 0.18 * SR)
        n = int(0.11 * SR)
        tt = t[:n]
        out[i : i + n] += (np.sin(2 * np.pi * f1 * tt) + np.sin(2 * np.pi * f2 * tt)) * 0.25 * np.hanning(n)
    i = int(0.9 * SR)
    tt = t[: len(t) - i]
    ring = (np.sin(2 * np.pi * 400 * tt) + np.sin(2 * np.pi * 450 * tt)) * 0.22 * (tt < 1.0)
    out[i:] += ring * _env(len(tt), 0.01, 0.05)
    return _norm(out, 0.45)


def heli_chop() -> np.ndarray:
    """Helicopter paas se hover karta hua: rotor blade-pass ~13 Hz ka 'thwop' + turbine ki seeti, 5 s."""
    sec = 5.0
    t = _t(sec)
    bp = np.clip(np.sin(2 * np.pi * 13 * t), 0, 1) ** 3
    thwop = _bandpass(_noise(sec), 60, 520) * (0.25 + 1.6 * bp)
    body = 0.22 * np.sin(2 * np.pi * 52 * t) * (0.6 + 0.4 * bp)
    whine = (0.05 * np.sin(2 * np.pi * 2350 * t) + 0.03 * np.sin(2 * np.pi * 4700 * t)) * (1 + 0.1 * np.sin(2 * np.pi * 0.6 * t))
    air = _bandpass(_noise(sec), 900, 3800) * 0.06 * (0.6 + 0.4 * bp)
    swell = 0.55 + 0.45 * np.sin(np.pi * t / sec)
    return _norm((thwop + body + whine + air) * swell * _env(len(t), 0.5, 0.9), 0.6)


def hydraulic_whine() -> np.ndarray:
    """Hydraulic power pack + cylinder ka dheere phailna: pump ki bhinbhinahat (pitch load ke saath chadhti) + tel ka hiss, 4.5 s."""
    sec = 4.5
    t = _t(sec)
    f = 185 + 40 * np.clip(t / 1.2, 0, 1) + 6 * np.sin(2 * np.pi * 0.8 * t)
    ph = 2 * np.pi * np.cumsum(f) / SR
    pump = 0.5 * np.sin(ph) + 0.28 * np.sin(2 * ph) + 0.16 * np.sin(3 * ph) + 0.1 * np.sin(5.02 * ph)
    rip = 1 + 0.12 * np.sin(2 * np.pi * 47 * t)
    hiss = _bandpass(_noise(sec), 2200, 7000) * 0.07
    strain = _bandpass(_noise(sec), 120, 420) * 0.25 * (0.5 + 0.5 * np.sin(2 * np.pi * 0.45 * t))
    return _norm((pump * rip * 0.6 + hiss + strain) * _env(len(t), 0.25, 0.6), 0.5)


def impact_wrench() -> np.ndarray:
    """Impact wrench se bada bolt kholna/kasna: tez 'rrrat-tat-tat' hammering + motor, do burst, 1.5 s."""
    sec = 1.5
    t = _t(sec)
    out = np.zeros_like(t)
    for b0, b1, rate in ((0.03, 0.62, 31.0), (0.82, 1.38, 27.0)):
        k = 0
        while b0 + k / rate < b1:
            i = int((b0 + k / rate) * SR)
            tt = t[: len(t) - i]
            out[i:] += (_bandpass(_noise(len(tt) / SR + 0.001)[: len(tt)], 900, 6500) * np.exp(-tt * 190) * 0.9
                        + np.sin(2 * np.pi * (1650 + 60 * (k % 3)) * tt) * np.exp(-tt * 120) * 0.35)
            k += 1
        seg = (t >= b0) & (t <= b1)
        out += seg * 0.14 * np.sin(2 * np.pi * 320 * t) * (1 + 0.3 * np.sin(2 * np.pi * rate * t))
    return _norm(out * _env(len(t), 0.002, 0.08), 0.6)


def crane_motor() -> np.ndarray:
    """Tower crane ka hoist winch chalta hua: electric motor ki goonj + gearbox + rassi drum pe, 6 s."""
    sec = 6.0
    t = _t(sec)
    f = 96 + 10 * np.clip(t / 0.8, 0, 1)
    ph = 2 * np.pi * np.cumsum(f) / SR
    motor = 0.4 * np.sin(ph) + 0.22 * np.sin(2 * ph) + 0.12 * np.sin(4 * ph) + 0.06 * np.sin(6 * ph)
    gear = _bandpass(_noise(sec), 500, 1900) * 0.18 * (0.7 + 0.3 * np.sin(2 * np.pi * 23 * t))
    rope = _bandpass(_noise(sec), 2500, 6000) * 0.03 * (0.5 + 0.5 * np.sin(2 * np.pi * 3.1 * t))
    return _norm((motor + gear + rope) * _env(len(t), 0.4, 0.8), 0.42)


def hoist_rattle() -> np.ndarray:
    """Construction hoist (mazdoor lift): jaali ka gate khadakta band + rack-pinion motor neeche jaata, 3.2 s."""
    sec = 3.2
    t = _t(sec)
    out = np.zeros_like(t)
    for t0, f, a in ((0.05, 780, 0.8), (0.19, 1120, 0.5), (0.31, 640, 0.9), (0.42, 1500, 0.35)):
        i = int(t0 * SR)
        out[i:] += _clank(t[: len(t) - i], f, 26, a)
    go = np.clip((t - 0.7) / 0.5, 0, 1)
    f = 70 + 38 * go
    ph = 2 * np.pi * np.cumsum(f) / SR
    motor = (0.35 * np.sin(ph) + 0.2 * np.sin(2 * ph) + 0.1 * np.sin(3 * ph)) * go
    rack = _bandpass(_noise(sec), 700, 2600) * 0.2 * go * (0.6 + 0.4 * np.sin(2 * np.pi * 17 * t))
    return _norm((out + motor + rack) * _env(len(t), 0.002, 0.7), 0.5)


SOUNDS = {
    "heli_chop": heli_chop, "hydraulic_whine": hydraulic_whine, "impact_wrench": impact_wrench, "crane_motor": crane_motor,
    "hoist_rattle": hoist_rattle,
    "arc_crack": arc_crack, "car_door": car_door, "foot_shuffle": foot_shuffle, "phone_dial": phone_dial,
    "lift_hum": lift_hum, "lift_ding": lift_ding, "cable_snap": cable_snap, "governor_spin": governor_spin, "prop_plane": prop_plane,
    "fan_whirr": fan_whirr, "bolt_rattle": bolt_rattle, "metal_snap": metal_snap, "blade_twang": blade_twang, "night_room_amb": night_room_amb,
    "roof_wind": roof_wind, "land_thud": land_thud,
    "steel_groan": steel_groan, "girder_crash": girder_crash, "wind_howl": wind_howl,
    "quake_rumble": quake_rumble, "stone_crack": stone_crack, "stone_impact": stone_impact, "flood_rush": flood_rush,
    "insect_swarm": insect_swarm, "brush_scrub": brush_scrub, "calendar_flip": calendar_flip,
    "sat_ping": sat_ping, "signal_loss": signal_loss, "clock_tick": clock_tick, "desync_warble": desync_warble,
    "fire_crackle": fire_crackle, "gas_jet": gas_jet, "fuse_melt": fuse_melt, "cng_blast": cng_blast,
    "pa_chime": pa_chime, "vb_horn": vb_horn, "air_dump": air_dump, "brake_clamp": brake_clamp, "brake_squeal": brake_squeal,
    "brake_release": brake_release, "wagon_clank": wagon_clank,
    "station_amb": station_amb, "hs_whoosh": hs_whoosh, "emu_horn": emu_horn, "pantograph_zap": pantograph_zap,
    "wheel_drop": wheel_drop, "crowd_murmur": crowd_murmur, "door_hiss": door_hiss,
    "rocket_launch": rocket_launch, "chakri_whirr": chakri_whirr, "sim_accent": sim_accent, "spin_cue": spin_cue,
    "tonal_rise": tonal_rise, "label_tick": label_tick, "night_wind": night_wind,
    "diwali_amb": diwali_amb, "fuse_sizzle": fuse_sizzle, "fountain_sparkle": fountain_sparkle,
    "spark_crackle": spark_crackle, "pressure_rise": pressure_rise, "clay_burst": clay_burst, "water_jet": water_jet,
    "roadside_amb": roadside_amb, "lab_amb": lab_amb, "glass_crack": glass_crack, "impact_soft": impact_soft,
    "glass_shatter": glass_shatter, "fragments_settle": fragments_settle, "layer_slide": layer_slide, "scale_shift": scale_shift,
    "heat_air": heat_air,
    "bathroom_amb": bathroom_amb, "relay_click": relay_click, "element_hum": element_hum, "contact_buzz": contact_buzz,
    "gauge_tick": gauge_tick, "low_drone": low_drone, "metal_creak": metal_creak, "heartbeat_low": heartbeat_low,
    "steam_hiss": steam_hiss, "bass_drop": bass_drop, "rupture_boom": rupture_boom, "steam_roar": steam_roar,
    "tile_clatter": tile_clatter, "gas_hiss": gas_hiss, "electric_buzz": electric_buzz,
    "rooftop_amb": rooftop_amb, "optic_shift": optic_shift, "photon_tick": photon_tick, "carrier_reveal": carrier_reveal,
    "inverter_hum": inverter_hum, "soft_resolve": soft_resolve,
    "ev_traffic": ev_traffic, "connector_latch": connector_latch, "garage_amb": garage_amb, "workshop_amb": workshop_amb,
    "forecourt_amb": forecourt_amb, "fuel_flow": fuel_flow, "nozzle_click": nozzle_click, "air_hiss": air_hiss,
    "liquid_rise": liquid_rise, "diaphragm_move": diaphragm_move, "latch_release": latch_release, "valve_close": valve_close,
    "splash_small": splash_small, "assemble_set": assemble_set,
    "space_amb": space_amb, "space_bed": space_bed, "mech_release": mech_release, "sep_thump": sep_thump,
    "reentry_rumble": reentry_rumble, "mortar_pop": mortar_pop, "chute_deploy": chute_deploy, "canopy_fill": canopy_fill,
    "descent_wind": descent_wind, "splash": splash, "ocean_amb": ocean_amb,
    "power_click": power_click, "relay_trip": relay_trip, "power_down": power_down, "power_up": power_up,
    "cine_rise": cine_rise, "city_amb": city_amb, "horn": horn, "monitor_beep": monitor_beep,
    "generator": generator, "train_amb": train_amb, "train_brake": train_brake, "bg_drone": bg_drone,
    "rivet_hammer": rivet_hammer, "metal_slide": metal_slide, "steel_ring": steel_ring, "river_amb": river_amb, "whoosh": whoosh,
    "server_amb": server_amb, "key_taps": key_taps, "ui_blip": ui_blip, "connector_click": connector_click,
    "transformer_hum": transformer_hum, "coolant_flow": coolant_flow, "air_rush": air_rush, "cine_impact": cine_impact,
}


def write_wav(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1)
    data = (x * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data)


def generate(out_dir: Path) -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    lic_p = out_dir / "licenses.json"
    lic = json.loads(lic_p.read_text(encoding="utf-8")) if lic_p.exists() else {}
    made = []
    for name, fn in SOUNDS.items():
        p = out_dir / f"{name}.wav"
        write_wav(p, fn())
        lic[p.name] = {"source": "procedural (studio/sfxgen.py, numpy)", "license": "own", "attribution": ""}
        made.append(p.name)
    lic_p.write_text(json.dumps(lic, ensure_ascii=False, indent=2), encoding="utf-8")
    return made


if __name__ == "__main__":
    from .config import STORIES_DIR, DIRS
    slug = sys.argv[1] if len(sys.argv) > 1 else sys.exit("use: python -m studio.sfxgen <slug>")
    d = STORIES_DIR / slug / DIRS["sfx"]
    print("\n".join(generate(d)))
    print("->", d)
