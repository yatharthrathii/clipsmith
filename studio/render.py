"""Render engine: timeline -> mp4 (stills + clips + fx + subtitles + overlays + voice/sfx/bg mix).

plan_timeline()  = sirf timing/asset resolution (policy guard aur UI iske upar chalte hain, render ke bina)
render_part()    = poora video; mode "preview" (540x960, 15fps, fast) ya "final" (1080x1920, 30fps)
"""
from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageStat

from . import assets, depth as depth_mod, labels, media, overlays, sfxlib, subtitles, wordsync
from .audio import find_voice, load_manifest
from .config import H, W, ffmpeg_exe
from .effects import FxState, ease, ken_burns_box, parallax_warp
from .story import Part, Story, part_output_name

FFMPEG = ffmpeg_exe()
CLIP_MIN_ZOOM = 1.09      # AI clips pe minimum crop (corner watermark hat jaye)
XFADE = 0.35              # reel mode: image -> image crossfade (seconds)
PUNCH_T = 0.28            # {punch}: itne sec me zoom jhatka poora
PUNCH_ZOOM = 0.10         # {punch}: extra zoom (1.10x)
LIFT_TARGET = 34.0        # dark AI images: mean luma isse kam ho to gamma lift
LIFT_MAX = 1.35
SHARPEN = 0.5             # upscaled stills pe unsharp (0 = off)
PARALLAX_AMP = 26.0       # fx.parallax=1 pe max shift (px @1080): paas wala hissa itna hilta hai
PARALLAX_GRID = (24, 42)  # mesh (x, y) tiles


@dataclass
class TimedSeg:
    id: str
    start: float
    end: float
    speak: float               # bolne ki lambai (subtitle timing ke liye)
    text: str
    speaker: str | None
    visual: str                # clip | image | missing
    image: Path | None
    clip: Path | None
    clip_dur: float | None
    voice: Path | None
    voice_source: str
    zoom: list[float]
    focus: list[float]
    desat: float | None
    fx: dict
    sfx: list[tuple[str, Path | None, float, float]]   # (name, path, abs_time, volume)
    overlays: list[tuple[Path, float, float, str | None]]   # (png, abs_from, abs_until, pos)
    subtitle: bool
    shot: int

    @property
    def dur(self) -> float:
        return self.end - self.start


@dataclass
class Timeline:
    segs: list[TimedSeg]
    total: float
    endcard_from: float | None
    title_until: float
    bg_audio: Path | None
    bg_volume: float
    fps: int
    stats: dict = field(default_factory=dict)
    runs: list[dict] = field(default_factory=list)     # lagaatar segments jo ek hi clip chalate hain: {clip, t0, dur, rate, meta, i0, i1}
    cuts: list[float] = field(default_factory=list)    # visual cut ke times (clip badla + clip ke andar ke hard cuts)
    events: list[tuple] = field(default_factory=list)   # clip meta ke frame-sync sfx: (name, path, t, vol, dur|None)
    label_times: list[float] = field(default_factory=list)   # 2D labels kab aate hain (label tick ke liye)


def plan_timeline(story: Story, part: Part) -> Timeline:
    d = story.defaults
    fps = part.fps or d.fps
    manifest = load_manifest(story, part.part)
    segs: list[TimedSeg] = []
    t = 0.0
    for s in part.segments:
        voice = find_voice(story, part.part, s.id) if s.text else None
        if voice:
            adur = media.duration(voice) or s.dur
            dur = adur + d.voice_gap
            speak = adur
        else:
            dur = s.dur
            speak = max(0.3, s.dur - 0.15)
        dur += s.pause_after
        img = assets.resolve_image(story, part, s)
        clip = assets.resolve_clip(story, part, s)
        shot_obj = part.shot_of(s.shot)
        if clip and shot_obj is not None and shot_obj.recut:
            clip = media.recut_clip(clip, shot_obj.recut)      # cold open: clip ke tukde naye order me (cache)
        clip_dur = media.duration(clip) if clip else None
        src = "none" if not s.text else ("missing" if not voice else manifest.get(s.id, {}).get("source", "human"))
        fx = {**d.fx, **s.fx}
        sfx = []
        for x in s.sfx:
            sfx.append((x.name, sfxlib.resolve(story, x.name, d.sfx_lib), t + min(x.at, dur), x.volume))
        ovs = []
        for o in s.overlays:
            png = story.path("overlays", o.file) if o.file else overlays.cached_overlay(o.kind, o.text)
            if png.exists():
                ovs.append((png, t + o.at, t + (o.until if o.until is not None else dur), o.pos))
        segs.append(TimedSeg(
            id=s.id, start=t, end=t + dur, speak=speak, text=s.text, speaker=s.speaker,
            visual="clip" if clip else ("image" if img else "missing"), image=img, clip=clip,
            clip_dur=clip_dur, voice=voice, voice_source=src, zoom=s.zoom, focus=s.focus,
            desat=s.desat, fx=fx, sfx=sfx, overlays=ovs, subtitle=s.subtitle, shot=s.shot))
        t += dur
    total = t
    end_dur = part.endcard_dur if part.endcard_dur is not None else d.endcard_dur
    endcard_from = total - end_dur if (part.endcard or part.end_question) else None
    bg_rel = part.bg_audio or d.bg_audio
    bg = story.dir / bg_rel if bg_rel else None
    tl = Timeline(segs=segs, total=total, endcard_from=endcard_from,
                  title_until=part.title_until if part.title_until is not None else d.title_until,
                  bg_audio=bg if bg and bg.exists() else None,
                  bg_volume=part.bg_volume if part.bg_volume is not None else d.bg_volume, fps=fps)
    _plan_runs(story, tl)
    clip_s = sum(x.dur for x in segs if x.visual == "clip")
    still_s = sum(x.dur for x in segs if x.visual == "image")
    tl.stats = {
        "total": round(total, 2), "clip_seconds": round(clip_s, 2), "still_seconds": round(still_s, 2),
        "missing_seconds": round(sum(x.dur for x in segs if x.visual == "missing"), 2),
        "stills_ratio": round(still_s / total, 3) if total else 1.0,
        "clips_used": len({x.shot for x in segs if x.visual == "clip"}),
        "first_text_at": next((x.start for x in segs if x.text), None),
        "voice": {x.id: x.voice_source for x in segs if x.text},
        "cuts": [round(c, 3) for c in tl.cuts],
        "sfx_sources": _sfx_sources(story, tl),
    }
    return tl


def _plan_runs(story: Story, tl: Timeline) -> None:
    """Clip runs (lagaatar segments, ek hi clip) + unka rate (render loop yahi use karta hai), clip meta (labels/cuts/sfx),
    aur timeline ke saare cut times."""
    d = story.defaults
    runs: list[dict] = []
    for i, s in enumerate(tl.segs):
        if s.visual != "clip":
            continue
        if runs and runs[-1]["clip"] == s.clip and runs[-1]["i1"] == i - 1:
            runs[-1]["i1"] = i
            runs[-1]["dur"] += s.dur
        else:
            runs.append({"clip": s.clip, "t0": s.start, "dur": s.dur, "i0": i, "i1": i, "clip_dur": s.clip_dur})
    cuts: list[float] = []
    events = []
    label_times: list[float] = []
    for r in runs:
        rate = 1.0
        if r["clip_dur"] and r["dur"] > r["clip_dur"]:
            rate = max(0.55, r["clip_dur"] / r["dur"])      # clip chhota: slow-mo me fit (max ~1.8x slow)
        r["rate"] = rate
        r["meta"] = labels.load_meta(r["clip"]) if d.labels != "off" else None
        if r["t0"] > 0.01:
            cuts.append(r["t0"])
        meta = r["meta"] or {}
        k = float(meta.get("fps", 30)) * rate
        for c in meta.get("cuts", []):
            t = r["t0"] + (float(c) - 1) / k
            if r["t0"] + 0.05 < t < r["t0"] + r["dur"] - 0.05:
                cuts.append(t)
        for e in meta.get("sfx", []):
            t = r["t0"] + (float(e["f"]) - 1) / k
            if t < r["t0"] + r["dur"]:
                events.append((e["name"], sfxlib.resolve(story, e["name"], d.sfx_lib), t, float(e.get("vol", 0.5)),
                               (float(e["dur"]) / rate) if e.get("dur") else None))
        for lb in meta.get("labels", []):
            t = r["t0"] + (float(lb.get("f0", 1)) - 1) / k
            if 0.05 < t < r["t0"] + r["dur"]:
                label_times.append(t)
    # stills ke beech bhi image badalna = cut
    for a, b in zip(tl.segs, tl.segs[1:]):
        if b.visual == "image" and (a.visual != "image" or a.image != b.image):
            cuts.append(b.start)
    tl.runs = runs
    tl.cuts = sorted(set(round(c, 3) for c in cuts))
    tl.events = events
    tl.label_times = sorted(label_times)


def _sfx_sources(story: Story, tl: Timeline) -> dict:
    """Kitne sound asli recording se aaye, kitne synth (status/hookcheck ke liye)."""
    out = {"lib": 0, "real": 0, "synth": 0, "missing": 0}
    names = {n for s in tl.segs for (n, _p, _t, _v) in s.sfx} | {e[0] for e in tl.events}
    for n in names:
        out[sfxlib.source_of(story, n, story.defaults.sfx_lib)] += 1
    return out


# ---------------------------------------------------------------- overlays for part-level cards

def _part_card(story: Story, part: Part, kind: str) -> Path | None:
    """title / endcard / disclaimer: explicit file ho to woh, warna template se render (cache)."""
    rel = getattr(part, "title_overlay" if kind == "title" else kind)
    if rel:
        p = story.path("overlays", rel) if not Path(rel).is_absolute() else Path(rel)
        if not p.exists():
            p = story.dir / rel
        return p if p.exists() else None
    out = story.path("overlays", f"p{part.part:02d}_{kind}_auto.png")
    key = {
        "title": lambda: overlays.tpl_title(story.title, part.part, part.title, story.channel,
                                         top=story.defaults.title_top, standalone=story.standalone),
        "endcard": lambda: (overlays.tpl_endcard(part.end_question, cta=story.endcard_cta, channel=story.channel,
                                                   handle=story.channel_handle, standalone=story.standalone)
                             if part.end_question else None),
        "disclaimer": lambda: overlays.tpl_disclaimer(),
    }[kind]()
    if key is None:
        return None
    sig = overlays.hashlib.sha1(key.encode("utf-8")).hexdigest()[:10]
    sig_p = out.with_suffix(".sig")
    if out.exists() and sig_p.exists() and sig_p.read_text() == sig:
        return out
    overlays.render_html(key, out)
    sig_p.write_text(sig)
    return out


# ---------------------------------------------------------------- render

def _fit_cover(im: Image.Image, w: int, h: int) -> Image.Image:
    target = w / h
    if im.width / im.height > target:
        nw = round(im.height * target)
        x0 = (im.width - nw) // 2
        im = im.crop((x0, 0, x0 + nw, im.height))
    else:
        nh = round(im.width / target)
        y0 = (im.height - nh) // 2
        im = im.crop((0, y0, im.width, y0 + nh))
    return im


def _auto_lift(im: Image.Image) -> Image.Image:
    """ChatGPT ki night images aksar bahut dark aati hain: mean luma < LIFT_TARGET ho to halka gamma lift."""
    mean = ImageStat.Stat(im.convert("L")).mean[0]
    if mean <= 0 or mean >= LIFT_TARGET:
        return im
    g = min(LIFT_MAX, (LIFT_TARGET / mean) ** 0.5)
    lut = [round(255 * (i / 255) ** (1 / g)) for i in range(256)]
    return im.point(lut * 3)


def _still(sources: dict, s: "TimedSeg", p: float, w: int, h: int, dx: float, dy: float,
           z_add: float = 0.0, parallax: float = 0.0, drift: tuple[float, float] = (0.0, 0.0),
           depths: dict | None = None) -> Image.Image:
    z0, z1 = s.zoom
    z = z0 + (z1 - z0) * ease(p) + z_add
    src = sources[(s.image, s.desat)]
    dep = depths.get(s.image) if (depths and parallax > 0) else None
    if dep is None:
        box = ken_burns_box(src.width, src.height, w, h, z, tuple(s.focus), dx, dy)
        return src.resize((w, h), Image.BILINEAR, box=box)
    # 2.5D: thoda bada crop lo (pad), depth-mesh se warp karo, phir beech se w x h kaato
    amp = PARALLAX_AMP * parallax * (w / W)
    pad = int(amp * 1.3) + 2
    z = max(z, 1.0 + 2.4 * pad / w)
    box = ken_burns_box(src.width, src.height, w, h, z, tuple(s.focus), dx, dy)
    spp = (box[2] - box[0]) / w            # source px per output px
    box2 = (box[0] - pad * spp, box[1] - pad * spp, box[2] + pad * spp, box[3] + pad * spp)
    box2 = (max(0.0, box2[0]), max(0.0, box2[1]), min(float(src.width), box2[2]), min(float(src.height), box2[3]))
    big = src.resize((w + 2 * pad, h + 2 * pad), Image.BILINEAR, box=box2)
    gx, gy = PARALLAX_GRID
    ds = dep.width / src.width            # depth map ka size source se alag ho sakta hai
    boxd = (max(0.0, box2[0] * ds), max(0.0, box2[1] * ds),
            min(float(dep.width), box2[2] * ds), min(float(dep.height), box2[3] * ds))
    dsmall = np.asarray(dep.resize((gx + 1, gy + 1), Image.BILINEAR, box=boxd), dtype=np.float32)
    warped = parallax_warp(big, dsmall, drift[0], drift[1], amp)
    return warped.crop((pad, pad, pad + w, pad + h))


CAP_IN, CAP_OUT = 0.24, 0.16     # doc caption: fade+slide in / fade out (seconds)
WORD_POP = 0.11                  # kinetic: naya shabd itni der bada/chamakta hai
WORD_BUMP = 0.035                # kinetic: naye shabd pe poora caption itna bump


def _anim_caption(img: Image.Image, t_in: float, t_left: float, scale: float) -> tuple[Image.Image, int]:
    """Subtle: fade in + 16px upar slide + 0.97->1 scale; end pe quick fade. Returns (img, dy)."""
    k = ease(max(0.0, min(1.0, t_in / CAP_IN)))
    alpha = k * max(0.0, min(1.0, t_left / CAP_OUT))
    if k >= 1.0 and alpha >= 1.0:
        return img, 0
    out = img
    if k < 1.0:
        sc = 0.97 + 0.03 * k
        out = img.resize((max(1, int(img.width * sc)), max(1, int(img.height * sc))), Image.BILINEAR)
    if alpha < 1.0:
        out = out.copy()
        out.putalpha(out.getchannel("A").point(lambda v: int(v * alpha)))
    return out, int(16 * scale * (1.0 - k))


MINI_IN = 0.22                   # mini caption: patti ke peeche se text baayein se khulta hai


def _anim_caption_mini(img: Image.Image, t_in: float, t_left: float, scale: float) -> tuple[Image.Image, int]:
    """Mini lower-third: baayein se wipe (accent patti pehle), end pe quick fade. Returns (img, dx)."""
    k = ease(max(0.0, min(1.0, t_in / MINI_IN)))
    alpha = max(0.0, min(1.0, t_left / CAP_OUT))
    if k >= 1.0 and alpha >= 1.0:
        return img, 0
    out = img
    if k < 1.0:
        bar = int(46 * scale)
        cw = min(img.width, bar + int((img.width - bar) * k))
        out = img.crop((0, 0, max(1, cw), img.height))
    if alpha < 1.0:
        out = out.copy()
        out.putalpha(out.getchannel("A").point(lambda v: int(v * alpha)))
    return out, int(-10 * scale * (1.0 - k))


def _bump(img: Image.Image, xy: tuple[int, int], t: float) -> tuple[Image.Image, tuple[int, int]]:
    """Kinetic: naye shabd pe poora caption halka sa bada (1+WORD_BUMP) -> normal, centre same."""
    k = 1.0 - ease(max(0.0, min(1.0, t / WORD_POP)))
    if k <= 0.01:
        return img, xy
    sc = 1.0 + WORD_BUMP * k
    nw, nh = max(1, int(img.width * sc)), max(1, int(img.height * sc))
    out = img.resize((nw, nh), Image.BILINEAR)
    return out, (xy[0] - (nw - img.width) // 2, xy[1] - (nh - img.height) // 2)


_VIG: dict = {}
_GRAIN: dict = {}


def _vignette_mask(w: int, h: int, amount: float) -> Image.Image:
    """Multiply mask: kinare 1-amount tak dark (smooth radial), centre 1."""
    key = (w, h, round(amount, 3))
    if key not in _VIG:
        import numpy as np
        y, x = np.mgrid[0:h, 0:w].astype(np.float32)
        nx = (x - w / 2) / (w / 2)
        ny = (y - h / 2) / (h / 2)
        r = np.sqrt(nx * nx * 0.85 + ny * ny)
        v = 1.0 - amount * np.clip((r - 0.45) / 0.75, 0.0, 1.0) ** 1.6
        _VIG[key] = Image.fromarray((v * 255).astype(np.uint8), "L").convert("RGB")
    return _VIG[key]


def _grain_bank(w: int, h: int, amount: float, n: int = 10):
    key = (w, h, round(amount, 3))
    if key not in _GRAIN:
        import numpy as np
        rng = np.random.default_rng(7)
        sd = amount * 255.0
        _GRAIN[key] = [np.clip(rng.normal(0.0, sd, (h, w, 1)), -3 * sd, 3 * sd).astype(np.int16) for _ in range(n)]
    return _GRAIN[key]


def _finish(frame: Image.Image, fx: dict, f: int) -> Image.Image:
    """Look: sharpen (unsharp), vignette (multiply), grain (luma noise) - fx keys sharpen/vignette/grain (0..1)."""
    sh = float(fx.get("sharpen", 0) or 0)
    vg = float(fx.get("vignette", 0) or 0)
    gr = float(fx.get("grain", 0) or 0)
    if sh > 0:
        frame = frame.filter(ImageFilter.UnsharpMask(radius=1.3, percent=int(min(sh, 1.5) * 90), threshold=2))
    if vg > 0:
        frame = ImageChops.multiply(frame, _vignette_mask(frame.width, frame.height, min(vg, 1.0)))
    if gr > 0:
        import numpy as np
        bank = _grain_bank(frame.width, frame.height, min(gr, 0.3))
        arr = np.asarray(frame, dtype=np.int16) + bank[f % len(bank)]
        frame = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")
    return frame


_LUTS: dict = {}


def _grade_lut(fx: dict) -> list[int] | None:
    """Halki color correction (fx: lift 0-0.2 shadows uthao, gamma ~1.0-1.3 midtones, contrast ~1.0-1.2)."""
    lift, gamma, contrast = float(fx.get("lift", 0)), float(fx.get("gamma", 1.0)), float(fx.get("contrast", 1.0))
    if not lift and gamma == 1.0 and contrast == 1.0:
        return None
    key = (lift, gamma, contrast)
    if key not in _LUTS:
        lut = []
        for v in range(256):
            x = v / 255.0
            x = lift + (1.0 - lift) * x
            x = x ** (1.0 / gamma)
            x = (x - 0.5) * contrast + 0.5
            lut.append(max(0, min(255, int(round(x * 255)))))
        _LUTS[key] = lut * 3
    return _LUTS[key]


BED_MIN = 4.5        # isse lambi sfx = "bed" (hawa, motor, bheed): apne shot ke saath fade ho ke khatm, agle shot me nahi bahti


def _mix_audio(story: Story, tl: Timeline, out_wav: Path, progress: Callable[[str], None] = print) -> dict | None:
    """Voice + script SFX + clip meta ke frame-sync events + cut whoosh + bg bed -> ek stereo WAV.
    SFX bus awaaz ke neeche halka dabta hai (sidechain), ant me limiter; defaults.loudness ho to us LUFS pe laata hai."""
    d = story.defaults
    cmd = [FFMPEG, "-y", "-v", "error"]
    filters: list[str] = []
    voice_labels: list[str] = []
    sfx_labels: list[str] = []
    FMT = "aresample=44100,aformat=sample_fmts=fltp:channel_layouts=stereo"
    idx = 0
    for sg in tl.segs:
        if sg.voice:
            cmd += ["-i", str(sg.voice)]
            filters.append(f"[{idx}:a]{FMT},volume={d.voice_gain},adelay={int(sg.start * 1000)}:all=1[v{idx}]")
            voice_labels.append(f"[v{idx}]")
            idx += 1
    # har segment ke shot ka ant (bed isi pe rukta hai)
    shot_end: dict[int, float] = {}
    j = 0
    while j < len(tl.segs):
        k = j
        while k + 1 < len(tl.segs) and tl.segs[k + 1].shot == tl.segs[j].shot:
            k += 1
        for m in range(j, k + 1):
            shot_end[m] = tl.segs[k].end
        j = k + 1
    items: list[tuple] = []      # (name, path, at, vol, limit_end|None, force_trim)
    for m, sg in enumerate(tl.segs):
        for name, pth, at, vol in sg.sfx:
            items.append((name, pth, at, vol, shot_end.get(m), False))
    for name, pth, at, vol, edur in tl.events:
        lim = next((r["t0"] + r["dur"] for r in tl.runs if r["t0"] <= at < r["t0"] + r["dur"]), None)
        if edur:
            items.append((name, pth, at, vol, at + edur if lim is None else min(lim, at + edur), True))
        else:
            items.append((name, pth, at, vol, lim, False))
    if d.cut_sfx > 0:
        wp = sfxlib.resolve(story, "whoosh_soft", True)
        for c in tl.cuts:
            items.append(("whoosh_soft", wp, max(0.0, c - 0.12), d.cut_sfx, None, False))
    if d.label_sfx > 0:
        tp = sfxlib.resolve(story, "ui_tick", True)
        for c in tl.label_times:
            items.append(("ui_tick", tp, c, d.label_sfx, None, False))
    durs: dict = {}
    n_sfx = 0
    for name, pth, at, vol, lim, force in items:
        if not pth or at >= tl.total:
            continue
        loop = name.endswith("_loop")
        if loop:
            cmd += ["-stream_loop", "-1"]
        cmd += ["-i", str(pth)]
        if pth not in durs:
            durs[pth] = media.duration(pth) or 0.0
        dur = durs[pth]
        chain = f"[{idx}:a]{FMT},volume={vol * d.sfx_gain:.3f}"
        if lim is not None and (loop or force or dur > BED_MIN) and at + dur > lim + 0.05:
            keep = max(0.4, lim - at)
            fo = min(0.4, keep * 0.5)
            chain += f",atrim=end={keep:.3f},afade=t=out:st={max(0.0, keep - fo):.3f}:d={fo:.3f}"
            if at > 0.05:
                chain += ",afade=t=in:d=0.12"
        elif loop:
            chain += f",atrim=end={max(0.4, tl.total - at):.3f}"
        chain += f",adelay={int(at * 1000)}:all=1[x{idx}]"
        filters.append(chain)
        sfx_labels.append(f"[x{idx}]")
        idx += 1
        n_sfx += 1
    bg_label = None
    if tl.bg_audio:
        cmd += ["-stream_loop", "-1", "-i", str(tl.bg_audio)]
        filters.append(f"[{idx}:a]{FMT},volume={tl.bg_volume}[bgraw]")
        bg_label = "[bgraw]"
        idx += 1
    if not (voice_labels or sfx_labels or bg_label):
        return None
    mix_inputs: list[str] = []
    n_side = (1 if sfx_labels else 0) + (1 if bg_label else 0)
    if voice_labels:
        filters.append(f"{''.join(voice_labels)}amix=inputs={len(voice_labels)}:duration=longest:normalize=0[voice]")
        if n_side:
            filters.append(f"[voice]asplit={n_side + 1}[vmix]" + "".join(f"[vs{q}]" for q in range(n_side)))
            mix_inputs.append("[vmix]")
        else:
            mix_inputs.append("[voice]")
    q = 0
    if sfx_labels:
        filters.append(f"{''.join(sfx_labels)}amix=inputs={len(sfx_labels)}:duration=longest:normalize=0[sfx]")
        if voice_labels:
            # awaaz ke neeche SFX halke dabte hain, chuppi me khul jaate hain
            filters.append(f"[sfx][vs{q}]sidechaincompress=threshold=0.05:ratio=2.2:attack=12:release=280[sfxd]")
            mix_inputs.append("[sfxd]")
            q += 1
        else:
            mix_inputs.append("[sfx]")
    if bg_label:
        if voice_labels:
            filters.append(f"{bg_label}[vs{q}]sidechaincompress=threshold=0.05:ratio=6:attack=40:release=400[bg]")
            mix_inputs.append("[bg]")
        else:
            mix_inputs.append(bg_label)
    if len(mix_inputs) == 1:
        filters.append(f"{mix_inputs[0]}anull[aout]")
    else:
        filters.append(f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=longest:normalize=0[aout]")
    tail = 0.10 if d.end_cut else 0.8
    filters.append("[aout]alimiter=limit=0.89:attack=4:release=60:level=false,afade=t=out:st=%.2f:d=%.2f[afinal]"
                   % (max(0, tl.total - tail), tail))
    # filter graph lamba ho sakta hai (60+ inputs): file se do (Windows command line limit)
    fscript = out_wav.with_suffix(".filter.txt")
    fscript.write_text(";\n".join(filters), encoding="utf-8")
    cmd += ["-filter_complex_script", str(fscript), "-map", "[afinal]", "-t", f"{tl.total:.3f}",
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav)]
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    fscript.unlink(missing_ok=True)
    if r.returncode != 0 or not out_wav.exists():
        raise RuntimeError("audio mix fail: " + r.stderr[-800:])
    info = {"voices": len(voice_labels), "sfx": n_sfx, "events": len(tl.events), "lufs": media.loudness(out_wav)}
    if d.loudness is not None and info["lufs"] is not None:
        gain = max(-12.0, min(8.0, float(d.loudness) - info["lufs"]))
        if abs(gain) > 0.3:
            tmp = out_wav.with_suffix(".norm.wav")
            r = subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(out_wav), "-af",
                                f"volume={gain:.2f}dB,alimiter=limit=0.89:attack=4:release=60:level=false",
                                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(tmp)], capture_output=True, text=True)
            if r.returncode == 0 and tmp.exists():
                tmp.replace(out_wav)
                info["gain_db"] = round(gain, 1)
                info["lufs"] = media.loudness(out_wav)
    progress(f"[render] audio: {info['voices']} voice, {info['sfx']} sfx ({info['events']} frame-sync), {info['lufs']} LUFS")
    return info


def render_part(story: Story, part: Part, mode: str = "final", out_path: Path | None = None,
                progress: Callable[[str], None] = print, preview_dir: Path | None = None) -> dict:
    tl = plan_timeline(story, part)
    scale = 1.0 if mode == "final" else 0.5
    w, h = int(W * scale), int(H * scale)
    fps = tl.fps if mode == "final" else min(tl.fps, 15)
    reel = story.style == "reel"
    sub_y = int((1390 if reel else 1290) * scale)
    exports = story.path("exports")
    exports.mkdir(parents=True, exist_ok=True)
    name = part_output_name(story, part)
    if mode != "final":
        name = name.replace(".mp4", "-preview.mp4")
    out_path = out_path or exports / name
    t0 = time.time()
    progress(f"[render] {story.title} P{part.part:02d} {mode} {w}x{h}@{fps} total={tl.total:.1f}s")
    if tl.stats["missing_seconds"]:
        progress(f"[render] WARNING: {tl.stats['missing_seconds']}s ka visual missing (kaala frame)")

    # --- subtitles
    sub_imgs, sub_times = [], []
    items = []
    comic = reel and story.text_style == "comic"
    seg_by_id = {x.id: x for x in part.segments}
    sub_pos: list = []   # comic: (v, h) per item; warna None
    sub_grp: list = []   # per item: (group_start, group_end, pop) kinetic states ek caption ka group hain
    kinetic = comic and story.defaults.captions == "kinetic"
    mini = story.defaults.caption_look == "mini"
    vdir = story.part_dir("voice", part.part)
    last_text_seg = next((x for x in reversed(tl.segs) if x.text and x.subtitle), None)
    first_cap = True     # video ka pehla caption: frame 0 se poora dikhe (feed me pehla frame hi faisla karta hai)
    for s in tl.segs:
        if not s.text or not s.subtitle:
            continue
        style = dict(story.characters.get(s.speaker, None).subtitle) if s.speaker in story.characters else {}
        if comic:
            mods = seg_by_id[s.id].mods if s.id in seg_by_id else []
            shot = part.shot_of(s.shot)
            in_shot = bool(shot and story.narrator and story.narrator in shot.characters)
            kind = subtitles.bubble_kind(s.speaker, mods, in_shot)
            if kind == "caption" and story.caption_style == "bold":
                style["caption_style"] = "bold"
            doc = kind == "caption" and story.defaults.captions in ("doc", "kinetic")
            v, hh = subtitles.bubble_pos(kind, mods)
            if doc and mini and not any(m in ("left", "right", "center") for m in mods):
                hh = "left"
            # tail override: bolne wala bubble se dusri taraf ho to script me {up}{tail-left} jaise tags
            if "up" in mods:
                style["tail_up"] = True
            if "down" in mods:
                style["tail_up"] = False
            if "tail-left" in mods:
                style["tail_h"] = "left"
            if "tail-right" in mods:
                style["tail_h"] = "right"
            st = s.start + ((0.03 if mini else 0.1) if doc else XFADE * 0.8)
            if st < tl.title_until + 0.15:
                st = min(tl.title_until + 0.15, s.end - 0.5)   # title card hatne ke baad hi text aaye
            at_zero = doc and first_cap and tl.title_until <= 0.0 and s.start <= 0.01
            if at_zero:
                st = 0.0
            first_cap = False
            en = s.end - 0.12
            if story.defaults.end_cut and s is last_text_seg and tl.endcard_from is None:
                en = tl.total + 1.0            # seedha cut: aakhri caption aakhri frame tak poora (fade nahi), loop saaf
            if doc:
                cap = (seg_by_id[s.id].caption if s.id in seg_by_id else None) or subtitles.clean_for_subtitle(s.text)
                big, _, small = cap.partition("|")
                if not small:
                    big, small = "", big
                style["big"], style["small"] = big.strip(), small.strip()
                if mini:
                    style["look"] = "mini"
                kind = "doc"
                n_words = subtitles.doc_word_count(style["small"], mini)
                if kinetic and n_words >= 2:
                    # shabd awaaz ki taal pe: onsets voice file se (STT nahi), har state 2 image (pop + normal)
                    if s.voice:
                        on, span = wordsync.load_onsets(vdir, s.id, s.voice)
                    else:
                        on, span = [], (0.0, s.speak)
                    wt = wordsync.word_times(n_words, on, span, s.speak)
                    # mini: head line segment ke shuru se (chhoti line ke shabd awaaz pe); classic: pehle shabd ke saath
                    g0 = st if (mini and style["big"]) else max(st, s.start + wt[0] - 0.05)
                    starts = [min(max(g0, s.start + t), en - 0.05) for t in wt]
                    if at_zero and starts[0] - g0 <= 0.04:
                        starts[0] = g0                  # pehla shabd 0.02-0.04 s pe ho to bhi caption frame 0 se (warna 1 frame khaali)
                    ga = -9.0 if at_zero else g0          # -9 = koi entry animation nahi (frame 0 pe poora)
                    if mini and style["big"] and starts[0] - g0 > 0.04:
                        items.append((cap, {**style, "reveal": 0, "new": False}, kind, v, hh))
                        sub_pos.append((v, hh))
                        sub_times.append((g0, starts[0]))
                        sub_grp.append((ga, en, False))
                    g0 = ga
                    for i, t_i in enumerate(starts):
                        t_next = starts[i + 1] if i + 1 < len(starts) else en
                        t_pop = min(t_i + WORD_POP, t_next)
                        items.append((cap, {**style, "reveal": i + 1, "new": True}, kind, v, hh))
                        sub_pos.append((v, hh))
                        sub_times.append((t_i, t_pop))
                        sub_grp.append((g0, en, True))
                        if t_pop < t_next:
                            items.append((cap, {**style, "reveal": i + 1, "new": False}, kind, v, hh))
                            sub_pos.append((v, hh))
                            sub_times.append((t_pop, t_next))
                            sub_grp.append((g0, en, False))
                    continue
                items.append((cap, style, kind, v, hh))
            else:
                items.append((subtitles.clean_for_subtitle(s.text), style, kind, v, hh))
            sub_pos.append((v, hh))
            sub_times.append((st, en))
            sub_grp.append((-9.0 if at_zero else st, en, False))
            continue
        if reel:
            # poori line ek card: fade ke baad aaye, segment khatam hone se thoda pehle jaaye
            items.append((subtitles.clean_for_subtitle(s.text), style))
            st = s.start + XFADE * 0.8
            if st < tl.title_until + 0.15:
                st = min(tl.title_until + 0.15, s.end - 0.5)
            sub_times.append((st, s.end - 0.12))
            continue
        chunks = subtitles.chunk_text(subtitles.clean_for_subtitle(s.text))
        weights = [len(c) + 2 for c in chunks]
        t = s.start + 0.05
        for c, wgt in zip(chunks, weights):
            d = s.speak * wgt / sum(weights)
            items.append((c, style))
            sub_times.append((t, t + d))
            t += d
    if comic:
        rendered = subtitles.render_bubbles(items)
    else:
        rendered = subtitles.render_cards(items) if reel else subtitles.render_chunks(items)
    for img in rendered:
        if img is not None and scale != 1.0:
            img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.LANCZOS)
        sub_imgs.append(img)

    # --- 2D callout labels (clip meta se): captions se takraav yahin suljhta hai, re-render nahi
    label_insts: list = []
    if story.defaults.labels != "off" and any((r.get("meta") or {}).get("labels") for r in tl.runs):
        cap_rects = []
        if comic:
            for k_sub, img in enumerate(sub_imgs):
                if img is None:
                    continue
                cv, ch = sub_pos[k_sub]
                cx, cy = subtitles.bubble_xy(img.width, img.height, cv, ch, w, h)
                cap_rects.append((sub_times[k_sub][0], sub_times[k_sub][1], (cx, cy, cx + img.width, cy + img.height)))
        label_insts = labels.build_instances(tl.runs, scale, cap_rects, log=progress)
        progress(f"[render] labels: {len(label_insts)}")

    # --- cards + overlays
    def _load(p: Path | None):
        if not p:
            return None
        o = overlays.load_overlay(p)
        if not o:
            return None
        im, (x, y) = o
        if scale != 1.0:
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
            x, y = int(x * scale), int(y * scale)
        return im, (x, y)

    title = _load(_part_card(story, part, "title"))
    disclaimer = _load(_part_card(story, part, "disclaimer")) if story.defaults.disclaimer else None
    watermark = _load(story.dir / story.defaults.watermark) if (story.defaults.watermark and part.watermark is not False) else None
    endcard = _load(_part_card(story, part, "endcard"))
    seg_overlays = {}
    for s in tl.segs:
        for png, a, b, _pos in s.overlays:
            seg_overlays.setdefault(png, _load(png))

    # --- sources (stills)
    sources: dict = {}
    depths: dict = {}
    want_parallax = any(float(s.fx.get("parallax", 0)) > 0 and s.visual == "image" for s in tl.segs)
    for s in tl.segs:
        if s.visual != "image":
            continue
        zmax = max(s.zoom) + (PUNCH_ZOOM if s.fx.get("punch") else 0.0)
        key = (s.image, s.desat)
        need = (round(w * zmax), round(h * zmax))
        if key not in sources or sources[key].size[0] < need[0]:
            im = _auto_lift(_fit_cover(Image.open(s.image).convert("RGB"), w, h))
            if s.desat is not None:
                im = ImageEnhance.Color(im).enhance(s.desat)
            im = im.resize(need, Image.LANCZOS)
            if SHARPEN > 0:
                im = im.filter(ImageFilter.UnsharpMask(radius=1.6, percent=int(90 * SHARPEN), threshold=3))
            sources[key] = im
        if want_parallax and s.image not in depths:
            # depth map (Depth Anything v2, cached) -> same crop/size as source, mode F (0..1, bada = paas)
            try:
                dpath = depth_mod.estimate(Path(s.image), progress=progress)
                darr = np.asarray(Image.open(dpath), dtype=np.float32) / 65535.0
                dimg = _fit_cover(Image.fromarray(darr, mode="F"), w, h).resize((w, h), Image.BILINEAR)
                depths[s.image] = dimg
            except Exception as e:  # noqa: BLE001
                progress(f"[render] depth fail {Path(s.image).name}: {e} (flat)")

    # --- audio: pehle alag WAV mix (voice + sfx + clip ke frame-sync events + bed), loudness, phir video ke saath
    mix_wav = out_path.with_suffix(".mix.wav")
    audio_info = _mix_audio(story, tl, mix_wav, progress)
    cmd = [FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
           "-r", str(fps), "-i", "-"]
    if audio_info:
        cmd += ["-i", str(mix_wav), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
    else:
        cmd += ["-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-map", "0:v", "-map", "1:a",
                "-c:a", "aac", "-b:a", "64k", "-shortest"]
    # Grain ki wajah se bitrate bhaagta hai; YouTube Shorts ke liye ~12 Mbps kaafi hai (woh re-encode karta hai).
    crf = "21" if mode == "final" else "27"
    preset = "medium" if mode == "final" else "veryfast"
    cmd += ["-t", f"{tl.total:.3f}", "-c:v", "libx264", "-preset", preset, "-crf", crf,
            "-maxrate", ("8M" if reel else "14M") if mode == "final" else "4M",
            "-bufsize", ("16M" if reel else "28M") if mode == "final" else "8M",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)]
    log_path = out_path.with_suffix(".log")
    log = open(log_path, "w", encoding="utf-8", errors="ignore")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=log, stderr=log)

    # --- frames
    fx_state = FxState(w, h)
    black = Image.new("RGB", (w, h))
    anim_caps = comic and story.defaults.captions in ("doc", "kinetic")
    fade_in = float(story.defaults.fade_in)
    fade_out = 0.0 if story.defaults.end_cut else float(getattr(story.defaults, "fade_out", 0.5))
    run_of = {i: r for r in tl.runs for i in range(r["i0"], r["i1"] + 1)}
    clip_run = None
    n_frames = round(tl.total * fps)
    preview_frames = {int((s.start + s.dur * 0.6) * fps) for s in tl.segs}
    if preview_dir:
        preview_dir.mkdir(parents=True, exist_ok=True)
    si = 0
    clip_iter, clip_last, clip_seg = None, None, None
    try:
        for f in range(n_frames):
            now = f / fps
            while si < len(tl.segs) - 1 and now >= tl.segs[si].end:
                si += 1
            s = tl.segs[si]
            p = min(1.0, (now - s.start) / s.dur) if s.dur else 1.0
            local_t = now - s.start
            punch = float(s.fx.get("punch", 0))
            penv = ease(min(1.0, local_t / PUNCH_T)) if punch else 0.0
            shake_amt = float(s.fx.get("shake", 0))
            if punch and local_t < PUNCH_T * 2.5:
                shake_amt = max(shake_amt, 0.8 * (1.0 - local_t / (PUNCH_T * 2.5)))
            dx, dy = fx_state.shake_offset(now, shake_amt)

            if s.visual == "clip":
                r_now = run_of.get(si)
                if clip_run is not r_now or clip_iter is None:
                    # Naya clip run: rate plan_timeline me tay hua (labels/sfx ka frame-sync usi se)
                    clip_iter = media.iter_frames(s.clip, fps, w, h, rate=(r_now or {}).get("rate", 1.0))
                    clip_last = None
                    clip_run = r_now
                clip_seg = s
                frame = next(clip_iter, None) if clip_iter else None
                if frame is None:
                    if clip_last is None:
                        frame = black
                    else:
                        frame = clip_last   # clip phir bhi chhota -> aakhri frame hold
                else:
                    clip_last = frame
                # Ken Burns clip pe bhi; kam se kam 1.09x crop taaki tool ka corner watermark (Veo/Kling) kat jaye.
                # Apne 3D clips (ai_visuals False) pe koi crop/zoom nahi: camera Blender me designed hai, tags/lint full frame pe.
                z0, z1 = s.zoom
                z = max(CLIP_MIN_ZOOM, z0 + (z1 - z0) * ease(p)) if story.ai_visuals else 1.0
                if z > 1.001:
                    box = ken_burns_box(w, h, w, h, z, tuple(s.focus), dx, dy)
                    frame = frame.resize((w, h), Image.BILINEAR, box=box)
                if s.desat is not None:
                    frame = ImageEnhance.Color(frame).enhance(s.desat)
            elif s.visual == "image":
                frame = _still(sources, s, p, w, h, dx, dy, z_add=PUNCH_ZOOM * punch * penv,
                               parallax=float(s.fx.get("parallax", 0)), drift=fx_state.drift(now), depths=depths)
                prev = tl.segs[si - 1] if si > 0 else None
                if (reel and not punch and prev is not None and prev.visual == "image" and local_t < XFADE
                        and (prev.image != s.image or prev.focus != s.focus)):
                    pf = _still(sources, prev, 1.0, w, h, dx, dy, parallax=float(prev.fx.get("parallax", 0)),
                                drift=fx_state.drift(now), depths=depths)
                    frame = Image.blend(pf, frame, ease(local_t / XFADE))
            else:
                frame = black.copy()

            frame = fx_state.apply(frame, now, f, s.fx)
            lut = _grade_lut(s.fx)
            if lut:
                frame = frame.point(lut)
            if s.fx.get("sharpen") or s.fx.get("vignette") or s.fx.get("grain"):
                frame = _finish(frame, s.fx, f)

            if label_insts:
                labels.draw(frame, label_insts, now, scale)
            if title and now < tl.title_until:
                frame.paste(title[0], title[1], title[0])
            if disclaimer:
                frame.paste(disclaimer[0], disclaimer[1], disclaimer[0])
            for png, a, b, pos in s.overlays:
                ov = seg_overlays.get(png)
                if ov and a <= now < b:
                    xy = ov[1]
                    if pos:
                        # Insta UI se bachke: upar watermark ke neeche, neeche caption/username ke upar
                        oy = {"top": int(330 * scale), "mid": (h - ov[0].height) // 2,
                              "bottom": int(1540 * scale) - ov[0].height}[pos]
                        xy = (xy[0], max(0, oy))
                    frame.paste(ov[0], xy, ov[0])
            if tl.endcard_from is not None and now >= tl.endcard_from and endcard:
                frame.paste(endcard[0], endcard[1], endcard[0])
            else:
                for k_sub, (img, (a, b)) in enumerate(zip(sub_imgs, sub_times)):
                    if img is not None and a <= now < b:
                        if comic:
                            v, hh = sub_pos[k_sub]
                            xy = subtitles.bubble_xy(img.width, img.height, v, hh, w, h)
                        else:
                            xy = ((w - img.width) // 2, sub_y - img.height // 2)
                        if anim_caps:
                            ga, gb, pop = sub_grp[k_sub] if k_sub < len(sub_grp) else (a, b, False)
                            if mini:
                                img, dx = _anim_caption_mini(img, now - ga, gb - now, scale)
                                xy = (xy[0] + dx, xy[1])
                            else:
                                img, dy = _anim_caption(img, now - ga, gb - now, scale)
                                xy = (xy[0], xy[1] + dy)
                                if pop:
                                    img, xy = _bump(img, xy, now - a)
                        frame.paste(img, xy, img)
                        break
            if watermark:
                frame.paste(watermark[0], watermark[1], watermark[0])
            if fade_in and now < fade_in:
                frame = Image.blend(black, frame, now / fade_in)
            if fade_out and now > tl.total - fade_out:
                frame = Image.blend(frame, black, min(1.0, (now - (tl.total - fade_out)) / fade_out))

            proc.stdin.write(frame.tobytes())
            if preview_dir and f in preview_frames:
                frame.resize((w // 3, h // 3)).save(preview_dir / f"f{f:04d}.jpg", quality=80)
            if f % (fps * 5) == 0:
                progress(f"[render] {now:5.1f}s / {tl.total:.1f}s")
    finally:
        proc.stdin.close()
        proc.wait()
        log.close()
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg fail hua, log dekho: {log_path}")
    log_path.unlink(missing_ok=True)
    mix_wav.unlink(missing_ok=True)
    elapsed = time.time() - t0
    result = {"output": str(out_path), "mode": mode, "seconds": round(tl.total, 2),
              "elapsed": round(elapsed, 1), **tl.stats, "audio": audio_info, "labels": len(label_insts),
              "caption_look": story.defaults.caption_look, "end_cut": bool(story.defaults.end_cut),
              "caption_at0": any(tm[0] <= 0.001 and (k >= len(sub_grp) or sub_grp[k][0] < 0) for k, tm in enumerate(sub_times))}
    (exports / f"{out_path.stem}.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    progress(f"[render] done {out_path.name} ({tl.total:.1f}s video, {elapsed:.0f}s render)")
    return result
