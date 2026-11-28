# AGENTS.md: how an AI agent makes a video with ClipSmith

You are an AI coding agent (Claude Code, Codex, Cursor, ...). A user opened this repo and gave you a prompt like
"make a 40 second 3D short about why a pressure cooker whistles". This file is your manual. Read it fully once,
then read `docs/blender-gotchas.md` before you write any Blender code.

ClipSmith turns a topic into a finished vertical (1080x1920, 30 fps) 3D explainer short:

```
topic -> facts -> script -> voice (TTS) -> shot timing -> Blender scene script -> test stills -> review -> final render
      -> clips -> build (captions, labels, sound, mix) -> checks (hook, policy) -> mp4 + upload text
```

All visuals are original procedural Blender 3D (Eevee, headless). Voice is TTS (Sarvam or ElevenLabs) or the
user's own recording. There is no AI image/video generation anywhere in the pipeline.

---

## 1. Golden rules

1. **Script first, approval second, build third.** Write the script, show it to the user, and wait for a clear yes
   before you spend TTS credits or GPU hours. Changing a script after voice + render is expensive.
2. **Facts must be checked.** Search the web for every number and claim. Put sources and any estimate you computed
   yourself in the part's upload description. If you cannot verify something, say "about" / "can" in the narration
   or drop it. Never invent a statistic.
3. **Never deliver a weak frame.** Look at the frames yourself (you must be able to read images). If something looks
   fake, broken, empty, too dark, blown out, clipped by a caption, or confusing, fix it and re-render that part
   before you call the video done. Tell the user honestly what still is not good.
4. **Respect licenses.** Only CC0 / CC-BY assets (or the user's own). CC-BY needs a credit line in the description
   (`models.credits()` helps). Never commit `.cache/`, models, Mixamo files, renders, `.env`, or `stories/`.
5. **No real brands, logos, people or app UIs** in the visuals. The channel name goes *inside* the scene (a number
   plate, a sign, a machine nameplate) via `A.brand()`; the default comes from `CLIPSMITH_BRAND` in `.env`.
6. **One Blender process at a time.** Assume an 8 GB RAM laptop with a 4 GB GPU. Do not run a build or another
   heavy Python job while a render is going.
7. **Ask the user only for real decisions** (topic, script approval, voice choice, anything that costs money).
   Everything else: pick a sensible default, say what you picked, keep going.

---

## 2. Environment check

Before the first video, confirm:

```
pip install -r requirements.txt
python -m studio doctor          # OK / WARN / FAIL for Python, Blender, ffmpeg, Chrome, GPU, RAM, keys, assets
python -m studio.assets_fetch    # free CC0 textures, HDRIs, NASA maps, sound library (~1 GB, once)
python -m pytest -q              # all tests should pass
```

Fix every FAIL before anything else. WARN lines are optional features (people, imported models); the fixes
are in `docs/assets.md`.

- **Blender 5.x** installed. Found automatically in `C:\Program Files\Blender Foundation\Blender 5.x\` on Windows,
  `/usr/bin/blender` on Linux, or set `BLENDER_EXE` in `.env`.
- **Chrome or Edge** installed (captions and labels are rendered with headless Chrome).
- **ffmpeg** comes from the `imageio-ffmpeg` pip package.
- `.env` (copy `.env.example`): at least one TTS key (`SARVAM_API_KEY` or `ELEVENLABS_API_KEY`).
- Assets in `.cache/` (not in git, see section 9). Without them, rigged humans, imported models and PBR textures
  will not load; procedural scenes still work.

If something is missing, tell the user exactly what to install and stop. Do not work around a missing Blender.

---

## 3. The pipeline, command by command

A "story" is a series/channel folder in `stories/<slug>/`; each short is a "part" (`partNN`). Examples use slug
`demo`, part `1`.

| Step | Command | Output |
|---|---|---|
| New series (once) | `python -m studio new demo --title "Demo"` (`--lang hi` for Hindi, `--voice sarvam\|elevenlabs\|human`) | `stories/demo/story.json` |
| Write script | edit `stories/demo/scripts/part01.txt` (format in section 4) | |
| Lint + length estimate | `python -m studio lint demo 1` | warnings, estimated seconds |
| Import | `python -m studio import demo 1` | `parts/part01.json` |
| Voice | `python -m studio voice tts demo 1` | `03-voice/part01/lN.mp3` |
| Check pronunciation | `python -m studio voice stt demo 1` | words the TTS got wrong |
| Redo one line | `python -m studio voice tts demo 1 --only l3 --force` | |
| Shot timing | `python -m studio timing demo 1` | `sims/explain/timing/demo_p01.json` |
| Blender skeleton | `python -m studio scaffold demo 1` | `sims/explain/ep01_demo.py` |
| Test stills | `python -m studio sim demo 1 --stills` | `reports/stills_p01.png` + lint log |
| Final render | `python -m studio.render_chunks demo 1 --chunk 20 "--extra=--samples 32"` | `05-clips/part01/*.mp4` |
| Clip review | `python -m studio review demo 1` | `reports/review_p01/` sheets + odd frames |
| Build | `python -m studio build demo 1` (`--preview` = fast 540p) | `08-exports/*.mp4` + policy + hook check |
| Contact sheet | `python -m studio sheet demo 1` and `--phone` | `reports/sheet_p01.png` |
| Hook check | `python -m studio check demo 1` | score + warnings |
| Labels/sound only | `python -m studio meta demo 1 --shots hook` then build | no re-render |

`python -m studio web` opens the same engine in a browser (http://localhost:8008). Everything the CLI does, the
web UI does too.

---

## 4. Writing the script

### Format (`stories/<slug>/scripts/partNN.txt`)

```
TITLE: Why Does A Pressure Cooker Whistle?
NEW: What is new in this short (one line)
HOOK: First line of the upload description
VOICE: elevenlabs                      # optional: which voice profile from story.json
BG: 06-sfx-music/space_bed.wav         # optional background bed

[SHOT clip] English description of what we see | motion: what moves
[SFX kitchen_amb 0 v=0.35]             # ambience: name, offset seconds, volume
Narration line spoken by the TTS. {top}{pace=1.0}
>> BIG CAPTION | small line, *accent* word
(pause)

[SHOT clip] Next shot ...
Next narration line.
```

- One `[SHOT clip]` = one Blender shot = one clip. Every narration line belongs to the shot above it.
- `{top}` / `{bottom}` moves that line's caption; `{pace=0.95}` slows one line.
- `>> ...` is an on-screen caption that is not spoken.
- For Hindi voices, write hard words in Devanagari so the TTS says them right; captions can stay Latin.
- Event sounds (impact, click) are placed from Blender with `L.sfx()`, not in the script.

### What makes a short work (measured on real uploads)

- **35-45 seconds.** The build warns above `defaults.max_sec` (45).
- **0-2 s: a question with options**, shown and spoken, started mid-action (the scene already moving on frame 0,
  caption on frame 0). Example: "Brake, or full throttle?".
- **Formula:** a thing everyone knows + a hidden question + a "what if" twist + one number people remember.
- **Give the answer early** (within ~10 s), then explain *why* in short pieces. No long intro, no "in this video".
- **Every line gets a new visual.** Shots 1.5-3 s, never longer than ~4 s.
- **One sendable line**: a fact a viewer would forward to a friend.
- **End** on the twist or number plus a simple question, then a hard cut (the last frame can match the first so
  it loops). Do not say "comment / like / share" in the voice; that goes in the caption.
- Show the script to the user with: word count, estimated seconds, and the sources for each fact.

---

## 5. Writing the Blender episode script

`python -m studio scaffold` creates `sims/explain/epNN_<slug>.py` with this shape:

```python
import lib as L          # scene, render, camera, materials, animation, lint, labels, sound
import assets as A       # reusable parts: humans, vehicles, buildings, roads, props, brand(), tags
import physics as PH     # shatter, slow motion, cloth, small fluids
L.setup()                # parse args, reset scene (set-builder modules like highway/crane import AFTER this)
T = L.timing("demo", 1)  # frames per shot, from the voice

def build():             # make the whole scene once; return handles you need later
    ...
    return {"ball": ball, "floor": floor}

S = L.scene_cache(build, "ep01_demo")   # cached .blend in .cache/blender/scenes/ (rebuild with --rebuild)

def reset_all():         # undo everything a shot changed (visibility, location, materials, keys)
    ...

def shot_hook(n):        # n = frame count for this shot; animate camera + objects for frames 1..n
    ...

SHOTS = {                # order = shot number in the part
    "hook": (T[0], shot_hook, {"samples": 32}),
    ...
}
L.run(SHOTS, reset_all)
```

Rules that save hours:

- Build the scene with the bmesh/numpy primitives in `lib` (`L.box`, `L.cylinder`, `L.sphere`, `L.plane`,
  `L.join`, ...). Never call `bpy.ops` in a loop; it is O(N^2) and turns 2 s into 30 min.
- Keep **sets** far apart in world space (e.g. y = 0, 300, 600) and switch with visibility per shot.
- Everything a shot changes must be reset in `reset_all()`. Leaked keyframes are the most common bug.
- Change the code above `def shot_` and the scene cache rebuilds; change shot functions and it does not.
- Camera helpers: `L.cam_fn`, `L.cam_push`, `L.cam_orbit`, `L.cam_rise`, `L.cam_rack`, `L.cam_hold`,
  `L.cam_cut`, `L.hard_cut(f)`, `L.punch`, `L.shake`. Look: `L.grade(...)`, `L.atmo(...)`, `L.pbr(...)`,
  `L.wear(...)`, `L.decal(...)`, `L.set_hdri(...)`.
- **Labels** are 2D overlays, not 3D text: `L.label("12 km", fx, fy, f0, f1, at=obj_or_point)`. Changing a
  label later only needs `studio meta` + `build`, not a re-render.
- **Sound effects** tied to frames: `L.sfx(frame, "impact", 0.5, dur=1.0)`. Library: `python -m studio sfx list`,
  `sfx find "glass"`, `sfx add <name> <freesound_id>` (CC0 only).
- Humans: `A.human(name, preset)`, `A.anim(H, clip, f0, f1)`, `A.walk(H, f0, p0, p1)`, `A.sit(H, seat, f0)`,
  `A.hold(H, prop)`, `A.hand_pose(...)`; faces: `faces.py`. Physics: `physics.py` (`PH.shatter`, `PH.slowmo`,
  `PH.cloth_sheet`, `PH.fluid_small`, `PH.bake`). Imported models: `models.py` (`MD.load(name)`, `MD.credits()`).
- Ready-made sets: `highway.py` (expressway), `rail.py` (track + overhead wires), `crane.py` (tower/luffing
  cranes), `moon.py` (lunar terrain), `chenab.py` (mountain gorge terrain, forests, steel arch parts),
  `vb.py` (a generic modern train), `taj_probe.py` + `taj_detail.py` (measure an untextured imported building
  with raycasts and add procedural surface detail). Small working examples: `demo_*.py`.

### Flags every episode script understands (pass after `--`)

| Flag | Meaning |
|---|---|
| `--stills` | render 3 test frames per shot (half res, few samples) |
| `--shots a,b` | only these shots |
| `--pick 1,40` | only these frames (with `--stills`) |
| `--range a,b` | frame range of a shot (partial re-render) |
| `--quality test\|final`, `--samples N`, `--fps N` | quality |
| `--rebuild` / `--nocache` | rebuild the scene cache / skip it |
| `--lint` | only run checks (camera inside a mesh, people floating, labels off-frame) |
| `--sweep` / `--nosweep` | camera collision check on every frame |
| `--lowmem` | smaller shadow/volume buffers (8 GB machines) |
| `--nomb` | no motion blur |
| `--metaonly` | only write labels/sound/cut metadata (what `studio meta` uses) |
| `--engine cycles`, `--hdri name` | stills experiments (Eevee is the video engine) |

Add your own `--dbg` shot for debugging: a static camera you can aim with arguments, so you can inspect one part
of the scene in seconds instead of rendering a whole shot.

---

## 6. The review loop (this is where quality comes from)

1. `studio sim --stills`, then **open `reports/stills_pNN.png` and look at it.** Open full-size frames when
   something is small in the sheet.
2. Fix, re-run stills. Expect 4-10 rounds. Stills are cheap (seconds per shot); final renders are not.
3. Ask per frame: Is the subject clear and big enough on a phone? Does the caption zone (bottom-left lower third,
   roughly y 0.70-0.80 of the frame) cover anything important? Is it too dark or blown out? Does anything float,
   intersect, or look like a placeholder? Does every shot change something visible?
4. Final render with `render_chunks` (chunks resume after a crash).
5. `studio review`: 8-frame sheet per clip + automatic scan for black, blown or odd single frames. Also look at
   the two frames before every cut: motion blur there causes smeared frames (`L.cut_hold` handles most cases).
6. Re-render only the broken frame ranges (`--range`), then build.
7. After `build`, look at `reports/sheet_pNN.png` and the phone sheet. Captions and labels are added at build
   time, so collisions only show up here. Fix with caption tags or `studio meta`, not a re-render.
8. `studio check` should be 90+. Common warnings: no motion in the first 0.5 s, first cut after 2 s, too many dark
   frames, too long.

When you hand over, list what is still weak. Never claim a video is perfect.

---

## 7. Rendering on small machines

- Eevee only for video (Cycles on a 4 GB GPU is minutes per frame).
- `render_chunks` runs each chunk in a fresh Blender process, retries 3 times (plus one more round after a pause),
  and resumes: if it reports missing frames, run the same command again and only the missing frames render.
- Run `python -m studio.assets_fetch` before the first stills. (The scene cache does rebuild when assets appear
  later, but the first look you judge should be the real one.)
- A RAM watchdog kills Blender before the machine freezes (`CLIPSMITH_MEM_LIMIT_MB`, `CLIPSMITH_MEM_MIN_FREE_MB`).
  If it kills chunks, close browsers and other apps, or lower `CLIPSMITH_MEM_MIN_FREE_MB` carefully.
- Windows + NVIDIA: if Blender exits with 0xC0000409 or the screen resets, the GPU driver timed out. Update the
  driver and raise `TdrDelay` (see `docs/blender-gotchas.md`).
- Typical cost: 1-4 s/frame, so a 45 s short (1350 frames) is 1-3 hours, plus re-render rounds.

---

## 8. Build, checks, upload text

- `studio build` makes the final mp4, policy card (YouTube "inauthentic/repetitive content" signals; a warning
  score, not a guarantee), hook check, and copies `<Title>.mp4` to `defaults.copy_to` if set.
- Upload title/description/tags live in the part JSON (`upload` fields). Include sources, "simulation /
  illustrative" notes, and CC-BY credits.
- `studio yt ...` can upload with the user's own Google OAuth client (`.secrets/client_secret.json`). Never upload
  without the user asking.

---

## 9. Assets (`.cache/`, never in git)

| Folder | What | License |
|---|---|---|
| `.cache/blender/pbr/<name>/` + `hdri/` | PBR textures and HDRIs (Poly Haven, ambientCG) | CC0 |
| `.cache/blender/models/<name>/` | imported glTF models + `license.txt` | CC-BY (credit!) or CC0 |
| `.cache/blender/humans/` | MakeHuman/MPFB presets + `actions.blend` | CC0 / CC-BY packs |
| `.cache/blender/mixamo/` | Mixamo FBX clips | user's own Adobe account, do not redistribute |
| `.cache/blender/tex/` | NASA Earth/sky maps etc. | public domain |
| `.cache/sfx/lib/` | freesound recordings + `licenses.json` | CC0 |

Step-by-step setup for every row (including Mixamo export settings and MPFB packs): `docs/assets.md`.
Free rows: `python -m studio.assets_fetch`. Highway sign textures: `python sims/explain/data/make_highway_tex.py`.

---

## 10. Honest limits to tell the user

- The look is "clean stylised realism" (Eevee + procedural), not photoreal.
- Humans are MakeHuman level: fine from a distance or from behind, plastic in face close-ups.
- Fire, smoke, water, cloth are approximations (volumes, particles, shaders), not full simulations.
- A good 45 s short takes many agent hours (script, scene code, 5-10 review rounds) and 2-6 render hours.
- TTS voices are flagged "yellow" by the policy guard (allowed, but your own voice scores better).

---

## 11. Where to look

- `docs/blender-gotchas.md`: symptom -> cause -> fix for everything we already got wrong. Read before coding.
- `examples/bounce/part01.txt` + `sims/explain/ep01_bounce.py`: a complete small episode (script, physics-driven
  animation, labels, frame-synced sounds, in-shot cuts, loop ending). Copy its structure for new episodes.
- `sims/explain/lib.py`, `assets.py`: helper docstrings.
- `studio/`: the engine (`cli.py`, `render.py`, `audio.py`, `blender.py`, `policy.py`, `check.py`, `labels.py`).
- `rules/`: policy weights, sound library catalog.
- Windows shell: big bash heredocs can break; write helper scripts to a temp file and run them. Set
  `PYTHONUTF8=1`.
