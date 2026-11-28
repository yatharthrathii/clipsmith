"""Kinetic captions ke liye word timing: awaaz ke envelope se syllable onsets (koi STT nahi).

Sarvam ka sync STT word timestamps nahi deta (sirf batch API), aur caption ke shabd (Latin screen text) bole gaye
shabdon (Hindi) se waise bhi 1:1 nahi hote. Isliye: voice file ka RMS envelope -> onsets (awaaz ke "dhakke") ->
caption ke k shabd un onsets pe baant do. Natija: shabd awaaz ki taal pe pop hote hain.

Cache: 03-voice/partNN/onsets.json {seg_id: {"sig": "<size>-<mtime>", "onsets": [...], "speech": [t0, t1]}}.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from .config import ffmpeg_exe

SR = 16000
HOP = 160          # 10 ms


def _pcm(path: Path) -> np.ndarray:
    r = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                       capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def onsets(path: Path, min_gap: float = 0.09) -> tuple[list[float], tuple[float, float]]:
    """Syllable-ish onsets (sec) + speech span (pehli/aakhri awaaz)."""
    x = _pcm(path)
    if x.size < HOP * 4:
        return [], (0.0, 0.0)
    n = x.size // HOP
    frames = x[: n * HOP].reshape(n, HOP)
    env = np.sqrt((frames ** 2).mean(axis=1))
    k = np.array([0.15, 0.2, 0.3, 0.2, 0.15])
    env = np.convolve(env, k, mode="same")
    mx = float(env.max()) or 1.0
    env = env / mx
    speech = np.where(env > 0.08)[0]
    span = (float(speech[0] * HOP / SR), float((speech[-1] + 1) * HOP / SR)) if speech.size else (0.0, n * HOP / SR)
    d = np.diff(env, prepend=env[0])
    out: list[float] = []
    gap = int(min_gap * SR / HOP)
    last = -gap
    for i in range(1, n - 1):
        # rising edge: diff peak, awaaz kaafi tez, pichhle onset se gap
        if d[i] > 0.035 and d[i] >= d[i - 1] and d[i] >= d[i + 1] and env[i + 1] > 0.18 and i - last >= gap:
            out.append(float(i * HOP / SR))
            last = i
    return out, span


def load_onsets(voice_dir: Path, seg_id: str, voice: Path) -> tuple[list[float], tuple[float, float]]:
    cache = voice_dir / "onsets.json"
    data = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    st = voice.stat()
    sig = f"{st.st_size}-{int(st.st_mtime)}"
    ent = data.get(seg_id)
    if ent and ent.get("sig") == sig:
        return list(ent["onsets"]), tuple(ent["speech"])
    on, span = onsets(voice)
    data[seg_id] = {"sig": sig, "onsets": [round(t, 3) for t in on], "speech": [round(span[0], 3), round(span[1], 3)]}
    try:
        cache.write_text(json.dumps(data, indent=1), encoding="utf-8")
    except OSError:
        pass
    return on, span


def word_times(n_words: int, on: list[float], span: tuple[float, float], speak: float) -> list[float]:
    """k shabdon ke start times (sec, voice file ke shuru se). Onsets kam pade to speech span par barabar baant do."""
    if n_words <= 0:
        return []
    t0, t1 = span if span[1] > span[0] + 0.2 else (0.0, max(speak, 0.5))
    if len(on) >= n_words and n_words > 1:
        # onsets ko n_words bins me: har shabd apne bin ka pehla onset (taal pe)
        idx = [round(i * len(on) / n_words) for i in range(n_words)]
        times = [on[min(j, len(on) - 1)] for j in idx]
    else:
        times = [t0 + (t1 - t0) * i / n_words for i in range(n_words)]
    # monotonic + min spacing 0.12 s, aur aakhri shabd speech end se pehle
    fixed = []
    for i, t in enumerate(times):
        if fixed and t < fixed[-1] + 0.12:
            t = fixed[-1] + 0.12
        fixed.append(t)
    return fixed
