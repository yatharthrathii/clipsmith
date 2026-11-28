"""Ready-to-paste prompts: image (ChatGPT/Gemini), motion (Flow/Kling), character sheets.

Har prompt ke end me STYLE LOCK chipakta hai aur batata hai kaunsi reference images upload karni hain.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .story import Part, Shot, Story

CONSISTENCY_LINE = ("Use the uploaded reference images for {names}: keep the exact same face, hair, "
                    "skin tone, clothes and accessories ({details}). Do not change their look.")
NEGATIVE_LINE = "No text, no captions, no logos, no brand names, no watermark, no extra fingers, no deformed hands."
MOTION_DEFAULTS = {
    "image": "",
    "clip": "Subtle handheld camera, slow natural movement, train vibration, realistic motion blur, "
            "no camera cuts, no text. 5 seconds.",
}


@dataclass
class PromptPack:
    shot: int
    type: str
    image_prompt: str
    motion_prompt: str = ""
    refs: list[str] = field(default_factory=list)
    filename_image: str = ""
    filename_clip: str = ""
    segments: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _char_details(story: Story, keys: list[str]) -> tuple[str, str, list[str]]:
    names, details, refs = [], [], []
    for k in keys:
        ch = story.characters.get(k)
        if not ch:
            continue
        names.append(ch.name.split()[0])
        if ch.look:
            details.append(f"{ch.name.split()[0]}: {ch.look}")
        refs += ch.refs
    return ", ".join(names), "; ".join(details), refs


def shot_prompts(story: Story, part: Part, shot: Shot) -> PromptPack:
    names, details, refs = _char_details(story, shot.characters)
    pieces = [shot.prompt.strip().rstrip(".") + "."]
    if names:
        pieces.append(CONSISTENCY_LINE.format(names=names, details=details or "as in the references"))
    if shot.location and shot.location in story.locations:
        loc = story.locations[shot.location]
        pieces.append(f"Location must match the uploaded reference image of {loc.name}.")
        if loc.ref:
            refs.append(loc.ref)
    if any(k in story.characters and not story.characters[k].face_visible for k in shot.characters):
        pieces.append("Keep this character's face completely hidden in shadow or out of frame.")
    if story.style == "reel" and story.text_style == "comic":
        pieces.append("Leave some clear, uncluttered empty space in the upper part of the frame above the characters' heads for speech bubbles to be added later.")
    pieces.append(NEGATIVE_LINE)
    if story.style_lock:
        pieces.append(story.style_lock.strip())
    image_prompt = " ".join(pieces)

    motion_prompt = ""
    if shot.type == "clip":
        motion = shot.motion.strip() or shot.prompt.strip()
        motion_prompt = f"{motion.rstrip('.')}. {MOTION_DEFAULTS['clip']}"

    p = part.part
    pack = PromptPack(
        shot=shot.n, type=shot.type, image_prompt=image_prompt, motion_prompt=motion_prompt,
        refs=sorted(set(refs)),
        filename_image=f"p{p:02d}_shot{shot.n:02d}.png",
        filename_clip=f"p{p:02d}_shot{shot.n:02d}.mp4" if shot.type == "clip" else "",
        segments=[s.id for s in part.segments if s.shot == shot.n],
    )
    if shot.type == "clip":
        pack.notes.append("Pehle image banao (ChatGPT), phir wahi image Flow/Kling me upload karke motion prompt do. "
                          "Veo/Kling ki apni awaaz mute rakho.")
    if shot.type == "overlay":
        pack.notes.append("Ye shot overlay se banega (studio overlay command), image ki zarurat nahi.")
    return pack


def part_prompts(story: Story, part: Part) -> list[PromptPack]:
    return [shot_prompts(story, part, sh) for sh in part.shots]


def character_sheet_prompts(story: Story, key: str) -> dict[str, str]:
    ch = story.characters[key]
    lock = story.style_lock.strip()
    first = ch.name.split()[0]
    if not ch.face_visible:
        return {"silhouette": f"{ch.look or 'Silhouette of a person'}, face completely in shadow. {NEGATIVE_LINE} {lock}"}
    return {
        "portrait": f"Portrait of {first}, {ch.look}. Neutral expression, plain light-grey background, soft even light. {NEGATIVE_LINE} {lock}",
        "turnaround": ("Using the exact same person from the reference image (same face, hair, clothes), create a "
                       "character reference sheet on a plain light-grey background: front view, three-quarter view, "
                       f"side profile, back view, and full body standing. Consistent lighting. {NEGATIVE_LINE} {lock}"),
        "expressions": ("Same person from the reference image, four close-up expressions in a 2x2 grid: "
                        f"neutral, scared, angry, quietly relieved. Plain background. {NEGATIVE_LINE} {lock}"),
    }


def prompts_markdown(story: Story, part: Part) -> str:
    out = [f"# {story.title} — Part {part.part} prompts", ""]
    for pk in part_prompts(story, part):
        out.append(f"## Shot {pk.shot} ({pk.type}) → `{pk.filename_image}`" + (f" + `{pk.filename_clip}`" if pk.filename_clip else ""))
        out.append(f"Lines: {', '.join(pk.segments) or '-'}")
        if pk.refs:
            out.append("Upload refs: " + ", ".join(pk.refs))
        out.append("")
        out.append("```")
        out.append(pk.image_prompt)
        out.append("```")
        if pk.motion_prompt:
            out.append("Motion (Flow/Kling):")
            out.append("```")
            out.append(pk.motion_prompt)
            out.append("```")
        for n in pk.notes:
            out.append(f"> {n}")
        out.append("")
    return "\n".join(out)
