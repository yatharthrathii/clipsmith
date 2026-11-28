"""CLI: python -m studio <command> ...

  list                                   saari stories
  new <slug> --title "..."               nayi story scaffold (story.json + folders + sample script)
  import <slug> <part|all>               scripts/partNN.txt -> parts/partNN.json
  prompts <slug> <part>                  ready-to-paste image/motion prompts (reports/prompts_pNN.md)
  status <slug> [part]                   assets/voice/clips ka status
  voice split <slug> <part> <file>       lambi recording -> l1..ln (narrator); --speaker rohit side char ke liye
  voice tts <slug> <part> [--voice elevenlabs|sarvam|naam[:speaker[:model]]] [--only l1,l2] [--force]   TTS (Sarvam / ElevenLabs)
  voice compare <slug> <part> [--only l1] [--voices sarvam,elevenlabs:Shrey]   ek line kai awaazon me (03-voice/partNN/_takes)
  voice use <slug> <part> <take>         bana hua take laga do (credit nahi)
  voice stt <slug> <part> [--take naam]  TTS ko wapas sun ke galat bole shabd (Sarvam STT)
  voice voices                           ElevenLabs ki awaazein + bache credit
  build <slug> <part> [--preview]        render (final = 1080p30, preview = 540p15) + hook check + upload folder me copy
  check <slug> <part>                    hook check: pehla frame, halchal, caption, pehla cut, lamba shot, lambai, sound
  review <slug> <part>                   har clip ki 8-frame sheet + ajeeb/kaale/jale frames ka scan
  meta <slug> <part> [--shots a,b]       labels / frame-sync sound / cuts dobara nikaalo (Blender, render nahi)
  sheet <slug> <part> [--phone]          contact sheet (--phone = phone ke asli size ki)
  stats <slug>                           YouTube analytics table (reports/analytics.json)
  sfx list | fetch | find "q" | add      asli sound ki library (studio/sfxlib.py)
  policy <slug> <part|all>               Policy Guard score card
  thumb <slug> <part>                    thumbnail (1080x1920 + 1280x720)
  yt auth | yt upload <slug> <part> [--next|--at ISO] [--public] | yt report <slug>
  web [--port 8008]                      browser UI
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import assets, audio, policy, prompts, render
from .script_parser import import_script
from .story import (Character, Location, Story, list_stories, load_part, load_story,
                    part_output_name, save_part)


def _utf8():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


def _parts(story: Story, arg: str) -> list[int]:
    if arg == "all":
        return story.list_parts() or story.list_scripts()
    return [int(arg)]


def cmd_list(a):
    for s in list_stories():
        print(f"{s.slug:20} {s.title:24} S{s.season} parts={len(s.list_parts())} scripts={len(s.list_scripts())}")


def cmd_new(a):
    slug = a.slug
    if getattr(a, "kind", "story") == "explainer":
        return cmd_new_explainer(a)
    st = Story(slug=slug, title=a.title or slug.replace("-", " ").upper(), genre=a.genre,
               style_lock="Photorealistic cinematic film still, shot on 35mm, natural skin texture, "
                          "muted color grade, soft film grain, vertical 9:16 frame, no text, no logos, no watermark.",
               narrator="hero")
    st.characters["hero"] = Character(name="Hero", role="Narrator (teri awaaz)", aliases=["hero", "narrator"],
                                      voice={"source": "human"})
    st.characters["villain"] = Character(name="Villain", role="Side character (Sarvam)", aliases=["villain"],
                                         voice={"source": "sarvam", "speaker": "abhilash", "filter": "telephone"},
                                         subtitle={"color": "#ffd166", "italic": True})
    st.locations["main"] = Location(name="Main location", prompt="Describe the main location here.", aliases=["main"])
    st.ensure_dirs()
    st.save()
    sample = st.script_file(1)
    if not sample.exists():
        sample.write_text(
            "TITLE: Part 1 ka naam\nNEW: Is part me kya naya hota hai (1-2 line, policy ke liye zaroori)\n"
            "END: Audience se sawaal 👇\nHOOK: Description ki pehli line\n\n"
            "[SHOT clip] English shot description for image + clip | motion: what moves\n"
            "[SFX ambience_loop]\nपहली line यहाँ।\n\n[SHOT image] Second shot description\n"
            "VILLAIN (phone): \"Side character ki line.\"\nNarrator ki agli line।\n", encoding="utf-8")
    print(f"Story created: {st.dir}\n  - edit story.json (characters, style lock)\n  - write scripts/part01.txt\n"
          f"  - python -m studio import {slug} 1")


def cmd_new_explainer(a):
    """3D explainer short: every part is its own short, clips from Blender, TTS or own voice, no AI visuals."""
    from .story import UploadTemplate
    slug = a.slug
    lang = (getattr(a, "lang", None) or "en").lower()
    hi = lang.startswith("hi")
    voice_src = getattr(a, "voice", None) or ("sarvam" if hi else "elevenlabs")
    locale = "hi-IN" if hi else "en-IN" if voice_src == "sarvam" else "en"
    st = Story(slug=slug, title=a.title or slug.replace("-", " ").title(), genre="explainer", kind="explainer",
               language="hi" if hi else "en",
               style_lock="Clean colorful 3D explainer (Blender, Eevee), vertical 9:16, bold white captions",
               narrator="hero", style="reel", platform="youtube", text_style="comic", caption_style="bold",
               ai_visuals=False, standalone=True,
               endcard_cta="Comment mein batao 👇" if hi else "Tell me in the comments 👇",
               logline=("Har short alag: ek jaani-pehchani cheez, ek chhupa sawaal, ek 'agar toh' twist, ek number." if hi else
                        "Every short stands alone: a familiar thing, a hidden question, a what-if twist, one number."))
    voice = {"source": voice_src, "language": locale}
    st.characters["hero"] = Character(name="Narrator", role="Narrator", aliases=["hero", "narrator"], voice=voice)
    if hi:
        st.upload = UploadTemplate(title="{part_title} #shorts",
                                   description="{hook}\n\n{part_title}: 3D animation mein samjho.\n\nYe 3D animation Blender me "
                                               "banayi gayi hai (koi stock ya AI visuals nahi). Facts public records se, "
                                               "numbers approximate.\n\n{hashtags}",
                                   hashtags=["#shorts", "#engineering", "#3danimation", "#hindi"], category_id="27",
                                   default_language="hi")
    else:
        st.upload = UploadTemplate(title="{part_title} #shorts",
                                   description="{hook}\n\n{part_title}, explained in 3D.\n\nThis animation was made in Blender "
                                               "(no stock footage, no AI visuals). Facts from public sources; numbers are "
                                               "approximate.\n\n{hashtags}",
                                   hashtags=["#shorts", "#engineering", "#science", "#3danimation"], category_id="27",
                                   default_language="en")
    st.defaults.disclaimer = False
    st.defaults.title_top = 330
    st.defaults.fx.update({"grain": 0.045, "vignette": 0.28, "sharpen": 0.35, "parallax": 0.0})
    st.defaults.captions = "kinetic"      # words pop in time with the voice
    # short-form defaults: small lower-third captions, no title card (text hook from frame 0), hard cut at the end
    # (loops), real sound effects, no watermark overlay (brand name lives inside the scene), 45 s length gate
    st.defaults.caption_look = "mini"
    st.defaults.title_until = 0.0
    st.defaults.fade_in = 0.0             # frame 0 is the hook: no fade from black
    st.defaults.end_cut = True
    st.defaults.voice_gap = 0.15
    st.defaults.sfx_gain = 0.3
    st.defaults.cut_sfx = 0.2
    st.defaults.label_sfx = 0.3
    st.defaults.loudness = -14.0
    st.defaults.max_sec = 45.0
    st.ensure_dirs()
    st.save()
    sample = st.script_file(1)
    if not sample.exists():
        if hi:
            body = ("TITLE: Short ka naam (number ke saath; upload folder me yahi file naam banta hai)\n"
                    "NEW: Belief before/after + facts + sources (2-3 line)\nHOOK: Description ki pehli line\n\n"
                    "[SHOT clip] Shot 1: ghatna frame 1 se (shaant drishya nahi) | motion: hard cut 2.5 s ke andar\n"
                    "[SFX wind_howl 0 v=0.3]\nPehli line: heavy what-if sawaal, topic ke naam ke saath. {bottom}\n"
                    ">> TEXT HOOK 3-5 SHABD | OPTION A? | OPTION B?\n\n"
                    "[SHOT clip] Shot 2: pehla jawab 5 s se pehle | motion: ...\nJawab + agla sawaal. {bottom}\n"
                    ">> *JAWAB* | CHHOTI LINE\n")
        else:
            body = ("TITLE: Short title with a number in it (also the exported file name)\n"
                    "NEW: What people believe vs what is true + sources (2-3 lines)\nHOOK: First line of the description\n\n"
                    "[SHOT clip] Shot 1: the event already happening on frame 1 | motion: hard cut within 2.5 s\n"
                    "[SFX wind_howl 0 v=0.3]\nLine 1: a what-if question with options, naming the topic. {bottom}\n"
                    ">> TEXT HOOK 3-5 WORDS | OPTION A? | OPTION B?\n\n"
                    "[SHOT clip] Shot 2: the answer before 5 s | motion: ...\nThe answer, then the next question. {bottom}\n"
                    ">> *ANSWER* | SHORT LINE\n")
        sample.write_text(body, encoding="utf-8")
    print(f"Explainer series created: {st.dir} (language {st.language}, voice {voice_src})\n"
          f"  - write scripts/part01.txt (every part = one short)\n"
          f"  - Blender script in sims/explain/, clips go to 05-clips/partNN/pNN_shotSS.mp4\n"
          f"  - python -m studio import {slug} 1 && python -m studio build {slug} 1")


def cmd_import(a):
    from . import check
    st = load_story(a.slug)
    rate = None
    for n in _parts(st, a.part) if a.part != "all" else st.list_scripts():
        if not st.script_file(n).exists():
            print(f"P{n:02d}: no script ({st.script_file(n)})")
            continue
        p = import_script(st, n)
        clips = sum(1 for s in p.shots if s.type == "clip")
        print(f"P{n:02d} '{p.title}': {len(p.segments)} lines, {len(p.shots)} shots ({clips} clips) -> {st.part_json(n).name}")
        if st.kind == "explainer":
            # lambai ka gate: TTS (credit) kharch karne se pehle bata do ki script lambi hai
            rate = rate or check.speech_rate(st, exclude=n)
            print("  " + check.format_length(check.predict_seconds(st, p, rate)))


def export_name(title: str) -> str:
    """Upload folder ke liye file naam: sirf title (pehle '?', '.' ya '|' tak), bina 'reel', Windows ke galat akshar hata ke."""
    import re
    t = re.split(r"[?|]|\.(?:\s|$)", title.strip(), maxsplit=1)[0]
    t = re.sub(r'[\\/:*"<>,]', "", t)
    t = re.sub(r"\s+", " ", t).strip(" .")
    return t or "video"


def _after_build(st, p, res) -> None:
    """Final build ke baad: hook check card + upload folder me copy (defaults.copy_to)."""
    from . import check
    import shutil
    video = Path(res["output"])
    try:
        rep = check.hookcheck(st, p, video)
        print("\n" + check.format_hookcheck(rep))
    except Exception as e:  # noqa: BLE001
        print(f"hook check failed: {e}")
    if st.defaults.copy_to:
        try:
            dst_dir = Path(st.defaults.copy_to)
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = dst_dir / f"{export_name(p.title or video.stem)}.mp4"
            shutil.copyfile(video, dst)
            print(f"\nUpload copy: {dst}")
        except OSError as e:
            print(f"upload copy failed: {e}")


def cmd_prompts(a):
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    md = prompts.prompts_markdown(st, p)
    out = st.path("reports", f"prompts_p{p.part:02d}.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"\nSaved: {out}")


def cmd_status(a):
    st = load_story(a.slug)
    for n in _parts(st, a.part or "all"):
        p = load_part(st, n)
        s = assets.part_status(st, p)
        v = audio.voice_status(st, p)
        n_visual_shots = len([x for x in p.shots if x.type != 'overlay'])
        print(f"P{n:02d} {p.title}: lines={s['lines']} images={s['images_present']}/{n_visual_shots} "
              f"clips={s['clips_present']}/{s['clips_planned']} voice(narrator)={v['narrator_done']}/{v['narrator_total']} "
              f"missing_visual={s['visual_missing']} missing_voice={s['voice_missing']} sfx_missing={s['sfx_missing']} "
              f"unreviewed={len(s['images_unreviewed'])}")


def _voices_table():
    """ElevenLabs account: credit + awaazein (Hindi wali pehle)."""
    from . import elevenlabs
    if not elevenlabs.configured():
        print("ELEVENLABS_API_KEY is not set in .env.")
        return
    sub = elevenlabs.subscription()
    if sub:
        print(f"ElevenLabs: plan {sub['tier']}, credits left {sub['left']} / {sub['limit']}  "
              f"(default model {elevenlabs.MODEL}: ~1 credit/akshar; 45 s ka short ~700-900 akshar)")
    vs = sorted(elevenlabs.voices(refresh=True), key=lambda v: (not v["hindi"], v["gender"] or "", v["name"]))
    print(f"{'name':44} {'hindi':5} {'gender':8} {'age':12} {'use case':26} voice_id")
    for v in vs:
        print(f"{v['name'][:43]:44} {'yes' if v['hindi'] else '-':5} {str(v['gender'] or '-'):8} "
              f"{str(v['age'] or '-'):12} {str(v['use_case'] or v['category'] or '-')[:25]:26} {v['id']}")
    print("\nUse: story.json -> characters.<key>.voices.<name> = {\"source\": \"elevenlabs\", \"speaker\": \"<first word of the name or voice_id>\"}"
          "\n     ya seedha: python -m studio voice compare <slug> <part> --only l1 --voices sarvam,elevenlabs:Shrey,elevenlabs:Krishna")


def cmd_voice(a):
    if a.vcmd == "voices":
        return _voices_table()
    if not a.slug or not a.part:
        sys.exit(f"voice {a.vcmd} <slug> <part> chahiye")
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    spec = a.voice
    if spec:
        name = audio.parse_spec(spec)[0]
        if name not in audio.voice_names(st):
            sys.exit(f"'{name}' awaaz nahi mili. Chuno: {', '.join(audio.voice_names(st))} (naam:speaker:model bhi chalta hai)")
    if a.vcmd == "split":
        rep = audio.split_long_take(st, p, Path(a.file), speaker=a.speaker, noise_db=a.noise,
                                    min_silence=a.min_silence, overwrite=a.overwrite)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif a.vcmd == "tts":
        plan = audio.tts_plan(st, p, spec, a.only, a.force)
        rows = [(s.id, *audio.resolve_voice(st, p, s, spec)) for s in plan]
        print("TTS plan: " + (", ".join(f"{i}[{lab}]" for i, lab, _ in rows) or "nothing (all ready; redo with --force)"))
        if a.dry or not plan:
            return
        rep = audio.tts_generate(st, p, only=a.only, spec=spec, force=a.force, log=print)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    elif a.vcmd == "compare":
        rep = audio.compare(st, p, specs=[x.strip() for x in a.voices.split(",") if x.strip()] if a.voices else None,
                            only=a.only, force=a.force)
        for r in rep["rows"]:
            print(f"{r['id']:4} {r['take']:28} {str(r['speaker'] or '')[:22]:22} {str(r['model'] or ''):22} "
                  f"{r['dur']} s  {r['lufs']} LUFS  {r['how']}")
        for e in rep["errors"]:
            print("ERROR", e)
        print(f"credits (ElevenLabs, new takes): ~{rep['credits']}\nListen: {audio.takes_dir(st, p.part)}"
              f"\nPasand aaye to: python -m studio voice use {st.slug} {p.part} <take>")
    elif a.vcmd == "use":
        label = a.file or spec
        if not label:
            sys.exit("voice use <slug> <part> <take ka naam>")
        print(json.dumps(audio.use_take(st, p, label, a.only), ensure_ascii=False, indent=2))
    elif a.vcmd == "stt":
        rep = audio.stt_check(st, p, only=a.only, take=a.take)
        for r in rep["rows"]:
            print(f"{r['id']:4} {'OK   ' if not r['diff'] else 'CHECK'} {r['heard']}")
            for w, h in r["diff"]:
                print(f"       written: {w or '-'}  |  heard: {h or '-'}")
        for e in rep["errors"]:
            print("ERROR", e)
    elif a.vcmd == "status":
        print(json.dumps(audio.voice_status(st, p), ensure_ascii=False, indent=2))


def cmd_build(a):
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    res = render.render_part(st, p, mode="preview" if a.preview else "final",
                             preview_dir=Path(a.frames) if a.frames else None)
    print(json.dumps({k: v for k, v in res.items() if k not in ("voice", "cuts")}, ensure_ascii=False, indent=2))
    rep = policy.evaluate(st, p)
    policy.save_report(st, rep)
    print(f"\nPolicy Guard: {rep.score}/100 {rep.band.upper()}  (reds: {[c.key for c in rep.reds]})")
    if not a.preview:
        _after_build(st, p, res)


def cmd_check(a):
    from . import check
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    video = Path(a.video) if a.video else None
    print(check.format_hookcheck(check.hookcheck(st, p, video, save=video is None)))


def cmd_review(a):
    from . import check
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    res = check.review_clips(st, p)
    bad = [k for k, v in res.items() if v["odd"] or v["dark"] or v["blown"]]
    print(f"{len(res)} clips, {len(bad)} worth a look: {bad or '-'}\nsheets: {st.path('reports', f'review_p{p.part:02d}')}")


def cmd_meta(a):
    from . import blender
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    shots = [x for x in (a.shots or "").split(",") if x] or None
    print("meta:", blender.write_meta(st, p, shots))
    print(f"next: python -m studio build {a.slug} {a.part}")


def cmd_stats(a):
    from . import check
    print(check.stats_table(load_story(a.slug)))


def cmd_sfx(a):
    from . import sfxlib
    sfxlib.main(a.rest)


def cmd_sim(a):
    """Blender explainer script chalao: --stills (framing check) ya clips render -> 05-clips (web UI wala hi code)."""
    from . import blender
    st = load_story(a.slug)
    n = int(a.part)
    p = load_part(st, n)
    script = a.script or p.sim
    if not script:
        raise SystemExit("pass --script (a file in sims/explain): " + ", ".join(blender.list_sims()))
    if p.sim != script:
        p.sim = script
        save_part(st, p)
    shots = [x for x in (a.shots or "").split(",") if x] or None
    tm = blender.shot_timing(st, p)
    print("timing:", ", ".join(f"{d['i']}={d['sec']}s/{d['frames']}f{'' if d['voice'] else '(no voice)'}" for d in tm["shots"]))
    out = blender.out_dir(st, p, "stills" if a.stills else a.quality)
    rc = blender.run_sim(script, out, quality="test" if a.stills else a.quality, shots=shots, stills=a.stills)
    if rc != 0:
        raise SystemExit(f"Blender exit {rc}")
    if a.stills:
        png = blender.stills_sheet(out, st.path("reports", f"stills_p{n:02d}.png"))
        print("stills sheet:", png)
    else:
        print("clips:", blender.collect_clips(st, p, out, script))
        print(f"next: python -m studio build {a.slug} {n}")


def cmd_timing(a):
    """Voice-first shot timing JSON (sims/explain/timing) likho aur dikhao."""
    from . import blender
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    tm = blender.shot_timing(st, p, margin=float(a.margin))
    for d in tm["shots"]:
        print(f"  shot {d['i']}: {d['sec']}s -> {d['frames']} f  lines {','.join(d['lines'])}{'' if d['voice'] else '  (no voice yet: estimated duration)'}")
    print(f"total {tm['total']}s -> sims/explain/timing/{st.slug}_p{p.part:02d}.json")


def cmd_scaffold(a):
    """Part ke shots se Blender episode skeleton (pipeline v2) banao."""
    from . import blender
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    dst = blender.scaffold(st, p, name=a.name, force=a.force)
    print("skeleton:", dst)
    print(f"next: python -m studio sim {a.slug} {a.part} --stills")


def cmd_sheet(a):
    """Final video ka contact sheet (reports/sheet_pNN.png)."""
    from . import blender
    st = load_story(a.slug)
    n = int(a.part)
    p = load_part(st, n)
    video = st.path("exports", part_output_name(st, p))
    if getattr(a, "phone", False):
        from . import check
        png = check.phone_sheet(video, st.path("reports", f"sheet_p{n:02d}_phone.png"))
        print("phone sheet (view at 100% = real phone size):", png or "build first")
        return
    png = blender.video_sheet(video, st.path("reports", f"sheet_p{n:02d}.png"))
    print("sheet:", png or "build first")


def cmd_policy(a):
    st = load_story(a.slug)
    for n in _parts(st, a.part):
        p = load_part(st, n)
        rep = policy.evaluate(st, p)
        out = policy.save_report(st, rep)
        print(rep.to_markdown())
        print(f"\n-> {out}\n")


def cmd_thumb(a):
    from . import overlays
    from PIL import Image
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    # base = pehla available image jo hero shot ho (ya segment image of max zoom)
    base = None
    for s in p.segments:
        img = assets.resolve_image(st, p, s)
        if img:
            base = Image.open(img).convert("RGB")
            break
    out = st.path("exports", f"{Path(part_output_name(st, p)).stem}-thumb.jpg")
    overlays.render_html(overlays.tpl_thumbnail(st.title, p.part, p.title, p.hook), out, bg=base)
    wide = out.with_name(out.stem + "-wide.jpg")
    im = Image.open(out)
    canvas = Image.new("RGB", (1280, 720), (10, 10, 12))
    th = im.resize((405, 720))
    canvas.paste(th, (437, 0))
    canvas.save(wide, quality=90)
    print(f"Thumbnail: {out}\nWide: {wide}")


def cmd_yt(a):
    from . import youtube
    if a.ycmd == "auth":
        youtube.auth()
        return
    st = load_story(a.slug)
    if a.ycmd == "report":
        print(f"Report: {youtube.daily_report(st, days=a.days)}")
        return
    p = load_part(st, int(a.part))
    rep = policy.evaluate(st, p)
    print(rep.to_markdown())
    if rep.reds and not a.force:
        print("\nThere are RED checks, upload stopped. Use --force to upload anyway (your call).")
        return
    video = st.path("exports", part_output_name(st, p))
    if not video.exists():
        print(f"Video not found: {video}. Build first.")
        return
    title = policy.build_title(st, p)
    desc = policy.build_description(st, p)
    when = None
    if a.at:
        from datetime import datetime
        when = datetime.fromisoformat(a.at)
        if when.tzinfo is None:
            when = when.replace(tzinfo=youtube.IST)
    elif a.next:
        when = youtube.next_slot(st, youtube.load_upload_log(st))
    thumb = st.path("exports", f"{video.stem}-thumb.jpg")
    entry = youtube.upload(st, p, video, title, desc, publish_at=when,
                           privacy="public" if a.public else "private", thumbnail=thumb if thumb.exists() else None)
    print(json.dumps(entry, ensure_ascii=False, indent=2))
    print("\nCheck once in YouTube Studio that 'Altered or synthetic content' shows Yes.")


def cmd_parallax(a):
    from . import parallax
    st = load_story(a.slug)
    p = load_part(st, int(a.part))
    shots = [int(a.shot)] if a.shot != "all" else [sh.n for sh in p.shots if sh.type == "image"]
    for n in shots:
        try:
            out = parallax.render_shot(st, p, n, dur=a.dur, gui=a.gui, depth_strength=a.depth_strength,
                                       push=a.push, sway=a.sway, dust=a.dust)
            print(f"Shot {n}: {out}")
        except Exception as e:  # noqa: BLE001
            print(f"Shot {n}: FAIL {e}")


def cmd_lint(a):
    from . import lint
    st = load_story(a.slug)
    parts = None if a.part in (None, 'all') else [int(a.part)]
    issues = lint.lint_story(st, parts)
    for i in issues:
        print(f"{'RED ' if i.level == 'red' else 'yel '} P{i.part:02d} {i.where}: {i.msg}")
    if st.kind == "explainer":
        from . import check
        rate = None
        for n in (parts or st.list_parts()):
            try:
                pp = load_part(st, n)
            except FileNotFoundError:
                continue
            rate = rate or check.speech_rate(st, exclude=n)
            d = check.predict_seconds(st, pp, rate)
            if parts or d.get("over"):
                print(f"     P{n:02d} " + check.format_length(d))
    reds = sum(1 for i in issues if i.level == 'red')
    print(f"\n{len(issues)} issues ({reds} red)")
    sys.exit(1 if reds else 0)


def cmd_web(a):
    import uvicorn
    from .web.app import app
    print(f"Studio UI: http://localhost:{a.port}")
    uvicorn.run(app, host="127.0.0.1", port=a.port, log_level="warning")


def main(argv=None):
    _utf8()
    ap = argparse.ArgumentParser(prog="studio", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list").set_defaults(fn=cmd_list)
    s = sub.add_parser("new"); s.add_argument("slug"); s.add_argument("--title"); s.add_argument("--genre", default="suspense")
    s.add_argument("--kind", choices=["story", "explainer"], default="explainer", help="explainer = 3D animation shorts (default); story = older AI-image story mode")
    s.add_argument("--lang", default="en", help="narration language: en (default) or hi")
    s.add_argument("--voice", choices=["sarvam", "elevenlabs", "human"], help="default: elevenlabs for en, sarvam for hi"); s.set_defaults(fn=cmd_new)
    s = sub.add_parser("import"); s.add_argument("slug"); s.add_argument("part"); s.set_defaults(fn=cmd_import)
    s = sub.add_parser("prompts"); s.add_argument("slug"); s.add_argument("part"); s.set_defaults(fn=cmd_prompts)
    s = sub.add_parser("status"); s.add_argument("slug"); s.add_argument("part", nargs="?"); s.set_defaults(fn=cmd_status)
    s = sub.add_parser("voice"); s.add_argument("vcmd", choices=["split", "tts", "compare", "use", "stt", "voices", "status"])
    s.add_argument("slug", nargs="?"); s.add_argument("part", nargs="?")
    s.add_argument("file", nargs="?", help="split: recording file | use: take name")
    s.add_argument("--speaker"); s.add_argument("--noise", type=float, default=-35.0)
    s.add_argument("--min-silence", type=float, default=0.45); s.add_argument("--overwrite", action="store_true"); s.add_argument("--dry", action="store_true")
    s.add_argument("--voice", "--provider", dest="voice", help="tts: voice = sarvam | elevenlabs | profile name | provider:speaker[:model]")
    s.add_argument("--voices", help="compare: comma-separated voices, e.g. sarvam,elevenlabs:Shrey")
    s.add_argument("--only", help="only these lines, e.g. l1,l3")
    s.add_argument("--force", action="store_true", help="regenerate even if a take exists (uses credits)")
    s.add_argument("--take", help="stt: check the take with this name")
    s.set_defaults(fn=cmd_voice)
    s = sub.add_parser("build"); s.add_argument("slug"); s.add_argument("part"); s.add_argument("--preview", action="store_true"); s.add_argument("--frames"); s.set_defaults(fn=cmd_build)
    s = sub.add_parser("policy"); s.add_argument("slug"); s.add_argument("part"); s.set_defaults(fn=cmd_policy)
    s = sub.add_parser("sim", help="run the Blender episode script: test stills or final clips (05-clips)"); s.add_argument("slug"); s.add_argument("part")
    s.add_argument("--script", help="sims/explain/<file>.py (default: the part's sim)"); s.add_argument("--stills", action="store_true")
    s.add_argument("--quality", choices=["test", "final"], default="final"); s.add_argument("--shots", help="e.g. hook,end (empty = all)"); s.set_defaults(fn=cmd_sim)
    s = sub.add_parser("sheet", help="contact sheet of the final video"); s.add_argument("slug"); s.add_argument("part")
    s.add_argument("--phone", action="store_true", help="real phone-size sheet (360 px tiles)"); s.set_defaults(fn=cmd_sheet)
    s = sub.add_parser("check", help="hook check (first 10 s, length, sound levels)"); s.add_argument("slug"); s.add_argument("part")
    s.add_argument("--video", help="run on another mp4 (e.g. an older upload)"); s.set_defaults(fn=cmd_check)
    s = sub.add_parser("review", help="per-clip frame sheets + scan for odd/black/blown frames"); s.add_argument("slug"); s.add_argument("part"); s.set_defaults(fn=cmd_review)
    s = sub.add_parser("meta", help="rewrite labels / frame-synced sounds / cuts (no re-render)"); s.add_argument("slug"); s.add_argument("part")
    s.add_argument("--shots"); s.set_defaults(fn=cmd_meta)
    s = sub.add_parser("stats", help="YouTube analytics table"); s.add_argument("slug"); s.set_defaults(fn=cmd_stats)
    s = sub.add_parser("sfx", help="sound library: list | fetch | find | add"); s.add_argument("rest", nargs=argparse.REMAINDER); s.set_defaults(fn=cmd_sfx)
    s = sub.add_parser("thumb"); s.add_argument("slug"); s.add_argument("part"); s.set_defaults(fn=cmd_thumb)
    s = sub.add_parser("yt"); s.add_argument("ycmd", choices=["auth", "upload", "report"]); s.add_argument("slug", nargs="?"); s.add_argument("part", nargs="?")
    s.add_argument("--next", action="store_true"); s.add_argument("--at"); s.add_argument("--public", action="store_true"); s.add_argument("--force", action="store_true"); s.add_argument("--days", type=int, default=28)
    s.set_defaults(fn=cmd_yt)
    s = sub.add_parser("parallax", help="Blender 2.5D clip: image -> depth -> parallax mp4 (05-clips)")
    s.add_argument("slug"); s.add_argument("part"); s.add_argument("shot", help="shot number or 'all' (image shots)")
    s.add_argument("--dur", type=float); s.add_argument("--gui", action="store_true", help="show the render in the Blender GUI")
    s.add_argument("--depth-strength", type=float, default=0.28); s.add_argument("--push", type=float, default=0.14)
    s.add_argument("--sway", type=float, default=0.05); s.add_argument("--dust", type=int, default=60)
    s.set_defaults(fn=cmd_parallax)
    s = sub.add_parser("scaffold", help="Blender episode skeleton from the part's [SHOT]s (sims/explain/epNN_<slug>.py)")
    s.add_argument("slug"); s.add_argument("part"); s.add_argument("--name"); s.add_argument("--force", action="store_true"); s.set_defaults(fn=cmd_scaffold)
    s = sub.add_parser("timing", help="voice-first shot timing JSON (read by L.timing() in Blender)")
    s.add_argument("slug"); s.add_argument("part"); s.add_argument("--margin", default="0.4"); s.set_defaults(fn=cmd_timing)
    s = sub.add_parser("lint", help="script lint: long lines, dashes, length estimate")
    s.add_argument("slug"); s.add_argument("part", nargs="?"); s.set_defaults(fn=cmd_lint)
    s = sub.add_parser("web"); s.add_argument("--port", type=int, default=8008); s.set_defaults(fn=cmd_web)
    s = sub.add_parser("doctor", help="check Blender, ffmpeg, Chrome, GPU, RAM, keys and assets")
    s.set_defaults(fn=lambda a: sys.exit(__import__("studio.doctor", fromlist=["main"]).main()))

    a = ap.parse_args(argv)
    a.fn(a)
