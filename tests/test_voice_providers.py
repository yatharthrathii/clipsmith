"""Do TTS providers (Sarvam + ElevenLabs): awaaz ka chunav, takes, compare/use, pace ka niyam. Koi asli API call nahi."""
from __future__ import annotations

import subprocess
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402

from studio import audio, elevenlabs, policy, sarvam  # noqa: E402
from studio.config import ffmpeg_exe  # noqa: E402
from studio.script_parser import build_part  # noqa: E402
from studio.story import Character, Story  # noqa: E402

SCRIPT = """TITLE: Test
NEW: naya
HOOK: hook

[SHOT clip] shot one | motion: x
पहली लाइन यहाँ है। {pace=0.9}
दूसरी लाइन भी है।
VILLAIN: "तीसरी लाइन।"
"""


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    from studio import config, story as story_mod
    monkeypatch.setattr(story_mod, "STORIES_DIR", tmp_path)
    monkeypatch.setattr(config, "STORIES_DIR", tmp_path)
    monkeypatch.setattr(elevenlabs, "RATE_CACHE", tmp_path / "rates.json")


@pytest.fixture
def calls(monkeypatch):
    """Nakli providers: Sarvam wav likhta hai, ElevenLabs mp3; har call darj hoti hai."""
    log: list[dict] = []

    def fake_sarvam(text, out, **kw):
        log.append({"p": "sarvam", "text": text, **kw})
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
            w.writeframes(b"\x10\x20" * 11025)
        return out

    def fake_eleven(text, out, **kw):
        log.append({"p": "elevenlabs", "text": text, **kw})
        subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "sine=frequency=300:duration=0.8",
                        "-c:a", "libmp3lame", str(out)], check=True)
        return {"voice_id": "v" * 20, "voice": kw.get("speaker") or "Def", "model": kw.get("model") or "eleven_v4",
                "chars": len(text), "speed": kw.get("speed"), "credits": 5}

    monkeypatch.setattr(sarvam, "synthesize", fake_sarvam)
    monkeypatch.setattr(sarvam, "configured", lambda: True)
    monkeypatch.setattr(elevenlabs, "synthesize", fake_eleven)
    monkeypatch.setattr(elevenlabs, "configured", lambda: True)
    monkeypatch.setattr(elevenlabs, "subscription", lambda: {"tier": "t", "used": 0, "limit": 9999, "left": 9999})
    return log


def story() -> Story:
    st = Story(slug="t", title="T", narrator="hero", kind="explainer", genre="explainer", ai_visuals=False)
    st.characters["hero"] = Character(
        name="Hero", aliases=["hero"], voice={"source": "sarvam", "speaker": "shubh", "pace": 1.2},
        voices={"elevenlabs": {"source": "elevenlabs", "speaker": "Shrey", "pace": 1.1, "tempo": 1.0}})
    st.characters["villain"] = Character(name="Villain", aliases=["villain"], voice={"source": "human"})
    st.ensure_dirs()
    return st


def setup():
    st = story()
    return st, build_part(st, 1, SCRIPT)


def test_resolve_voice():
    st, p = setup()
    l1, l3 = p.seg("l1"), p.seg("l3")
    assert audio.resolve_voice(st, p, l1)[0] == "sarvam"
    lab, v = audio.resolve_voice(st, p, l1, "elevenlabs")
    assert (lab, v.source, v.speaker) == ("elevenlabs", "elevenlabs", "Shrey")
    lab, v = audio.resolve_voice(st, p, l1, "elevenlabs:Krishna:eleven_v4_turbo")
    assert lab == "elevenlabs-krishna-eleven-v4-turbo" and v.speaker == "Krishna" and v.model == "eleven_v4_turbo"
    assert audio.resolve_voice(st, p, l3, "elevenlabs")[1].source == "human"      # insaan ki awaaz TTS nahi banti
    p.voice = "elevenlabs"                                                        # script header VOICE:
    assert audio.resolve_voice(st, p, l1)[0] == "elevenlabs"
    assert audio.resolve_voice(st, p, l1, "sarvam")[0] == "sarvam"                # spec part.voice se upar
    assert audio.voice_names(st) == ["sarvam", "elevenlabs"]


def test_default_tts_then_switch_and_back(calls):
    st, p = setup()
    assert [s.id for s in audio.tts_plan(st, p)] == ["l1", "l2"]                  # villain (human) plan me nahi
    r = audio.tts_generate(st, p)
    assert r["generated"] == ["l1", "l2"] and not r["errors"]
    assert audio.load_manifest(st, 1)["l1"]["take"] == "sarvam"
    assert audio.tts_plan(st, p) == []                                            # sab ready: apne aap kuch nahi badalta
    assert calls[0]["pace"] == 0.9 and calls[1]["pace"] == 1.2                    # {pace=} apni awaaz pe lagta hai

    # doosri awaaz maango: poora part badle, purani awaaz takes me bache
    assert [s.id for s in audio.tts_plan(st, p, "elevenlabs")] == ["l1", "l2"]
    r = audio.tts_generate(st, p, spec="elevenlabs")
    assert r["generated"] == ["l1", "l2"] and r["credits"] == 10
    m = audio.load_manifest(st, 1)
    assert m["l1"]["source"] == "elevenlabs" and m["l1"]["take"] == "elevenlabs"
    assert audio.take_path(st, 1, "l1", "sarvam").exists() and audio.take_path(st, 1, "l1", "elevenlabs").exists()
    el = [c for c in calls if c["p"] == "elevenlabs"]
    assert el[0]["speed"] == 1.1                                                  # Sarvam ke {pace=0.9} ka asar nahi
    assert el[0]["previous_text"] is None and el[0]["next_text"].startswith("दूसरी")
    assert audio.tts_plan(st, p, "elevenlabs") == []

    # wapas Sarvam: koi nayi API call nahi
    n = len(calls)
    rep = audio.use_take(st, p, "sarvam")
    assert rep["installed"] == ["l1", "l2"] and len(calls) == n
    assert audio.load_manifest(st, 1)["l2"]["source"] == "sarvam"
    st2 = audio.voice_status(st, p)
    assert st2["narrator_tts"] == 2 and {t["label"] for t in st2["rows"][0]["takes"]} == {"sarvam", "elevenlabs"}


def test_compare_does_not_touch_installed(calls):
    st, p = setup()
    audio.tts_generate(st, p)
    before = audio.find_voice(st, 1, "l1").read_bytes()
    rep = audio.compare(st, p, only="l1")
    assert [(r["take"], r["how"]) for r in rep["rows"]] == [("sarvam", "cached"), ("elevenlabs", "generated")]
    assert audio.find_voice(st, 1, "l1").read_bytes() == before
    assert audio.load_manifest(st, 1)["l1"]["source"] == "sarvam"
    n = len(calls)
    assert audio.compare(st, p, only="l1")["rows"][1]["how"] == "cached" and len(calls) == n   # dobara = credit nahi
    audio.compare(st, p, only="l1", specs=["elevenlabs:Krishna"])
    assert audio.take_path(st, 1, "l1", "elevenlabs-krishna").exists()


def test_human_recording_never_overwritten(calls):
    st, p = setup()
    mine = audio.voice_dir(st, 1) / "l1.wav"
    mine.write_bytes(b"RIFFmine")
    assert [s.id for s in audio.tts_plan(st, p, "elevenlabs", force=True)] == ["l2"]
    audio.tts_generate(st, p, spec="elevenlabs", force=True)
    assert mine.read_bytes() == b"RIFFmine" and audio.voice_status(st, p)["narrator_done"] == 1


def test_credit_preflight_blocks(calls, monkeypatch):
    st, p = setup()
    monkeypatch.setattr(elevenlabs, "subscription", lambda: {"tier": "starter", "used": 0, "limit": 5, "left": 5})
    r = audio.tts_generate(st, p, spec="elevenlabs")
    assert r["errors"] and "credit kam" in r["errors"][0] and not calls


def test_voice_header_and_policy(calls):
    st = story()
    p = build_part(st, 1, "VOICE: elevenlabs\n" + SCRIPT)
    assert p.voice == "elevenlabs"
    audio.tts_generate(st, p)
    assert audio.load_manifest(st, 1)["l1"]["source"] == "elevenlabs"
    chk = next(c for c in policy.evaluate(st, p).checks if c.key == "narrator_human")
    assert chk.level == "yellow"                                                # chuni hui TTS = yellow, red nahi


def test_word_diff():
    assert audio.word_diff("फ़ाइटर जेट, तार पकड़ लिया।", "फाइटर जेट तार पकड लिया") == []
    assert audio.word_diff("स्टील का तार पकड़ लेता है", "स्टील का कार पकड़ लेता है") == [["तार", "कार"]]
    # STT nukta wale akshar ek code point me deta hai (U+095C), script me ड + nukta: farak nahi ginna
    assert audio.word_diff("गाड़ी मज़ाक", "गाड़ी मज़ाक") == []


def test_elevenlabs_voice_lookup(monkeypatch):
    vs = [{"id": "a" * 20, "name": "Shrey - Deep Hindi Voice"}, {"id": "b" * 20, "name": "Shreya G - Expressive"},
          {"id": "c" * 20, "name": "Krishna - Energetic Hindi Voice"}]
    monkeypatch.setattr(elevenlabs, "voices", lambda refresh=False, max_age=0: vs)
    assert elevenlabs.resolve_voice("shrey")[0] == "a" * 20                       # 'Shrey' != 'Shreya'
    assert elevenlabs.resolve_voice("Krishna")[1].startswith("Krishna")
    assert elevenlabs.resolve_voice("Z" * 20) == ("Z" * 20, "Z" * 20)             # voice_id seedha
    with pytest.raises(RuntimeError):
        elevenlabs.resolve_voice("Hindi")                                         # do se milta hai
    with pytest.raises(RuntimeError):
        elevenlabs.resolve_voice("nahi-hai")
