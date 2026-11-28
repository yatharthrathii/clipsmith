"""Browser UI (FastAPI + Jinja2). `python -m studio web` -> http://localhost:8008

Sab kuch local: stories folder hi database hai. Builds background thread me chalte hain, log /jobs/<id> se.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import assets, audio, blender, elevenlabs, policy, prompts, render, sarvam, youtube
from ..config import AUDIO_EXTS, IMAGE_EXTS, VIDEO_EXTS
from ..script_parser import import_script
from ..story import (Overlay, Segment, Story, list_stories, load_part, load_story,
                     part_output_name, save_part)

HERE = Path(__file__).parent
app = FastAPI(title="ClipSmith")
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
tpl = Jinja2Templates(directory=HERE / "templates")

JOBS: dict[str, dict] = {}


def _job(fn, label: str) -> str:
    jid = uuid.uuid4().hex[:8]
    JOBS[jid] = {"id": jid, "label": label, "status": "running", "log": [], "result": None,
                 "started": datetime.now().strftime("%H:%M:%S")}

    def log(msg):
        JOBS[jid]["log"].append(str(msg))

    def run():
        try:
            JOBS[jid]["result"] = fn(log)
            JOBS[jid]["status"] = "done"
        except Exception as e:  # noqa: BLE001
            log(f"ERROR: {e}")
            JOBS[jid]["status"] = "error"

    threading.Thread(target=run, daemon=True).start()
    return jid


def _story(slug: str) -> Story:
    try:
        return load_story(slug)
    except FileNotFoundError:
        raise HTTPException(404, "story not found")


def _part(st: Story, n: int):
    try:
        return load_part(st, n)
    except FileNotFoundError:
        raise HTTPException(404, "part not found (import the script first)")


def _policy_cached(st: Story, n: int) -> dict | None:
    p = st.path("reports", f"policy_p{n:02d}.json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


# ---------------------------------------------------------------- pages

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    rows = []
    for s in list_stories():
        parts = s.list_parts()
        rows.append({"story": s, "parts": len(parts), "scripts": len(s.list_scripts()),
                     "uploaded": sum(1 for n in parts if load_part(s, n).upload.video_id)})
    return tpl.TemplateResponse(request, "index.html", {"rows": rows, "sarvam": sarvam.configured(), "elevenlabs": elevenlabs.configured(),
                                                        "yt": youtube.configured(), "blender": blender.blender_exe(),
                                                        "sims": blender.list_sims()})


@app.post("/new")
def new_story(slug: str = Form(...), title: str = Form(...), kind: str = Form("explainer"), lang: str = Form("en")):
    from ..cli import cmd_new
    import argparse
    slug = slug.strip().lower().replace(" ", "-")
    cmd_new(argparse.Namespace(slug=slug, title=title.strip(), genre="suspense", kind=kind, lang=lang, voice=None))
    return RedirectResponse(f"/s/{slug}", status_code=303)


def _timing(st, p):
    try:
        from .. import blender as _b
        return _b.shot_timing(st, p)
    except Exception:  # noqa: BLE001
        import traceback
        traceback.print_exc()
        return None


@app.get("/s/{slug}", response_class=HTMLResponse)
def story_page(request: Request, slug: str):
    st = _story(slug)
    parts = []
    for n in sorted(set(st.list_parts()) | set(st.list_scripts())):
        row = {"n": n, "has_script": st.script_file(n).exists(), "has_json": st.part_json(n).exists()}
        if row["has_json"]:
            p = load_part(st, n)
            s = assets.part_status(st, p)
            v = audio.voice_status(st, p)
            pol = _policy_cached(st, n)
            video = st.path("exports", part_output_name(st, p))
            row.update({"title": p.title, "lines": s["lines"], "clips": f"{s['clips_present']}/{s['clips_planned']}",
                        "visual_missing": len(s["visual_missing"]),
                        "voice": f"{sum(1 for r in v['rows'] if r.get('file'))}/{len(v['rows'])}",
                        "policy": pol, "video": video.exists(), "video_id": p.upload.video_id,
                        "publish_at": p.upload.publish_at})
        parts.append(row)
    chars = {k: prompts.character_sheet_prompts(st, k) for k in st.characters}
    uploads = youtube.load_upload_log(st)
    return tpl.TemplateResponse(request, "story.html", {"st": st, "parts": parts, "chars": chars,
                                                        "uploads": uploads,
                                                        "story_json": json.dumps(st.model_dump(), ensure_ascii=False, indent=2)})


@app.post("/s/{slug}/story-json")
def save_story_json(slug: str, data: str = Form(...)):
    st = _story(slug)
    new = Story.model_validate(json.loads(data))
    new.slug = st.slug
    new.save()
    return RedirectResponse(f"/s/{slug}", status_code=303)


@app.get("/s/{slug}/p/{n}", response_class=HTMLResponse)
def part_page(request: Request, slug: str, n: int):
    st = _story(slug)
    script = st.script_file(n).read_text(encoding="utf-8") if st.script_file(n).exists() else ""
    if not st.part_json(n).exists():
        return tpl.TemplateResponse(request, "part.html", {"st": st, "n": n, "p": None, "script": script})
    p = load_part(st, n)
    status = assets.part_status(st, p)
    vstat = audio.voice_status(st, p)
    packs = prompts.part_prompts(st, p)
    pol = _policy_cached(st, n)
    review = assets.load_review(st, n)
    tl = render.plan_timeline(st, p)
    out = part_output_name(st, p)
    video = st.path("exports", out)
    preview = st.path("exports", out.replace(".mp4", "-preview.mp4"))
    thumb = st.path("exports", f"{Path(out).stem}-thumb.jpg")
    seg_json = {s.id: s.model_dump(exclude_none=True) for s in p.segments}
    stills_png = st.path("reports", f"stills_p{n:02d}.png")
    sheet_png = st.path("reports", f"sheet_p{n:02d}.png")
    phone_png = st.path("reports", f"sheet_p{n:02d}_phone.png")
    hook_p = st.path("reports", f"hookcheck_p{n:02d}.json")
    try:
        hook = json.loads(hook_p.read_text(encoding="utf-8")) if hook_p.exists() else None
    except ValueError:
        hook = None
    try:
        from .. import check as _check
        length = _check.predict_seconds(st, p)
    except Exception:  # noqa: BLE001
        length = None
    return tpl.TemplateResponse(request, "part.html", {
        "hook": hook, "length": length, "phone_png": phone_png.name if phone_png.exists() else None,
        "label_count": sum(len((r.get("meta") or {}).get("labels", [])) for r in tl.runs), "event_count": len(tl.events),
        "st": st, "n": n, "p": p, "script": script, "status": status, "vstat": vstat, "packs": packs,
        "pol": pol, "review": review, "checks": assets.REVIEW_CHECKS, "tl": tl, "seg_json": json.dumps(seg_json, ensure_ascii=False),
        "images": assets.list_files(st.part_dir("images", n), IMAGE_EXTS),
        "clips": assets.list_files(st.part_dir("clips", n), VIDEO_EXTS),
        "video": video.exists(), "preview": preview.exists(), "thumb": thumb.exists(),
        "video_mtime": datetime.fromtimestamp(video.stat().st_mtime).strftime("%d %b %H:%M") if video.exists() else None,
        "title_final": policy.build_title(st, p), "desc_final": policy.build_description(st, p),
        "sarvam": sarvam.configured(), "elevenlabs": elevenlabs.configured(),
        "yt": youtube.configured(), "sfx": assets.sfx_library(st),
        "tts_plan": [s.id for s in audio.tts_plan(st, p)],
        "voice_names": audio.voice_names(st), "tts_ready": {k: m.configured() for k, m in audio.PROVIDERS.items()},
        "narr_voice": st.characters[st.narrator].voice if st.narrator in st.characters else None,
        "sims": blender.list_sims(), "sim_shots": blender.sim_shots(p.sim, _timing(st, p)) if p.sim else [],
        "blender": blender.blender_exe(), "output_name": out,
        "stills_png": stills_png.name if stills_png.exists() else None,
        "stills_mtime": datetime.fromtimestamp(stills_png.stat().st_mtime).strftime("%d %b %H:%M") if stills_png.exists() else None,
        "sheet_png": sheet_png.name if sheet_png.exists() else None,
    })


# ---------------------------------------------------------------- actions

@app.post("/s/{slug}/p/{n}/script")
def save_script(slug: str, n: int, text: str = Form(...)):
    st = _story(slug)
    f = st.script_file(n)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text.replace("\r\n", "\n"), encoding="utf-8")
    import_script(st, n)
    return RedirectResponse(f"/s/{slug}/p/{n}", status_code=303)


@app.post("/s/{slug}/p/{n}/import")
def do_import(slug: str, n: int):
    st = _story(slug)
    if not st.script_file(n).exists():
        raise HTTPException(400, "no script for this part")
    import_script(st, n)
    return RedirectResponse(f"/s/{slug}/p/{n}", status_code=303)


@app.post("/s/{slug}/p/{n}/asset")
async def upload_asset(slug: str, n: int, kind: str = Form(...), name: str = Form(""),
                       file: UploadFile = File(...)):
    st = _story(slug)
    ext = Path(file.filename or "").suffix.lower()
    ok = {"image": IMAGE_EXTS, "clip": VIDEO_EXTS, "voice": AUDIO_EXTS, "sfx": AUDIO_EXTS, "overlay": (".png",)}[kind]
    if ext not in ok:
        raise HTTPException(400, f"{ext} is not allowed for {kind}")
    if kind == "sfx":
        folder = st.path("sfx")
    elif kind == "overlay":
        folder = st.path("overlays")
    else:
        folder = st.part_dir({"image": "images", "clip": "clips", "voice": "voice"}[kind], n)
    folder.mkdir(parents=True, exist_ok=True)
    fname = (name.strip() or Path(file.filename).stem) + ext
    (folder / fname).write_bytes(await file.read())
    if kind == "voice":
        m = audio.load_manifest(st, n)
        m[Path(fname).stem] = {"source": "human", "text_hash": None, "from": file.filename}
        audio.save_manifest(st, n, m)
    return RedirectResponse(f"/s/{slug}/p/{n}", status_code=303)


@app.post("/s/{slug}/p/{n}/voice-take")
async def voice_take(slug: str, n: int, file: UploadFile = File(...), speaker: str = Form(""),
                     noise: float = Form(-35.0), min_silence: float = Form(0.45)):
    st = _story(slug)
    p = _part(st, n)
    d = st.part_dir("voice", n)
    d.mkdir(parents=True, exist_ok=True)
    take = d / f"take_{speaker or 'narrator'}{Path(file.filename).suffix.lower()}"
    take.write_bytes(await file.read())
    rep = audio.split_long_take(st, p, take, speaker=speaker or None, noise_db=noise, min_silence=min_silence, overwrite=True)
    return JSONResponse(rep)


@app.post("/s/{slug}/p/{n}/review")
def save_review(slug: str, n: int, image: str = Form(...), ok: str = Form("0"), note: str = Form(""),
                checks: list[str] = Form([])):
    st = _story(slug)
    r = assets.load_review(st, n)
    r[image] = {"ok": ok == "1", "checks": {k: (k in checks) for k, _ in assets.REVIEW_CHECKS}, "note": note,
                "at": datetime.now().isoformat(timespec="minutes")}
    assets.save_review(st, n, r)
    return RedirectResponse(f"/s/{slug}/p/{n}#assets", status_code=303)


@app.post("/s/{slug}/p/{n}/segment/{sid}")
async def update_segment(slug: str, n: int, sid: str, request: Request):
    st = _story(slug)
    p = _part(st, n)
    s = p.seg(sid)
    if not s:
        raise HTTPException(404, "segment not found")
    data = await request.json()
    allowed = {"image", "clip", "dur", "zoom", "focus", "desat", "fx", "subtitle", "pause_after", "overlays"}
    for k, v in data.items():
        if k in allowed:
            if k == "overlays":
                v = [Overlay.model_validate(o) for o in v]
            setattr(s, k, v)
    Segment.model_validate(s.model_dump())
    save_part(st, p)
    return {"ok": True}


@app.post("/s/{slug}/p/{n}/meta")
async def update_meta(slug: str, n: int, request: Request):
    st = _story(slug)
    p = _part(st, n)
    data = await request.json()
    for k in ("title_until", "endcard_dur", "bg_audio", "bg_volume", "new_event", "end_question", "hook", "sim", "voice"):
        if k in data:
            setattr(p, k, data[k])
    if "upload" in data:
        for k in ("title", "description", "synthetic_label", "made_for_kids"):
            if k in data["upload"]:
                setattr(p.upload, k, data["upload"][k])
    save_part(st, p)
    return {"ok": True}


@app.post("/s/{slug}/p/{n}/build")
def do_build(slug: str, n: int, mode: str = Form("preview")):
    st = _story(slug)
    p = _part(st, n)

    def fn(log):
        res = render.render_part(st, p, mode=mode, progress=log)
        rep = policy.evaluate(st, p)
        policy.save_report(st, rep)
        log(f"Policy Guard: {rep.score}/100 {rep.band.upper()}")
        if mode == "final":
            # CLI jaisa hi: hook check card + upload folder me "<Title>.mp4"
            from .. import check as _check
            from ..cli import export_name
            import shutil
            try:
                hk = _check.hookcheck(st, p, Path(res["output"]))
                for line in _check.format_hookcheck(hk).splitlines():
                    log(line)
            except Exception as e:  # noqa: BLE001
                log(f"hook check failed: {e}")
            if st.defaults.copy_to:
                try:
                    dst = Path(st.defaults.copy_to)
                    dst.mkdir(parents=True, exist_ok=True)
                    out = dst / f"{export_name(p.title or Path(res['output']).stem)}.mp4"
                    shutil.copyfile(res["output"], out)
                    log(f"Upload copy: {out}")
                except OSError as e:
                    log(f"upload copy failed: {e}")
        return res

    return {"job": _job(fn, f"build P{n:02d} {mode}")}


@app.post("/s/{slug}/p/{n}/hookcheck")
def do_hookcheck(slug: str, n: int):
    """Hook check: pehla frame, halchal, caption, pehla cut, lamba shot, lambai, sound (final video pe)."""
    from .. import check as _check
    st = _story(slug)
    p = _part(st, n)
    try:
        return _check.hookcheck(st, p)
    except FileNotFoundError:
        raise HTTPException(400, "run a final build first")


@app.post("/s/{slug}/p/{n}/phone-sheet")
def do_phone_sheet(slug: str, n: int):
    from .. import check as _check
    st = _story(slug)
    p = _part(st, n)
    png = _check.phone_sheet(st.path("exports", part_output_name(st, p)), st.path("reports", f"sheet_p{n:02d}_phone.png"))
    if not png:
        raise HTTPException(400, "run a final build first")
    return {"ok": True, "sheet": png.name}


@app.post("/s/{slug}/p/{n}/review-clips")
def do_review_clips(slug: str, n: int):
    from .. import check as _check
    st = _story(slug)
    p = _part(st, n)
    return {"job": _job(lambda log: {k: {kk: vv for kk, vv in v.items() if kk != "sheet"}
                                     for k, v in _check.review_clips(st, p, log=log).items()}, f"clips review P{n:02d}")}


@app.post("/s/{slug}/p/{n}/relabel")
def do_relabel(slug: str, n: int, shots: str = Form("")):
    """Labels / frame-sync sound / cuts dobara nikaalo (Blender chalta hai, render nahi). Phir Build."""
    st = _story(slug)
    p = _part(st, n)
    if not p.sim:
        raise HTTPException(400, "no Blender script (sim) is set for this part")
    want = [s.strip() for s in shots.split(",") if s.strip()] or None

    def fn(log):
        done = blender.write_meta(st, p, want, log=log)
        log(f"Meta refreshed for {len(done)} shots. Now click Build (no render needed).")
        return {"meta": done}

    return {"job": _job(fn, f"labels/sound P{n:02d}")}


@app.post("/s/{slug}/p/{n}/sim")
def do_sim(slug: str, n: int, action: str = Form("stills"), script: str = Form(""), quality: str = Form("final"),
           shots: str = Form("")):
    """Blender: stills (framing check) ya render (clips -> 05-clips, phir build)."""
    st = _story(slug)
    p = _part(st, n)
    script = (script or p.sim or "").strip()
    if not script:
        raise HTTPException(400, "choose a sim script")
    if p.sim != script:
        p.sim = script
        save_part(st, p)
    want = [s.strip() for s in shots.split(",") if s.strip()] or None
    stills = action == "stills"
    out = blender.out_dir(st, p, "stills" if stills else quality)

    def fn(log):
        if stills:
            for f in out.glob("still_*.png"):
                f.unlink()
        rc = blender.run_sim(script, out, quality="test" if stills else quality, shots=want, stills=stills, log=log)
        if rc != 0:
            raise RuntimeError(f"Blender exit {rc}; check the log")
        if stills:
            png = blender.stills_sheet(out, st.path("reports", f"stills_p{n:02d}.png"))
            log(f"stills sheet: {png.name if png else 'not created'}")
            return {"stills": str(png)}
        copied = blender.collect_clips(st, p, out, script, log=log)
        log(f"Copied {len(copied)} clips. Now click Build -> Final.")
        return {"clips": copied}

    return {"job": _job(fn, f"blender {'stills' if stills else quality} P{n:02d}")}


@app.post("/s/{slug}/p/{n}/sheet")
def do_sheet(slug: str, n: int):
    """Final video ka contact sheet (review ke liye)."""
    st = _story(slug)
    p = _part(st, n)
    video = st.path("exports", part_output_name(st, p))
    png = blender.video_sheet(video, st.path("reports", f"sheet_p{n:02d}.png"))
    if not png:
        raise HTTPException(400, "run a final build first")
    return {"ok": True, "sheet": png.name}


@app.post("/s/{slug}/p/{n}/policy")
def do_policy(slug: str, n: int):
    st = _story(slug)
    p = _part(st, n)
    rep = policy.evaluate(st, p)
    policy.save_report(st, rep)
    return rep.to_dict()


async def _body(request: Request) -> dict:
    try:
        d = await request.json()
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _voice_spec(st: Story, spec) -> str | None:
    spec = (spec or "").strip() or None
    if spec and audio.parse_spec(spec)[0] not in audio.voice_names(st):
        raise HTTPException(400, f"voice not found: {spec} (choose from: {', '.join(audio.voice_names(st))})")
    return spec


@app.post("/s/{slug}/p/{n}/tts")
async def do_tts(slug: str, n: int, request: Request):
    """Body (optional): {"voice": "elevenlabs" | "naam:speaker:model", "only": "l1,l2", "force": false}."""
    st = _story(slug)
    p = _part(st, n)
    d = await _body(request)
    spec = _voice_spec(st, d.get("voice"))

    def fn(log):
        r = audio.tts_generate(st, p, only=d.get("only"), spec=spec, force=bool(d.get("force")), log=log)
        for e in r["errors"]:
            log(f"ERROR: {e}")
        log(f"new: {r['generated']}  reused from takes: {r['reused']}  ElevenLabs credits ~{r['credits']}")
        return r
    return {"job": _job(fn, f"tts P{n:02d}" + (f" [{spec}]" if spec else ""))}


@app.post("/s/{slug}/p/{n}/voice-compare")
async def do_voice_compare(slug: str, n: int, request: Request):
    """Ek line kai awaazon me (sirf takes; jo laga hai wo nahi badalta). Body: {"voices": "sarvam,elevenlabs", "only": "l1"}."""
    st = _story(slug)
    p = _part(st, n)
    d = await _body(request)
    specs = [_voice_spec(st, x) for x in str(d.get("voices") or "").split(",") if x.strip()] or None

    def fn(log):
        r = audio.compare(st, p, specs=specs, only=d.get("only"), force=bool(d.get("force")), log=log)
        for e in r["errors"]:
            log(f"ERROR: {e}")
        log(f"{len(r['rows'])} takes, ElevenLabs credits ~{r['credits']}. Listen in the table's 'Takes' column and click 'use' on the one you like.")
        return r
    return {"job": _job(fn, f"compare P{n:02d}")}


@app.post("/s/{slug}/p/{n}/voice-use")
async def do_voice_use(slug: str, n: int, request: Request):
    """Bana hua take laga do (API call nahi). Body: {"take": "elevenlabs", "only": "l1"}."""
    st = _story(slug)
    p = _part(st, n)
    d = await _body(request)
    if not d.get("take"):
        raise HTTPException(400, "take name is required")
    return audio.use_take(st, p, d["take"], d.get("only"))


@app.post("/s/{slug}/p/{n}/voice-stt")
async def do_voice_stt(slug: str, n: int, request: Request):
    """TTS lines ko wapas suno (Sarvam STT): galat bole shabd log me."""
    st = _story(slug)
    p = _part(st, n)
    d = await _body(request)

    def fn(log):
        r = audio.stt_check(st, p, only=d.get("only"), take=d.get("take"))
        for row in r["rows"]:
            log(f"{row['id']} {'OK' if not row['diff'] else 'CHECK'}: {row['heard']}")
            for w, h in row["diff"]:
                log(f"      written: {w or '-'} | heard: {h or '-'}")
        for e in r["errors"]:
            log(f"ERROR: {e}")
        bad = [row["id"] for row in r["rows"] if row["diff"]]
        log(f"{len(r['rows'])} lines checked, mismatches: {bad or 'none'}")
        if bad or r["errors"]:
            raise RuntimeError("some words were heard differently (see above)")     # error = log khula rahe, page reload na ho
        return r
    return {"job": _job(fn, f"stt P{n:02d}")}


@app.get("/voices/elevenlabs")
def el_voices(refresh: int = 0):
    if not elevenlabs.configured():
        raise HTTPException(400, "ELEVENLABS_API_KEY not set in .env")
    return {"subscription": elevenlabs.subscription(), "voices": elevenlabs.voices(refresh=bool(refresh))}


@app.post("/s/{slug}/p/{n}/thumb")
def do_thumb(slug: str, n: int):
    from ..cli import cmd_thumb
    import argparse
    cmd_thumb(argparse.Namespace(slug=slug, part=str(n)))
    return RedirectResponse(f"/s/{slug}/p/{n}#publish", status_code=303)


@app.post("/s/{slug}/p/{n}/yt-upload")
def do_yt_upload(slug: str, n: int, when: str = Form("next"), at: str = Form(""), force: str = Form("0")):
    st = _story(slug)
    p = _part(st, n)
    rep = policy.evaluate(st, p)
    if rep.reds and force != "1":
        return JSONResponse({"error": "RED checks: " + ", ".join(c.title for c in rep.reds) +
                             ". Fix them first, or tick 'force'."}, status_code=400)
    video = st.path("exports", part_output_name(st, p))
    if not video.exists():
        return JSONResponse({"error": "final video has not been built"}, status_code=400)
    publish_at = None
    if when == "next":
        publish_at = youtube.next_slot(st, youtube.load_upload_log(st))
    elif when == "at" and at:
        publish_at = datetime.fromisoformat(at).replace(tzinfo=youtube.IST)
    thumb = st.path("exports", f"{video.stem}-thumb.jpg")

    def fn(log):
        return youtube.upload(st, p, video, policy.build_title(st, p), policy.build_description(st, p),
                              publish_at=publish_at, thumbnail=thumb if thumb.exists() else None, progress=log)

    return {"job": _job(fn, f"yt upload P{n:02d}")}


@app.post("/s/{slug}/yt-report")
def do_yt_report(slug: str):
    st = _story(slug)
    return {"job": _job(lambda log: str(youtube.daily_report(st)), "yt report")}


@app.get("/jobs/{jid}")
def job(jid: str):
    j = JOBS.get(jid)
    if not j:
        raise HTTPException(404)
    return j


@app.get("/jobs")
def jobs():
    return list(JOBS.values())[-20:]


# ---------------------------------------------------------------- files

@app.get("/media/{slug}/{path:path}")
def media_file(slug: str, path: str):
    st = _story(slug)
    f = (st.dir / path).resolve()
    if not str(f).startswith(str(st.dir.resolve())) or not f.exists():
        raise HTTPException(404)
    return FileResponse(f)


@app.get("/s/{slug}/p/{n}/prompts.md")
def prompts_md(slug: str, n: int):
    st = _story(slug)
    p = _part(st, n)
    return HTMLResponse(f"<pre style='white-space:pre-wrap;font-family:Consolas,monospace'>{prompts.prompts_markdown(st, p)}</pre>")
