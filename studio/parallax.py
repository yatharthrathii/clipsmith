"""2.5D parallax clips: image -> depth -> Blender render -> mp4 (05-clips/partNN/pNN_shotSS_2p5d.mp4).

Blender zaroori hai (blender.org, 4.2+ / 5.x). Path .env me BLENDER_EXE se ya auto-detect.
Live dekhna: `python -m studio parallax <slug> <part> <shot> --gui` -> Blender GUI me render hota dikhega.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from . import depth, media
from .config import CACHE_DIR, ROOT, env
from .story import Part, Story

BLENDER_CANDIDATES = [
    r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.1\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 5.0\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
    r"C:\Program Files\Blender Foundation\Blender 4.2\blender.exe",
    "/usr/bin/blender",
]
SCRIPT = ROOT / "studio" / "blender_2p5d.py"


def find_blender() -> str | None:
    p = env("BLENDER_EXE")
    if p and Path(p).exists():
        return p
    for c in BLENDER_CANDIDATES:
        if Path(c).exists():
            return c
    base = Path(r"C:\Program Files\Blender Foundation")
    if base.exists():
        exes = sorted(base.glob("Blender */blender.exe"))
        if exes:
            return str(exes[-1])
    return None


def render_clip(image: Path, out_mp4: Path, dur: float, fps: int = 30, w: int = 1080, h: int = 1920,
                focus=(0.5, 0.45), depth_strength: float = 0.28, push: float = 0.14, sway: float = 0.05,
                dust: int = 60, gui: bool = False, progress=print, keep_blend: Path | None = None) -> Path:
    blender = find_blender()
    if not blender:
        raise RuntimeError("Blender nahi mila. blender.org se install karo ya .env me BLENDER_EXE=path do.")
    dmap = depth.estimate(image, progress=progress)
    frames = CACHE_DIR / "p2p5" / out_mp4.stem
    frames.mkdir(parents=True, exist_ok=True)
    for f in frames.glob("*.png"):
        f.unlink()
    args = [blender] + ([] if gui else ["-b"]) + ["--python", str(SCRIPT), "--",
            "--image", str(image.resolve()), "--depth", str(dmap.resolve()), "--out", str(frames.resolve()),
            "--dur", f"{dur:.3f}", "--fps", str(fps), "--w", str(w), "--h", str(h),
            "--focus", f"{focus[0]}", f"{focus[1]}", "--depth-strength", str(depth_strength),
            "--push", str(push), "--sway", str(sway), "--dust", str(dust)]
    if keep_blend:
        args += ["--save", str(keep_blend.resolve())]
    progress(f"[parallax] {image.name} -> {out_mp4.name} ({dur:.1f}s, {w}x{h}@{fps}) blender {'GUI' if gui else 'headless'}")
    t0 = time.time()
    log = out_mp4.with_suffix(".blender.log")
    with open(log, "w", encoding="utf-8", errors="ignore") as lf:
        r = subprocess.run(args, stdout=lf, stderr=subprocess.STDOUT, cwd=str(ROOT))
    n = len(list(frames.glob("f_*.png")))
    if r.returncode != 0 or n == 0:
        raise RuntimeError(f"Blender fail (frames={n}), log: {log}")
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    rr = subprocess.run([media.FFMPEG, "-y", "-v", "error", "-framerate", str(fps), "-i", str(frames / "f_%04d.png"),
                         "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p",
                         "-movflags", "+faststart", str(out_mp4)], capture_output=True, text=True)
    if rr.returncode != 0:
        raise RuntimeError(rr.stderr[-500:])
    log.unlink(missing_ok=True)
    progress(f"[parallax] done {out_mp4.name}: {n} frames, {time.time() - t0:.0f}s")
    return out_mp4


def render_shot(story: Story, part: Part, shot_n: int, dur: float | None = None, gui: bool = False,
                progress=print, **kw) -> Path:
    """Shot ki image -> 05-clips/partNN/pNN_shotSS_2p5d.mp4. Build me ye clip apne aap use hogi."""
    from . import assets
    from .render import plan_timeline
    segs = [s for s in part.segments if s.shot == shot_n]
    if not segs:
        raise ValueError(f"Shot {shot_n} me koi line nahi.")
    img = assets.resolve_image(story, part, segs[0])
    if not img:
        raise FileNotFoundError(f"Shot {shot_n} ki image nahi mili (04-images/part{part.part:02d}/p{part.part:02d}_shot{shot_n:02d}.png).")
    if dur is None:
        tl = plan_timeline(story, part)
        dur = sum(s.dur for s in tl.segs if s.shot == shot_n) + 0.5
    out = story.part_dir("clips", part.part) / f"p{part.part:02d}_shot{shot_n:02d}_2p5d.mp4"
    fps = part.fps or story.defaults.fps
    focus = tuple(segs[0].focus)
    return render_clip(img, out, dur, fps=fps, focus=focus, gui=gui, progress=progress,
                       keep_blend=out.with_suffix(".blend"), **kw)
