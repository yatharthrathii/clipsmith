"""Hook check, lambai ka gate, phone-size sheet, clip review, analytics table.

Wajah (Nov 11 2026, 12 shorts ka YouTube data): do jagah log jaate hain: shuru me swipe (24-58%) aur 5-10 s ke beech
(20-35 point). Ye module build ke baad wahi cheezein naapta hai jo pehle 10 s tay karti hain, taaki "shaant pehla frame",
"caption der se", "8 s lamba shot", "65 s ka video" upload se pehle pakde jaayen.

    python -m studio check <slug> <part>         hook check card (reports/hookcheck_pNN.json)
    python -m studio review <slug> <part>        har clip: 8-frame sheet + ajeeb/kaale/jale frame scan (reports/review_pNN/)
    python -m studio sheet <slug> <part> --phone  phone ke asli size ki sheet (100% zoom pe dekho)
    python -m studio stats <slug>                analytics table (reports/analytics.json: Ask Studio ke numbers)
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image

from . import media
from .audio import find_voice, load_manifest
from .config import ffmpeg_exe
from .story import Part, Story, load_part, part_output_name

FF = ffmpeg_exe()

# Thresholds (Nov 11 data + Zack-style saancha): badalne ho to yahin
T = {
    "first_luma_warn": 70.0, "first_luma_red": 45.0,        # pehle frame ki mean roshni (0-255)
    "motion_warn": 6.0, "motion_red": 2.0,                  # pehle 0.5 s me badlaav, frame ke upar ke 60% me (0-255 mean abs diff).
                                                            # Nov 11 calibrate: Rocket 15 / Anar 80 (sabse zyada ruke), shaant shuru wale 1-5
    "first_cut_warn": 2.6, "first_cut_red": 4.0,            # pehla cut (s)
    "shot_warn": 4.2, "shot_red": 6.0,                      # sabse lamba shot (s)
    "voice_warn": 0.35, "voice_red": 0.8,                   # pehli awaaz (s)
    "dark_luma": 45.0, "dark_warn": 8.0, "dark_red": 25.0,  # kaale frames ka % (phone pe feed me kaala)
    "synth_warn": 0.5,                                      # isse zyada hissa synth sound = warn
}


@dataclass
class Item:
    key: str
    label: str
    level: str          # ok | warn | red
    value: str
    fix: str = ""


def _gray_frames(video: Path, times: list[float], w: int = 90, h: int = 160) -> list[np.ndarray | None]:
    out = []
    for t in times:
        r = subprocess.run([FF, "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"], capture_output=True)
        out.append(np.frombuffer(r.stdout, dtype=np.uint8).astype(np.float32).reshape(h, w)
                   if len(r.stdout) == w * h else None)
    return out


def _luma_series(video: Path, fps: float = 2.0, w: int = 54, h: int = 96) -> np.ndarray:
    """Poore video ka mean luma (fps samples/sec)."""
    r = subprocess.run([FF, "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={w}:{h},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True)
    n = len(r.stdout) // (w * h)
    if not n:
        return np.zeros(0)
    return np.frombuffer(r.stdout[: n * w * h], dtype=np.uint8).reshape(n, h * w).mean(axis=1)


def scene_cuts(video: Path, thr: float = 0.22, min_gap: float = 0.5) -> list[float]:
    """ffmpeg scene detect se cut times (jab clip meta na ho). Ek hi set ke milte-julte shots chhoot sakte hain."""
    r = subprocess.run([FF, "-hide_banner", "-i", str(video), "-vf", f"select='gt(scene,{thr})',showinfo", "-an",
                        "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="ignore")
    ts = [float(x) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr)]
    out: list[float] = []
    for t in ts:
        if not out or t - out[-1] >= min_gap:
            out.append(t)
    return out


def _voice_onset(story: Story, part: Part) -> float | None:
    from . import wordsync
    seg = next((s for s in part.segments if s.text), None)
    if not seg:
        return None
    v = find_voice(story, part.part, seg.id)
    if not v:
        return None
    on, span = wordsync.load_onsets(story.part_dir("voice", part.part), seg.id, v)
    return float(span[0]) if span else (on[0] if on else None)


def hookcheck(story: Story, part: Part, video: Path | None = None, save: bool = True) -> dict:
    """Final export pe hook check. Return {"items": [...], "reds": n, "warns": n, "score": 0-100}."""
    from .render import plan_timeline
    video = video or story.path("exports", part_output_name(story, part))
    if not video.exists():
        raise FileNotFoundError(f"no video: {video} (build first)")
    tl = plan_timeline(story, part)
    dur = media.duration(video) or tl.total
    items: list[Item] = []

    def add(key, label, val, level, value, fix=""):
        items.append(Item(key, label, level, value, fix if level != "ok" else ""))

    def lvl(v, warn, red, higher_bad=True):
        if higher_bad:
            return "red" if v >= red else ("warn" if v >= warn else "ok")
        return "red" if v <= red else ("warn" if v <= warn else "ok")

    # 1. pehla frame: roshni
    g = _gray_frames(video, [0.0, 0.25, 0.5])
    if g[0] is not None:
        l0 = float(g[0].mean())
        add("first_luma", "First frame brightness", l0, lvl(l0, T["first_luma_warn"], T["first_luma_red"], False), f"{l0:.0f}/255",
            "First frame is dark: it looks black in the phone feed. Open on a bright shot, or raise exposure/lights.")
        # 2. pehle 1 s me halchal
        top = int(g[0].shape[0] * 0.6)          # caption zone ke upar ka hissa: caption ka aana halchal nahi ginta
        diffs = [float(np.abs(x[:top] - g[0][:top]).mean()) for x in g[1:] if x is not None]
        if diffs:
            mv = max(diffs)
            add("motion", "Motion in the first 0.5 s", mv, lvl(mv, T["motion_warn"], T["motion_red"], False),
                f"{mv:.1f} (15 = calm, 80 = busy)",
                "Opening is almost still: start the action (falling, breaking, fast camera) on frame 1; calm orbits later.")
    # 3. caption frame 0 pe
    ej = video.with_suffix(".json")
    cap0 = None
    if ej.exists():
        try:
            cap0 = json.loads(ej.read_text(encoding="utf-8")).get("caption_at0")
        except ValueError:
            cap0 = None
    if cap0 is not None:
        add("caption0", "Caption from frame 0", cap0, "ok" if cap0 else "red", "yes" if cap0 else "no",
            "Remove the title card (title_until 0) and give line 1 a >> caption: the text hook must show on frame 0.")
    external = video.parent != story.path("exports")       # purana/bahar ka mp4: sirf jo video se naapa ja sakta hai
    # 4. pehli awaaz
    vo = None if external else _voice_onset(story, part)
    if vo is not None:
        add("voice0", "Voice starts at once", vo, lvl(vo, T["voice_warn"], T["voice_red"]), f"{vo:.2f} s",
            "The first voice file starts with silence: trim it.")
    # 5/6. cuts: clip meta (pakka) ya scene detect (andaaza)
    exact = any((r.get("meta") or {}).get("cuts") is not None for r in tl.runs if r.get("meta"))
    have_meta = 0 if external else sum(1 for r in tl.runs if r.get("meta"))
    cuts = [] if external else list(tl.cuts)
    src = "meta"
    if have_meta < len(tl.runs) or external:
        det = scene_cuts(video)
        cuts = sorted(set([round(c, 2) for c in cuts] + [round(c, 2) for c in det]))
        merged: list[float] = []
        for c in cuts:
            if not merged or c - merged[-1] > 0.4:
                merged.append(c)
        cuts = merged
        src = "meta + scene-detect" if exact else "scene-detect (estimate)"
    pts = [0.0] + cuts + [dur]
    shots = [round(b - a, 2) for a, b in zip(pts, pts[1:])]
    fc = cuts[0] if cuts else dur
    add("first_cut", "First cut", fc, lvl(fc, T["first_cut_warn"], T["first_cut_red"]), f"{fc:.1f} s",
        "First shot is long: hard-cut to a second view within 1.5-2.5 s.")
    longest = max(shots) if shots else dur
    li = shots.index(longest) if shots else 0
    add("longest_shot", "Longest shot", longest, lvl(longest, T["shot_warn"], T["shot_red"]),
        f"{longest:.1f} s (@{pts[li]:.1f} s), {len(shots)} shots, avg {dur / max(1, len(shots)):.1f} s [{src}]",
        "Keep every shot under 4 s: cut to a second camera in the same set (wide + cutaway).")
    # 7. lambai
    mx = story.defaults.max_sec
    if mx:
        add("length", "Length", dur, "red" if dur > mx * 1.25 else ("warn" if dur > mx + 0.5 else "ok"),
            f"{dur:.1f} s (max {mx:.0f})", f"{dur - mx:.0f} s too long: cut the script (half the viewers are gone after ~30 s).")
    # 8. ant: fade nahi (aakhri frame ki roshni vs 1.5 s pehle)
    ge = _gray_frames(video, [max(0.0, dur - 1.6), max(0.0, dur - 0.05)])
    ls_end = (float(ge[1].mean()) / max(1.0, float(ge[0].mean()))) if (ge[0] is not None and ge[1] is not None) else None
    if ls_end is not None:
        add("end_cut", "Hard cut at the end (loop)", ls_end, "ok" if ls_end > 0.6 else "warn",
            "yes" if ls_end > 0.6 else f"last frame at {ls_end * 100:.0f}% brightness (fade)",
            "Fade-outs lost 7-10 points of retention in the last 2 s: set defaults.end_cut true.")
    # 9. kaale frames
    ls = _luma_series(video)
    if ls.size:
        dark = float((ls < T["dark_luma"]).mean() * 100)
        add("dark", "Dark frames", dark, lvl(dark, T["dark_warn"], T["dark_red"]), f"{dark:.0f}% (mean {ls.mean():.0f}/255)",
            "A large part of the video is dark, and most viewers watch on phones. Raise key light/exposure in night scenes.")
    # 10. sound: asli vs synth
    ss = tl.stats.get("sfx_sources") or {}
    tot = sum(ss.values()) or 1
    synth = (ss.get("synth", 0) + ss.get("missing", 0)) / tot
    if not external:
        add("sfx", "Real sound effects", synth, "warn" if (synth > T["synth_warn"] or ss.get("missing")) else "ok",
            f"{ss.get('lib', 0) + ss.get('real', 0)} real, {ss.get('synth', 0)} synth, {ss.get('missing', 0)} missing; "
            f"{len(tl.events)} frame-sync",
            "Many sounds are synthetic/missing: add real CC0 sounds with `python -m studio.sfxlib find \"...\"` (rules/sfx_map.json).")
        # 11. SFX ka level awaaz ke muqable (bina sune): bed 14-24 dB neeche, ghatna wale 6-14 dB neeche theek
        try:
            ab = audio_balance(story, part)
        except Exception:  # noqa: BLE001
            ab = {}
        if ab.get("bed_gap") is not None:
            bg, pg = ab["bed_gap"], ab["peak_gap"]
            bad = bg > 25 or pg > 16 or pg < 5 or bg < 12
            add("sfx_level", "SFX level", bg, "warn" if bad else "ok",
                f"bed {bg:.0f} dB below the voice, events {pg:.0f} dB below",
                ("SFX too quiet (inaudible on a phone): raise defaults.sfx_gain." if (bg > 25 or pg > 16)
                 else "SFX may cover the voice: lower defaults.sfx_gain."))
            rep_audio = ab
        else:
            rep_audio = None
    else:
        rep_audio = None
    reds = sum(1 for i in items if i.level == "red")
    warns = sum(1 for i in items if i.level == "warn")
    score = max(0, 100 - 18 * reds - 7 * warns)
    rep = {"part": part.part, "video": str(video), "seconds": round(dur, 2), "score": score, "reds": reds, "warns": warns,
           "cuts": [round(c, 2) for c in cuts], "shots": shots, "audio": rep_audio,
           "items": [{"key": i.key, "label": i.label, "level": i.level, "value": i.value, "fix": i.fix} for i in items]}
    if save:
        p = story.path("reports", f"hookcheck_p{part.part:02d}.json")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    return rep


def format_hookcheck(rep: dict) -> str:
    mark = {"ok": " ok ", "warn": "WARN", "red": "RED "}
    lines = [f"Hook check P{rep['part']:02d}: {rep['score']}/100  ({rep['reds']} red, {rep['warns']} warn)  {rep['seconds']} s"]
    for i in rep["items"]:
        lines.append(f"  [{mark[i['level']]}] {i['label']:26} {i['value']}")
        if i["fix"]:
            lines.append(f"         -> {i['fix']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- lambai ka gate (TTS se pehle)

def _part_source(story: Story, part: Part) -> str | None:
    """Is part ka narrator kis provider se bolega (sarvam / elevenlabs / human)."""
    from .audio import resolve_voice
    seg = next((s for s in part.segments if s.text and not s.speaker), None)
    rv = resolve_voice(story, part, seg) if seg else None
    return rv[1].source if rv else None


def speech_rate(story: Story, exclude: int | None = None, source: str | None = None) -> float | None:
    """Is story ki awaaz kitne shabd/s bolti hai: pichhle parts ke voice files se (script ke shabd / asli seconds).

    source = sirf us provider ki lines (ElevenLabs aur Sarvam ki raftaar alag hai); uska data na ho to None.
    """
    words = secs = 0.0
    for n in reversed(story.list_parts()):      # naye parts pehle: awaaz/speaker badalti rahi hai (rahul -> shubh)
        if n == exclude:
            continue
        try:
            p = load_part(story, n)
        except Exception:  # noqa: BLE001
            continue
        man = load_manifest(story, n)
        for s in p.segments:
            if not s.text or s.speaker:
                continue
            v = find_voice(story, n, s.id)
            if not v or (source and man.get(s.id, {}).get("source", "human") != source):
                continue
            d = media.duration(v)
            if d:
                words += len(s.text.split())
                secs += d
        if secs > 150:
            break
    return (words / secs) if secs > 20 else None


def predict_seconds(story: Story, part: Part, rate: float | None = None) -> dict:
    """Script se anumaan (TTS se pehle): shabd / rate + har line ka gap + pause."""
    src = _part_source(story, part)
    narr = story.characters.get(story.narrator)
    if src and narr and src != narr.voice.source:
        # is part ki awaaz story ke default se alag (jaise VOICE: elevenlabs): usi provider ki raftaar se naapo
        rate = speech_rate(story, exclude=part.part, source=src) or rate
    # fallback before any voice exists: Hindi narration ~3.9 words/s (Devanagari words are short),
    # English TTS ~2.6 words/s; after the first voiced part the real rate is measured instead
    rate = rate or speech_rate(story, exclude=part.part) or (3.9 if story.language.startswith("hi") else 2.6)
    lines = [s for s in part.segments if s.text]
    words = sum(len(s.text.split()) for s in lines)
    sec = words / rate + len(lines) * story.defaults.voice_gap + sum(s.pause_after for s in part.segments)
    mx = story.defaults.max_sec
    out = {"words": words, "rate": round(rate, 2), "seconds": round(sec, 1), "max": mx}
    if mx and sec > mx:
        out["over"] = round(sec - mx, 1)
        out["cut_words"] = int(round((sec - mx) * rate))
    return out


def format_length(d: dict) -> str:
    s = f"length estimate: {d['words']} words @ {d['rate']} words/s = ~{d['seconds']} s"
    if d.get("max"):
        s += f" (max {d['max']:.0f} s)"
    if d.get("over"):
        s += f"  <-- {d['over']} s TOO LONG: cut ~{d['cut_words']} words before TTS"
    return s


# ---------------------------------------------------------------- phone-size sheet + clip review

def phone_sheet(video: Path, dest: Path, every: float = 2.0, cols: int = 6, tile_w: int = 360) -> Path | None:
    """Contact sheet jisme har tile 360 px chaudi (laptop screen pe 100% zoom = lagbhag phone ka asli size).
    Yahin dekho ki caption/label padhne layak hain: purani sheet (270 px) me sab theek lagta tha."""
    if not video.exists():
        return None
    dur = media.duration(video) or 0.0
    n = max(1, int(dur / every) + 1)
    rows = (n + cols - 1) // cols
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(video), "-vf",
                    f"fps=1/{every},scale={tile_w}:-1,tile={cols}x{rows}:padding=4:color=0x202020", "-frames:v", "1", str(dest)],
                   check=True)
    return dest


def review_clips(story: Story, part: Part, log=print) -> dict:
    """Har clip (05-clips/partNN): 8-frame sheet + scan: ajeeb frame (dono padosiyon se alag = flicker/camera andar),
    kaala, jala hua, aakhri frame. Sheets reports/review_pNN/."""
    folder = story.part_dir("clips", part.part)
    out_dir = story.path("reports", f"review_p{part.part:02d}")
    out_dir.mkdir(parents=True, exist_ok=True)
    res = {}
    for clip in sorted(folder.glob(f"p{part.part:02d}_shot*.mp4")):
        w, h = 54, 96
        r = subprocess.run([FF, "-v", "error", "-i", str(clip), "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"],
                           capture_output=True)
        n = len(r.stdout) // (w * h)
        if n < 3:
            continue
        fr = np.frombuffer(r.stdout[: n * w * h], dtype=np.uint8).astype(np.float32).reshape(n, w * h)
        luma = fr.mean(axis=1)
        d_prev = np.abs(fr[1:-1] - fr[:-2]).mean(axis=1)
        d_next = np.abs(fr[1:-1] - fr[2:]).mean(axis=1)
        d_skip = np.abs(fr[2:] - fr[:-2]).mean(axis=1)
        # ajeeb = frame dono padosiyon se bahut alag, par padosi aapas me milte hain (ek frame ka jhatka)
        odd = [int(i + 2) for i in np.where((d_prev > 14) & (d_next > 14) & (d_skip < 0.5 * np.minimum(d_prev, d_next)))[0]]
        dark = [int(i + 1) for i in np.where(luma < 18)[0]]
        blown = [int(i + 1) for i in np.where(luma > 235)[0]]
        info = {"frames": int(n), "odd": odd, "dark": dark[:20], "blown": blown[:20],
                "mean_luma": round(float(luma.mean()), 1), "last_vs_prev": round(float(np.abs(fr[-1] - fr[-2]).mean()), 1)}
        sheet = out_dir / f"{clip.stem}.png"
        step = max(1, n // 8)
        sel = "+".join(f"eq(n\\,{min(n - 1, k * step)})" for k in range(8))
        subprocess.run([FF, "-y", "-loglevel", "error", "-i", str(clip), "-vf",
                        f"select='{sel}',scale=270:-1,tile=8x1", "-fps_mode", "passthrough", "-frames:v", "1", str(sheet)])
        info["sheet"] = str(sheet)
        flag = "  <-- DEKHO" if (odd or dark or blown) else ""
        log(f"  {clip.name}: {n} f, luma {info['mean_luma']}, ajeeb {odd or '-'}, kaale {len(dark)}, jale {len(blown)}{flag}")
        res[clip.name] = info
    (out_dir / "review.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


# ---------------------------------------------------------------- analytics (Ask Studio ke numbers)

def _n(v) -> str:
    return f"{v:5.0f}" if v is not None else "    -"


def stats_table(story: Story) -> str:
    """reports/analytics.json -> table + format ke hisaab se average. File haath se/Claude se bharti hai (YouTube connect nahi)."""
    p = story.path("reports", "analytics.json")
    if not p.exists():
        return f"no analytics file: {p}"
    d = json.loads(p.read_text(encoding="utf-8"))
    rows = d.get("videos", [])
    out = [f"YouTube analytics ({d.get('as_of', '?')}), {len(rows)} shorts",
           f"{'short':34} {'fmt':8} {'sec':>4} {'ruke%':>6} {'dekha%':>7} {'@10s':>5} {'@30s':>5} {'views':>6}"]
    for r in sorted(rows, key=lambda r: -(r.get('viewed_pct') or 0)):
        out.append(f"{r['title'][:34]:34} {r.get('format', ''):8} {r.get('sec', 0):4.0f} {r.get('viewed_pct') or 0:6.1f} "
                   f"{r.get('apv') or 0:7.1f} {_n(r.get('r10'))} {_n(r.get('r30'))} {r.get('views') or 0:6d}")
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r.get("format", "?"), []).append(r)
    out.append("")
    for k, g in groups.items():
        def avg(key):
            v = [x[key] for x in g if x.get(key) is not None]
            return sum(v) / len(v) if v else 0.0
        out.append(f"  {k:10} n={len(g):2}  ruke {avg('viewed_pct'):.0f}%  dekha {avg('apv'):.0f}%  @10s {avg('r10'):.0f}%  @30s {avg('r30'):.0f}%")
    return "\n".join(out)


# ---------------------------------------------------------------- sound ka santulan (bina sune naapna)

def _rms_windows(path: Path, win: float = 0.4) -> np.ndarray:
    """WAV -> har `win` sec ki RMS (dBFS)."""
    import wave
    with wave.open(str(path), "rb") as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        x = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    k = int(sr * win)
    m = len(x) // k
    if not m:
        return np.zeros(0)
    r = np.sqrt((x[: m * k].reshape(m, k) ** 2).mean(axis=1) + 1e-12)
    return 20 * np.log10(r)


def audio_balance(story: Story, part: Part) -> dict:
    """Awaaz aur SFX ko alag-alag mix karke unka level naapo: SFX awaaz se kitne dB neeche hain.
    Thumb rule: bed/ambience awaaz se 14-22 dB neeche, ghatna wale sound (hit/whoosh) 6-12 dB neeche."""
    import dataclasses
    import tempfile
    from . import render
    tl = render.plan_timeline(story, part)
    st2 = story.model_copy(deep=True)
    st2.defaults.loudness = None
    quiet = lambda *_a, **_k: None  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        tv = dataclasses.replace(tl, segs=[dataclasses.replace(s, sfx=[]) for s in tl.segs], events=[], cuts=[],
                                 label_times=[], bg_audio=None)
        ts = dataclasses.replace(tl, segs=[dataclasses.replace(s, voice=None) for s in tl.segs])
        vw, sw = Path(tmp) / "v.wav", Path(tmp) / "s.wav"
        if not render._mix_audio(st2, tv, vw, quiet) or not render._mix_audio(st2, ts, sw, quiet):
            return {}
        v, s = _rms_windows(vw), _rms_windows(sw)
    n = min(len(v), len(s))
    v, s = v[:n], s[:n]
    speech = v > -40
    voice_db = float(np.median(v[speech])) if speech.any() else None
    act = s > -70
    out = {"voice_db": round(voice_db, 1) if voice_db is not None else None,
           "sfx_bed_db": round(float(np.median(s[act])), 1) if act.any() else None,
           "sfx_peak_db": round(float(np.percentile(s[act], 95)), 1) if act.any() else None,
           "sfx_silent_pct": round(float((~act).mean() * 100), 0)}
    if voice_db is not None and out["sfx_bed_db"] is not None:
        out["bed_gap"] = round(voice_db - out["sfx_bed_db"], 1)
        out["peak_gap"] = round(voice_db - out["sfx_peak_db"], 1)
    return out
