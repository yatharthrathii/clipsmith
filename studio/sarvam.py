"""Sarvam AI client: Bulbul TTS + Saarika STT (TTS line ko wapas sun ke galat bole shabd pakadna).

Key: .env me SARVAM_API_KEY. API: POST https://api.sarvam.ai/text-to-speech (2,500 chars/request).
Response: {"audios": ["<base64 wav>"]}.
"""
from __future__ import annotations

import base64
from pathlib import Path

import requests

from .config import env

URL = "https://api.sarvam.ai/text-to-speech"
MODEL = env("SARVAM_MODEL", "bulbul:v3")
MAX_CHARS = 2500


def configured() -> bool:
    return bool(env("SARVAM_API_KEY"))


def synthesize(text: str, out_wav: Path, speaker: str = "priya", language: str = "hi-IN",
               pace: float = 1.0, pitch: float = 0.0, loudness: float = 1.2, temperature: float = 0.6,
               preprocessing: bool = True) -> Path:
    """bulbul:v3: pitch/loudness nahi, temperature (0.01-1.0) = expressiveness. v2: pitch/loudness."""
    key = env("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("SARVAM_API_KEY .env me nahi hai.")
    text = text.strip()
    if len(text) > MAX_CHARS:
        raise ValueError(f"Text {len(text)} chars, limit {MAX_CHARS}.")
    body = {
        "text": text,
        "target_language_code": language,
        "speaker": speaker,
        "model": MODEL,
        "pace": pace,
        "speech_sample_rate": 22050,
        "enable_preprocessing": preprocessing,
    }
    if MODEL.startswith("bulbul:v3"):
        body["temperature"] = temperature
    else:
        body["pitch"], body["loudness"] = pitch, loudness
    r = requests.post(URL, json=body, headers={"api-subscription-key": key,
                                               "Content-Type": "application/json"}, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Sarvam {r.status_code}: {r.text[:400]}")
    data = r.json()
    audios = data.get("audios") or []
    if not audios:
        raise RuntimeError(f"Sarvam ne audio nahi diya: {str(data)[:300]}")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    out_wav.write_bytes(base64.b64decode(audios[0]))
    return out_wav


STT_URL = "https://api.sarvam.ai/speech-to-text"
STT_MODEL = env("SARVAM_STT_MODEL", "saarika:v2.5")


def transcribe(audio: Path, language: str = "hi-IN") -> str:
    """Audio file -> jo suna gaya (Devanagari). Kisi bhi provider ki line jaanchne ke liye."""
    key = env("SARVAM_API_KEY")
    if not key:
        raise RuntimeError("SARVAM_API_KEY .env me nahi hai (STT Sarvam se hota hai).")
    with open(audio, "rb") as fh:
        r = requests.post(STT_URL, headers={"api-subscription-key": key},
                          files={"file": (Path(audio).name, fh, "audio/mpeg")},
                          data={"model": STT_MODEL, "language_code": language}, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"Sarvam STT {r.status_code}: {r.text[:300]}")
    return (r.json().get("transcript") or "").strip()
