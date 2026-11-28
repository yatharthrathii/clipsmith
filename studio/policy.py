"""Policy Guard: har part ka YouTube-monetization risk score card.

Ye GUARANTEE nahi hai. rules/policy_rules.json ke signals (NOTES.md research) ko check karta hai aur
RED / YELLOW / GREEN ke saath seedha bolta hai kya theek karna hai. Build kabhi nahi rokta: faisla tera.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import assets
from .config import RULES_DIR
from .render import plan_timeline
from .story import Part, Story, load_part

RULES_PATH = RULES_DIR / "policy_rules.json"


def load_rules() -> dict:
    return json.loads(RULES_PATH.read_text(encoding="utf-8"))


@dataclass
class Check:
    key: str
    title: str
    level: str            # green | yellow | red | info
    score: float          # 0..1 of weight
    weight: int
    detail: str
    fix: str = ""

    @property
    def points(self) -> float:
        return round(self.score * self.weight, 1)


@dataclass
class Report:
    story: str
    part: int
    checks: list[Check] = field(default_factory=list)
    score: int = 0
    band: str = "red"
    generated_at: str = ""
    disclaimer: str = ("This score is not a YouTube guarantee. A human reviewer makes the final call. "
                       "It only catches known 'inauthentic content' signals.")

    @property
    def reds(self) -> list[Check]:
        return [c for c in self.checks if c.level == "red"]

    @property
    def yellows(self) -> list[Check]:
        return [c for c in self.checks if c.level == "yellow"]

    def to_dict(self) -> dict:
        return {
            "story": self.story, "part": self.part, "score": self.score, "band": self.band,
            "generated_at": self.generated_at, "disclaimer": self.disclaimer,
            "checks": [{"key": c.key, "title": c.title, "level": c.level, "points": c.points,
                        "weight": c.weight, "detail": c.detail, "fix": c.fix} for c in self.checks],
        }

    def to_markdown(self) -> str:
        icon = {"green": "🟢", "yellow": "🟡", "red": "🔴", "info": "ℹ️"}
        out = [f"# Policy Guard — {self.story} Part {self.part}", "",
               f"**Score: {self.score}/100 ({self.band.upper()})**  ·  {self.generated_at}", "",
               f"> {self.disclaimer}", ""]
        for c in self.checks:
            out.append(f"- {icon[c.level]} **{c.title}** ({c.points}/{c.weight}): {c.detail}")
            if c.fix and c.level in ("red", "yellow"):
                out.append(f"  - Fix: {c.fix}")
        return "\n".join(out)


def _contains_any(text: str, words: list[str]) -> list[str]:
    t = text.lower()
    return [w for w in words if re.search(rf"(?<![a-z0-9]){re.escape(w.lower())}(?![a-z0-9])", t)]


def _full_text(story: Story, part: Part) -> str:
    bits = [part.title, part.end_question, part.hook, part.new_event, part.upload.title or "",
            part.upload.description or ""]
    bits += [s.text for s in part.segments]
    bits += [o.text for s in part.segments for o in s.overlays]
    bits += [sh.prompt for sh in part.shots]
    return "\n".join(b for b in bits if b)


def _structure_signature(story: Story, part: Part) -> list[tuple]:
    """Per segment (asli lambai 0.5 s steps, caption zone, visual type). Pehle parsed `dur` (reading cap = sab 4.8) + zoom cycle tha ->
    clip wale explainer parts ka signature hamesha same (do alag shorts '88%' same dikhte the). Ab voice timing se."""
    zones = {}
    for seg in part.segments:
        zones[seg.id] = "top" if "top" in seg.mods else "bottom" if "bottom" in seg.mods else "mid"
    try:
        tl = plan_timeline(story, part)
        return [(round((ts.end - ts.start) * 2) / 2, zones.get(ts.id, "mid"), ts.visual) for ts in tl.segs if ts.id in zones]
    except Exception:  # noqa: BLE001  (voice/clips missing -> parsed dur fallback)
        return [(round(seg.dur * 2) / 2, zones[seg.id], "clip" if seg.clip else "image" if seg.image else "missing") for seg in part.segments]


def _similarity(a: list[tuple], b: list[tuple]) -> float:
    if not a or not b:
        return 0.0
    n = min(len(a), len(b))
    same = sum(1 for x, y in zip(a[:n], b[:n]) if x == y)
    len_pen = abs(len(a) - len(b)) / max(len(a), len(b))
    return max(0.0, same / n - len_pen)


def audio_credits(story: Story, part: Part) -> list[str]:
    """Jo SFX/music CC BY hai, uski attribution line (licenses.json ka 'attribution' field)."""
    lib = assets.sfx_library(story)
    used = {x.name for s in part.segments for x in s.sfx}
    bg_rel = part.bg_audio or story.defaults.bg_audio
    if bg_rel:
        used.add(Path(bg_rel).stem)
    return sorted({lib[n]["attribution"] for n in used if n in lib and lib[n].get("attribution")})


def build_description(story: Story, part: Part) -> str:
    if part.upload.description:
        return part.upload.description
    tpl = story.upload.description
    desc = tpl.format(hook=part.hook or part.new_event, playlist=story.upload.playlist_id or "(playlist link)",
                      hashtags=" ".join(story.upload.hashtags), story=story.title, part=part.part,
                      part_title=part.title)
    credits = audio_credits(story, part)
    if credits:
        desc += "\n\nCredits: " + " · ".join(credits)
    return desc


def build_title(story: Story, part: Part) -> str:
    if part.upload.title:
        return part.upload.title
    return story.upload.title.format(story=story.title, part=part.part, part_title=part.title)


def evaluate(story: Story, part: Part, rules: dict | None = None) -> Report:
    R = rules or load_rules()
    Wt, Th = R["weights"], R["thresholds"]
    tl = plan_timeline(story, part)
    st = assets.part_status(story, part)
    rep = Report(story=story.slug, part=part.part, generated_at=datetime.now().strftime("%Y-%m-%d %H:%M"))
    C = rep.checks

    # 1. narrator = human voice
    narr = [s for s in tl.segs if s.text and (s.speaker is None or s.speaker == story.narrator)]
    n_tts = sum(1 for s in narr if s.voice_source not in ("human", "missing", "none"))   # sarvam/elevenlabs/koi bhi TTS
    n_missing = sum(1 for s in narr if s.voice_source == "missing")
    n_ok = sum(1 for s in narr if s.voice_source == "human")
    narr_ch = story.characters.get(story.narrator)
    tts_sources = ("sarvam", "elevenlabs")
    part_voice = (getattr(part, "voice", None) or "").split(":")[0]
    narrator_tts_chosen = bool(narr_ch and (
        narr_ch.voice.source in tts_sources or part_voice in tts_sources
        or (part_voice in narr_ch.voices and narr_ch.voices[part_voice].source in tts_sources)))
    if n_tts and narrator_tts_chosen:
        # User ne jaan-boojh ke TTS narrator chuna hai: block nahi, par warning poori.
        C.append(Check("narrator_human", "Narrator voice", "yellow", 0.25, Wt["narrator_human"],
                       f"{n_tts} narrator lines are TTS (chosen in story.json). AI script + AI voice + AI visuals is YouTube's full "
                       "'inauthentic' set. What protects you: a distinct event per part, your own story/editing, disclosure.",
                       "To lower the risk, record the narration yourself; the policy then turns GREEN."))
    elif n_tts:
        C.append(Check("narrator_human", "Narrator voice", "red", 0, Wt["narrator_human"],
                       f"{n_tts} narrator lines are TTS. AI script + AI voice is the strongest 'inauthentic' signal.",
                       "Record the narrator lines yourself (03-voice/partNN/lN.mp3). Use TTS only for side characters."))
    elif narrator_tts_chosen and n_missing:
        C.append(Check("narrator_human", "Narrator voice", "yellow", 0.25, Wt["narrator_human"],
                       f"Narrator is TTS, {n_missing}/{len(narr)} lines not generated yet (TTS key / `voice tts`).",
                       "Run `python -m studio voice tts <slug> <part>`. A human recording would make this GREEN."))
    elif n_missing == len(narr):
        C.append(Check("narrator_human", "Narrator voice", "yellow", 0.3, Wt["narrator_human"],
                       f"0 of {len(narr)} narrator lines are recorded. The video has no voice yet.",
                       "Record the whole narration in one take, then split it into lines with `studio voice split`."))
    elif n_missing:
        C.append(Check("narrator_human", "Narrator voice", "yellow", 0.6, Wt["narrator_human"],
                       f"{n_ok}/{len(narr)} narrator lines are human, {n_missing} missing.",
                       "Record the remaining lines."))
    else:
        C.append(Check("narrator_human", "Narrator voice", "green", 1, Wt["narrator_human"],
                       f"All {len(narr)} narrator lines are your own voice (manifest: human)."))

    # 2. motion clips
    clips = tl.stats["clips_used"]
    planned = st["clips_planned"]
    if clips >= Th["clips_green"]:
        C.append(Check("motion_clips", "Real motion clips", "green", 1, Wt["motion_clips"],
                       f"{clips} shots use animated clips ({planned} planned)."))
    elif clips >= Th["clips_yellow"]:
        C.append(Check("motion_clips", "Real motion clips", "yellow", 0.5, Wt["motion_clips"],
                       f"Only {clips} clip(s); {planned} planned.",
                       "Render at least 2 motion clips (05-clips/partNN/pNN_shotSS.mp4)."))
    else:
        C.append(Check("motion_clips", "Real motion clips", "red", 0, Wt["motion_clips"],
                       "0 motion clips. Stills + zoom only = 'image slideshow' (YouTube's explicit example).",
                       f"Render clips for the {planned} planned clip shots."))

    # 3. stills ratio
    ratio = tl.stats["stills_ratio"]
    if ratio >= Th["stills_ratio_red"]:
        lvl, sc = "red", 0
    elif ratio >= Th["stills_ratio_yellow"]:
        lvl, sc = "yellow", 0.5
    else:
        lvl, sc = "green", 1
    C.append(Check("stills_ratio", "Share of stills", lvl, sc, Wt["stills_ratio"],
                   f"{int(ratio * 100)}% of the time is still image + zoom, {int(tl.stats['clip_seconds'])} s of clips.",
                   "Move long lines onto clip shots or split the shot." if lvl != "green" else ""))

    # 4. disclosure
    desc = build_description(story, part)
    req = R["required_description_phrases"]
    has_phrase = all(any(alt.lower() in desc.lower() for alt in p.split('|')) for p in req)
    if not story.ai_visuals and story.genre in ("explainer", "documentary", "education"):
        has_phrase = True   # non-fiction, visuals apne: 'kaalpanik' likhna galat hoga
    label_ok = part.upload.synthetic_label or not story.ai_visuals
    if label_ok and has_phrase and not part.upload.made_for_kids:
        C.append(Check("disclosure", "AI disclosure + description", "green", 1, Wt["disclosure"],
                       ("Synthetic label ON" if part.upload.synthetic_label else
                        "Own visuals (ai_visuals=false), no label needed") + ", description OK, not made for kids."))
    else:
        probs = []
        if not label_ok:
            probs.append("synthetic label OFF")
        if not has_phrase:
            probs.append(f"description lacks {req}")
        if part.upload.made_for_kids:
            probs.append("made_for_kids=true (comments off, fewer ads)")
        C.append(Check("disclosure", "AI disclosure + description", "red", 0, Wt["disclosure"],
                       "; ".join(probs), "parts/partNN.json -> upload.synthetic_label=true, and fix the description template."))

    # 5. banned terms
    full = _full_text(story, part) + "\n" + desc + "\n" + build_title(story, part)
    hits = _contains_any(full, R["banned_terms"]["brands"] + R["banned_terms"]["ringtones"])
    sfx_names = " ".join(assets.sfx_library(story).keys())
    hits += [f"sfx:{h}" for h in _contains_any(sfx_names, R["banned_terms"]["ringtones"])]
    if hits:
        C.append(Check("banned_terms", "Real brand / trademark", "red", 0, Wt["banned_terms"],
                       f"Found: {', '.join(hits)}", "Use generic names ('betting app', 'loan app'). No real jingles or logos."))
    else:
        C.append(Check("banned_terms", "Real brand / trademark", "green", 1, Wt["banned_terms"], "No real brand/app/bank/ringtone names found."))
    bait = _contains_any(build_title(story, part) + " " + (part.hook or ""), R["emotional_bait_terms"])
    if bait:
        C.append(Check("emotional_bait", "Emotional-bait title/hook", "yellow", 0, 0,
                       f"In title/hook: {', '.join(bait)}. A main target of YouTube's July 2026 enforcement.",
                       "No 'true story'-style claims in the title for fiction."))

    # 6. distinct episode
    ne = (part.new_event or "").strip()
    others = [load_part(story, n) for n in story.list_parts() if n != part.part]
    dup = [o.part for o in others if o.new_event.strip() and o.new_event.strip() == ne]
    if len(ne) < Th["min_new_event_chars"]:
        C.append(Check("distinct_episode", "What is new in this part", "yellow", 0.3, Wt["distinct_episode"],
                       "The NEW: line in the script is empty or short. Reviewers look for a distinct storyline per episode.",
                       "Write this part's new event after NEW: in scripts/partNN.txt (1-2 lines), then import."))
    elif dup:
        C.append(Check("distinct_episode", "What is new in this part", "red", 0, Wt["distinct_episode"],
                       f"NEW: line is the same as Part {dup}.", "Every part needs a new event."))
    else:
        C.append(Check("distinct_episode", "What is new in this part", "green", 1, Wt["distinct_episode"], f"NEW: {ne[:90]}…"))

    # 7. template repetition (structure vs other parts)
    sig = _structure_signature(story, part)
    sims = [(o.part, _similarity(sig, _structure_signature(story, o))) for o in others]
    worst = max(sims, key=lambda x: x[1]) if sims else (None, 0.0)
    same_end = [o.part for o in others if o.end_question.strip() and o.end_question.strip() == part.end_question.strip()]
    if worst[1] >= Th["repetition_red"] or same_end:
        C.append(Check("template_repetition", "Template repetition", "red", 0, Wt["template_repetition"],
                       f"Structure {int(worst[1] * 100)}% the same as Part {worst[0]}" + (f"; end question same as Part {same_end}" if same_end else ""),
                       "Change shot lengths/zoom/order and give every part its own end question."))
    elif worst[1] >= Th["repetition_yellow"]:
        C.append(Check("template_repetition", "Template repetition", "yellow", 0.5, Wt["template_repetition"],
                       f"Structure {int(worst[1] * 100)}% similar to Part {worst[0]}.", "Vary it a little (clip positions, pacing)."))
    else:
        C.append(Check("template_repetition", "Template repetition", "green", 1, Wt["template_repetition"],
                       f"Max {int(worst[1] * 100)}% structural overlap with other parts." if sims else "First part, nothing to compare."))

    # 8. hook
    fta = tl.stats["first_text_at"]
    if fta is None:
        C.append(Check("hook", "First 2 seconds", "red", 0, Wt["hook"], "No lines at all.", "Write the script."))
    elif fta > Th["hook_max_seconds"] or tl.title_until > Th["title_overlay_max_seconds"]:
        C.append(Check("hook", "First 2 seconds", "yellow", 0.4, Wt["hook"],
                       f"First line starts at {fta:.1f} s, title until {tl.title_until:.1f} s.",
                       "Hook within 2 s; shorten the title overlay (defaults.title_until)."))
    else:
        C.append(Check("hook", "First 2 seconds", "green", 1, Wt["hook"], f"First line at {fta:.1f} s, title until {tl.title_until:.1f} s."))

    # 9. duration
    tot = tl.total
    if tot < Th["duration_min"] or tot > Th["duration_max"]:
        C.append(Check("duration", "Length", "red", 0, Wt["duration"], f"{tot:.0f} s: outside the Shorts range ({Th['duration_min']}-{Th['duration_max']} s).", "Cut or extend the script."))
    elif tot > Th["duration_ideal_max"]:
        C.append(Check("duration", "Length", "yellow", 0.6, Wt["duration"], f"{tot:.0f} s. OK, but retention drops past 60 s.", "Cut lines that do not move the story."))
    else:
        C.append(Check("duration", "Length", "green", 1, Wt["duration"], f"{tot:.0f}s."))

    # 10. audio license
    lib = assets.sfx_library(story)
    used = {x.name for s in part.segments for x in s.sfx}
    bg_rel = part.bg_audio or story.defaults.bg_audio
    if bg_rel:
        used.add(Path(bg_rel).stem)
    unlicensed = [n for n in used if n in lib and not lib[n].get("license")]
    missing = [n for n in used if n not in lib]
    if missing or unlicensed:
        C.append(Check("audio_license", "Music/SFX license", "yellow", 0.4, Wt["audio_license"],
                       (f"Missing files: {missing}. " if missing else "") + (f"No license note: {unlicensed}." if unlicensed else ""),
                       "Record source + license of every file in 06-sfx-music/licenses.json."))
    else:
        C.append(Check("audio_license", "Music/SFX license", "green", 1, Wt["audio_license"], "Every audio file has a source/license note." if used else "No SFX used."))

    # 11. subtitles
    no_sub = [s.id for s in part.segments if s.text and not s.subtitle]
    C.append(Check("subtitles", "Subtitles", "green" if not no_sub else "yellow", 1 if not no_sub else 0.5,
                   Wt["subtitles"], "Every spoken line has a subtitle." if not no_sub else f"No subtitle: {no_sub}"))

    # 12. evidence of effort (info)
    ev = []
    if story.script_file(part.part).exists():
        ev.append("script")
    if n_ok:
        ev.append(f"{n_ok} recordings")
    if (story.path("characters")).exists() and any(story.path("characters").iterdir()):
        ev.append("character sheets")
    C.append(Check("effort", "Proof of effort (for appeals)", "info", 0, 0, ", ".join(ev) or "nothing"))

    if story.platform == "instagram":
        for c in C:
            if c.key in ("narrator_human", "motion_clips", "stills_ratio", "template_repetition"):
                c.level, c.weight = "info", 0
                c.detail = "Instagram reel: this YouTube monetization rule does not apply here. " + c.detail
        C.append(Check("platform", "Platform", "yellow", 0, 0,
                       "This is an image-slideshow reel: Instagram only. Do not post it on YouTube "
                       "(there an 'image slideshow' is an inauthentic-content risk).",
                       "For YouTube use the Short version with motion clips."))
    total_w = sum(c.weight for c in C)
    rep.score = int(round(100 * sum(c.points for c in C) / total_w)) if total_w else 0
    bands = R["score_bands"]
    rep.band = "green" if rep.score >= bands["green"] and not rep.reds else ("yellow" if rep.score >= bands["yellow"] else "red")
    if rep.reds and rep.band == "green":
        rep.band = "yellow"
    return rep


def save_report(story: Story, rep: Report) -> Path:
    d = story.path("reports")
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"policy_p{rep.part:02d}.md"
    p.write_text(rep.to_markdown(), encoding="utf-8")
    (d / f"policy_p{rep.part:02d}.json").write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def channel_checks(story: Story, upload_log: list[dict]) -> list[Check]:
    """Channel-level signals: upload cadence."""
    R = load_rules()
    out = []
    by_day: dict[str, int] = {}
    for u in upload_log:
        day = (u.get("published_at") or u.get("uploaded_at") or "")[:10]
        if day:
            by_day[day] = by_day.get(day, 0) + 1
    over = {d: n for d, n in by_day.items() if n > R["thresholds"]["uploads_per_day_max"]}
    if over:
        out.append(Check("cadence", "Upload cadence", "yellow", 0, 0, f"More than 1 upload on a day: {over}",
                         "Max 1 Short per day. Mass uploads look 'mass-produced' to reviewers."))
    else:
        out.append(Check("cadence", "Upload cadence", "green", 1, 0, "Roz max 1 upload."))
    return out
