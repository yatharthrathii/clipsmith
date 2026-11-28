"""Script (.txt) -> Part timeline.

Script format (stories/<slug>/scripts/partNN.txt), Hinglish me samjhao:

    TITLE: सुबह 4:07
    NEW: Akash chalti train me uthta hai, bag me 8 lakh, phone baja
    END: तुम होते तो उठाते? Haan ya Na 👇
    HOOK: सुबह 4:07... एक चलती ट्रेन, ₹8 लाख...

    [SHOT clip] Extreme close-up of Akash's eyes snapping open on an upper berth | motion: eyes slowly open
    [SFX train_loop] [SFX ring]
    सुबह 4 बजकर 7 मिनट... मेरी आँख एक चलती ट्रेन में खुली।
    [SHOT image] Wide shot of the sleeper coach at night
    मुझे याद नहीं मैं इसमें कब चढ़ा।
    ROHIT (phone, flashback): "अकाश जी, बस एक आख़िरी बेट..."
    [OVERLAY call] MAT UTHANA calling...
    (pause)

Rules:
  - `KEY: value` header lines (TITLE, NEW, END, HOOK, BG, OUTPUT, VOICE) sirf file ke upar.
  - `[SHOT image|clip|overlay] description | motion: ...` naya shot shuru karta hai; neeche ki lines usi shot me.
  - `[SFX name]` apni line pe = agli line ke shuru me; line ke andar = us shabd ke paas.
  - `[OVERLAY kind] text` = current shot ke upar overlay (call/sms/note/live/ticket).
  - `[OVERLAY kind+] text` = wahi, par shot ki baaki saari lines pe bhi rehta hai (sticky).
  - `[OVERLAY sms bottom] text` = card ki jagah top/mid/bottom (chehra na dhake).
  - `[SHOT 2]` = wapas shot 2 ki image pe (nayi image nahi); `{punch}` line pe = reveal wala tez zoom + jhatka.
  - Bubble tail: `{up}`/`{down}` disha, `{tail-left}`/`{tail-right}` side (jab bolne wala bubble se alag taraf ho).
  - `NAME (mods): text` = side character. NAME story.json ke character/alias se match hota hai.
  - `(pause)` ya `*(…)*` = pichhli line ke baad 0.6s ki chuppi.
  - `#` se shuru = comment. Khaali line ignore.
  - Baaki sab = narrator ki line.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .story import Overlay, Part, Segment, Sfx, Shot, Story

HEADER_RE = re.compile(r"^(TITLE|NEW|END|HOOK|BG|OUTPUT|NOTE|VOICE)\s*:\s*(.*)$", re.I)
SHOT_RE = re.compile(r"^\[SHOT\s+(image|clip|overlay|\d+)\]\s*(.*)$", re.I)  # [SHOT 2] = wapas shot 2 ki image
# [SFX name] | [SFX name 1.5] (1.5s baad) | [SFX name v=0.4] (volume) | [SFX name 1.5 v=0.4]
SFX_RE = re.compile(r"\[SFX\s+([\w\-]+)(?:\s+(?!v=)([\d.]+))?(?:\s+v=([\d.]+))?\]", re.I)
OVERLAY_RE = re.compile(r"^\[OVERLAY\s+(\w+)(\+)?(?:\s+(top|mid|bottom))?\]\s*(.*)$", re.I)  # kind+ = poore shot tak; pos optional
SPEAKER_RE = re.compile(r"^([A-Za-zऀ-ॿ][\wऀ-ॿ .]{0,30}?)\s*(?:\(([^)]*)\))?\s*:\s+(.+)$")
PAUSE_RE = re.compile(r"^\(?\*?\(?\s*(pause|रुककर|ruk ?kar)\s*\)?\*?\)?$", re.I)
HOLD_RE = re.compile(r"^\[HOLD\s+([\d.]+)\]$", re.I)
CAPTION_RE = re.compile(r"^>>\s*(.*)$")                 # >> GHANTA 4 | Tower *backup* par.  (screen text, bola nahi jaata)
PACE_RE = re.compile(r"\{pace=([\d.]+)\}", re.I)       # {pace=0.95} = is line ka TTS pace
# bubble/caption ki jagah: {top} {mid} {bottom} {left} {right} {center}
POS_RE = re.compile(r"\{(top|mid|bottom|left|right|center|think|box|punch|up|down|tail-left|tail-right)\}", re.I)
# punch = reveal pe tez zoom; up/down = tail ki disha; tail-left/right = tail bubble ke kis side se nikle
DIRECTION_RE = re.compile(r"^\*?\((.*)\)\*?$")
PAUSE_SECONDS = 0.6
# Shabd ke hisaab se bolne ki speed (Hindi narration, dheere): ~2.3 shabd/sec
WORDS_PER_SEC = 2.3


@dataclass
class ParsedLine:
    text: str
    speaker: str | None = None
    mods: list[str] = field(default_factory=list)
    shot: int = 0
    sfx: list[Sfx] = field(default_factory=list)
    pause_after: float = 0.0
    note: str = ""
    caption: str | None = None
    voice_pace: float | None = None


def _strip_md(s: str) -> str:
    s = s.strip()
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"(?<!\*)\*(?!\*)(.+?)\*(?!\*)", r"\1", s)
    return s.strip()


def _estimate_dur(text: str) -> float:
    words = len(text.split())
    d = words / WORDS_PER_SEC + 0.4
    if "..." in text or "…" in text or "—" in text:
        d += 0.4
    return round(max(1.6, min(d, 9.0)), 2)


def parse_script(story: Story, text: str) -> tuple[dict, list[Shot], list[ParsedLine]]:
    headers: dict[str, str] = {}
    shots: list[Shot] = []
    lines: list[ParsedLine] = []
    pending_sfx: list[Sfx] = []
    cur_shot = 0
    in_header = True

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if in_header:
            m = HEADER_RE.match(line)
            if m:
                headers[m[1].upper()] = m[2].strip()
                continue
            in_header = False

        m = SHOT_RE.match(line)
        if m and m[1].isdigit():
            # purana shot dobara: aage ki lines usi image pe
            n_back = int(m[1])
            if not 1 <= n_back <= len(shots):
                raise ValueError(f"[SHOT {n_back}]: abhi tak sirf {len(shots)} shot hain")
            cur_shot = n_back
            continue
        if m:
            cur_shot = len(shots) + 1
            desc, motion = m[2], ""
            if "|" in desc:
                desc, _, rest = desc.partition("|")
                mm = re.search(r"motion\s*:\s*(.*)", rest, re.I)
                motion = mm[1].strip() if mm else rest.strip()
            shot = Shot(n=cur_shot, type=m[1].lower(), prompt=desc.strip(), motion=motion)
            shot.characters = _detect_characters(story, shot.prompt)
            shot.location = _detect_location(story, shot.prompt)
            shots.append(shot)
            continue

        m = OVERLAY_RE.match(line)
        if m:
            ov = Overlay(kind=m[1].lower(), text=m[4].strip(), sticky=bool(m[2]),
                         pos=(m[3].lower() if m[3] else None))
            # Overlay us line pe lagta hai jo isi shot me abhi aayi; shot abhi shuru hua ho
            # to placeholder banao, cleanup me agli asli line pe shift ho jayega.
            if lines and lines[-1].shot == cur_shot and lines[-1].text:
                lines[-1].__dict__.setdefault("_overlays", []).append(ov)
            else:
                ph = ParsedLine(text="", shot=cur_shot)
                ph.__dict__["_overlays"] = [ov]
                lines.append(ph)
            continue

        m = CAPTION_RE.match(line)
        if m:
            if lines and lines[-1].text:
                lines[-1].caption = m[1].strip()
            continue

        if PAUSE_RE.match(line):
            if lines:
                lines[-1].pause_after += PAUSE_SECONDS
            continue

        m = HOLD_RE.match(line)
        if m:
            # bina awaaz ka visual beat (jaise band aankhein 1.3s), subtitle nahi
            hl = ParsedLine(text="", shot=cur_shot, sfx=pending_sfx)
            hl.__dict__["_hold"] = float(m[1])
            pending_sfx = []
            lines.append(hl)
            continue

        # standalone SFX line(s)
        only_sfx = SFX_RE.sub("", line).strip() == ""
        if only_sfx:
            for mm in SFX_RE.finditer(line):
                pending_sfx.append(Sfx(name=mm[1], at=float(mm[2] or 0), volume=float(mm[3] or 0.8)))
            continue

        m = DIRECTION_RE.match(line)
        if m:
            note = _strip_md(m[1])
            if lines:
                lines[-1].note = (lines[-1].note + " " + note).strip()
            continue

        # dialogue / narration line
        speaker, mods, body = None, [], line
        m = SPEAKER_RE.match(_strip_md(line))
        if m:
            key = story.resolve_character(_strip_md(m[1]))
            if key:
                speaker = key
                mods = [x.strip().lower() for x in (m[2] or "").split(",") if x.strip()]
                body = m[3]
        body = _strip_md(body)
        for tag in POS_RE.findall(body):
            mods.append(tag.lower())
        body = POS_RE.sub('', body).strip()
        pm = PACE_RE.search(body)
        voice_pace = float(pm[1]) if pm else None
        body = PACE_RE.sub('', body).strip()
        if speaker is None and len(body) > 2 and body[0] in '"“' and body[-1] in '"”' \
                and body.count('"') + body.count('“') + body.count('”') == 2:
            speaker = story.narrator or None   # narrator khud bol raha hai -> bubble
        inline_sfx: list[Sfx] = []
        if SFX_RE.search(body):
            plain_len = max(1, len(SFX_RE.sub("", body)))
            for mm in SFX_RE.finditer(body):
                frac = len(SFX_RE.sub("", body[: mm.start()])) / plain_len
                inline_sfx.append(Sfx(name=mm[1], at=round(frac, 3) * -1,          # negative = fraction marker
                                      volume=float(mm[3] or 0.8)))
            body = SFX_RE.sub("", body)
            body = re.sub(r"\s{2,}", " ", body).strip()
        pl = ParsedLine(text=body, speaker=speaker, mods=mods, shot=cur_shot,
                        sfx=pending_sfx + inline_sfx, voice_pace=voice_pace)
        pending_sfx = []
        lines.append(pl)

    # khaali placeholder lines (overlay-before-text) hatao, overlays aage shift karo
    cleaned: list[ParsedLine] = []
    carry: list[Overlay] = []
    sticky: list[tuple[int, Overlay]] = []   # (shot, overlay) jo shot khatam hone tak har line pe lage
    for pl in lines:
        ovs = pl.__dict__.pop("_overlays", [])
        if not pl.text and "_hold" not in pl.__dict__:
            carry += ovs
            continue
        mine = carry + ovs
        carry = []
        sticky = [(sh, ov) for sh, ov in sticky if sh == pl.shot]
        pl.__dict__["_overlays"] = [ov for _, ov in sticky] + mine
        sticky += [(pl.shot, ov) for ov in mine if ov.sticky]
        cleaned.append(pl)
    return headers, shots, cleaned


def _detect_characters(story: Story, prompt: str) -> list[str]:
    p = prompt.lower()
    found = []
    for key, ch in story.characters.items():
        names = [key, ch.name.split()[0]] + ch.aliases
        if any(re.search(rf"\b{re.escape(n.lower())}\b", p) for n in names if n and n.isascii()):
            found.append(key)
    return found


def _detect_location(story: Story, prompt: str) -> str | None:
    p = prompt.lower()
    for key, loc in story.locations.items():
        names = [key, loc.name] + loc.aliases
        if any(n and n.isascii() and n.lower() in p for n in names):
            return key
    return None


def _reading_dur(text: str) -> float:
    """Reel card: padhne ka time (~3.2 shabd/sec + 0.7s), 2.0s se 4.8s ke beech."""
    words = len(text.split())
    return round(max(2.0, min(words / 3.2 + 0.7, 4.8)), 2)


REEL_MOVES = [[1.0, 1.10], [1.12, 1.0], [1.04, 1.14], [1.10, 1.02]]


def script_hash(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def build_part(story: Story, n: int, text: str, existing: Part | None = None) -> Part:
    """Script se Part banao. `existing` ho to visuals/zoom/focus/dur id ke hisaab se bachao."""
    headers, shots, lines = parse_script(story, text)
    part = Part(part=n)
    if existing:
        part = existing.model_copy(deep=True)
        part.shots = []
        part.segments = []
    part.title = headers.get("TITLE", part.title)
    part.new_event = headers.get("NEW", part.new_event)
    part.end_question = headers.get("END", part.end_question)
    part.hook = headers.get("HOOK", part.hook)
    if headers.get("BG"):
        part.bg_audio = headers["BG"]
    if headers.get("OUTPUT"):
        part.output = headers["OUTPUT"]
    if headers.get("VOICE"):
        part.voice = headers["VOICE"].strip()       # is part ki awaaz: elevenlabs | sarvam | profile ka naam
    part.shots = shots
    part.script_hash = script_hash(text)

    old = {s.id: s for s in (existing.segments if existing else [])}

    old_by_text = {(o.text, o.speaker): o for o in old.values() if o.text}
    segs: list[Segment] = []
    n_line = n_hold = 0
    for pl in lines:
        hold = pl.__dict__.get("_hold")
        if hold is not None:
            n_hold += 1
            sid = f"h{n_hold}"
            seg = Segment(id=sid, text="", shot=pl.shot, dur=hold, subtitle=False,
                          zoom=[1.0, 1.03])
        else:
            n_line += 1
            sid = f"l{n_line}"
            seg = Segment(id=sid, text=pl.text, speaker=pl.speaker, mods=pl.mods, shot=pl.shot,
                          dur=_estimate_dur(pl.text), pause_after=pl.pause_after, note=pl.note,
                          caption=pl.caption, voice_pace=pl.voice_pace)
        # sfx: negative `at` = fraction of line -> seconds
        for sx in pl.sfx:
            at = sx.at
            if at < 0:
                at = round(-at * seg.dur, 2)
            seg.sfx.append(Sfx(name=sx.name, at=at, volume=sx.volume))
        seg.overlays = list(pl.__dict__.get("_overlays", []))
        if pl.speaker:
            ch = story.characters.get(pl.speaker)
            if ch and not ch.face_visible:
                seg.desat = seg.desat if seg.desat is not None else 0.3
        if "flashback" in pl.mods:
            seg.desat = 0.3
        o = old.get(sid)
        if o is not None and o.text != pl.text:
            # line beech me judi/hati -> IDs shift; purana segment text se dhundho, warna kuch mat uthao
            o = old_by_text.get((pl.text, pl.speaker))
        if o:
            # visuals + timing jo user ne haath se set kiye the, bachao
            seg.image, seg.clip = o.image, o.clip
            seg.zoom, seg.focus = o.zoom, o.focus
            seg.fx = o.fx
            seg.subtitle = o.subtitle
            if o.desat is not None:
                seg.desat = o.desat
            if o.text == seg.text:
                seg.dur = o.dur
            if o.overlays and not seg.overlays:
                seg.overlays = o.overlays
            if o.sfx and not seg.sfx:
                seg.sfx = o.sfx
        # {punch} tag script se aata hai, purane JSON se nahi
        if "punch" in pl.mods:
            seg.fx = {**seg.fx, "punch": 1.0}
        else:
            seg.fx = {k: v for k, v in seg.fx.items() if k != "punch"}
        segs.append(seg)
    if story.style == "reel":
        _reelify(story, part, segs, old)
    part.segments = segs
    return part


def _reelify(story: Story, part: Part, segs: list[Segment], old: dict) -> None:
    """Reel: har slide padhne layak lambi; ek hi image pe lagaatar slides aage zoom; end card ke liye hold."""
    k = 0
    run_shot = None
    for i, seg in enumerate(segs):
        o = old.get(seg.id)
        if seg.text:
            seg.dur = _reading_dur(seg.text)   # reel: timing hamesha formula se (awaaz nahi hoti)
            if seg.fx.get("punch"):
                seg.dur = max(seg.dur, 2.8)   # reveal ko saans lene do
            if i == 0:
                # title card ke peeche pehli line chhup jaati hai: title hatne ke baad 1.5s aur do
                tu = part.title_until if part.title_until is not None else story.defaults.title_until
                seg.dur = max(seg.dur, round(tu + 1.5, 2))
        if o and o.zoom != [1.0, 1.08]:
            run_shot = seg.shot
            continue  # user ka set kiya zoom (build_part pehle hi copy kar chuka)
        if seg.shot == run_shot and i > 0:
            prev = segs[i - 1]
            seg.zoom = [prev.zoom[1], round(min(prev.zoom[1] + 0.07, 1.45), 2)]
        else:
            seg.zoom = list(REEL_MOVES[k % len(REEL_MOVES)])
            k += 1
        run_shot = seg.shot
    end_dur = part.endcard_dur if part.endcard_dur is not None else story.defaults.endcard_dur
    if segs and part.end_question and segs[-1].id != "end":
        last = segs[-1]
        segs.append(Segment(id="end", text="", shot=last.shot, dur=end_dur, subtitle=False,
                            zoom=[last.zoom[1], round(last.zoom[1] + 0.02, 2)], focus=list(last.focus),
                            desat=last.desat))


def import_script(story: Story, n: int, path: Path | None = None) -> Part:
    from .story import load_part, save_part
    p = path or story.script_file(n)
    text = p.read_text(encoding="utf-8")
    existing = None
    if story.part_json(n).exists():
        existing = load_part(story, n)
    part = build_part(story, n, text, existing)
    save_part(story, part)
    return part
