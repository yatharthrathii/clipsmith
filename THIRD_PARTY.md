# Third-party software and assets

ClipSmith's own code is MIT (see `LICENSE`). It does not bundle any third-party code, models, textures, sounds or
fonts. Everything below is installed or downloaded separately and keeps its own license.

## Python packages (installed by pip)

| Package | License |
|---|---|
| Pillow | MIT-CMU (HPND) |
| numpy | BSD-3-Clause |
| imageio-ffmpeg (ships an ffmpeg binary) | BSD-2-Clause; the bundled ffmpeg binary is GPL/LGPL |
| pydantic | MIT |
| FastAPI | MIT |
| uvicorn | BSD-3-Clause |
| Jinja2 | BSD-3-Clause |
| python-multipart | Apache-2.0 |
| requests | Apache-2.0 |
| python-dotenv | BSD-3-Clause |
| psutil | BSD-3-Clause |
| pytest (dev) | MIT |

## Programs used at runtime (installed by the user)

| Program | License | How it is used |
|---|---|---|
| Blender | GPL-2.0-or-later | run as a separate process (`blender -b --python ...`); scripts in `sims/explain/` run inside it |
| MPFB / MakeHuman for Blender (optional) | GPL-3.0 (code), assets mostly CC0 | Blender extension for rigged people |
| Google Chrome / Microsoft Edge | proprietary | headless, renders captions and labels to PNG |

Output you render with Blender is yours; Blender's GPL does not apply to it.

## Assets downloaded by `python -m studio.assets_fetch`

| Source | License | Notes |
|---|---|---|
| [Poly Haven](https://polyhaven.com) textures and HDRIs | CC0 1.0 | list in `rules/assets_catalog.json` |
| [ambientCG](https://ambientcg.com) textures | CC0 1.0 | list in `rules/assets_catalog.json` |
| NASA Earth Observatory (Blue Marble, Black Marble) | public domain | credit "NASA Earth Observatory" as a courtesy |
| [freesound.org](https://freesound.org) recordings | CC0 1.0 only | ids pinned in `rules/sfx_map.json` |

A `licenses.json` next to each downloaded folder records the exact source of every file.

## Assets the user supplies

| Source | License | Notes |
|---|---|---|
| [Mixamo](https://www.mixamo.com) animations | Adobe terms: free for use in videos, no attribution; raw files may not be redistributed | each user downloads with their own account |
| MakeHuman community asset packs | mostly CC0, some CC-BY | credit CC-BY packs |
| Imported 3D models (Sketchfab etc.) | use only CC0 or CC-BY | CC-BY requires a credit line in the video description (`models.credits()`) |

## Voice services (optional, the user's own API keys)

Sarvam AI and ElevenLabs text-to-speech are called over their APIs with keys from `.env`. Their terms of service
apply to the generated audio.
