# ClipSmith

Turn a topic into a finished vertical 3D explainer short (1080x1920, 30 fps): script, voice, original Blender 3D
animation, captions, labels, sound, and checks. Built to be driven by an AI coding agent: open the repo in Claude
Code, Codex or Cursor, describe the video you want, and the agent does the rest by following `AGENTS.md`.

```
topic -> facts -> script -> voice (TTS) -> shot timing -> Blender scene -> test stills -> review -> render
      -> build (captions, 2D labels, frame-synced sound, mix) -> hook check + policy check -> mp4 + upload text
```

- **Original 3D only.** Scenes are procedural Blender (Eevee, headless) plus CC0/CC-BY assets. No AI image or
  video generation anywhere.
- **Voice:** Sarvam AI or ElevenLabs TTS, or your own recording. English and Hindi supported.
- **Runs on a laptop.** Developed on Windows with an 8 GB RAM / 4 GB GPU machine: chunked, resumable renders and a
  RAM watchdog keep it from freezing.
- **Quality gates:** test stills with automatic lint (camera inside a mesh, floating people, labels off-frame),
  per-clip frame review, a hook check for the first seconds, and a policy card for YouTube's "inauthentic /
  repetitive content" signals.

## Requirements

- Windows 10/11 (Linux likely works; macOS untested), Python 3.11+
- [Blender 5.x](https://www.blender.org/download/)
- Google Chrome or Microsoft Edge (renders captions and labels)
- A GPU that runs Eevee (developed on a GTX 1650 4 GB), 8 GB RAM minimum, ~10 GB free disk per video
- An API key for [Sarvam AI](https://www.sarvam.ai) or [ElevenLabs](https://elevenlabs.io), unless you record
  your own voice
- For best results: an AI coding agent that can **look at images** (it has to review rendered frames)

## Quick start

```
git clone <this repo> clipsmith
cd clipsmith
pip install -e .                     # installs the `clipsmith` command (same as `python -m studio`)
cp .env.example .env                 # then fill in a TTS key and your brand name
clipsmith doctor                     # checks Blender, ffmpeg, Chrome, GPU, RAM, keys, assets
python -m studio.assets_fetch        # free CC0 textures, HDRIs, NASA maps, sounds (~1 GB, once)
```

Install from the cloned folder with `pip install -e .`; the engine finds `stories/`, `rules/` and `sims/` relative
to the repo, so a plain `pip install clipsmith` into site-packages is not supported.

Optional: rigged people (MakeHuman/MPFB + Mixamo animations) and imported models. See
[docs/assets.md](docs/assets.md).

### Make a video with an AI agent

Open the folder in your agent and ask, for example:

> Make a 40 second 3D short in English about why a pressure cooker whistles. Show me the script first.

The agent reads `AGENTS.md` (pipeline, rules, commands) and `docs/blender-gotchas.md` (traps we already hit),
writes the script, waits for your approval, then makes the voice, the Blender scene, the stills, the render and the
final mp4, reviewing frames along the way.

### Try the example first

A small finished example (rubber ball vs clay ball, ~18 s, no voice needed) shows the whole pipeline. The steps
are in the header of `sims/explain/ep01_bounce.py`; it renders in about 25 minutes on a GTX 1650.

### Or drive it yourself

```
clipsmith new demo --title "Demo"                 # new series (--lang hi for Hindi)
# write stories/demo/scripts/part01.txt  (format: AGENTS.md section 4)
clipsmith import demo 1
clipsmith voice tts demo 1
clipsmith scaffold demo 1                         # sims/explain/ep01_demo.py skeleton
clipsmith sim demo 1 --stills                     # reports/stills_p01.png
python -m studio.render_chunks demo 1 --chunk 20 "--extra=--samples 32"
clipsmith review demo 1
clipsmith build demo 1                            # 08-exports/*.mp4 + hook check + policy
clipsmith web                                     # the same pipeline in a browser, http://localhost:8008
```

## Repository layout

```
AGENTS.md / CLAUDE.md     manual for AI agents
docs/                     blender-gotchas.md (symptom -> cause -> fix), assets.md (downloads and licenses)
examples/bounce/           a complete small example: script (part01.txt) + its Blender episode (sims/explain/ep01_bounce.py)
studio/                   the engine: CLI, web UI, voice, timing, Blender runner, render/mix, checks, policy
sims/explain/             Blender-side helpers (run inside Blender):
    lib.py                  scene, camera, materials, lighting, cuts, labels, sound events, lint, render
    assets.py               reusable parts: rigged humans, vehicles, buildings, roads, props, in-scene brand name
    humans.py, faces.py     MakeHuman/MPFB characters, Mixamo retarget, facial expressions
    physics.py              shatter, slow motion, cloth, small fluids
    models.py               imported glTF models (scale, axis, wheels, credits)
    highway.py, rail.py, crane.py, moon.py, chenab.py, vb.py
                            ready-made sets: expressway, railway, tower cranes, lunar terrain, mountain gorge, a train
    taj_probe.py, taj_detail.py
                            measure an untextured imported building and add procedural surface detail
    demo_*.py               small working examples
rules/                    policy weights, sound library catalog, asset catalog
tests/                    pytest suite
stories/                  your series (created on first use, not in git)
.cache/                   downloaded assets, scene caches, renders (not in git)
```

## Honest limits

- The look is "clean stylised realism" (Eevee + procedural), not photoreal.
- People are MakeHuman level: fine at a distance or from behind, plastic in face close-ups.
- Fire, smoke, water and cloth are approximations (volumes, particles, shaders), not full simulations.
- A good 45 s short still takes many agent hours (script, scene code, several review rounds) plus 1-6 render hours.
- Developed and tested on Windows only. Code comments, CLI messages and the web UI are partly in Hinglish.
- The policy card flags known risk signals; it does not guarantee monetization.

## License

MIT for the code (see [LICENSE](LICENSE)). Downloaded and user-supplied assets keep their own licenses: see
[THIRD_PARTY.md](THIRD_PARTY.md). Never commit `.cache/`, `stories/`, `.env` or downloaded files.
