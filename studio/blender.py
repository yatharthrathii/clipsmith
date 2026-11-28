"""Blender headless (bpy) explainer scripts chalana: sims/explain/*.py -> clips 05-clips/partNN/pNN_shotSS.mp4.

Web UI aur CLI dono isi ko use karte hain. Blender ka output line-by-line log me jaata hai ("[ex] ..." lines + progress).
"""
from __future__ import annotations

import re
import json
import math
import subprocess
import time
from pathlib import Path
from typing import Callable

from .config import CACHE_DIR, ROOT, blender_exe, ffmpeg_exe
from .story import Part, Story

SIMS_DIR = ROOT / "sims" / "explain"
SHOTS_RE = re.compile(r'"(\w+)":\s*\(\s*([^,()]+?)\s*,\s*shot_\w+\s*[,)]')   # SHOTS = {"hero": (200, shot_hero), ...} ya (T[1], shot_hero, {...})
TIMING_DIR = SIMS_DIR / "timing"
FRA_RE = re.compile(r"^Fra:(\d+)")


def list_sims() -> list[str]:
    """sims/explain ke scripts (naam), naye pehle."""
    if not SIMS_DIR.exists():
        return []
    return [p.name for p in sorted(SIMS_DIR.glob("*.py"), key=lambda p: p.stat().st_mtime, reverse=True)]


def sim_shots(script: str, timing: dict | None = None) -> list[tuple[str, int]]:
    """Script ke SHOTS dict se (naam, frames) order me: yahi order = shot 1, 2, 3... frames literal na ho (T[1]) to
    timing JSON se (shot_timing) warna 0."""
    p = SIMS_DIR / script
    if not p.exists():
        return []
    out = []
    for i, m in enumerate(SHOTS_RE.finditer(p.read_text(encoding="utf-8")), start=1):
        fr = m.group(2).strip()
        if fr.isdigit():
            out.append((m.group(1), int(fr)))
        else:
            sh = (timing or {}).get("shots", [])
            out.append((m.group(1), int(sh[i - 1]["frames"]) if i - 1 < len(sh) else 0))
    return out


def shot_timing(story: Story, part: Part, margin: float = 0.4) -> dict:
    """Voice-first timing: har [SHOT] ke liye uski lines ka voice (ya fallback dur) + gap + pause -> seconds/frames.
    JSON sims/explain/timing/<slug>_pNN.json me likhta hai; Blender script `T = L.timing(slug, part)` se padhta hai."""
    from .audio import find_voice
    from .render import plan_timeline
    tl = plan_timeline(story, part)
    fps = tl.fps
    per: dict[int, dict] = {}
    for s in tl.segs:
        if s.id == "end":
            continue
        d = per.setdefault(int(s.shot), {"i": int(s.shot), "sec": 0.0, "lines": [], "voice": True})
        d["sec"] += s.dur
        d["lines"].append(s.id)
        if s.text and not find_voice(story, part.part, s.id):
            d["voice"] = False
    shots = []
    for i in sorted(per):
        d = per[i]
        d["sec"] = round(d["sec"], 3)
        d["frames"] = max(24, math.ceil((d["sec"] + margin) * fps))
        shots.append(d)
    data = {"slug": story.slug, "part": part.part, "fps": fps, "margin": margin, "total": round(tl.total, 2), "shots": shots}
    TIMING_DIR.mkdir(parents=True, exist_ok=True)
    (TIMING_DIR / f"{story.slug}_p{part.part:02d}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return data


def out_dir(story: Story, part: Part, tag: str = "final") -> Path:
    return CACHE_DIR / "blender" / "out" / f"{story.slug}_p{part.part:02d}_{tag}"


def run_sim(script: str, out: Path, quality: str = "final", shots: list[str] | None = None, stills: bool = False,
            log: Callable[[str], None] = print, extra: list[str] | None = None) -> int:
    """Blender chalao, log me progress. Return code 0 = ok."""
    exe = blender_exe()
    if not exe:
        raise RuntimeError("Blender nahi mila (config.BLENDER_PATHS). Blender 4.2+ install karo.")
    sp = SIMS_DIR / script
    if not sp.exists():
        raise FileNotFoundError(f"sim script nahi: {sp}")
    out.mkdir(parents=True, exist_ok=True)
    cmd = [exe, "-b", "--python", str(sp), "--", "--out", str(out), "--quality", quality, "--ffmpeg", ffmpeg_exe()]
    if shots:
        cmd += ["--shots", ",".join(shots)]
    if stills:
        cmd.append("--stills")
    if extra:
        cmd += extra
    log(f"[blender] {script} quality={quality} shots={','.join(shots) if shots else 'sab'} {'stills' if stills else ''}")
    t0 = time.time()
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                            errors="replace", cwd=str(ROOT))
    killed = _mem_watchdog(proc, log)
    last_fra = -1
    for line in proc.stdout:  # type: ignore[union-attr]
        line = line.rstrip()
        m = FRA_RE.match(line)
        if m:
            f = int(m.group(1))
            if f != last_fra and f % 10 == 0:
                log(f"  frame {f} ({time.time() - t0:.0f}s)")
            last_fra = f
            continue
        if line.startswith(("[ex]", "[lint]", "[qc]", "[ph]", "[models]")) or "Traceback" in line or "Error" in line or line.startswith("  File"):
            log(line)
    proc.wait()
    if killed.is_set():
        log("[blender] MEMORY KILL: RAM limit paar (laptop hang se bacha), exit code 137")
        return 137
    log(f"[blender] exit {proc.returncode} ({time.time() - t0:.0f}s)")
    return proc.returncode


def _mem_watchdog(proc, log, interval: float = 0.5):
    """Blender ka RAM (working set) har 2 s dekho; system ki free RAM MEM_MIN_FREE_MB se neeche ya process MEM_LIMIT_MB se upar
    -> kill (8 GB laptop pe swap-hang se bachne ke liye). Env: CLIPSMITH_MEM_LIMIT_MB, CLIPSMITH_MEM_MIN_FREE_MB."""
    import threading
    import os
    killed = threading.Event()
    try:
        import psutil
    except ImportError:
        return killed
    total = psutil.virtual_memory().total // 2 ** 20
    # 8 GB laptop: ek bada render (~3.5 GB Blender) VS Code ke saath chala tha (Windows idle pages pagefile me daal deta hai);
    # hang tab hua jab Blender akela 6+ GB maang raha tha. Isliye process limit 3600 MB, available 200 MB se neeche = thrash.
    limit = int(os.environ.get("CLIPSMITH_MEM_LIMIT_MB", min(max(2500, total - 1800), 3600)))
    min_free = int(os.environ.get("CLIPSMITH_MEM_MIN_FREE_MB", 300))
    peak = [0]

    def run():
        try:
            ps = psutil.Process(proc.pid)
        except psutil.Error:
            return
        while proc.poll() is None:
            try:
                mi = ps.memory_info()
                rss = mi.rss // 2 ** 20                       # working set = asli RAM; private (commit) sirf log me (reserve, RAM nahi)
                priv = getattr(mi, "private", 0) // 2 ** 20
                for ch in ps.children(recursive=True):
                    try:
                        rss += ch.memory_info().rss // 2 ** 20
                    except psutil.Error:
                        pass
                free = psutil.virtual_memory().available // 2 ** 20
            except psutil.Error:
                return
            peak[0] = max(peak[0], rss)
            if rss > limit or free < min_free:
                log(f"[mem] Blender {rss} MB (limit {limit}, commit {priv}), free {free} MB (min {min_free}) -> KILL")
                killed.set()
                try:
                    for ch in ps.children(recursive=True):
                        ch.kill()
                    ps.kill()
                except psutil.Error:
                    pass
                return
            time.sleep(interval)
        log(f"[mem] peak {peak[0]} MB (working set)")
    threading.Thread(target=run, daemon=True).start()
    return killed


def collect_clips(story: Story, part: Part, out: Path, script: str, log: Callable[[str], None] = print) -> list[str]:
    """<out>/<shotname>.mp4 -> 05-clips/partNN/pNN_shotSS.mp4 (SHOTS order = shot number)."""
    dest = story.part_dir("clips", part.part)
    dest.mkdir(parents=True, exist_ok=True)
    copied = []
    for i, (name, _frames) in enumerate(sim_shots(script), start=1):   # frames yahan zaroori nahi
        src = out / f"{name}.mp4"
        if not src.exists():
            log(f"  shot {i} ({name}): clip nahi bana")
            continue
        dst = dest / f"p{part.part:02d}_shot{i:02d}.mp4"
        dst.write_bytes(src.read_bytes())
        copied.append(dst.name)
        log(f"  shot {i} ({name}) -> {dst.name}")
    collect_meta(story, part, out, script, log=log)
    return copied


def collect_meta(story: Story, part: Part, out: Path, script: str, log: Callable[[str], None] = print) -> list[str]:
    """<out>/<shotname>.meta.json (labels/sfx/cuts) -> 05-clips/partNN/pNN_shotSS.meta.json."""
    dest = story.part_dir("clips", part.part)
    dest.mkdir(parents=True, exist_ok=True)
    done = []
    for i, (name, _frames) in enumerate(sim_shots(script), start=1):
        src = out / f"{name}.meta.json"
        if src.exists():
            dst = dest / f"p{part.part:02d}_shot{i:02d}.meta.json"
            dst.write_bytes(src.read_bytes())
            done.append(dst.name)
    if done:
        log(f"  meta: {len(done)} shot(s)")
    return done


def write_meta(story: Story, part: Part, shots: list[str] | None = None, log: Callable[[str], None] = print) -> list[str]:
    """Sirf meta (labels, frame-sync sfx, cuts) dobara nikaalo: Blender chalta hai par render nahi. Label ka text/jagah ya
    sound ka frame badalne ke baad yahi chalao, phir build."""
    script = part.sim
    if not script:
        raise RuntimeError("part.sim nahi hai")
    shot_timing(story, part)
    out = out_dir(story, part, "meta")
    rc = run_sim(script, out, quality="test", shots=shots, stills=False, log=log, extra=["--metaonly", "--nosweep"])
    if rc != 0:
        raise RuntimeError(f"Blender exit {rc}")
    return collect_meta(story, part, out, script, log=log)


def stills_sheet(out: Path, dest_png: Path, cols: int = 6) -> Path | None:
    """--stills ke PNG -> ek contact sheet (PIL)."""
    from PIL import Image
    files = sorted(out.glob("still_*.png"), key=lambda p: p.stat().st_mtime)
    if not files:
        return None
    w, h = 240, 426
    rows = (len(files) + cols - 1) // cols
    im = Image.new("RGB", (w * cols, h * rows), "white")
    for i, f in enumerate(files):
        t = Image.open(f).convert("RGB")
        t = _still_with_labels(t, f, out).resize((w, h))
        im.paste(t, ((i % cols) * w, (i // cols) * h))
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest_png)
    return dest_png


def _still_with_labels(img, still_path: Path, out: Path):
    """still_<shot>_<frame>.png pe us frame ke 2D labels bana do (meta se), taaki stills me hi dikhe label kahan aayega."""
    m = re.match(r"still_(.+)_(\d+)\.png$", still_path.name)
    if not m:
        return img
    mp = out / f"{m.group(1)}.meta.json"
    if not mp.exists():
        return img
    try:
        from . import labels
        meta = json.loads(mp.read_text(encoding="utf-8"))
        f = int(m.group(2))
        fps = float(meta.get("fps", 30))
        scale = img.width / 1080.0
        run = {"clip": None, "t0": 0.0, "dur": float(meta.get("frames", f)) / fps + 1.0, "rate": 1.0, "meta": meta}
        insts = labels.build_instances([run], scale, [])
        for li in insts:
            li.intro = False
        img = img.copy()
        labels.draw(img, insts, (f - 1) / fps + 1e-4, scale)
    except Exception as e:  # noqa: BLE001
        print("[stills] labels skip:", e)
    return img


def video_sheet(video: Path, dest_png: Path, every: float = 3.5, cols: int = 8) -> Path | None:
    """Final video ka contact sheet (ffmpeg tile), review ke liye."""
    if not video.exists():
        return None
    dest_png.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg_exe(), "-y", "-loglevel", "error", "-i", str(video),
                    "-vf", f"fps=1/{every},scale=270:-1,tile={cols}x2", "-frames:v", "1", str(dest_png)], check=True)
    return dest_png


SCAFFOLD_HEAD = '''"""{title} (ClipSmith pipeline v2 skeleton, `studio scaffold` se).

Shots (script ka SHOTS order = clip number): {shot_list}
Flow: stills (`studio sim {slug} {part} --stills`) -> lint/qc padho -> fix -> render. Scene cache: build() ka hissa badle
tabhi dobara banta hai (--rebuild force). Timing: T = L.timing() (studio sim har baar JSON refresh karta hai).
v3 helpers: insaan `A.human(name, preset)` + `A.anim/walk/sit/hold`; physics `PH.shatter/cloth_sheet/fluid_small` + `PH.bake(n)`;
cut rhythm `L.cam_cut/hard_cut/punch/shake/speed_ramp/match_cam`; look `L.grade(preset)`, `L.decal(...)`.
v4 (Nov 2026): labels 2D callout hain, Blender me nahi bante: `L.label("700 m", fx, fy, f0, f1, at=<world point/Object>)`
(kaala 3D tag nahi); sound frame pe: `L.sfx(frame, "impact_wrench", 0.5, dur=1.0)`. Dono `<shot>.meta.json` me jaate hain,
badalne ke baad `studio meta {slug} {part}` (render nahi). Hook rule: shot 1 ka frame 1 = ghatna/sabse tagda drishya,
pehla cut 2.5 s ke andar, koi shot 4 s se lamba nahi (`studio check` naapta hai).
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bpy  # noqa: E402
import lib as L  # noqa: E402
import assets as A  # noqa: E402
import physics as PH  # noqa: E402   (PH.shatter / cloth_sheet / fluid_small, shot fn me; reset me PH.clear())
from assets import M, Part, tag  # noqa: E402
from lib import FPS, Vector, box, cylinder, ease, key_hide, key_loc, key_rot, key_scale, mat, plane, set_time  # noqa: E402

L.setup()
T = L.timing("{slug}", {part})          # shot index -> frames (voice + gap + pause + 0.4 s margin)
A.TAG_MODE = "overlay"                  # A.tag()/tag_view() bhi 2D label ban jaate hain (purane helpers chalte rahen)


def build():
    """Poori static scene yahan (groups alag y-offset pe). Return handles: shots inme se objects/Parts uthate hain."""
{groups}
    # TODO: assets banao, e.g. car = A.car("car", (0.75, 0.76, 0.78)); G1.add(car["all"], car.root)
    return {{{handles}}}


S = L.scene_cache(build, "{key}")
{group_vars}
DYN = [L.cam, L.cam.data, L.sun] + sum((g.objs for g in L.GROUPS), [])
INIT = {{o.name: (o.location.copy(), o.rotation_euler.copy(), o.scale.copy(), o.parent, o.hide_render)
        for o in DYN if isinstance(o, bpy.types.Object)}}
KEYED = []          # materials jinke node values shots me key hote hain (reset me restore)
SNAP = {{}}


def _snap(m):
    d = {{}}
    for nd in m.node_tree.nodes:
        for i, s in enumerate(nd.inputs):
            if hasattr(s, "default_value"):
                v = s.default_value
                d[(nd.name, i)] = tuple(v) if hasattr(v, "__len__") else v
    return d


def _restore(m):
    for (nn, i), v in SNAP.get(m.name, {{}}).items():
        nd = m.node_tree.nodes.get(nn)
        if nd is not None:
            try:
                nd.inputs[i].default_value = v
            except (TypeError, ValueError):
                pass


def reset_all():
    PH.clear()
    L.CUTS.clear()
    L.clear_anim(DYN)
    for m in KEYED:
        if m.node_tree.animation_data:
            m.node_tree.animation_data_clear()
        _restore(m)
    if L.scene.world.node_tree.animation_data:
        L.scene.world.node_tree.animation_data_clear()
    if L.scene.animation_data:
        L.scene.animation_data_clear()
    for o in DYN:
        if isinstance(o, bpy.types.Object) and o.name in INIT:
            loc, rot, sc, par, hid = INIT[o.name]
            o.parent = par
            o.location, o.rotation_euler, o.scale = loc, rot, sc
    for g in L.GROUPS:
        g.hide(True)
    A.rehide()
    L.cam.data.dof.use_dof = False
    L.cam.data.lens = 35
    L.scene.view_settings.exposure = 0.0


'''

SCAFFOLD_SHOT = '''def shot_{name}(n):
    """Shot {i} ({sec}s): {prompt}
    motion: {motion}
    VO: {lines}
    caption: {caption}"""
    L.show_only({group})
    set_time("day")
    # TODO camera: L.cam_push(n, tgt, d0, d1, az=-35, el=12, lens=35, dof=(d, f)) / cam_orbit / cam_rise / cam_rack / cam_hold
    # cuts: L.cam_cut(n, [(0.4, lambda k, s: L.cam_push(k, ..., start=s)), (0.6, lambda k, s: L.cam_orbit(k, ..., start=s))])
    # impact: L.punch(f, amt=0.06, dur=7, shake_amt=0.004); insaan: A.anim(H, "idle", 1, n) / A.walk(H, f0, p0, p1)
    # label: L.label("NAAM", 0.4, 0.3, f0=10, f1=n, at=(x, y, z)); sound: L.sfx(12, "metal_clang", 0.45)
    L.cam_hold(n, (0, -6, 1.6), (0, 0, 1.0), lens=35)


'''

SCAFFOLD_TAIL = '''SHOTS = {{
{entries}
}}
L.run(SHOTS, reset_all)
'''


def scaffold(story: Story, part: Part, name: str | None = None, force: bool = False) -> Path:
    """Blender episode skeleton (pipeline v2: scene_cache + timing + lint + cam presets) part ke shots se."""
    tm = shot_timing(story, part)
    key = f"ep{part.part:02d}_{story.slug}"
    name = name or f"{key}.py"
    dst = SIMS_DIR / name
    if dst.exists() and not force:
        raise FileExistsError(f"{dst} pehle se hai (--force se overwrite)")
    segs_by_shot: dict[int, list] = {}
    for s in part.segments:
        segs_by_shot.setdefault(int(s.shot), []).append(s)
    shots = sorted({sh.n for sh in part.shots} | set(segs_by_shot))
    shot_meta = {sh.n: sh for sh in part.shots}
    tsec = {d["i"]: d["sec"] for d in tm["shots"]}
    names = []
    for i in shots:
        sh = shot_meta.get(i)
        base = re.sub(r"[^a-z0-9]+", "_", (sh.prompt if sh else "shot").lower()).strip("_").split("_")
        nm = "_".join(base[:2]) or f"s{i}"
        if nm in names or not nm[0].isalpha():
            nm = f"s{i}_{nm}"
        names.append(nm)
    groups = "\n".join(f"    G{i} = L.group(\"g{i}_{names[k]}\", (0, {k * 300}, 0))" for k, i in enumerate(shots))
    handles = ", ".join(f'"G{i}": G{i}' for i in shots)
    group_vars = "\n".join(f'G{i} = S["G{i}"]' for i in shots)
    head = SCAFFOLD_HEAD.format(title=part.title or story.title, shot_list=", ".join(f"{i}={n}" for i, n in zip(shots, names)),
                                slug=story.slug, part=part.part, groups=groups, handles=handles, key=key, group_vars=group_vars)
    body = []
    entries = []
    for i, nm in zip(shots, names):
        sh = shot_meta.get(i)
        segs = segs_by_shot.get(i, [])
        lines = " / ".join(s.text for s in segs if s.text) or "-"
        caps = " / ".join((s.caption or "") + (" {" + ",".join(m for m in s.mods if m in ("top", "bottom")) + "}" if any(m in ("top", "bottom") for m in s.mods) else "") for s in segs if s.caption) or "-"
        zone = next((m for s in segs for m in s.mods if m in ("top", "bottom")), None)
        body.append(SCAFFOLD_SHOT.format(name=nm, i=i, sec=tsec.get(i, "?"), prompt=(sh.prompt if sh else "").replace('"', "'"),
                                         motion=(sh.motion if sh else "-").replace('"', "'"), lines=lines.replace('"', "'"),
                                         caption=caps.replace('"', "'"), group=f"G{i}"))
        opts = f', {{"zone": "{zone}"}}' if zone else ""
        entries.append(f'    "{nm}": (T[{i}], shot_{nm}{opts}),')
    dst.write_text(head + "".join(body) + SCAFFOLD_TAIL.format(entries="\n".join(entries)), encoding="utf-8")
    if part.sim != name:
        part.sim = name
        from .story import save_part
        save_part(story, part)
    return dst
