"""Paths, env, aur constants. Secrets sirf .env se aate hain."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
STORIES_DIR = ROOT / "stories"
RULES_DIR = ROOT / "rules"
SECRETS_DIR = ROOT / ".secrets"          # OAuth tokens (gitignored)
CACHE_DIR = ROOT / ".cache"              # subtitle/overlay renders (gitignored)

load_dotenv(ROOT / ".env")

W, H = 1080, 1920                        # Shorts frame
FPS_DEFAULT = 30
AUDIO_EXTS = (".mp3", ".m4a", ".wav", ".ogg", ".aac", ".opus", ".flac")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")
VIDEO_EXTS = (".mp4", ".mov", ".webm", ".mkv")

# Story folder ke andar ke sub-folders (purane layout se compatible)
# explainer (3D animation shorts) ko sirf ye chahiye; baaki folders (characters/locations/images/sfx) nahi bante
EXPLAINER_DIRS = ("voice", "clips", "overlays", "exports", "parts", "scripts", "reports")

DIRS = {
    "characters": "01-characters",
    "locations": "02-locations",
    "voice": "03-voice",
    "images": "04-images",
    "clips": "05-clips",
    "sfx": "06-sfx-music",
    "overlays": "07-overlays",
    "exports": "08-exports",
    "parts": "parts",
    "scripts": "scripts",
    "reports": "reports",
}

BLENDER_PATHS = [
    r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe",
    "/usr/bin/blender",
]

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
]


def env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


def find_chrome() -> str | None:
    for p in CHROME_PATHS:
        if Path(p).exists():
            return p
    return None


def blender_exe() -> str | None:
    p = env("BLENDER_EXE")
    if p and Path(p).exists():
        return p
    for p in BLENDER_PATHS:
        if Path(p).exists():
            return p
    return None


def ffmpeg_exe() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


for _d in (SECRETS_DIR, CACHE_DIR):
    _d.mkdir(exist_ok=True)
