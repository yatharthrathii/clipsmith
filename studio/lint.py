"""Script lint: AI-jaisi likhai aur reel ke liye galat cheezein pakadta hai.

python -m studio lint <slug> [part|all]
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .script_parser import build_part
from .story import Story

AI_TELLS = {
    "—": "em dash (—): reads as AI-written, use a comma or full stop",
    "–": "en dash (–): remove it",
    "…": "ellipsis char (…): keep even three dots rare",
    "⁠": "invisible char",
}
MAX_WORDS_BUBBLE = 14      # speech bubble me isse zyada = padhne me bhaari
MAX_WORDS_CAPTION = 18
MAX_DOTS_PER_PART = 3      # "..." kitni baar


@dataclass
class Issue:
    part: int
    where: str
    level: str      # red | yellow
    msg: str


def lint_text(text: str, part: int, where: str) -> list[Issue]:
    out = []
    for ch, msg in AI_TELLS.items():
        if ch in text:
            out.append(Issue(part, where, "red", msg))
    return out


def lint_part(story: Story, n: int, text: str) -> list[Issue]:
    issues: list[Issue] = []
    for i, raw in enumerate(text.splitlines(), 1):
        issues += lint_text(raw, n, f"line {i}")
    p = build_part(story, n, text)
    dots = 0
    for s in p.segments:
        if not s.text:
            continue
        words = len(s.text.split())
        limit = MAX_WORDS_BUBBLE if s.speaker else MAX_WORDS_CAPTION
        if words > limit:
            issues.append(Issue(n, s.id, "yellow", f"{words} words (up to {limit} is fine): split the line"))
        dots += s.text.count("...")
        if re.search(r"\b(dil ki dhadkan tez|saans ruk gayi|waqt tham gaya|khamoshi chha gayi)\b", s.text.lower()):
            issues.append(Issue(n, s.id, "yellow", "cliche phrase, write it in your own words"))
    if dots > MAX_DOTS_PER_PART:
        issues.append(Issue(n, "part", "yellow", f'"..." used {dots} times: keep it to {MAX_DOTS_PER_PART}, more reads as AI-written'))
    if not p.end_question.strip() and story.kind != "explainer":
        issues.append(Issue(n, "END", "red", "END: no question"))     # explainer: END optional (koi end card nahi)
    if not p.new_event.strip() or len(p.new_event) < 40:
        issues.append(Issue(n, "NEW", "yellow", "NEW: empty or too short"))
    first = next((s for s in p.segments if s.text), None)
    if first and len(first.text.split()) > 12:
        issues.append(Issue(n, first.id, "yellow", "first line is long: the hook should be readable in 2 seconds"))
    return issues


def lint_story(story: Story, parts: list[int] | None = None) -> list[Issue]:
    out = []
    for n in parts or story.list_scripts():
        f = story.script_file(n)
        if f.exists():
            out += lint_part(story, n, f.read_text(encoding="utf-8"))
    return out
