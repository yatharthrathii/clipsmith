"""Voice pipeline: per-line files, manifest (source: human/sarvam/elevenlabs), long-take split, TTS, takes, STT check.

03-voice/partNN/<segment id>.<ext>      = us line ki awaaz (jo build me jaati hai)
03-voice/partNN/manifest.json           = {"l6": {"source": "sarvam", "speaker": "...", "take": "sarvam", "text_hash": "..."}}
03-voice/partNN/_takes/<id>.<label>.mp3 = usi line ke alag-alag provider/awaaz ke take (compare ke liye; credit dobara nahi lagta)
03-voice/partNN/_takes/takes.json       = {"l6": {"elevenlabs": {"source", "speaker", "model", "dur", "text_hash"}}}

Kaun si awaaz: character.voice (default) | character.voices[naam] (doosri awaazein) | part.voice / script `VOICE:` |
CLI `--voice naam[:speaker[:model]]`. Manifest hi Policy Guard ko batata hai kaun kaise bana.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import shutil
import unicodedata
from pathlib import Path

from . import elevenlabs, media, sarvam
from .config import AUDIO_EXTS
from .story import Part, Segment, Story, Voice

PROVIDERS = {"sarvam": sarvam, "elevenlabs": elevenlabs}       # TTS providers: naam -> module (configured())
KEY_NAME = {"sarvam": "SARVAM_API_KEY", "elevenlabs": "ELEVENLABS_API_KEY"}


def voice_dir(story: Story, part: int) -> Path:
    d = story.part_dir("voice", part)
    d.mkdir(parents=True, exist_ok=True)
    return d


def find_voice(story: Story, part: int, seg_id: str) -> Path | None:
    d = voice_dir(story, part)
    for ext in AUDIO_EXTS:
        p = d / f"{seg_id}{ext}"
        if p.exists():
            return p
    return None


def load_manifest(story: Story, part: int) -> dict:
    p = voice_dir(story, part) / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_manifest(story: Story, part: int, m: dict) -> None:
    (voice_dir(story, part) / "manifest.json").write_text(
        json.dumps(m, ensure_ascii=False, indent=2), encoding="utf-8")


def voice_source(story: Story, part: int, seg: Segment, manifest: dict | None = None) -> str:
    """human | sarvam | elevenlabs | missing (file ke hisaab se)."""
    if not seg.text:
        return "none"
    if not find_voice(story, part, seg.id):
        return "missing"
    m = manifest if manifest is not None else load_manifest(story, part)
    return m.get(seg.id, {}).get("source", "human")


def text_hash(t: str) -> str:
    return hashlib.sha1(t.encode("utf-8")).hexdigest()[:10]


# ---------------------------------------------------------------- long take -> lines

def split_long_take(story: Story, part: Part, take: Path, speaker: str | None = None,
                    noise_db: float = -35.0, min_silence: float = 0.45,
                    overwrite: bool = False) -> dict:
    """Ek lambi recording (saari lines ek saath, beech me 0.5s+ chuppi) ko l1..ln me baanto.

    speaker=None => narrator ki lines. Lines ki ginti match nahi hui to kuch nahi likhta, sirf report deta hai.
    """
    targets = [s for s in part.segments if s.text and (s.speaker == speaker)]
    chunks = media.silence_split(take, noise_db=noise_db, min_silence=min_silence)
    report = {"expected": len(targets), "found": len(chunks), "written": [], "ok": False,
              "chunks": [(round(a, 2), round(b, 2)) for a, b in chunks]}
    if len(chunks) != len(targets):
        report["hint"] = ("Lines aur tukde match nahi hue. --noise (jaise -30/-40) ya --min-silence (0.3/0.7) badal ke "
                          "dobara try karo, ya recording me har line ke beech 1 sec ruko.")
        return report
    d = voice_dir(story, part.part)
    manifest = load_manifest(story, part.part)
    for seg, (a, b) in zip(targets, chunks):
        out = d / f"{seg.id}.mp3"
        if out.exists() and not overwrite:
            continue
        media.cut_audio(take, out, a, b)
        manifest[seg.id] = {"source": "human", "text_hash": text_hash(seg.text), "from": take.name}
        report["written"].append(seg.id)
    save_manifest(story, part.part, manifest)
    report["ok"] = True
    return report


# ---------------------------------------------------------------- kaun si awaaz

def _slug(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (t or "").lower()).strip("-")


def parse_spec(spec: str | None) -> tuple[str | None, str | None, str | None]:
    """'elevenlabs' | 'elevenlabs:Krishna' | 'elevenlabs:Krishna:eleven_v4_turbo' -> (naam, speaker, model)."""
    if not spec:
        return None, None, None
    bits = [b.strip() for b in str(spec).split(":")]
    return (bits[0] or None, bits[1] if len(bits) > 1 and bits[1] else None,
            bits[2] if len(bits) > 2 and bits[2] else None)


def voice_names(story: Story) -> list[str]:
    """Is story me chunne layak naam: default sources + profile naam + providers."""
    out: list[str] = []
    for ch in story.characters.values():
        for k in [ch.voice.source] + list(ch.voices):
            if k not in out and (k in PROVIDERS or k in ch.voices):
                out.append(k)
    return out + [k for k in PROVIDERS if k not in out]


def resolve_voice(story: Story, part: Part, seg: Segment, spec: str | None = None) -> tuple[str, Voice] | None:
    """Is line ki awaaz -> (label, Voice). label = take ka naam (file `<id>.<label>.mp3`).

    Kram: spec (CLI/web) > part.voice > character.voice. Naam character.voices me ho to wahi; provider ka naam ho aur
    profile na ho to us provider ke default. Jis character ki awaaz insaan ki hai use provider ka naam TTS nahi banata.
    """
    ch = story.characters.get(seg.speaker or story.narrator)
    if not ch:
        return None
    name, spk, model = parse_spec(spec or getattr(part, "voice", None))
    v, label = ch.voice, ch.voice.source
    if name and name in ch.voices:
        v, label = ch.voices[name], name
    elif name and name != ch.voice.source:
        hit = next(((k, x) for k, x in ch.voices.items() if x.source == name), None)
        if hit:
            label, v = hit
        elif name in PROVIDERS and ch.voice.source in PROVIDERS:
            v, label = Voice(source=name, language=ch.voice.language, filter=ch.voice.filter), name
        # warna (anjaan naam / insaan ki awaaz wala character): character ka default
    if v.source in PROVIDERS and (spk or model):
        v = v.model_copy(update={k: x for k, x in (("speaker", spk), ("model", model)) if x})
        label = "-".join([label] + [_slug(x) for x in (spk, model) if x])
    return _slug(label) or "voice", v


# ---------------------------------------------------------------- takes (ek line, kai awaazein)

def takes_dir(story: Story, part: int) -> Path:
    return voice_dir(story, part) / "_takes"


def take_path(story: Story, part: int, seg_id: str, label: str) -> Path:
    return takes_dir(story, part) / f"{seg_id}.{label}.mp3"


def load_takes(story: Story, part: int) -> dict:
    p = takes_dir(story, part) / "takes.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}


def save_takes(story: Story, part: int, t: dict) -> None:
    d = takes_dir(story, part)
    d.mkdir(parents=True, exist_ok=True)
    (d / "takes.json").write_text(json.dumps(t, ensure_ascii=False, indent=2), encoding="utf-8")


def _tts_text(t: str) -> str:
    t = t.strip().strip('"“”')
    return t.replace("—", ", ").replace("...", "…")


def _context(part: Part, seg: Segment) -> tuple[str | None, str | None]:
    """Usi speaker ki pichhli aur agli line (ElevenLabs previous_text / next_text)."""
    same = [s for s in part.segments if s.text and s.speaker == seg.speaker]
    i = next((k for k, s in enumerate(same) if s.id == seg.id), None)
    if i is None:
        return None, None
    return (_tts_text(same[i - 1].text) if i > 0 else None,
            _tts_text(same[i + 1].text) if i + 1 < len(same) else None)


def _synth(story: Story, part: Part, seg: Segment, v: Voice, out: Path) -> dict:
    """Ek line ko v ki awaaz me out (mp3) pe banao: provider -> filter -> tempo -> loudness. Return jaankari.

    Script ka {pace=} us awaaz ke paimane pe likha hota hai jiske liye script bani (part.voice ya character ka default).
    Kisi doosre provider se banate waqt (compare / --voice) wo tag nahi lagta, us awaaz ka apna pace chalta hai.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    text = _tts_text(seg.text)
    flt = v.filter or ("telephone" if "phone" in seg.mods else None)
    if "whisper" in seg.mods:
        flt = "whisper"
    own = resolve_voice(story, part, seg)
    pace = (seg.voice_pace if own and own[1].source == v.source else None) or v.pace
    tmp = out.with_name(out.stem + ".tmp.mp3")
    if v.source == "sarvam":
        raw = out.with_name(out.stem + ".raw.wav")
        sarvam.synthesize(text, raw, speaker=v.speaker or "priya", language=v.language, pace=pace,
                          pitch=v.pitch, temperature=v.temperature)
        info = {"speaker": v.speaker or "priya", "model": sarvam.MODEL, "chars": len(text)}
    elif v.source == "elevenlabs":
        raw = out.with_name(out.stem + ".raw.mp3")
        prev, nxt = _context(part, seg) if v.context else (None, None)
        r = elevenlabs.synthesize(text, raw, speaker=v.speaker, model=v.model, language=v.language, speed=pace,
                                  stability=v.stability, similarity=v.similarity, style=v.style,
                                  previous_text=prev, next_text=nxt)
        info = {"speaker": r["voice"], "voice_id": r["voice_id"], "model": r["model"], "chars": r["chars"],
                "credits": r["credits"] if r.get("credits") is not None else elevenlabs.credit_cost(text, r["model"])}
    else:
        raise ValueError(f"'{v.source}' TTS provider nahi hai ({', '.join(PROVIDERS)}).")
    try:
        if flt:
            media.apply_audio_filter(raw, out, flt)
        elif v.source == "sarvam":
            media.wav_to_mp3(raw, out)
        else:
            shutil.copyfile(raw, out)
        if v.source == "sarvam":
            if v.tempo and abs(v.tempo - 1.0) > 0.01:
                media.change_tempo(out, tmp, v.tempo)
                tmp.replace(out)
        else:       # ElevenLabs ki file ke aage/peeche chuppi hoti hai: kaato (timing isi se nikalti hai)
            media.finish_voice(out, tmp, tempo=v.tempo or 1.0, trim=True)
            tmp.replace(out)
        if v.lufs is not None:
            cur = media.loudness(out)
            if cur is not None and abs(v.lufs - cur) > 0.3:
                media.finish_voice(out, tmp, gain_db=max(-12.0, min(12.0, v.lufs - cur)), trim=False)
                tmp.replace(out)
    finally:
        raw.unlink(missing_ok=True)
        tmp.unlink(missing_ok=True)
    d = media.duration(out)
    info.update({"source": v.source, "filter": flt, "pace": pace, "tempo": v.tempo,
                 "dur": round(d, 2) if d else None, "lufs": media.loudness(out), "text_hash": text_hash(seg.text)})
    return info


def make_take(story: Story, part: Part, seg: Segment, label: str, v: Voice, force: bool = False) -> tuple[Path, str]:
    """Take banao ya (text wahi ho to) purana lautao. Return (file, 'generated' | 'cached')."""
    tp = take_path(story, part.part, seg.id, label)
    ent = load_takes(story, part.part).get(seg.id, {}).get(label)
    if tp.exists() and ent and ent.get("text_hash") == text_hash(seg.text) and not force:
        return tp, "cached"
    info = _synth(story, part, seg, v, tp)
    takes = load_takes(story, part.part)
    takes.setdefault(seg.id, {})[label] = info
    save_takes(story, part.part, takes)
    return tp, "generated"


def _adopt(story: Story, part: Part, seg: Segment, manifest: dict) -> str | None:
    """Jo TTS file abhi laga hai use takes me bhi rakh lo (overwrite se pehle / compare ke liye). Return label."""
    cur = find_voice(story, part.part, seg.id)
    ent = manifest.get(seg.id, {})
    if not cur or ent.get("source", "human") not in PROVIDERS:
        return None
    label = _slug(ent.get("take") or ent["source"])
    takes = load_takes(story, part.part)
    old = takes.get(seg.id, {}).get(label)
    tp = take_path(story, part.part, seg.id, label)
    if tp.exists() and old and old.get("text_hash") == ent.get("text_hash"):
        return label
    tp.parent.mkdir(parents=True, exist_ok=True)
    if cur.suffix.lower() == ".mp3":
        shutil.copyfile(cur, tp)
    else:
        media.wav_to_mp3(cur, tp)
    d = media.duration(tp)
    takes.setdefault(seg.id, {})[label] = {
        "source": ent["source"], "speaker": ent.get("speaker"), "model": ent.get("model"), "filter": ent.get("filter"),
        "dur": round(d, 2) if d else None, "lufs": media.loudness(tp), "text_hash": ent.get("text_hash"), "adopted": True}
    save_takes(story, part.part, takes)
    return label


def install_take(story: Story, part: Part, seg: Segment, label: str, manifest: dict) -> None:
    """Take ko us line ki asli awaaz banao (purani TTS file takes me bachi rehti hai). Insaan ki recording nahi chhedta."""
    tp = take_path(story, part.part, seg.id, label)
    ent = load_takes(story, part.part).get(seg.id, {}).get(label)
    if not tp.exists() or not ent:
        raise FileNotFoundError(f"{seg.id}: '{label}' ka take nahi hai")
    cur = find_voice(story, part.part, seg.id)
    if cur and manifest.get(seg.id, {}).get("source", "human") == "human":
        raise PermissionError(f"{seg.id}: apni recording lagi hai ({cur.name}); TTS lagana ho to pehle wo file hatao")
    if cur:
        cur_ent = manifest.get(seg.id, {})
        if _slug(cur_ent.get("take") or cur_ent.get("source") or "") != label:
            _adopt(story, part, seg, manifest)     # wahi label ho to mat chhedo: text badla ho to adopt naye take ko purani file se dhak deta tha
        if cur.suffix.lower() != ".mp3":
            cur.unlink()
    shutil.copyfile(tp, voice_dir(story, part.part) / f"{seg.id}.mp3")
    manifest[seg.id] = {"source": ent["source"], "speaker": ent.get("speaker"), "model": ent.get("model"),
                        "filter": ent.get("filter"), "take": label, "text_hash": ent.get("text_hash")}


# ---------------------------------------------------------------- TTS

def _ids(only) -> set[str] | None:
    if not only:
        return None
    if isinstance(only, str):
        only = only.split(",")
    return {x.strip() for x in only if x and x.strip()} or None


def tts_plan(story: Story, part: Part, spec: str | None = None, only=None, force: bool = False) -> list[Segment]:
    """Jin lines ki TTS banani/badalni hai.

    Bina spec aur bina part.voice: sirf jo line missing hai ya jiska text badla (purane parts kabhi apne aap nahi badalte).
    spec ya part.voice ho: wo lines bhi jin pe abhi koi DOOSRI awaaz lagi hai. force: sab dobara (naya credit).
    Insaan ki recording kabhi plan me nahi aati.
    """
    out = []
    ids = _ids(only)
    manifest = load_manifest(story, part.part)
    explicit = bool(spec or getattr(part, "voice", None))
    for s in part.segments:
        if not s.text or (ids and s.id not in ids):
            continue
        rv = resolve_voice(story, part, s, spec)
        if not rv or rv[1].source not in PROVIDERS:
            continue
        ent = manifest.get(s.id, {})
        existing = find_voice(story, part.part, s.id)
        if existing and ent.get("source", "human") == "human":
            continue  # user ne khud record kiya, overwrite mat karo
        if existing and ent.get("text_hash") == text_hash(s.text) and not force:
            if not explicit or _slug(ent.get("take") or ent.get("source", "")) == rv[0]:
                continue
        out.append(s)
    return out


def _preflight(story: Story, part: Part, jobs: list[tuple[Segment, str, Voice]], force: bool) -> list[str]:
    """Keys hain? ElevenLabs ke credit kaafi hain? (aadha part ban ke na ruke)."""
    errs: list[str] = []
    takes = load_takes(story, part.part)
    need = 0
    for s, label, v in jobs:
        if not PROVIDERS[v.source].configured():
            e = f"{KEY_NAME[v.source]} .env me nahi hai."
            if e not in errs:
                errs.append(e)
        ent = takes.get(s.id, {}).get(label)
        cached = bool(ent and ent.get("text_hash") == text_hash(s.text)
                      and take_path(story, part.part, s.id, label).exists())
        if v.source == "elevenlabs" and (force or not cached):
            need += elevenlabs.credit_cost(_tts_text(s.text), v.model)
    if need and not errs:
        sub = elevenlabs.subscription()
        if sub and need > sub["left"]:
            errs.append(f"ElevenLabs credit kam: chahiye ~{need}, bache {sub['left']} ({sub['tier']}). "
                        "Kam lines (--only), sasta model (elevenlabs::eleven_v4_turbo), ya Sarvam.")
    return errs


def tts_generate(story: Story, part: Part, only=None, spec: str | None = None, force: bool = False,
                 log=None) -> dict:
    """Plan ki lines banao aur laga do. Take pehle se ho (compare se) to wahi lagta hai: credit nahi."""
    plan = tts_plan(story, part, spec, only, force)
    report = {"generated": [], "reused": [], "errors": [], "skipped_narrator": [], "lines": {}, "credits": 0}
    if not plan:
        return report
    jobs = [(s, *resolve_voice(story, part, s, spec)) for s in plan]
    report["errors"] = _preflight(story, part, jobs, force)
    if report["errors"]:
        return report
    manifest = load_manifest(story, part.part)
    for s, label, v in jobs:
        try:
            _, how = make_take(story, part, s, label, v, force=force)
            install_take(story, part, s, label, manifest)
            ent = load_takes(story, part.part)[s.id][label]
            report["generated" if how == "generated" else "reused"].append(s.id)
            report["lines"][s.id] = {"take": label, "dur": ent.get("dur"), "lufs": ent.get("lufs")}
            if how == "generated":
                report["credits"] += ent.get("credits") or 0
            if log:
                log(f"{s.id}: {label} {how} {ent.get('dur')} s")
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"{s.id}: {e}")
        save_manifest(story, part.part, manifest)
    return report


def compare(story: Story, part: Part, specs: list[str] | None = None, only=None, force: bool = False,
            log=None) -> dict:
    """Ek hi line kai awaazon me (sirf takes me; jo laga hai wo nahi badalta). specs None = default + saari profiles."""
    ids = _ids(only)
    manifest = load_manifest(story, part.part)
    jobs: list[tuple[Segment, str, Voice]] = []
    for s in part.segments:
        if not s.text or (ids and s.id not in ids):
            continue
        ch = story.characters.get(s.speaker or story.narrator)
        if not ch:
            continue
        _adopt(story, part, s, manifest)
        names = specs or ([ch.voice.source] if ch.voice.source in PROVIDERS else []) + list(ch.voices)
        for sp in names:
            rv = resolve_voice(story, part, s, sp)
            if rv and rv[1].source in PROVIDERS and not any(j[0].id == s.id and j[1] == rv[0] for j in jobs):
                jobs.append((s, rv[0], rv[1]))
    report = {"rows": [], "errors": _preflight(story, part, jobs, force), "credits": 0}
    if report["errors"]:
        return report
    for s, label, v in jobs:
        try:
            tp, how = make_take(story, part, s, label, v, force=force)
            ent = load_takes(story, part.part)[s.id][label]
            if how == "generated":
                report["credits"] += ent.get("credits") or 0
            report["rows"].append({"id": s.id, "take": label, "source": ent.get("source"), "speaker": ent.get("speaker"),
                                   "model": ent.get("model"), "dur": ent.get("dur"), "lufs": ent.get("lufs"),
                                   "how": how, "file": str(tp)})
            if log:
                log(f"{s.id}: {label} {how} {ent.get('dur')} s")
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"{s.id} [{label}]: {e}")
    return report


def use_take(story: Story, part: Part, label: str, only=None) -> dict:
    """Bane hue takes ko laga do (koi API call nahi). Jis line ka take nahi/purana hai wo report me."""
    ids = _ids(only)
    label = _slug(label)
    manifest = load_manifest(story, part.part)
    takes = load_takes(story, part.part)
    report = {"installed": [], "missing": [], "stale": [], "errors": []}
    for s in part.segments:
        if not s.text or (ids and s.id not in ids):
            continue
        ent = takes.get(s.id, {}).get(label)
        if not ent or not take_path(story, part.part, s.id, label).exists():
            report["missing"].append(s.id)
        elif ent.get("text_hash") != text_hash(s.text):
            report["stale"].append(s.id)
        else:
            try:
                install_take(story, part, s, label, manifest)
                report["installed"].append(s.id)
            except Exception as e:  # noqa: BLE001
                report["errors"].append(str(e))
    save_manifest(story, part.part, manifest)
    return report


# ---------------------------------------------------------------- STT check (TTS ne sahi bola?)

_PUNCT = re.compile(r"[।,.?!\"'“”‘’…:;()\-–—|]+")


def _norm_words(t: str) -> list[str]:
    t = unicodedata.normalize("NFD", t)     # 'ड़' ek akshar wala roop (U+095C) -> ड + nukta, tabhi nukta hat-ta hai
    t = t.replace("़", "").replace("ँ", "ं").replace("‍", "").replace("‌", "")
    return [w for w in _PUNCT.sub(" ", t).lower().split() if w]


def word_diff(script: str, heard: str) -> list[list[str]]:
    """Script ke jo shabd sunne me alag aaye: [[likha, suna], ...]. Nukta/chandrabindu ka farak nahi ginta."""
    a, b = _norm_words(script), _norm_words(heard)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op != "equal":
            out.append([" ".join(a[i1:i2]), " ".join(b[j1:j2])])
    return out


def stt_check(story: Story, part: Part, only=None, take: str | None = None, log=None) -> dict:
    """Har line ko Sarvam STT se wapas suno. take = takes me se kisi label ki file (warna jo laga hai)."""
    ids = _ids(only)
    report = {"rows": [], "errors": []}
    for s in part.segments:
        if not s.text or (ids and s.id not in ids):
            continue
        f = take_path(story, part.part, s.id, _slug(take)) if take else find_voice(story, part.part, s.id)
        if not f or not f.exists():
            continue
        ch = story.characters.get(s.speaker or story.narrator)
        try:
            heard = sarvam.transcribe(f, language=ch.voice.language if ch else "hi-IN")
        except Exception as e:  # noqa: BLE001
            report["errors"].append(f"{s.id}: {e}")
            continue
        row = {"id": s.id, "file": f.name, "text": s.text, "heard": heard, "diff": word_diff(_tts_text(s.text), heard)}
        report["rows"].append(row)
        if log:
            log(f"{s.id}: {'OK' if not row['diff'] else row['diff']}")
    return report


# ---------------------------------------------------------------- status

def voice_status(story: Story, part: Part) -> dict:
    manifest = load_manifest(story, part.part)
    takes = load_takes(story, part.part)
    rows = []
    for s in part.segments:
        if not s.text:
            continue
        src = voice_source(story, part.part, s, manifest)
        f = find_voice(story, part.part, s.id)
        ent = manifest.get(s.id, {})
        h = text_hash(s.text)
        dur = media.duration(f) if f else None          # tooti file pe None: status phir bhi dikhe
        rows.append({"id": s.id, "speaker": s.speaker or story.narrator, "source": src,
                     "file": f.name if f else None,
                     "dur": round(dur, 2) if dur else None,
                     "stale": bool(f and ent.get("text_hash") and ent["text_hash"] != h),
                     "take": (ent.get("take") or (src if src in PROVIDERS else None)) if f else None,
                     "takes": [{"label": k, "dur": t.get("dur"), "speaker": t.get("speaker"), "model": t.get("model"),
                                "stale": t.get("text_hash") != h, "file": f"_takes/{s.id}.{k}.mp3"}
                               for k, t in takes.get(s.id, {}).items()
                               if take_path(story, part.part, s.id, k).exists()]})
    return {"rows": rows,
            "narrator_total": sum(1 for r in rows if r["speaker"] == story.narrator),
            "narrator_done": sum(1 for r in rows if r["speaker"] == story.narrator and r["source"] == "human"),
            "narrator_tts": sum(1 for r in rows if r["speaker"] == story.narrator and r["source"] in PROVIDERS),
            "missing": [r["id"] for r in rows if r["source"] == "missing"]}
