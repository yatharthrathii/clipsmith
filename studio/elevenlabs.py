"""ElevenLabs TTS client (Sarvam ke saath doosra provider; chunav story.json / part / CLI se).

Key: .env me ELEVENLABS_API_KEY. Optional: ELEVENLABS_MODEL (default eleven_v4), ELEVENLABS_VOICE (default voice).
API: POST https://api.elevenlabs.io/v1/text-to-speech/{voice_id}?output_format=mp3_44100_128  -> mp3 bytes.
Kharcha: asli credit har jawab ke `character-cost` header se (Nov 2026, Hindi: v4 ~0.4 credit/akshar, v4_turbo ~0.2);
seekha hua rate .cache/elevenlabs_rates.json me, usi se agla anumaan (preflight) banta hai.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import requests

from .config import CACHE_DIR, env

BASE = (env("ELEVENLABS_BASE", "https://api.elevenlabs.io") or "").rstrip("/")
MODEL = env("ELEVENLABS_MODEL", "eleven_v4")
NO_LANGUAGE_CODE = ("eleven_multilingual_v2",)      # docs: language_code in models pe supported nahi
SPEED_RANGE = (0.7, 1.2)                            # isse bahar ki raftaar ke liye Voice.tempo (ffmpeg) use karo
HALF_COST = ("turbo", "flash", "conversational")    # in models pe aadha kharcha
RATE_CACHE = CACHE_DIR / "elevenlabs_rates.json"    # {model: {"chars": n, "credits": n}} asli kharche se
VOICE_CACHE = CACHE_DIR / "elevenlabs_voices.json"
_ID_RE = re.compile(r"^[A-Za-z0-9]{20}$")


def configured() -> bool:
    return bool(env("ELEVENLABS_API_KEY"))


def _headers() -> dict:
    key = (env("ELEVENLABS_API_KEY") or "").strip()
    if not key:
        raise RuntimeError("ELEVENLABS_API_KEY .env me nahi hai.")
    return {"xi-api-key": key}


def _err(r: requests.Response) -> str:
    try:
        d = r.json().get("detail")
        if isinstance(d, dict):
            return f"ElevenLabs {r.status_code} {d.get('status', '')}: {d.get('message', '')}"[:400]
        return f"ElevenLabs {r.status_code}: {str(d)[:300]}"
    except ValueError:
        return f"ElevenLabs {r.status_code}: {r.text[:300]}"


def _rates() -> dict:
    try:
        return json.loads(RATE_CACHE.read_text(encoding="utf-8")) if RATE_CACHE.exists() else {}
    except ValueError:
        return {}


def _learn_rate(model: str, chars: int, credits: int) -> None:
    d = _rates()
    e = d.setdefault(model, {"chars": 0, "credits": 0})
    e["chars"] += chars
    e["credits"] += credits
    try:
        RATE_CACHE.write_text(json.dumps(d, indent=1), encoding="utf-8")
    except OSError:
        pass


def credit_cost(text: str, model: str | None = None) -> int:
    """Anumaan: is text pe kitne credit lagenge (pehle ke asli kharche se; data na ho to 1 ya 0.5 / akshar)."""
    model = model or MODEL or ""
    e = _rates().get(model)
    if e and e.get("chars", 0) >= 10:
        k = e["credits"] / e["chars"]
    else:
        k = 0.5 if any(x in model.lower() for x in HALF_COST) else 1.0
    return int(round(len(text) * k + 0.5))


# ---------------------------------------------------------------- account

def subscription() -> dict | None:
    """{"tier", "used", "limit", "left"} ya None (key ke paas permission na ho / network)."""
    try:
        r = requests.get(BASE + "/v1/user/subscription", headers=_headers(), timeout=30)
    except (requests.RequestException, RuntimeError):
        return None
    if r.status_code != 200:
        return None
    d = r.json()
    used, limit = int(d.get("character_count") or 0), int(d.get("character_limit") or 0)
    return {"tier": d.get("tier"), "used": used, "limit": limit, "left": max(0, limit - used),
            "reset_unix": d.get("next_character_count_reset_unix")}


def voices(refresh: bool = False, max_age: float = 86400.0) -> list[dict]:
    """Account ki 'My Voices' (id, name, category, gender, language, use_case). 24 ghante cache."""
    if not refresh and VOICE_CACHE.exists() and time.time() - VOICE_CACHE.stat().st_mtime < max_age:
        try:
            return json.loads(VOICE_CACHE.read_text(encoding="utf-8"))
        except ValueError:
            pass
    out, token = [], None
    for _ in range(10):
        params = {"page_size": 100}
        if token:
            params["next_page_token"] = token
        r = requests.get(BASE + "/v2/voices", headers=_headers(), params=params, timeout=30)
        if r.status_code != 200:
            raise RuntimeError(_err(r))
        d = r.json()
        for v in d.get("voices", []):
            lab = v.get("labels") or {}
            out.append({"id": v["voice_id"], "name": v.get("name", ""), "category": v.get("category"),
                        "gender": lab.get("gender"), "age": lab.get("age"), "accent": lab.get("accent"),
                        "language": lab.get("language"), "use_case": lab.get("use_case"),
                        "hindi": lab.get("language") == "hi" or any(
                            x.get("language") == "hi" for x in (v.get("verified_languages") or []))})
        token = d.get("next_page_token")
        if not d.get("has_more") or not token:
            break
    try:
        VOICE_CACHE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return out


def resolve_voice(speaker: str | None) -> tuple[str, str]:
    """Naam ya voice_id -> (voice_id, naam). Naam = poora naam, ya pehla shabd ('Shrey' != 'Shreya')."""
    speaker = (speaker or env("ELEVENLABS_VOICE") or "").strip()
    if not speaker:
        raise RuntimeError("ElevenLabs voice nahi chuni: story.json me voice.speaker (naam ya voice_id) do, "
                           "ya .env me ELEVENLABS_VOICE. List: python -m studio voice voices")
    if _ID_RE.match(speaker):
        return speaker, speaker
    q = speaker.lower()
    for attempt in (False, True):
        vs = voices(refresh=attempt)
        exact = [v for v in vs if v["name"].lower() == q]
        first = [v for v in vs if re.split(r"[\s\-–,]+", v["name"].lower())[0] == q]
        part = [v for v in vs if q in v["name"].lower()]
        for hits in (exact, first, part):
            if len(hits) == 1:
                return hits[0]["id"], hits[0]["name"]
            if len(hits) > 1:
                raise RuntimeError(f"ElevenLabs voice '{speaker}' ek se zyada se milti hai: "
                                   + ", ".join(h["name"] for h in hits[:6]) + ". Poora naam ya voice_id do.")
    raise RuntimeError(f"ElevenLabs voice '{speaker}' account ki My Voices me nahi mili. "
                       "List: python -m studio voice voices")


# ---------------------------------------------------------------- TTS

def synthesize(text: str, out_mp3: Path, speaker: str | None = None, model: str | None = None,
               language: str = "hi-IN", speed: float = 1.0, stability: float | None = None,
               similarity: float | None = None, style: float | None = None, seed: int | None = None,
               previous_text: str | None = None, next_text: str | None = None) -> dict:
    """Ek line -> mp3. Return {"voice_id", "voice", "model", "chars", "speed", "credits"}.

    previous_text / next_text = aas-paas ki lines (bola nahi jaata, sirf lehja jodne ke liye).
    """
    headers = {**_headers(), "Content-Type": "application/json", "Accept": "audio/mpeg"}
    text = text.strip()
    model = model or MODEL
    vid, vname = resolve_voice(speaker)
    spd = min(SPEED_RANGE[1], max(SPEED_RANGE[0], float(speed or 1.0)))
    vs: dict = {"speed": round(spd, 3)}
    if stability is not None:
        vs["stability"] = stability
    if similarity is not None:
        vs["similarity_boost"] = similarity
    if style is not None:
        vs["style"] = style
    body: dict = {"text": text, "model_id": model, "voice_settings": vs}
    if language and model not in NO_LANGUAGE_CODE:
        body["language_code"] = language.split("-")[0].lower()
    if seed is not None:
        body["seed"] = int(seed)
    if previous_text:
        body["previous_text"] = previous_text[-600:]
    if next_text:
        body["next_text"] = next_text[:600]
    url = f"{BASE}/v1/text-to-speech/{vid}"
    r = None
    for attempt in range(3):
        r = requests.post(url, params={"output_format": "mp3_44100_128"}, json=body, headers=headers, timeout=180)
        if r.status_code == 200:
            break
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(3 * (attempt + 1))
            continue
        raise RuntimeError(_err(r))
    if not r.content or len(r.content) < 500:
        raise RuntimeError("ElevenLabs ne audio nahi diya (khaali jawab).")
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    out_mp3.write_bytes(r.content)
    try:
        credits = int(r.headers.get("character-cost", ""))
        _learn_rate(model, len(text), credits)
    except ValueError:
        credits = None
    return {"voice_id": vid, "voice": vname, "model": model, "chars": len(text), "speed": vs["speed"],
            "credits": credits, "request_id": r.headers.get("request-id")}
