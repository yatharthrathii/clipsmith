"""Story aur Part ke data models + load/save.

Story  = stories/<slug>/story.json   (characters, style lock, voices, upload templates, defaults)
Part   = stories/<slug>/parts/partNN.json (timeline: segments, shots, overlays, upload meta)
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from .config import DIRS, EXPLAINER_DIRS, STORIES_DIR


class Voice(BaseModel):
    source: str = "human"              # human | sarvam | elevenlabs | none
    speaker: Optional[str] = None      # Sarvam speaker id | ElevenLabs voice ka naam ya voice_id
    pace: float = 1.0                  # Sarvam pace | ElevenLabs speed (0.7-1.2 me clamp; isse zyada = tempo)
    pitch: float = 0.0
    filter: Optional[str] = None       # telephone | whisper | None
    language: str = "hi-IN"
    temperature: float = 0.6           # bulbul:v3 expressiveness 0.01-1.0
    tempo: float = 1.0                 # TTS ke baad ffmpeg atempo (pitch same), 1.15 = 15% tez
    model: Optional[str] = None        # provider ka model (ElevenLabs: eleven_v4 | eleven_v4_turbo | eleven_multilingual_v2 ...)
    stability: Optional[float] = None  # ElevenLabs 0-1 (kam = zyada bhaav, zyada = sapaat); None = voice ka apna
    similarity: Optional[float] = None # ElevenLabs similarity_boost 0-1
    style: Optional[float] = None      # ElevenLabs style 0-1
    context: bool = True               # ElevenLabs: aas-paas ki lines previous/next_text me (lehja juda rahe)
    lufs: Optional[float] = None       # har TTS line ko is loudness pe laao (jaise -19): do providers ka level barabar


class Character(BaseModel):
    name: str
    age: Optional[int] = None
    role: str = ""
    look: str = ""                     # prompt me paste hone wala description
    aliases: list[str] = Field(default_factory=list)   # script me jo naam likhe (Devanagari bhi)
    refs: list[str] = Field(default_factory=list)      # reference images (story-relative)
    voice: Voice = Field(default_factory=Voice)
    voices: dict[str, Voice] = Field(default_factory=dict)   # doosri awaazein naam se: {"elevenlabs": {...}}; part/CLI se chuno
    subtitle: dict[str, Any] = Field(default_factory=dict)   # {"color": "#ffd166", "italic": true}
    face_visible: bool = True


class Location(BaseModel):
    name: str
    prompt: str = ""
    ref: Optional[str] = None
    aliases: list[str] = Field(default_factory=list)


class UploadTemplate(BaseModel):
    title: str = "{story} | Part {part} — {part_title}"
    description: str = ("{hook}\n\nसारे पार्ट्स: {playlist}\n\n"
                        "⚠️ ये एक काल्पनिक कहानी है। सभी पात्र और घटनाएँ काल्पनिक हैं।\n"
                        "Visuals AI की मदद से बनाए गए हैं।\n\n{hashtags}")
    hashtags: list[str] = Field(default_factory=lambda: ["#hindistory", "#suspense", "#shorts"])
    playlist_id: Optional[str] = None
    category_id: str = "24"           # Entertainment
    default_language: str = "hi"
    publish_hour_ist: int = 19         # roz ka slot (shaam 7 baje)


class Defaults(BaseModel):
    fps: int = 30
    bg_audio: Optional[str] = None
    bg_volume: float = 0.2
    title_until: float = 2.6
    endcard_dur: float = 2.5
    voice_gap: float = 0.3
    disclaimer: bool = True            # upar 'काल्पनिक कहानी' strip (YouTube Shorts me rakho)
    watermark: Optional[str] = None    # story-relative full-frame PNG (07-overlays/watermark.png)
    title_top: int = 150               # title card kitna neeche (watermark se bachne ke liye)
    fade_in: float = 0.4               # shuru me kaale se fade (0 = turant pehla frame)
    fade_out: float = 0.5              # end pe kaale me fade (seconds)
    sfx_gain: float = 1.0              # saare SFX ka global multiplier (0.3 = bahut halke)
    voice_gain: float = 1.0            # narration ka multiplier (limiter aage hai)
    captions: str = "card"             # reel/comic captions: card | doc (bada number + chhoti line, >> syntax) | kinetic (doc + shabd ek-ek awaaz pe)
    caption_look: str = "classic"      # doc/kinetic ka look: classic (bada, beech me) | mini (chhota lower-third: accent patti + 54/36 px, baayein)
    end_cut: bool = False              # True = ant pe fade nahi, seedha cut (Shorts loop ke liye); fade_out ignore
    labels: str = "overlay"            # Blender clip ke saath <clip>.meta.json ke labels: overlay (2D callout build me) | off
    sfx_lib: bool = True               # True = [SFX naam] pehle asli recording (.cache/sfx/lib) se, na mile to story ka synth
    cut_sfx: float = 0.0               # > 0 = har hard cut pe halka whoosh (volume), clip meta ke "cuts" se
    label_sfx: float = 0.0             # > 0 = har 2D label ke aane pe halka tick (volume)
    loudness: Optional[float] = None   # LUFS target (jaise -14): final mix pe loudnorm; None = sirf limiter
    max_sec: Optional[float] = None    # lambai ka gate: script/timeline isse lambi ho to import/lint/hookcheck warn kare
    copy_to: Optional[str] = None      # final build ki copy is folder me "<Title>.mp4" naam se (upload folder)
    fx: dict[str, float] = Field(
        default_factory=lambda: {"grain": 0.35, "shake": 0.25, "flicker": 0.15, "vignette": 0.6})


class Story(BaseModel):
    slug: str
    title: str
    season: int = 1
    language: str = "hi"
    genre: str = "suspense"
    logline: str = ""
    style_lock: str = ""
    narrator: str = ""                 # character key jo narrate karta hai
    characters: dict[str, Character] = Field(default_factory=dict)
    locations: dict[str, Location] = Field(default_factory=dict)
    upload: UploadTemplate = Field(default_factory=UploadTemplate)
    defaults: Defaults = Field(default_factory=Defaults)
    notes: str = ""
    channel: str = ""                  # brand naam (title/end card pe)
    style: str = "short"               # short (voice + chhote subtitles) | reel (text-card slides, Instagram)
    platform: str = "youtube"          # youtube | instagram (policy checks isi se badalte hain)
    endcard_cta: str = "कमेंट में बताओ 👇"
    text_style: str = "card"           # reel me: card (neeche box) | comic (speech bubbles + caption box)
    caption_style: str = "box"         # comic me narration: box (cream card) | bold (safed bold text, kaali outline)
    ai_visuals: bool = True            # False = visuals apne (Blender sim/asli footage): synthetic label zaroori nahi
    channel_handle: str = ""           # @handle (end card pe)
    standalone: bool = False           # True = har part alag short (title card pe 'Part N' nahi, end card pe 'agla part' nahi)
    kind: str = "story"                # story (kahani: images/characters) | explainer (3D animation clips: kam folders)

    # --- paths ---
    @property
    def dir(self) -> Path:
        return STORIES_DIR / self.slug

    def path(self, kind: str, *parts: str) -> Path:
        base = self.dir / DIRS[kind]
        return base.joinpath(*parts) if parts else base

    def part_dir(self, kind: str, part: int) -> Path:
        return self.path(kind, f"part{part:02d}")

    def part_json(self, part: int) -> Path:
        return self.path("parts", f"part{part:02d}.json")

    def script_file(self, part: int) -> Path:
        return self.path("scripts", f"part{part:02d}.txt")

    def list_parts(self) -> list[int]:
        out = []
        for p in sorted(self.path("parts").glob("part*.json")):
            m = re.match(r"part(\d+)\.json", p.name)
            if m:
                out.append(int(m[1]))
        return out

    def list_scripts(self) -> list[int]:
        out = []
        for p in sorted(self.path("scripts").glob("part*.txt")):
            m = re.match(r"part(\d+)\.txt", p.name)
            if m:
                out.append(int(m[1]))
        return out

    def resolve_character(self, name: str) -> Optional[str]:
        """Script me likha naam (ROHIT / आंटी / CALL) -> character key."""
        n = name.strip().lower()
        for key, ch in self.characters.items():
            if n == key.lower() or n == ch.name.lower() or n == ch.name.split()[0].lower():
                return key
            if any(n == a.lower() for a in ch.aliases):
                return key
        return None

    def save(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / "story.json").write_text(
            json.dumps(self.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")

    def ensure_dirs(self) -> None:
        keys = EXPLAINER_DIRS if self.kind == "explainer" else tuple(DIRS)
        for k in keys:
            (self.dir / DIRS[k]).mkdir(parents=True, exist_ok=True)


class Sfx(BaseModel):
    name: str
    at: float = 0.0                    # seconds from segment start
    volume: float = 0.8


class Shot(BaseModel):
    n: int
    type: str = "image"                # image | clip | overlay
    prompt: str = ""                   # English shot description
    motion: str = ""                   # clip ke liye motion prompt
    characters: list[str] = Field(default_factory=list)
    location: Optional[str] = None
    recut: Optional[list[list[float]]] = None   # clip ke tukdon ka naya order [[start, end], ...] seconds (cold open: ghatna pehle), bina re-render


class Overlay(BaseModel):
    kind: str                          # call | sms | note | live | ticket | custom
    text: str = ""
    file: Optional[str] = None         # overlays folder me rendered PNG
    at: float = 0.0
    until: Optional[float] = None      # None = segment end tak
    sticky: bool = False               # True = isi shot ki aage ki lines pe bhi rahe ([OVERLAY kind+])
    pos: Optional[str] = None          # top | mid | bottom: card ki jagah override ([OVERLAY sms bottom])


class Segment(BaseModel):
    id: str
    text: str = ""
    speaker: Optional[str] = None      # None = narrator
    mods: list[str] = Field(default_factory=list)      # phone, flashback, whisper, camera
    shot: int = 0
    image: Optional[str] = None        # images/partNN/<file>
    clip: Optional[str] = None         # clips/partNN/<file>
    dur: float = 3.0                   # fallback jab voice file na ho
    pause_after: float = 0.0
    zoom: list[float] = Field(default_factory=lambda: [1.0, 1.08])
    focus: list[float] = Field(default_factory=lambda: [0.5, 0.45])
    desat: Optional[float] = None
    fx: dict[str, float] = Field(default_factory=dict)
    sfx: list[Sfx] = Field(default_factory=list)
    overlays: list[Overlay] = Field(default_factory=list)
    subtitle: bool = True
    note: str = ""
    caption: Optional[str] = None      # screen text (>> "GHANTA 4 | Tower backup par."), None = spoken text
    voice_pace: Optional[float] = None # {pace=0.95}: is line ka TTS pace


class PartUpload(BaseModel):
    model_config = ConfigDict(extra="allow")   # haath se jode fields (kuch bhi) import/save me na udein
    title: Optional[str] = None
    description: Optional[str] = None
    synthetic_label: bool = True       # "Altered or synthetic content" = Yes
    made_for_kids: bool = False
    tags: list[str] = Field(default_factory=list)
    pinned_comment: Optional[str] = None
    publish_at: Optional[str] = None   # ISO datetime
    video_id: Optional[str] = None
    uploaded_at: Optional[str] = None


class Part(BaseModel):
    model_config = ConfigDict(extra="allow")   # notes jaise extra fields re-import pe bache rahen
    part: int
    title: str = ""
    new_event: str = ""                # is part me kya NAYA hota hai (policy: distinct storyline)
    end_question: str = ""
    hook: str = ""                     # description ki pehli line
    fps: Optional[int] = None
    output: Optional[str] = None
    title_overlay: Optional[str] = None
    title_until: Optional[float] = None
    disclaimer: Optional[str] = None
    endcard: Optional[str] = None
    endcard_dur: Optional[float] = None
    bg_audio: Optional[str] = None
    bg_volume: Optional[float] = None
    shots: list[Shot] = Field(default_factory=list)
    segments: list[Segment] = Field(default_factory=list)
    upload: PartUpload = Field(default_factory=PartUpload)
    script_hash: Optional[str] = None
    sim: Optional[str] = None          # explainer: sims/explain/<script>.py jo is part ke clips banata hai
    voice: Optional[str] = None        # is part ki awaaz: character.voices ka naam ya provider (script header VOICE:); None = default
    watermark: Optional[bool] = None   # False = is part pe story ka watermark overlay nahi (naam scene ke andar); None = story default
    notes: str = ""

    def seg(self, sid: str) -> Optional[Segment]:
        return next((s for s in self.segments if s.id == sid), None)

    def shot_of(self, n: int) -> Optional[Shot]:
        return next((s for s in self.shots if s.n == n), None)


# ---------------------------------------------------------------- loaders

def list_stories() -> list[Story]:
    out = []
    if not STORIES_DIR.exists():
        return out
    for d in sorted(STORIES_DIR.iterdir()):
        if (d / "story.json").exists():
            try:
                out.append(load_story(d.name))
            except Exception as e:  # noqa: BLE001
                print(f"[story] {d.name}: load fail: {e}")
    return out


def load_story(slug: str) -> Story:
    p = STORIES_DIR / slug / "story.json"
    if not p.exists():
        raise FileNotFoundError(f"Story nahi mili: {p}")
    data = json.loads(p.read_text(encoding="utf-8"))
    data.setdefault("slug", slug)
    return Story.model_validate(data)


def load_part(story: Story, n: int) -> Part:
    p = story.part_json(n)
    if not p.exists():
        raise FileNotFoundError(f"Part JSON nahi mila: {p}")
    return Part.model_validate(json.loads(p.read_text(encoding="utf-8")))


def save_part(story: Story, part: Part) -> Path:
    p = story.part_json(part.part)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(part.model_dump(exclude_none=True), ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return p


def part_output_name(story: Story, part: Part) -> str:
    return part.output or f"{story.slug.upper()}-P{part.part:02d}.mp4"
