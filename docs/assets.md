# Assets: what to download and how

Nothing in this section is in git. Everything lives in `.cache/` on your machine. Run `python -m studio doctor`
any time to see what is installed and what is missing.

| What | Needed for | How |
|---|---|---|
| PBR textures, HDRIs, NASA Earth maps, sound library | most scenes, all videos | automatic (step 1) |
| Highway sign textures | `highway.py` set | automatic (step 2) |
| MPFB (MakeHuman) + asset packs | rigged people | manual (step 3) |
| Mixamo animations | people that move | manual, your own account (step 4) |
| Imported 3D models | vehicles, props you don't want to model | manual, optional (step 5) |

Scenes built only from procedural geometry need nothing beyond step 1.

---

## 1. Free assets (automatic)

```
python -m studio.assets_fetch            # ~1 GB: textures, HDRIs, NASA Earth maps, CC0 sound library
python -m studio.assets_fetch --list     # what is installed
python -m studio.assets_fetch --only pbr,hdri
```

- Textures and HDRIs: [Poly Haven](https://polyhaven.com) and [ambientCG](https://ambientcg.com), CC0. The list of
  local names is `rules/assets_catalog.json`. Use them in scenes as `L.pbr("concrete_floor_worn", scale=2.0)`
  and `L.set_hdri("studio_small_09")`.
- Earth maps: NASA Blue Marble and Black Marble, public domain (credit "NASA Earth Observatory" in the
  description). The NASA cloud map is no longer on a public URL; `moon.earth()` falls back to procedural clouds.
- Sounds: freesound.org, only CC0 recordings, pinned by id in `rules/sfx_map.json`. Add more with
  `python -m studio sfx find "door slam"` and `python -m studio sfx add door_slam <id>`.
  The fetcher reads freesound's public pages; freesound sometimes answers automated requests with
  `403 Forbidden` (rate limit or network block). Then wait and run `python -m studio.assets_fetch --only sfx`
  again later. Until a sound exists the build still works, that sound is simply silent and `clipsmith check`
  reports it as missing. You can always drop your own CC0/licensed file at
  `stories/<slug>/06-sfx-music/real/<name>.wav`: it takes priority over the library.

Each folder gets a `licenses.json` with the source of every file.

## 2. Highway sign textures (automatic)

```
python sims/explain/data/make_highway_tex.py
```

Draws the gantry boards, speed limit, SOS box, hoarding, number plate and dials with headless Chrome into
`.cache/blender/tex/highway/`. The hoarding and number plate show `CLIPSMITH_BRAND` from `.env`.

## 3. Rigged people: MPFB (MakeHuman for Blender)

1. In Blender: **Edit > Preferences > Get Extensions**, search **MPFB**, install it.
2. Install the MakeHuman **system assets** and the **CC0 community asset packs** (skins, hair, eyebrows,
   eyelashes, clothes) through MPFB's asset-pack installer ("load pack from zip"). Packs are on
   [static.makehumancommunity.org](http://static.makehumancommunity.org/assets/assetpacks.html). For facial
   expressions (`faces.py`) also install the **faceunits** pack. Check each pack's license: most are CC0, a
   few are CC-BY (credit them).
3. Do step 4 (Mixamo) before building presets: the rig is calibrated against a Mixamo clip.

## 4. Animations: Mixamo (your own Adobe account)

Mixamo animations are free to use in videos, but the files **may not be redistributed**, so every user downloads
their own.

1. Sign in at [mixamo.com](https://www.mixamo.com), pick any character, search an animation.
2. Download with: **Format FBX Binary, Skin: Without Skin, 30 fps**, keyframe reduction none. Leave
   **In Place unticked** for walks/runs (the root motion is used to avoid foot sliding).
3. Save as `.cache/blender/mixamo/<clip_name>.fbx`. The file name is the clip name you use in code:
   `A.anim(H, "walking", f0, f1)`.
4. Build the action library (retargets every FBX onto the MPFB rig):

   ```
   blender -b --python sims/explain/humans.py -- --build
   ```

A useful starter set (names as used by the helpers; `LOOPS` in `humans.py` lists which clips loop):
`idle, breathing_idle, standing_idle, walking, running, talking, thinking, looking_around, pointing,
waving, picking_up, typing, texting_while_standing, sitting_idle, happy_idle, surprised, scared, clapping`.
Add others as a scene needs them, then run `--build` again.

5. Now build the character presets (one `.blend` per character in `.cache/blender/humans/`):

   ```
   blender -b --python sims/explain/humans.py -- --presets                 # all presets
   blender -b --python sims/explain/humans.py -- --presets male_worker,female_casual
   blender -b --python sims/explain/humans.py -- --test male_worker        # test still: LOOK at it
   ```

   The presets (body shape, skin, hair, clothes) are defined in `PRESETS` in `sims/explain/humans.py`. If an
   asset named there is not installed, MPFB **silently leaves it out** (no hair, no shirt). Always open the
   `--test` still; if something is missing, install that pack or change the preset to an asset you have.

Use in a scene: `H = A.human("worker", "male_worker", loc=(0, 0, 0))`, then `A.anim(H, "walking", 1, 120)`.

## 5. Imported 3D models (optional)

1. Download glTF/GLB from Sketchfab (or similar) **only if the license is CC0 or CC-BY**. Avoid NC
   (non-commercial), ND, "Standard"/paid licenses, models with real brand names/logos, game rips, and
   photogrammetry scans you would need to clean.
2. Extract into `.cache/blender/models/<name>/` and keep the author's `license.txt` there.
3. Add an entry to `CFG` in `sims/explain/models.py` (real length in metres, which axis is the front, regex
   for wheels and for badges to hide). Load with `MD.load(name)`.
4. Put `MD.credits()` output in the video description (CC-BY requires it).

Check `docs/blender-gotchas.md` section 13 before using an imported model (scale, materials, glass, logos).

---

## Licenses in short

| Source | License | In the description |
|---|---|---|
| Poly Haven, ambientCG, freesound (CC0 only) | CC0 | nothing required |
| NASA imagery | public domain | "NASA Earth Observatory" (courtesy) |
| MakeHuman assets | CC0 (some packs CC-BY) | credit CC-BY packs |
| Mixamo | Adobe terms: free in videos, no file redistribution | nothing required |
| Imported models | CC-BY / CC0 | CC-BY: author + model + license |

The code in this repo is MIT. The assets above keep their own licenses; never commit them.
