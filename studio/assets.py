"""Asset manager: har segment ke liye image/clip/voice/sfx/overlay ka status + review checklist.

Naming: 04-images/partNN/pNN_shotSS.png (ya _a/_b variants), 05-clips/partNN/pNN_shotSS.mp4
Review: 04-images/partNN/review.json  {"p01_shot03.png": {"ok": true, "checks": {...}, "note": ""}}
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .config import IMAGE_EXTS, VIDEO_EXTS
from .story import Part, Segment, Story

REVIEW_CHECKS = [
    ("face", "Chehra reference se match karta hai"),
    ("hands", "Haath/ungliyan theek (6 ungli nahi, muda hua nahi)"),
    ("text", "Koi AI text/logo/brand/watermark nahi"),
    ("continuity", "Kapde, ghadi, nishaan, location pichhle shot jaise"),
    ("frame", "9:16 me zaroori cheez beech me, zoom ke liye jagah"),
]


def _shot_files(folder: Path, part: int, shot: int, exts: tuple[str, ...]) -> list[Path]:
    if not folder.exists():
        return []
    # p01_shot02.png, p01_shot02b.png, p01_shot02_call.png, p01_shot02_2p5d.mp4 (par p01_shot021 nahi)
    pat = re.compile(rf"^p{part:02d}_shot{shot:02d}(?![0-9])\w*\.", re.I)
    return sorted(p for p in folder.iterdir() if p.suffix.lower() in exts and pat.match(p.name))


def resolve_image(story: Story, part: Part, seg: Segment) -> Path | None:
    folder = story.part_dir("images", part.part)
    if seg.image:
        p = folder / seg.image
        return p if p.exists() else None
    files = _shot_files(folder, part.part, seg.shot, IMAGE_EXTS)
    return files[0] if files else None


def resolve_clip(story: Story, part: Part, seg: Segment) -> Path | None:
    folder = story.part_dir("clips", part.part)
    if seg.clip:
        p = folder / seg.clip
        return p if p.exists() else None
    files = _shot_files(folder, part.part, seg.shot, VIDEO_EXTS)
    return files[0] if files else None


def resolve_sfx(story: Story, name: str) -> Path | None:
    d = story.path("sfx")
    for ext in (".mp3", ".wav", ".ogg", ".m4a", ".flac"):
        p = d / f"{name}{ext}"
        if p.exists():
            return p
    return None


def sfx_library(story: Story) -> dict:
    """06-sfx-music/ ki files + licenses.json (source/license) -> {name: {...}}."""
    d = story.path("sfx")
    lic_p = d / "licenses.json"
    lic = json.loads(lic_p.read_text(encoding="utf-8")) if lic_p.exists() else {}
    out = {}
    if d.exists():
        for p in sorted(d.iterdir()):
            if p.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a", ".flac"):
                out[p.stem] = {"file": p.name, **lic.get(p.name, lic.get(p.stem, {}))}
    return out


def load_review(story: Story, part: int) -> dict:
    p = story.part_dir("images", part) / "review.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def save_review(story: Story, part: int, data: dict) -> None:
    d = story.part_dir("images", part)
    d.mkdir(parents=True, exist_ok=True)
    (d / "review.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def part_status(story: Story, part: Part) -> dict:
    """UI/CLI/policy ke liye ek nazar me sab."""
    from .audio import load_manifest, voice_source

    manifest = load_manifest(story, part.part)
    review = load_review(story, part.part)
    sfx_lib = sfx_library(story)
    rows = []
    for s in part.segments:
        img = resolve_image(story, part, s)
        clip = resolve_clip(story, part, s)
        shot = part.shot_of(s.shot)
        rows.append({
            "id": s.id, "shot": s.shot, "shot_type": shot.type if shot else "image",
            "speaker": s.speaker, "text": s.text,
            "image": img.name if img else None,
            "image_reviewed": bool(img and review.get(img.name, {}).get("ok")),
            "clip": clip.name if clip else None,
            "voice": voice_source(story, part.part, s, manifest),
            "sfx": [{"name": x.name, "found": x.name in sfx_lib} for x in s.sfx],
            "overlays": [o.kind for o in s.overlays],
            "visual": "clip" if clip else ("image" if img else "missing"),
        })
    shots = []
    for sh in part.shots:
        segs = [r for r in rows if r["shot"] == sh.n]
        shots.append({
            "n": sh.n, "type": sh.type, "prompt": sh.prompt,
            "image": next((r["image"] for r in segs if r["image"]), None),
            "clip": next((r["clip"] for r in segs if r["clip"]), None),
            "segments": [r["id"] for r in segs],
            "done": (sh.type == "overlay") or (sh.type == "clip" and any(r["clip"] for r in segs))
                    or (sh.type == "image" and any(r["image"] for r in segs)),
        })
    n_text = sum(1 for r in rows if r["text"])
    return {
        "rows": rows, "shots": shots,
        "visual_missing": [r["id"] for r in rows if r["visual"] == "missing" and r["shot_type"] != "overlay"],
        "voice_missing": [r["id"] for r in rows if r["text"] and r["voice"] == "missing"],
        "clips_present": sum(1 for sh in shots if sh["clip"]),
        "clips_planned": sum(1 for sh in shots if sh["type"] == "clip"),
        "images_present": sum(1 for sh in shots if sh["image"]),
        "images_unreviewed": [r["image"] for r in rows if r["image"] and not r["image_reviewed"]],
        "lines": n_text,
        "sfx_missing": sorted({x["name"] for r in rows for x in r["sfx"] if not x["found"]}),
        "bg_audio_ok": bool((part.bg_audio or story.defaults.bg_audio)
                            and (story.dir / (part.bg_audio or story.defaults.bg_audio)).exists()),
    }


def list_files(folder: Path, exts: tuple[str, ...]) -> list[str]:
    if not folder.exists():
        return []
    return sorted(p.name for p in folder.iterdir() if p.suffix.lower() in exts)
