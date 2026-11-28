# Blender gotchas for scene scripts (Blender 5.x, Eevee, headless)

This file collects the traps we hit while writing a few dozen headless Blender scene scripts with the helpers in
`sims/explain/` (`lib.py` = `L`, `assets.py` = `A`, `humans.py`, `faces.py` = `FC`, `physics.py` = `PH`, `models.py` = `MD`, plus
the set modules `highway.py`, `rail.py`, `crane.py`, `moon.py`, `chenab.py`, `vb.py`, `astro.py`, `taj_probe.py`, `taj_detail.py`).
The output was 9:16 explainer shorts, 1080x1920 @ 30 fps, rendered with Eevee on a laptop (8 GB RAM, 4 GB GPU).

It is written for coding agents. Each lesson is **symptom -> cause -> fix**. Numbers marked *(worked for us)* are measured
values from real renders. They are starting points, not laws: scene scale, HDRI and view transform (AgX) all shift them.

Most of these bugs were invisible in small contact-sheet tiles and only showed up in full-size final frames. Read section 1 first.

## Contents

1. [Review discipline](#1-review-discipline)
2. [Scene build and performance](#2-scene-build-and-performance)
3. [RAM on an 8 GB machine](#3-ram-on-an-8-gb-machine)
4. [Scene cache (`L.scene_cache`)](#4-scene-cache-lscene_cache)
5. [Materials and textures](#5-materials-and-textures)
6. [Lighting and exposure](#6-lighting-and-exposure)
7. [Camera, 9:16 framing, DOF, motion blur](#7-camera-916-framing-dof-motion-blur)
8. [Keyframes, visibility and cut traps](#8-keyframes-visibility-and-cut-traps)
9. [Volumes: fire, smoke, dust, haze, steam](#9-volumes-fire-smoke-dust-haze-steam)
10. [Particles](#10-particles)
11. [Text, labels and 3D tags](#11-text-labels-and-3d-tags)
12. [Rigged humans (MPFB + Mixamo)](#12-rigged-humans-mpfb--mixamo)
13. [Imported glTF / Sketchfab models](#13-imported-gltf--sketchfab-models)
14. [Booleans, cutaways, lathes](#14-booleans-cutaways-lathes)
15. [Physics and simulated motion](#15-physics-and-simulated-motion)
16. [Big sets: terrain, cities, sky, Earth, water](#16-big-sets-terrain-cities-sky-earth-water)
17. [Render pipeline (chunks, GPU, watchdog, meta)](#17-render-pipeline-chunks-gpu-watchdog-meta)
18. [Windows host quirks](#18-windows-host-quirks)

---

## 1. Review discipline

- **"No errors" is not "looks good".** Lint clean, hook check 100, policy green and "0 odd frames" all passed on videos that still had
  weak frames (bare untextured surfaces, mannequin-like people, a blown panel). Before calling a render final, open full-size frames of
  every shot and ask "would I call this frame weak?". If yes, refine and re-render. Only hard engine/hardware limits go in a "known limits" list.
- **Contact-sheet tiles hide bugs.** At ~270 px a tag looks clipped when it is not, leaves collapsed onto a trunk look like a green blob,
  a 1-frame camera pass through a pole is skipped. Always crop full frames (`ffmpeg -ss t -frames:v 1`) for the doubtful ones.
- **Test stills miss things the final render has.** Stills are 50% res, few samples, no motion blur, only 3 pick frames (1, n/2, n-2).
  Problems that only appeared in final renders: motion-blur smears, particle streak bugs, shadow artefacts that change per frame,
  DOF of a later segment bleeding into the whole shot, composition of moving people.
- **Review checklist that caught real bugs:**
  - 8-frame sheet per clip (`python -m studio review <slug> <part>` does this plus an odd/dark/blown scan).
  - Per-frame mean-luma scan of the frames folder: flag a frame that differs from the median of its neighbours by > ~8 (or is 35+
    darker than both neighbours). Catches 1-2 frame dark flashes (camera passing through a pole, clip-range precision, euler wrap).
  - **Cut pairs:** tile frames c-2 and c-1 for every hard cut. Smear / ghost / missing-object frames right before a cut never show in an
    8-frame sheet.
  - **Last and second-last frame of every clip.** Pops on the final frames (a trail touching a light, an arc flicker turning off) hide there.
  - After the first build, make a 2 fps sheet **with captions and 2D labels burned in**: caption-over-subject and label-over-moving-object
    collisions only show there. `python -m studio sheet <slug> <part> --phone` shows true phone size.
  - Close-up debug render of every prop cluster (shelf contents, a counter, inside a cabinet) at final quality, not just shot tiles.
  - A frame that a flicker scan flags may be an intentional flicker. Open it before "fixing" it.
- **Look at people, not only objects.** A person standing still for 4 s, a face close-up, or arms forced into a pose read as a mannequin.
  Give every person an action (holding, touching, thinking) and prefer back / 3-4 views (see section 12).
- **When an effect is the point of the shot (fire, explosion, steam), render its test still first** and ask "does this read as fire
  without a label?". Round glowing balls and single-colour orange blobs fail.

## 2. Scene build and performance

- **`bpy.ops` per object is O(N^2).** 5,500 objects took 30-50 min to build because every helper did select_all + transform_apply. The
  `lib` primitives (`L.box/cylinder/cone/sphere/torus/plane/unit_cyl/join/text3d`, `L.light_obj`) use bmesh / data API: 2,000 objects
  240 s -> 1 s. Never call `bpy.ops` in a loop.
- **bmesh ops are O(N^2) too at scale.** Each `bmesh.ops` call touches the whole mesh's flags; 45k boxes via `A.multi_box` did not finish
  in 10 min. For thousands of boxes/rods/blobs build vertex/loop/poly arrays with numpy and `foreach_set`: `crane.fast_boxes`,
  `crane.fast_blobs`, `highway.np_mesh/boxes/beams/blobs`, `moon.np_mesh/grid_mesh`. A 45k-box city built in ~10 s.
- **Object count budget.** 20k objects = 66 min stills and a crash. Merge repeated thin things into one mesh (`rail.multi_cyl` for
  wires/braces, `A.multi_box` per material, `L.join` for frames), make crowds from one joined proto + linked copies (`A.inst`,
  `rail.fig_mesh/crowd_inst`). ~3,000 objects was comfortable. Lint ray-casts every Part, so mark heavy non-resting things `kind="prop"`.
- **New meshes are smooth by default (Blender 4.1+).** Boxes look like pillows; a shader splitting walls/roofs on Normal.z paints roof
  colour up the wall as a round arch. Fix: `me.shade_flat()` / `use_smooth=False`, and use "True Normal" in shaders.
- **`L.join` keeps the first object's origin, transform and modifiers.**
  - A bevel modifier on the first part spreads to every joined part. Apply modifiers first.
  - Setting `joined.location = target` afterwards moves the first part's origin to the target, so the rest sinks or floats (pots half
    inside a shelf for two renders). Bake: `o.data.transform(Matrix.Translation(o.location)); o.location = (0,0,0)` before placing.
  - Scale stays the base object's scale: a linked copy's scale = base scale x factor.
- **Call `bpy.context.view_layer.update()` before `L.join` and before reading `matrix_world` of objects you just moved/rotated.**
  Without it new objects report identity `matrix_world` and everything collapses onto the first part's origin (tree leaves stacked at
  the trunk base for four renders; arrows standing upright; parent inverse computed wrong).
- **`L.unit_cyl` mesh is centred, not bottom-anchored, in practice.** It is created and `set_origin` is called before the matrix updates,
  so the mesh spans z -0.5..0.5 and `L.seg_set(o, p0, p1)` centres the cylinder on p0. Beams between two points stopped halfway / a
  cable V became a straight line. Either place it at the midpoint, or measure the mesh's z-min and offset. Check with a top view.
- **Curves -> mesh.** A curve tube cannot take a boolean modifier (`modifiers.new` returns None) and cannot be `L.join`ed: convert with
  `A.to_mesh`, then remove doubles (caps leave duplicate verts).
- **Lathe silhouettes look faceted** because the profile has too few points (segments are fine). Resample the profile with Catmull-Rom
  ~4x. Long faces in a lathe show a shading seam along their length when you cut holes in them: subdivide along the length (~24 segs).
- **`hash(str)` differs per process.** A per-object offset `hash(k) % 23` changed in every render chunk. Use a stable hash (`sum(map(ord, k))`).
- Proto objects kept for instancing: mark `o["_hidden"] = True` and park them far away (z -400). `A.inst` copies custom props, so delete
  `_hidden` on each instance or the copies stay hidden forever.

## 3. RAM on an 8 GB machine

- **One shot per Blender process, one process at a time.** Stills and renders both. The laptop hard-hung (not crashed) when Blender's
  working set exceeded physical RAM. Do not build a scene while another render runs (that killed a render).
- **Watchdog** (`studio/blender.py`): kills Blender (RC 137) when its working set > `CLIPSMITH_MEM_LIMIT_MB` (default up to 3600) or system
  available < `CLIPSMITH_MEM_MIN_FREE_MB` (default 300). Judge by working set, not commit/private: at render start commit shows 3.6 GB while
  WS is 1.6 GB (that false kill happened). Lowering min-free to 150 / 90 / 60 / 20 MB was needed on busy days; retries usually pass.
- **Measure, do not guess, where memory goes:** sample available/WS every second to CSV; dump images by MB, verts by name prefix, material
  counts; hide things by regex and A/B. The real culprits we found:
  - MPFB presets ship Subsurf render level 1 on every part: 19k -> 76k verts per person. `A.human(subdiv=0)` (default) removes it;
    teeth/tongue are dropped unless `teeth=True`.
  - 4K textures: `image.scale()` only lives in memory, the cache reload brings 4K back. `A.shrink_images(max_px, images)` writes small
    PNGs to `.cache/blender/tex_small/<px>/`. **MPFB textures are packed**, so scaling must also re-pack.
  - Several people with the same preset duplicated materials (349 -> 122 after sharing).
  - **A random material per object is a RAM bomb:** random leaf tint per blob = 536 shaders, 1.3 -> 2.9 GB, killed. Quantise variation to
    3-4 palette materials, or vary with `object.color` + Object Info in one material.
  - Each 2K PBR set ~65 MB. With 20+ PBR materials, `A.shrink_images(1024 or 640, pbr_images)` at build.
  - Every `A.building` has its own 2 materials: ~47 buildings were fine, 88 killed at 2.6 GB.
- *(worked for us)* 26 rigged people + a station peaked at 2.3-2.5 GB WS after the fixes above (was 4+ GB and hung). A 6000-object outdoor set
  peaked ~2.0 GB at test res.
- Close browsers, chat apps (webview processes ~1 GB) and Docker/WSL before long renders. Check `psutil.virtual_memory().available` first;
  under ~2.3 GB, run the light shots first.
- `--lowmem` (lib) = shadow pool 256, volumetric tile 16, fewer samples/rays: quality drops. It also caused "Shadow buffer full" warnings.
  Note `python -m studio.render_chunks` defaults `--extra` to `--lowmem`; pass `--extra="--samples 32"` (or similar) for full quality.
- Stopping a chunked render: kill the Python runner too, not only Blender, or it retries and eats RAM.

## 4. Scene cache (`L.scene_cache`)

`S = L.scene_cache(build, "key")` saves the built scene to `.cache/blender/scenes/<key>.blend` and reloads it next run.

- **What the hash covers:** the episode script text *before the first `\ndef shot_`*, plus `lib.py` and `assets.py`. Not `highway.py`,
  `crane.py`, `rail.py`, `chenab.py`, etc. When you change those, bump a `CACHE_V` constant in the build part of the script.
  `--rebuild` forces, `--nocache` bypasses.
- **Installed assets are part of the hash too** (PBR folders, HDRI files, models, human presets, `tex/`): a scene
  first built before `python -m studio.assets_fetch` (fallback flat materials) rebuilds automatically once the assets exist.
  - A shot-only helper placed above the first `def shot_` triggers rebuilds on every edit. Put an empty `def shot_marker_(): pass`
    above shot helpers so editing them does not rebuild.
  - Values read from `L.arg()` inside `build()` do not change the hash: the old scene is reused silently. Change defaults in code.
- **Module-level Python references die on load** (load = open_mainfile): `scene`, materials held in globals, image refs. Re-take
  `scene = L.scene` after the cache call and rebind materials **by name** (`bpy.data.materials.get(name)`), including lists of materials
  (lists are not rebound for you). Using a stale ref gives `ReferenceError` / "StructRNA of type Material has been removed".
- **Materials with 0 users are not saved.** Materials only used inside shot functions (arrows, rulers, pulses) vanish from the cache
  .blend, so chunk renders fail while stills (which rebuilt) worked. Set `use_fake_user = True` on every module-level material and make
  the rebind loop raise if one is missing.
- **`matrix_parent_inverse` is not reliable across save/load.** A chain of parented segments jumped 350 m after reload. Parent with identity
  inverse and a relative local location: `b.parent = a; b.matrix_parent_inverse = Identity; b.location = pivot_b - pivot_a`. To reparent while
  keeping the world transform: `mw = o.matrix_world.copy(); o.parent = P; o.matrix_parent_inverse = Identity(); o.matrix_world = mw`
  (`= P.matrix_world.inverted()` was wrong; it moved an object onto a platform).
- **Serialisable data only in the build() return dict.** numpy floats became strings (`Vector('...')` TypeError on load): cast with
  `float()`. Floats/lists inside Parts are fine; avoid loose dicts of Vectors/None.
- **Images loaded by `L.pbr` at module level go stale after load.** Calling `L.pbr(...)` again inside a shot for the same texture gives
  "Image has been removed". Copy an existing material (`m.copy()`) and change its nodes instead.
- **Do not trust the render of the run that rebuilt.** On a fresh-build run a head accessory appeared at the wrong person and poses/parents
  were off; the cache-loaded run was correct. After a rebuild, do one throwaway run, then stills.
- While a chunked render runs, each chunk re-reads the script: edit only *other* shots' code; never `lib.py`/`assets.py` (hash changes,
  remaining chunks rebuild a different scene).

## 5. Materials and textures

- **`L.detail(m)` rewires Base Color (and roughness) through a Mix node.**
  - Keyframing `bsdf.inputs["Base Color"]` then does nothing: key `L.base_socket(m)` (that is what `L.color_key` uses).
  - **Never `L.detail` a `L.pbr` material:** it replaces the image link with its own Mix = whole terrain / grass turned white.
    For variation on PBR use `L.wear(dust=...)` or a tint. Also do not `L.wear()` a material that already has `detail()`.
  - Noise is in Object coords: on unit-sphere objects scaled up, use scale ~7 (1 cm cells); on real-size objects 0.01-0.3.
- **PBR via `L.pbr(name, scale=m_per_tile, tint=...)`** (box projection, no UVs needed; library in `.cache/blender/pbr/`, CC0 sets with
  `manifest.json`). Texture colour leaks: a linen PBR came out blue-grey on cloth, a red sandstone went chocolate in shade
  (*worked for us:* tint (1.3, 0.98, 0.88) + a fill light). Bump 0.03-0.06 on small objects; 0.25 looks like crumpled foil.
- **Photo textures tile visibly at distance.** Fade photo + fine bump with Camera Data "View Distance" and mix in an averaged colour; use
  two scales of the same texture mixed with noise (anti-tiling).
- **Metals in dark rooms read black/brown.** Full metallic reflects a dim environment. Cast aluminium: metal 0.55 + tint 1.4 + rough 0.95.
  Steel: metal ~0.55 + neutral tint 0.5 (metal 1.0 = black, cream tint = wood). Chrome tags/rings become black mirrors: satin
  (rough 0.4, metal 0.55). Shiny glass (rough 0.15, metal 0.4) reflects sky to white: rough 0.3, metal 0.25.
- **glTF quirks:** no metallicRoughness texture = Metallic 1.0 default (roofs turned chrome; set ~0.12 / rough 0.62). Spec-gloss
  models import as flat brown: rebuild in Principled (diffuse black + coloured specular = metal parts). **Occlusion PNGs are often R-channel
  only (G/B 255)**: multiplying the RGB tints shadows green-blue. glTF "glass" is often opaque grey -> blown white windows at night
  (`MD.load` now sets alpha 0.12 when Alpha is unlinked).
- **Per-instance variation without new materials:** `object.color` read through Object Info (walls of 100+ houses from one material), object
  custom props read via an Attribute node of type OBJECT (works in Eevee Next), or a second UV layer carrying per-face random values
  (window colour, lit/unlit, curtain) shaded with a CONSTANT ColorRamp.
- **White Noise fed by UV/coords flickers per pixel** when the input float jitters: FLOOR the input first.
- **Clothing/kit patterns** that must stay on the body while bending: use Generated coords (rest pose), not Object coords
  (a waist mask on Object coords slid on a seated person).
- **Alpha modes:** DITHERED alpha at very low values (0.06) looks like sand grain in test and final. For an x-ray cover use a twin copy
  (`o.copy()`, material slot linked to OBJECT, a ghost material showing edges) and swap visibility. For splats/decals DITHERED avoids
  sorting issues. BLENDED surfaces get no reflection (liquid looked flat): use an opaque glossy surface with a ripple bump for liquids.
  Back-face text through an x-ray shell: `use_backface_culling`.
- **Lattice/screen patterns:** alpha lattice on Object coords `fract(x/p), fract(z/p)` with a dark plane behind (or the wall shows through white).
- **Eevee does evaluate the AO node.** Multiplying base colour by AO (joints to ~0.62) adds depth to untextured marble/plaster; AO
  (distance 1.4 cm) on gloves separates fingers.
- **Flat, untextured surfaces are the giveaway.** Free building models are often geometry only. `taj_probe.py` raycasts depth/height maps of
  an untextured building (BVH is object-local: transform ray origin/end by `matrix_world.inverted()`, hits back to world);
  `taj_detail.py` places measured procedural detail (arch outline strips, bands, screens, dado, finials) per facade frame.
- **Procedural decals:** `L.decal(...)` (scratches/dirt/rust/label/warning). For stain planes multiply noise-threshold alpha by a spherical
  Generated-coords mask or the plane edges show. Put decal + text children in the Part's list or a group hide leaves them visible.
- **Hot metal:** emission alone makes a white block. Key base colour white -> orange -> red (`L.color_key`), dim the key lights 0.3x during
  it, and deform the surface: reads as "melting". Peak emission strength: keep a ramp end in yellow and strength ~3.5-8; above that AgX
  flattens to white.
- Colours: real copper (0.95, 0.64, 0.54) under cool light looks like pink skin; a bullet read right at (0.95, 0.50, 0.17) + warm key.
- `lib.sphere` (bmesh) has no UV map: image textures come out black/garbage. Build equirect coords in the shader (`moon.sph_uv`).
- Compositor glare default is a 4-point star on car paint: in Blender 5.2 set `node.inputs["Type"].default_value = "Bloom"`
  (no `glare_type` attr), threshold ~2.2, strength ~0.12. Small bright sparks get '+' stars: keep their emission under ~1.25-1.4.
- `L.lens_fx(vignette=...)` draws a visible ellipse in 5.x; do not use vignette there (dispersion is fine).
- `L.windows(..., lit=)` is inverted: `A.building` passes `1 - lit`, so `L.windows(lit=0.9)` lights ~10%.

## 6. Lighting and exposure

All under AgX. Area/point light watts scale with distance and scene scale; these are *(worked for us)* values.

| Situation | Values |
|---|---|
| Outdoor sunny, pale roofs | albedo 0.45-0.5 (0.7 clipped 40%), sun 2.4-2.8, HDRI 0.9, exposure -0.35..-0.45 |
| Outdoor, sun behind-left of camera | HDRI 0.5, sun 5.0 (sun in front of camera = white sky) |
| Dawn/sunset puresky | HDRI 0.4-0.42 + warm tint, sun 2.0 at el ~9 deg, exposure -0.3 |
| White marble/plaster close set | sun 1.3, exposure -1.0 |
| Small tiled room (1.6 x 2.2 m) | window area 16 W + bulb 7 W + HDRI 0.04, exposure -0.35 (55 W + exp +0.35 = all white) |
| Bedroom by day | window area 150 W, fill 42 W, sun 2.6, exposure -0.2 (first guess was 4x too bright) |
| Room with phone/hand POV | area 95 W, lamp 55 W, window 40 W (420 W = 70% blown) |
| Studio, 10 cm object | key ~26 W @ 1.5 m, fill 16, rim 30, macro 0.3-0.7 W, exposure -0.5, HDRI 0.25 |
| Studio, bigger props | `L.studio_lights(centre, dist=3.2, key=30, fill=16, rim=40)` + 140-260 W areas, exposure -0.6 (key 1600 = white) |
| Brass/steel macro | exposure -0.85..-1.0, areas 55/18/40 W (200/60/120 blew it) |
| Macro area light 0.16 m from subject | 1.2 W (22 W blown); fingertip at 10 cm: 0.03-0.1 W |
| Fill in front of a room | 20 W (160 W = white frame) |

- **Double shadows.** Eevee Next extracts the HDRI sun and casts its shadow too (`world.use_sun_shadow` defaults True): every object gets two
  shadows in different directions, most obvious top-down. Set `scene.world.use_sun_shadow = False`, or align the HDRI sun with your sun lamp.
  `L.set_hdri(name, strength, rot_z=deg)`: rot_z is in degrees. To align, measure the HDRI's sun azimuth once (brightest pixel) and set
  `rot_z = theta_hdri - az + 90`.
- **Far shadows.** A sun shadow fell from a spacecraft onto an Earth sphere 100 m away (black disc), and a black space background sphere
  shadowed Earth. `shadow_cascade_max_distance` does nothing in Eevee Next: set `visible_shadow = False` on those objects.
- **"Shadow buffer full" = slow.** 12+ shadow-casting area lights in a closed room: 20 s/frame. Shadows on 4-5 lights only, `use_shadow=False`
  on fills, `light.shadow_maximum_resolution = 0.004` -> 4-7 s/frame, no visible difference. Time one final frame before a long render.
- **Shadow artefacts far from origin.** A macro set placed ~5 km from origin got comb/triangle marks and grey blotches on skin that changed per
  frame (fine in some frames). Motion blur/raytracing/shadow res did not help; `use_shadow=False` on that set's lights did. Keep sets within
  ~300-1500 units of origin, especially close-up sets. Check 5+ frames for frame-varying artefacts.
- **Point light specular = flat white disc** in glass/paint. Set `light.data.specular_factor = 0` on flashes and on lights near glossy
  surfaces (street lamps ~0.35), small radius.
- **Interiors in Eevee get unblocked sky ambient** (cabins looked blue and washed): lower that set's HDRI (~0.45x), add own fill + a soft low bounce
  light. A few-watt point light is negligible next to sun 3.2: raise exposure and lower HDRI for interior shots.
- **Big far area lights blow white surfaces** (26 kW from 100 m; `spread` did not help because subject and blown surface are in the same cone).
  For cutaways underground use SPOT lights from below, cone 50-60 deg, aimed at the subject.
- **Ceiling-mounted emergency point light lights the ceiling only:** use a downward SPOT (~150 deg).
- **"Off" light still glows grey.** Leftover emission 0.04 under exposure +0.9 reads as a lit panel in AgX. Off = emission ~0.003, dark base
  colour, rough 1 / specular 0. Print the evaluated emission before blaming base colour.
- **Light between camera and a camera-child tag** washes the tag plate (looks like DOF blur). Keep lights in front of the tag plane, toward the subject.
- **Lights placed under a shelf/panel edge** fall into its shadow; nudge inward and `L.look_at`. Seated people block light in macro: a
  shadowless fill boosted 3-4x for that segment.
- **Exposure flash:** `scene.view_settings.exposure = v; scene.keyframe_insert("view_settings.exposure", frame=f)` (ViewSettings has no
  keyframe_insert). Clear with `scene.animation_data_clear()` in reset.
- **Light keys:** `A.light_key(lt, energy, frame)`, energy before frame; swapping them left a work light stuck at 131-144 W and a flash that
  never fired. On a blown frame print the light keys first, touch exposure last. A light's first key holds backward: key 0 at frame 1 if it
  must start off. Light `data` keys persist across shots in one process: clear in reset.
- **Mid-shot set switch:** key sun, world HDRI strength/rotation/tint and exposure at the cut *and one frame before it*, all CONSTANT. A static
  `L.set_hdri()` applies to the whole shot (a dawn sun-disc reflection blew a plinth for 5 rounds). HDRI image itself cannot be keyed: one
  image per shot, vary strength.
- Arc/electric flashes: point 9-12 kW + emission 40-60 = whole frame pink-white; 2-2.6 kW + emission 22-32 enough. A flicker
  `base +- amp` with amp == base hits 0 = black frame where the flash is the only light; use 0.6/0.4.
- Emissive solid sphere "flash" = sun-like blob. Blended alpha fireball (scale 0.3 -> 2.2, alpha 0.55 -> 0) + big point light + exposure +0.15.
- Cheap studio grey backdrop = mock-up look; a deep blue-slate backdrop + rim light reads like a macro photo.

## 7. Camera, 9:16 framing, DOF, motion blur

**Framing in 9:16**

- Horizontal coverage is tiny (HFOV ~23 deg at lens 50). *(worked for us)* lens 35 at 3.6 m covers about +-1 m; lens 48 at 0.3 m covers +-6 cm.
  Put side-by-side things in perspective (near one big, far one small) or stack them vertically. Two far-apart objects shrink into a band.
- Long objects (trains, planes, wings) only fill the frame when their length points at the camera (3/4 front, front-above); from the side they
  are a thin strip. Low wide things (an engine bay) cannot fill 9:16: push in from far and end on the next segment's camera (match cut).
- Keep the camera level with people (camera z ~ target z): looking up with lens 24 makes upright things lean.
- **Caption zone:** the mini caption band sits at y 0.705-0.795, x 0.06-0.74 of the frame (68-78% down, left 3/4). Keep the subject in
  y 0.15-0.68 or at x > 0.76. Bright white walls/floors behind the caption make it unreadable. Draw the band on still sheets before rendering.
  Shot opts `{"zone": "top"|"bottom"}` makes lint warn when a 3D tag enters the caption zone.
- The first frame of shot 1 must be the strongest image and already moving (hook check measures motion in the first 0.5 s). A slow push + light
  shake scored low; a 14-15 frame ease-out push-in from ~1 m back with a wider lens scored well. For a loop, hold the hook's first frame
  through the last ~30 frames (the build trims ~10 at the end).

**Camera traps**

- **Isolated dark/odd frames = camera clip range.** Near 0.03 m with far 400 km (ratio 1.3e7) gave flat grey sky and half interior lighting on
  specific frames. Keep **far/near < ~2e6** (0.10 m .. 120 km was clean). Large ground planes beyond `clip_end` cut off and show a bright HDRI
  band as a hairline horizon: size the plane vs clip_end (*worked for us:* sea plane 240 km, clip_end 130 km; ground 400 km for a camera 600 m up).
  Text 2 cm above a deck in far shots: `clip_start` 1-2 m.
- **Camera inside geometry.** Lint (`L.run`) checks pick frames; it missed a mast crossing the camera every ~81 frames. `_cam_sweep` now
  lints every frame of `--range` during render; use `--sweep` with stills; `--nosweep` disables. It skips `_nolint` objects and open surfaces:
  heightfields/decks/terrain are not caught. Clamp the camera z to `surface(x, y) + margin` yourself.
- Under a large plane the camera sees its back face as a "roof": put underground/underwater sets outside the ground plane's extent.
- Camera next to a track/road: keep clear of the mast/pole line; a fast background pole crossing the frame is parallax, not a bug.
- **Top-down cameras break camera-relative tag placement** (`A.tag_view`'s right vector is `v.cross(z)` = zero). Tilt ~20 deg.
- **`L.cam_fn` eases by default.** For a camera tracking an object whose position is a formula, pass `ease_fn=lambda u: u` or the camera drifts
  ahead/behind (a train left the frame; a POV camera exited a moving coach). Also compute positions from the same frame mapping:
  `L.cam_fn(f1 - f0 + 1, lambda u: loc_of(f0 + u*(f1 - f0)), ...)`. A wrong mapping ran the camera half a frame ahead of a 15 m/frame object.
- `L.cam_fn` writes compatible eulers (fixed: a +179 -> -181 wrap produced a full-smear motion-blur frame mid-shot).
- `L.shake()` reads the camera position at that frame: call it after the camera keys.
- Do not aim the camera at the destination of an incoming object: it exits the frame in 10 frames. Put the camera ~13 cm off the flight line,
  ease the object in (`u**2.3`), slow the last frames, target and focus follow the object.
- Falling objects onto a tray: from 40 deg side the tray is 27% of frame; from above (~63 deg) with the tray's length vertical it fills.
- Two people facing each other: camera perpendicular to their line (profile two-shot), lens ~22, target between them.
- When a heavy set and the hero do not fit, a separate 1-1.5 s segment with its own camera and a hard cut is cheaper than a compromise wide.

**DOF**

- **`L.cam_fn` does not key `use_dof`.** It sets `cam.data.dof.use_dof` statically: the last `cam_fn` in a shot decides DOF for the whole shot
  (a 0.4 m macro DOF blurred two earlier segments). If segments differ, keep DOF on for the shot and key focus/f-stop per segment
  (f/64 where you want "off"), set after the last `cam_fn`. A single key holds for the whole shot.
- Macro DOF maths: 10 cm, lens 50, f/2.8 -> < 1 mm in focus. 20 cm, lens 40, f/11 -> ~16 mm. A cold-plate macro needed f/10 at 20 cm;
  f/4-5 at 10-20 cm with lens 60-70 for general macro.
- Pull-backs with focus 5-7 m smear tags at 1.4 m on f/5: f/14.

**Motion blur**

- `L.SHUTTER` (default 0.35) is the global shutter; `lib.run` re-applies render settings after every shot fn, so setting
  `scene.render.motion_blur_shutter` directly is overwritten. Set `L.SHUTTER = v` (module level or inside the shot fn).
- Per-shot opts `{"mb": False}` for: particle-heavy shots, fast-rotating emitters, slow particles (Eevee draws L-shaped or very long streaks),
  and shots where particles vanish in the animation render. Test with `--range a,b --nomb`: streaks gone = MB bug.
- Fast spinning parts (rotors, fan blades): tight close-ups show the blade 4-5 frames only. Wider framing + a speed ramp (`L.speed_ramp`), or
  a fixed per-frame rotation step plus a blurred disc mesh instead of MB.
- Hard cuts: see section 8 (`L.hard_cut`, `L.cut_hold`).

## 8. Keyframes, visibility and cut traps

The most expensive class of bugs: silent, and often invisible in stills.

- **A single visibility key holds for the whole shot.** `L.key_hide(o, f, True)` alone = hidden from frame 1 (piers, signal cones, LEDs,
  a cut panel all "missing" across several rounds). Always key the opposite state at frame 1 first: `L.key_hide(o, 1, False)` then the change.
- **Any first key holds backward to frame 1.** A pose/aim key at frame fC also applies to 1..fC (zombie arms); a lamp emission key at f > 1
  keeps that value from the start; a pose tilt keyed mid-shot tilts the spine from frame 1 (and measurements taken earlier are now wrong).
  Key the "before" state at fC-1 (for bones, `pb.keyframe_insert` writes the NLA-evaluated pose) with CONSTANT, or key frame 1.
- **A "hide from frame f" helper that keys "visible" at frame 1 un-hides things** that were hidden at frame 1 (arrows appeared before
  their tag). To hide later, key only the hide at f2 with `L.key_hide(o, f2, True)` after an explicit frame-1 key of the intended state.
- **Static `hide_render = True` loses to an existing fcurve.** If anything keyed visibility on that object (group switches do), the fcurve wins
  at render (two people appeared in front of the camera). Always use keys once any key exists.
- **Group show/hide un-hides helpers.** `L.show_only(g)` / `Group.hide(False)` set every object visible except ones with `_hidden`.
  Mark cutters, protos, seat boxes and logo badges `o["_hidden"] = True` (`A.hidden_cutter` does). Without it: grey cutter tubes, white discs,
  a 10 m proto tree at origin, a logo badge reappearing. Tags (`_tag`), fragments and aux FX (flames, arrows, puffs) also get reset to rest
  position by naive group un-hide: skip them in any custom set-switch helper.
- **Scene "cuts" between sets + your own hide keys conflict.** A set-switch helper that shows every object of the incoming set overrides
  your per-object keys at that frame. Keep a "keep hidden" list the switch respects, call your own hide keys *after* the switch (same frame
  overwrites), and if a shot switches twice, remember each object's state per cut rather than reading frame 1.
- **`hide_viewport` makes `matrix_world` stale** (depsgraph does not evaluate it): seat boxes/emitters reported origin, a driver sat on the road.
  Invisible helpers should use `hide_render=True` + `_hidden` only. Before measuring an object in a hidden set (`sit_on`, raycasts), unhide
  viewport + `view_layer.update()`, or measure at a frame where the set is visible. `scene.ray_cast` ignores hidden-set objects, and poses of
  people in a hidden set are not evaluated (`--dump` shows stale matrices: not a bug).
- **`L.key_loc` sets location.** `loc.z + 0.28` then `loc.z + 0.05` is cumulative: a vehicle stayed 26-33 cm in the air after a blast. Store
  `p0 = loc.copy()` and key absolute values. Same class: head/spine "turn" helpers written to add to the previous key; decide absolute vs
  delta explicitly and document it (8, +16, 0, -20 vs 8, 24, 24, 6).
- **Returning an object to its start pose:** key a hold at f_end-1 before the reset key, or it slides back over 20 frames.
- **Shared actions on clones.** Copies whose object data/animation is shared with a proto (Blender 5 layered actions) all hide together when
  one is keyed. Give each copy its own animation (`animation_data_clear()` then key).
- **ParticleSettings keys leak across shots.** A slow-mo `settings.keyframe_insert("timestep")` lives on the datablock; `L.clear_anim(objs)`
  clears objects only. In reset: `settings.animation_data_clear()` and restore timestep (sparks were 36-82 frames slow in later shots).
- **Material value keys leak too.** Snapshot node input defaults of keyed materials at build and restore in reset (shared materials included).
  Key Math-node inputs, not Value-node outputs, if your restore only snapshots inputs.
- Objects created inside a shot fn persist into the next shot in the same process: in reset delete everything not in the post-load object set
  (`BASE_OBJS = set(bpy.data.objects)` after the cache call). A new object made in a shot may not render in stills until a frame set +
  `matrix_world` read after its keys.
- **Hard cuts and motion blur.** `L.hard_cut(f)` makes the camera's f-1 keys CONSTANT and sets shutter position START. If anything else jumps at
  the cut (a car relocates, a set switches), its sub-frame at f-1 shows it mid-jump: one smeared frame, a ghost car, or a missing car.
  `L.cut_hold()` (run automatically by `L.run` after each shot fn; `--nocuthold` to disable) makes every fcurve that jumps at a cut CONSTANT at
  c-1. Still review cut pairs (section 1).
- **Mid-shot set switch:** also key sun/world/exposure one frame before the cut, or the first segment fades toward the next set's values.
- Shot fns run in SHOTS dict order; the `--shots` list order does not matter.

## 9. Volumes: fire, smoke, dust, haze, steam

Eevee volumes render (Principled Volume -> Material Output Volume on a box/sphere mesh). They have hard limits:

- **A volume fully inside a closed body is invisible** (fire inside an engine bay = nothing). Put volumes and particles outside the shell.
- **Density too high makes the volume disappear.** Reliably gone at 60, sometimes at 7+. Keep density ~1-3 and get darkness from colour.
  Exceptions that worked: dust/smoke against a bright road needed 6-10 to be visible at all; a dense steam plume in a room ~40-60.
- **Too many volume objects visible in one frame drop some** (~90 puffs: exhaust + fire + dust). Show each puff only in its own segment.
  Pool helpers that set `hide_render=False` before your frame-1 key make every pooled puff visible from frame 1: keep pooled puffs hidden.
- **Do not keyframe `volumetric_end`** across a set switch: one constant per shot. *(worked for us)* 160 m near a road, 260-700 for a street,
  2600-3000 for sky/cloud sets.
- **Square froxel puffs / vertical stripes** (small smoke, or looking down through a plume): `L.VOL.update(tile="4", samples=96)` (or 128) in the
  shot. `lib.run` re-applies render settings after the shot fn, so setting `scene.eevee.volumetric_tile_size` directly is lost; that is why
  `L.VOL` exists. Clear it in reset.
- **Halftone dots on emissive volume edges** are fixed by render samples, not tile size: 32 dotted, 64 clean, similar time.
- **Emission is not multiplied by density.** Fading density at the edges still leaves a uniformly glowing sharp disc. Multiply emission by the
  same falloff (squared). Perceived glow ~ emission / density.
- **Puff recipe (smoke/dust/fire balls):** unit sphere, Object coords, density = smoothstep radial falloff (full at ~0.25R, zero at ~0.95R) x
  noise (scale relative to sphere size: 0.18 on a 9 m sphere, not 1.2), random rotation + non-uniform scale per puff. Opaque/blended spheres
  look like balloons. Key the density/emission multiplier on a Math node input.
- **Fog seen from 250 m:** a 10 m puff is thinner than one Eevee depth slice: density 0.3 nearly invisible, 3.5 right; emission 0.9 max.
- **Big uniform box = hard grey band** at its top edge. Fade density by Object-Z with a smoothstep MapRange and make the box much larger than the
  frame (*worked for us:* valley mist density 0.0004, full below -280 m, zero above -40 m).
- **Do not put a km-scale `L.atmo` haze over the whole set:** nearby dust/smoke puffs vanish and render slows. Distance haze belongs in surface
  materials: mix to emission by Camera Data View Distance with the HDRI horizon colour (`highway.haze(m, near, far)` + `highway.haze_set`).
  For km scenes measure horizon colours from the HDRI and drive a ColorRamp by azimuth; sampling the HDRI image directly put cloud streaks in the
  haze, and a generated image (`images.new` + pixels) rendered black.
- `L.atmo_key` may raise IndexError on Blender 5.x (node type lookup). Find the node by
  `bl_idname == "ShaderNodeVolumePrincipled"` and key its Density socket yourself.
- *(worked for us)* bathroom steam 0.012 (0.045 = milk); smoke/gas dens 0.3 emis 0.35; emissive cores dens/emis ~1-1.5 with radius smaller than
  camera distance (scaled-up studio sets scale the radius too: camera ended up inside); room fog under exposure -1.1: dens 5-7, emis 0.12
  (0.35 = white). Steam plume: emission 0.05 (0.10 x density 22 = white laser).
- **Fire that reads as fire** (round glowing balls and one-colour orange failed review): temperature = core falloff x noise x object alpha ->
  ColorRamp red -> orange -> yellow-white; emission = emis x temp^1.4; density carried in `object.color` so a puff cools into dark smoke.
  *(worked for us)* emis 9, dens 1.5, ~20 puffs (7 big at once, the rest staggered so the fire keeps burning), each with its own rotation and
  squash. Keep fire attached to the burning object. A blast light ~3.5 kW (60 kW = white).
- **Splash/spray:** volume balls alone = cotton wool. Use 3-4 broken cones with streaky alpha rising/falling + elongated droplets along velocity
  (particles, thousands) + a light volume mist + a foam ring.
- **Steam jet:** do not use thin "stream" lines (laser/palm-tree look); one dense plume volume + droplet particles + spreading fog.
- **Dust after an impact hides the result:** fade it to ~0.08 alpha within ~24 frames so the dent/crack is readable.
- Volumes seen from straight above can show grey squares: drop dust in that angle.
- Sun-flash shadows inside cloud volumes make straight-edged black chunks: set the sun to 0 there, `use_shadow=False` on nearby lights.

## 10. Particles

- **mass 0.001 + drag -> NaN positions** (nothing renders). mass 1.0, drag <= 0.3.
- **`lifetime` is in frames**, it does not stretch with `timestep`. For slow-mo (timestep x slow) set lifetime = life x FPS / slow.
  Slow-mo sparks look like snow: lower the rate.
- **"In stills but missing in animation" = frame/cache range.** Particle caches bake only to `scene.frame_end`; a previous shot's end once cut the
  bake. `lib.run` now sets the frame range before the shot fn and `PH.bake` uses the max. Check ranges first when this symptom appears.
  `--range a,b` renders part of a shot at final quality, but the particle cache is not baked from frame 1 there, so judge particle density on full
  shots or stills, not `--range`.
- **Pre-roll for mid-air shots:** emitter starting at frame 1 = empty first frames. Negative `settings.frame_start` plus
  `psys.point_cache.frame_start = min(1, f0)` works.
- **Hidden emitter does not evaluate.** An emitter in a hidden group shows no particles when the group appears: keep it visible from frame 1
  (far from camera). **Instance object must stay visible too** (an aux/hidden droplet proto rendered nothing): park it under the floor.
- Fast-moving emitter leaves a dotted trail: `settings.subframes = 5`. Inherit velocity via `object_factor`; for a disc of sparks around a spinning
  emitter: inherit 1, drag 0.02, life 0.3, and the body must make ~3 turns within a spark's life.
- Velocity: a plane emitter + `normal_factor` + `factor_random` ~0.16 behaves better than `object_align_factor`. A one-sided quad is a better
  emitter than a thin cylinder.
- **Size vs scale:** a 1.5 cm spark 2 m away is 1 px; a 3 cm spark proto at size 0.45 in a 1.3 m macro is a 60-100 px streak of "straw".
  Think in pixels at the camera distance. *(worked for us)* proto 1.4 x 0.45 cm + bloom for wide; size 0.15 + vel 0.7 in macro.
- "Wind particles" as round balls read as snow/bokeh; long thin streaks (proto 9 : 0.11 : 0.11, rotation = velocity) read as fast air.
- Keep emitters behind the subject relative to the camera: a confetti/note particle crossed the lens and covered half the frame.
- Point lights at an exhaust turned a stick into a white streak: ~22 W, small radius, offset; an ember point light 0.05 W.

## 11. Text, labels and 3D tags

- **Prefer 2D labels over 3D tags.** `L.label(text, fx, fy, f0, f1, kind, at=)` writes clip meta; the studio build draws a thin-line callout that
  avoids captions. `A.TAG_MODE = "overlay"` turns legacy `A.tag/A.tag_view` calls into labels. Changing labels or frame-synced sounds
  (`L.sfx(frame, name, vol)`) needs `python -m studio meta <slug> <part> --shots <one>` (Blender `--metaonly`, ~10-25 s) + build, not a re-render.
  - Anchor near the thing named (a label on the wrong side drew its line across another part and named it).
  - Labels anchored at points along depth (100/500/1000 m) collapse onto one spot in perspective: drop anchors and stack them.
  - End a label before a moving object passes through it.
  - `kind="num"` makes the first word big: write the number first; join words with a non-breaking space to keep them all big.
  - Clip duration runs ~6% longer than the voice segment (timing margin) and the build retimes it: label video time = shot start +
    frame / 30 / rate, not frame / 30.
- **Legacy 3D tags (`A.tag/A.tag_view/A.tsize`), if you must:**
  - In 9:16 the width overflows, not the height. Size = min(0.085 x half_height, 1.7 x half_width / (0.92 x chars)); long labels: stack
    single-line tags (multi-line FONT `dimensions` gives the first line only). Two tags never fit side by side.
  - Place in camera space (fx, fy), never by guessing world coords.
  - **Tag depth occludes:** a camera-child tag at `dist` sits behind any object closer than `dist` (gone, lint does not catch it). Keep
    `dist` below the nearest subject distance (0.6-0.7 in close-ups; just under focus distance in macro).
  - DOF blurs tags at 1 m when focus is 6-9 m: f/8-f/11 minimum or no DOF in those segments; keep `dist` near the focus distance.
  - Tags are sized for lens 50: scale by 50/lens. Lens-changing shots move camera-child tags in frame: place per segment.
  - In macro (0.4 m, 85 mm) the tag text was cut into stripes by its own plate 0.3 mm behind: move the plate ~3 mm back.
  - Tags created in shots must be deleted in reset.
- **`L.text3d` is centre-aligned.** Text wrapped on a curved surface faces the camera at the camera's angle (only half the word showed).
- Text rotations: viewer at -y: (90, 0, 0); viewer at -x: (90, 0, -90); viewer at +x: (90, 0, 90).
- Text on cones/cups/cylinders: SimpleDeform bend was wrong; remap the text mesh's vertices onto the surface directly (`A.to_mesh` first).
  Text on a fuselage/curved body: shrinkwrap scattered letters / missed one side; raycast each vertex onto the target (BVH) and measure the usable
  span by rays. Unhit vertices snap to a surface behind (thin black line between fins): small max distance + copy depth from a hit neighbour.
- Blender's font cannot shape Devanagari (and lacks some symbols like the rupee sign or arrows): render such signs/dials as textures (headless
  Chrome) or keep them in captions.
- FONT objects in the scene cache: convert to mesh (`A.to_mesh`). Brand lint (`A.mark_brand`) counts FONT objects only, so it falsely warns
  "name not readable" for mesh text.
- Embossed text on a curved surface: `L.text3d` -> `A.to_mesh` -> move verts to surface + 0.35 mm, SOLIDIFY 0.5 mm; readable in macro.
- Number labels and numbers painted on the set (floor numbers on a wall) in the same frame contradict each other: hide the set's.
- A per-frame changing display (digits): `bpy.app.handlers.frame_change_pre` updating `text.body` works in renders; put the text in front of any
  glass box, not inside it.

## 12. Rigged humans (MPFB + Mixamo)

`A.human(name, preset, loc, rot_z, subdiv=0, teeth=False)` builds from presets in `humans.py` (library `.cache/blender/humans/`); clips via
`A.anim(P, clip, f0, f1, speed, blend)`, `A.walk`, `A.sit`, `A.hand_pose`, `A.hold`, `A.anim_clear`. Faces: `faces.py`.

**Building the library (if you touch `humans.py`)**

- MPFB rig fit needs `create_human(detailed_helpers=True, mask_helpers=False)` (joint-* vertex groups), else bones land at T-pose positions
  while the mesh is A-pose. Mask helpers yourself afterwards ("Hide helpers" MASK).
- MPFB mixamo weights are not normalised (0.2-2.0): normalise. Pose bones default to XYZ euler: set QUATERNION or Mixamo quaternion curves
  are ignored. Blender 5 fcurves live at `action.layers[0].strips[0].channelbag(slot).fcurves`.
- Retarget: direct action assign breaks arms (different bone roll). Calibrate limb directions to the FBX rest, apply rest (bake shape keys,
  apply armature modifier), then per-frame world-space delta rotations; scale hips location by hips-height ratio; remove xy drift and store it
  so walking speed matches stride. `astro.py` has the general version for non-MPFB rigs (both rigs must rest in T-pose; do not map fingers).
- Armature-only FBX: the importer takes the export-time pose as rest. Add a T-pose key outside the range, export at that frame, and keep the hips
  at standing height there.
- New preset: add to `PRESETS` and run `blender -b --python sims/explain/humans.py -- --presets <name>` (seconds).

**Animation order and NLA traps**

- **`A.anim()` sets `animation_data.action = None`.** Any aim/IK/hold/hand keys made before it are silently detached. Order: all `A.anim`
  strips first, then bone overrides (aim, IK, finger curls via `A.hand_pose`). Re-apply `A.hand_pose` after every `A.anim`.
- Later aim keys hold backward into earlier segments (see section 8). Bake the NLA pose into the action every ~2 frames before the change,
  CONSTANT, when switching from clip motion to an override.
- When a walk ends before the shot ends, NLA holds the last pose mid-stride: always follow a walk with an idle clip (`breathing_idle`,
  `blend=10`). `A.anim_clear` destroys an earlier hold strip you may need.
- One clip's sub-range at its own speed: action frame range + strip scale (strip scale max 1000; a 0.02-frame hold trick failed). To freeze,
  hold a single action frame scaled to the needed length on an upper track. Freeze a jump at its peak, not after landing.
- **The "walking" clip's stored drift is ~0**, so `A.walk` can walk in place. Key the root along a line yourself (~1.2 m/s),
  `rot = atan2(d.y, d.x) + pi/2`.
- Root heights differ between clips (a lying idle's hips at 1.09x standing, another at 0.09): switching clips on a placed person sinks them into
  the floor. Hold the first frame of the same clip (speed ~0.02), then play it.
- A rigged person cannot be both parented to a vehicle seat and standing free in one shot (root keys apply to the whole shot): use a second
  person of the same preset and hide the first.
- Parenting a rigged person to a vehicle: `A.anim_clear` returns the root to its stored init transform (unparented) and the person vanished; delete
  the stored init prop at build.

**Clip traps (check feet/shoulders in world coords before using a clip from the side)**

- `standing_idle_02`: feet 64 cm apart, torso turned ~50 deg; looks fine from the front, leaning from the side. Upright neutral: `breathing_idle`.
- `looking_around` / `happy_idle` rotate the torso or the whole body ~90 deg: use a second strip where the torso must stay forward.
- Some clips sink feet 6-11 cm into the floor (reaction/stumble/idle variants): lift the root or pick another clip.
- Texting/phone clips keep a closed fist: the phone never looks held. Use `A.hand_pose(P, "R", curl=(35, 45, 22), thumb=(12, 22, 12), axis="X")`
  (curl only on local X; Y/Z twist fingers). Start such clips at a negative offset if the hand starts low. For a near-still POV hand, play the clip
  at speed ~0.05.
- Adult clips on a child preset: arms splayed (doll), feet in the floor. Natural idle/thinking/opening clips worked; forcing arms down made a mannequin.
- `thumbs_up` lunges forward oddly; `salute` reads clearly. A pointing clip frozen at 50% gives an arm forward.
- Picking-up clips are long (288 f): speed 3-5 with a negative start; scan the grip-to-target distance per frame to find the touch frame.

**Hands, props, IK**

- MPFB/Mixamo grip frame (measured): +X = toward the palm (fingers curl this way), Y = along the fingers, Z = toward the thumb. Palm normal = bone +X
  for the right hand, -X for the left. A phone on the palm: `A.hold(P, phone_root, "R", rot=(0, 0, 90), loc=(0.028, 0.015, 0))`; less than
  ~2.5 cm offset sinks it into the fingers. For a POV phone, orient from the bone frame: screen normal ~0.55 Z + 0.45 toward the eye, long axis
  eye -> phone, ~2.8 cm above the palm.
- Two-bone arm IK (shoulder-elbow-wrist): pole behind-below (+-0.45, 0.55, -0.70); a pure sideways pole on a near target pushes the upper arm at the
  camera. Check the elbow bends the anatomically right way (a pole on the wrong side folded an arm through the chest). Check reach: presets are short
  (a male preset ~1.62 m, shoulder 1.41, reach to wrist ~0.49): scale the root (1.10) or move the person; measure from bone heads, never guess.
- Thumb solving on a phone: solve only Thumb1's 3 axes + Thumb2/3 X; freeing all 9 axes twisted the skin into a spike.
- Pushing a trolley: walking clip + per-frame IK of both hands to the handle; hold-walk clips hang the arms out. Hands on a steering wheel: palms toward
  the rim, wrist = grip + n x 0.085 + outward x 0.03; feet: ankle = pedal + (-0.155, 0, -0.075).
- The head bone starts above the neck: eye level ~ head bone + 0.08-0.16 m. Keep POV cameras out of the skull (hide hair/eyes, `clip_start` ~0.13).

**Look**

- **Avoid frontal face close-ups and straight-on wide shots of MakeHuman bodies** (plastic skin, puffed belly, stiff arms). What worked: 3/4 faces at
  medium distance (lens ~48, f/5.6), profile/back views, two heads from behind-above, the object macro with the person blurred behind, removing
  the back wall so the camera sees through it with the person soft in the background.
- Clothes: only `male/female_casualsuit*` and `elegantsuit` assets are safe; some community clothes show the body through (no delete groups). Some
  casual suits carry a MakeHuman logo on the shirt: paint a plain colour above the waist in the shader (Generated coords; waist ~0.50-0.565 of
  height depending on suit). Shorts assets can be far too short. Flat-coloured shirts read as slabs in macro: add a UV-space check/stripe pattern.
- Low-poly clothing looks angular in close-ups: SUBSURF render 2 on clothes only. A SMOOTH modifier on a shirt shrinks it so skin pokes
  through: add DISPLACE +6 mm after it.
- White T-shirts blow out: dim only the bright part of the cloth texture.
- Garments without assets: copy the body, keep the vertices of MPFB's `helper-tights` / `helper-skirt` groups, inflate 1.2 cm along normals, cut
  hems with `bmesh.ops.bisect_plane`. Make these shells **before** face setup or they inherit shape keys.
- Accessories on the head: place in rest pose on the head top, then parent to the Head bone; hide hair under hats.
- Expressions (`faces.py`): `FC.setup(P)` at build (loads 32 ARKit units only, RAM), `FC.pose/face/blinks`, `FC.reset` in reset; create the human
  with `teeth=True`. MPFB's `FaceService.set_expression` names shape keys differently, so `interpolate_targets` does not carry them to brows/lids/
  teeth (teeth stay behind an open mouth); load units with `TargetService.load_target(body, path, name=unit)` then interpolate.
  Preset objects are not in a view layer after append: link to the scene collection + `view_layer.update()` first.
- Do not expect "real person" Sketchfab models to replace rigs: they are frozen statues (body + clothes + hair one mesh), scans of real people, or
  unrigged game characters. Only separate garment meshes are usable.
- Lint (`L.run`): figures/vehicles floating > 3 cm or seated hips > 6 cm from the seat get warned. Use `A.stand_on`, `A.sit_on`, `A.settle`,
  `A.mount(fig, vehicle)`, never hand-typed z (every person in one scene floated 7-12 cm). Put riders/drivers in the vehicle's Part list so hiding the
  vehicle hides them. Enable `A.AUTO_SETTLE` in shots, not in build (parts stacked at origin hit each other).

## 13. Imported glTF / Sketchfab models

`MD.load(name, length, forward, loc, rot_z, coat, kind)` imports from `.cache/blender/models/<name>/`, auto-axis/scale, wheels by name,
`MD.credits()` / `MD.credit_line()` from `license.txt`.

- **Licences:** use CC0 / CC-BY only, and generate the credit text from `license.txt` (`MD.credits()`), never by hand (a hand-typed credit named the
  wrong author). Skip CC-BY-NC, CC-BY-SA (share-alike may bind the video), "Sketchfab Standard", rips from games (a "CC-BY" upload of a game model
  is not the uploader's to licence) and AI-generated meshes if your visuals must be non-AI. Real brand logos/plates/badges on models must go.
- **Logo removal:** badges are often separate meshes (hide by regex and set `_hidden`, or group show brings them back); plate/livery text is in
  textures: patch with PIL (measure exact boxes on a gridded 4x zoom; generic deviation masks eat neighbouring panels; UVs may need only a
  vertical flip). Keep originals in a `textures_orig/` folder. Relief logos on wheel caps stay visible under raking light: cover with a plain disc.
- **Name matching:** `"wheel_rf.0" in o.name` also matched a child whose name contained the parent's name. Parse the part number explicitly.
  Mirrored left wheels show mirrored sidewall text: separate material for that side.
- `forward` must be set per model (one plane flew backwards): check which end is the nose from a tail/fin vertex. glTF wheels may share one mesh:
  copy mesh data before shifting origins. Models with no named wheels cannot spin wheels (skip).
- **`merge_vertices=True` (the `MD` import default) breaks UVs on some models** (comb/triangle marks on a face). Import that model with
  `merge_vertices=False` and find connected pieces by rounded coordinates.
- Model ground planes distort the auto size: delete flat ground meshes before measuring. Furniture models are often under-scaled (a sofa seat at
  0.30 m): rescale and place hips on the seat point.
- **Do not re-parent a glTF model's children** (a button panel became 100x bigger): parent only its root. glTF objects carry their own import
  rotation (Y-up): compose animated rotations with it (`Matrix.Rotation(t, 3, axis) @ init_rot`), do not overwrite `rotation_euler`.
- Splitting a merged mesh (fuselage + wing in one): select faces by a predicate on face centres; bisect first along the cut plane or long faces
  drag "threads" along. Separating wheels/pedals: split by connected islands and pick islands centred on the axle.
- Second vehicle from one heavy model: copy objects with shared mesh (`o.copy()`, `rail.clone_part` style) and link paint/lamp slots to OBJECT for
  different colours; but clear copied animation (shared actions).
- Emissive "front light" materials are shared with mirrors/indicators/rear lamps: assign emission only to real headlamp objects.
- Mark static models `set_kind("prop")` or lint treats them as vehicles "floating".
- Toy-like models (big seat blocks, low-poly, branded boards) lost to procedural builds every time: a stadium bowl from stepped rings and card crowds,
  a cutaway machine, a city from numpy boxes. Untextured models need a detail layer (section 5).
- Heavy models (600k-1M verts): fine once, not as many instances; shrink their textures (`A.shrink_images(512-1024, model_images)`).

## 14. Booleans, cutaways, lathes

- **EXACT booleans fail silently on non-manifold targets** (output = input; poly count grows but nothing is cut), and after several applied static
  booleans. Check `A.nonmanifold(o)` after each apply; Blender 5.2 solvers are FLOAT, EXACT, MANIFOLD (FAST is gone); MANIFOLD worked on shells.
  One non-manifold edge where two bores touch breaks the chain: keep 2 mm clearances.
- Curve-tube cutters: convert to mesh + remove doubles first (non-manifold caps); `caps=False` cutters wipe out the whole body.
- **Cutaway without booleans:** spin a profile 180 deg in bmesh and close both end faces with their own "cut" material (flat shading), inner faces on
  a separate slot. `A.lathe_x/lathe_z` for full lathes. Far more robust and fast (600 objects in ~25 s). For hollow car-like bodies use
  `A.loft(..., shell=0.06)` (outer + inner skin + caps) instead of cavity booleans.
- **Solid boxes swallow interiors.** A cabinet/satellite body as a solid box showed a flat wall and hid every unit inside. Build 5 panels + a thin
  inner shell, open face toward the camera; a cutaway body needs hollow shell, trims and liners in the cut list, or black boxes float.
- **Place the camera along the opening's normal**, not a world axis (a rotated body's -y face normal was (0.44, -0.84, 0.31); the world -y camera saw
  the side wall).
- Cracks on a half-cut shell: put them on silhouette edges (angles 0.1-0.6 and 2.5-3.05 rad from the cut), not on the hidden face.
- Cavity faces: append the cutter's material slot to the target before the boolean so pocket faces get a dark material.
- Section through soil (wells, pipes): full cylinders vanish inside the soil block; use half shells + half solid cores with flat faces and offset the
  block face 5 cm (no z-fight).
- X-ray views: twin mesh with a ghost material swapped by visibility (section 5), not dithered alpha.

## 15. Physics and simulated motion

- **Prefer keyframed, precomputed motion.** Flight paths, coning, falls, rollovers and breaking were computed in plain Python (numpy, no Blender)
  and written as per-frame keys: parameter scans take seconds outside Blender. Add simple guides where physics is unstable (zero torque for the
  first 0.25 s of a launch or it tumbles at low speed).
- **`PH.shatter(obj, f_hit, impact, v, n, ..., radial=)`**: Voronoi pieces by bmesh bisect + rigid body with kinematic handoff for velocity
  (force fields on empties return None). Seeds denser at impact and **sector-bounded** (nearest seeds in 16 angular sectors), otherwise edge cells stay
  open and produce pane-size duplicate pieces (white frame). Use the evaluated mesh (solidify). `PH.slowmo` keys rigid-body time scale;
  `PH.hide_near(pieces, f0, f1, cam)` hides pieces near the lens; `PH.bake(n)` at the end of the shot fn; `PH.clear()` in reset.
  For `radial` blasts scale speed with scene scale (27 m/s at 6x scale blew everything out of frame; 4-5.5 m/s under slowmo 0.05-0.08).
  Pieces come flat-shaded: `use_smooth` + `mesh.set_sharp_from_angle(38 deg)`.
- Keyed alternatives that read well: Voronoi chips with ballistic keys and an impact wave; panels on parabolas + flash + debris particles for a blast;
  a dark scar box + emissive embers + 6-7 small falling pieces for an impact.
- Dust without air: one mesh, one triangle per grain, shape key V (value = t) and G (value = g t^2) = exact parabola, no bake, safe in chunks.
  Grains 3-10 mm; 3 cm+ read as glass.
- Falling ropes/wires: N `L.unit_cyl` segments set per frame between resampled equal-length polylines, free end leading.
- Fast-moving vehicles: keep the hero near origin and move the world under it (one root empty keyed -x with the world, traffic and world-fixed FX as
  children). Cameras then work in hero coordinates. A slow-motion factor k(f) applied to everything (world, wheels, debris) keeps them in sync.
- Smoke trails: build a mesh whose UV.x = birth time and key a material "now" value per frame; works for falling paths too. Trimming a curve with
  `bevel_factor_end` renormalises UVs over the visible part, so UV fades run backwards and the tip touched a light in the last 2 frames (white column).
- Small flying things in the sky: scale the object up (26x) and work in that unit for camera distance so the city below becomes bokeh.
- A camera on the line of a moving object sees its path end-on (invisible): offset it, add a glowing head + a thin fading trail.
- Mantaflow (`PH.fluid_small/fluid_bake`) only for tiny domains (res 32-64, ~4 s bake); cloth via `PH.cloth_sheet`. Large water = shaders (section 16).

## 16. Big sets: terrain, cities, sky, Earth, water

- **Terrain:** numpy heightfields. Ridged `1 - |sin|` on a grid makes pyramids: sum 3 rotated ridged terms + domain warp. Split rock vs scrub by slope
  (> ~0.62 rock) or do it in one material (`chenab.terrain_mat`: slope + altitude + noise jitter + canopy patches + distance-averaged colour).
  Clamp the river bed below the water and keep banks >= water + 0.9 m, or ground noise pokes through as "patches". LOD seams: overlap coarse under
  fine (0.9 m / 9 m) instead of holes + skirts (black seam lines from above).
- **z-fighting thresholds at distance:** two ground layers 12 cm apart fight at 200 m (use 60 cm); things 2-6 cm above ground fight at 300 m (25-55 cm).
  An interior floor at z=0 on a group whose 400 m ground is also z=0 showed grass.
- **Toy-diorama cities** come from random buildings around an empty circle. Fill a whole grid of blocks (60 m blocks, 3x4 cells, ~12% empty plots),
  mostly 1-3 floors, two roof colours; place a few detailed `A.building` near the hero. From above, a believable night town needs curving lanes (warp the
  grid), row houses wall to wall, parapets + stair rooms + tanks on roofs, light in the lanes (lamp dot + ground pool + bounce on lower walls), not on
  roofs. Separate boxes + white dots = "circuit board". Lane meshes over empty land turn into a wireframe floor at night: shade them like the ground.
- Facades: `rail.facade_mat` (Object-coords fract window rects + sill bump, colour variants) beats `L.windows` checkers at distance.
  `A.building`: windows used to be hidden inside their frame (fixed); light windows by assigning an emissive material to pane faces. Its solid
  parapet covers the whole roof (remove for a hero roof); balconies are now bars (solid rails read as black rectangles at night).
- Trees: chunky protos with many small clumps plus a dark inner core sphere (no sky through gaps); close trees need leafy alpha
  (Voronoi LESS_THAN 0.6 on Object coords) or they look like faceted balls; grass as triangle blades (spheres read as cauliflower). A camera-behind
  low-poly tree throws an angular shadow that looks like a texture flaw: delete it.
- **Sky:** clear puresky HDRIs look flat; a sunset-cloud puresky looked more photographic; HDRIs with a visible sun disc at low angle glare and wash;
  some dawn HDRIs contain mountains on the horizon (wrong for flat land and for aerials). Puresky HDRIs show sky below the horizon too: a flat haze plane
  makes a hard horizon (remove it, use material haze). HDRI clouds are HDR (3-5): when graying the sky (smog) mix factor ~1.0 or clouds still glow.
  A/B HDRIs with an argv flag on frame 1 of two shots (4 HDRIs in ~10 s each).
- **Night star sky from a star map:** in Blender's environment mapping u = 0.5 - atan2(y, x)/2pi (centre = +X), v = asin(z)/pi + 0.5. With a map
  whose centre is RA 0 and RA increasing leftwards, the texture direction is the celestial vector itself; rotate with Mapping = R_sky transposed (rows
  = east, north, up from latitude/LST). Verify by drawing rings at a few known bright stars. Star-map values are compressed: Gamma 1.6-2.3. Stars
  dome brightness 2.3-2.8x (deep blue, not black) also reduced "dark frame" warnings on phones.
- **Earth:** use public-domain NASA day/night/cloud textures with equirect coords from the shader (`moon.sph_uv`); `moon.earth()` builds one.
  Night lights straight into emission show 7-11 km/px blobs: use them as density multiplied by small Voronoi dots (towns, lanes, roads), masked by
  dot(N, sun dir). Atmosphere rim: LayerWeight Facing -> MapRange straight into alpha (inverting it painted the whole disc blue); at night rim
  emission 0.05 / alpha 0.5. Keep the camera far enough that a 5400 px texture is sharp (~150+ units for radius 100). When stacking new shells over a
  sphere, check radii (one shell sat below another and never rendered). Clouds alpha From 0.34-0.5 / To 0.7.
- **Sea:** one big plane + shader (3 noise scales of bump, a keyed `flow` value for moving waves, foam masks by world x/y around the ship, distance
  haze to horizon colour); Ocean modifier GENERATE output is centred on the object origin. Planar light probe at water level
  (`bpy.data.lightprobes.new(name, "PLANE")`) gives full reflections for ~+150 MB; without it SSR reflects on-screen things only.
- **Underwater:** fog density 0.02-0.05, the underside of the surface as a faint emissive plane with no shadow, exposure ~0.25 (1.5 = white);
  clamp camera z above the seabed heightfield.
- **Flight deck / road markings** belong in the surface shader (Object-coords masks), not thin meshes (z-fight at distance).
- **Tunnels/rings passing the camera:** per-frame travel must be under half the ring spacing or it strobes (6 units spacing at 10.8/frame flickered;
  24 at 2.2/frame was fine).
- Emissive lines passing close to the camera become thick bands: fade alpha by Camera Data View Distance.

## 17. Render pipeline (chunks, GPU, watchdog, meta)

- **A chunk killed 3 times is skipped, then retried once more after 20 s.** If frames are still missing the shot gets
  no mp4 and the log says so. Run the exact same `render_chunks` command again: it resumes and renders only the
  missing frames (rc 137 = the RAM watchdog killed Blender; close browsers/other apps first).

- **Engine: Eevee.** Measured on a 4 GB laptop GPU, 1080x1920: Eevee ~6 s/frame vs Cycles 128 samples + MB 270 s, 48 samples no MB 134 s.
  `--engine cycles --samples N --nomb` exists for hero stills only.
- Eevee final samples default 32: vs 64, PSNR 45-66 dB (invisible) at ~45% less time; 24 showed DOF noise. Raise to 64 for emissive-volume
  shots (halftone dots). Typical final cost here: 2.5-14 s/frame (volumes + DOF + blended glass at the top end).
- **Chunked rendering** (`python -m studio.render_chunks <slug> <part> --chunk N --shots a,b --extra "..." --retries 3`): each chunk is a fresh
  Blender process; existing frames are skipped (resume); a crash costs one chunk. Every chunk re-runs the shot setup (13 rigged people + per-frame IK
  took ~55 s), so use bigger chunks (40-60) for heavy setups, 20 for crash-prone scenes.
  - SHOTS are read from the script **text by regex**: build `SHOTS` as a literal dict, not in a loop ("clips: []", nothing renders). The part JSON
    must have `sim` set.
  - **Partial re-render:** delete exactly the PNGs of the range from the shot's frames folder (and any chunk copy), aligned to chunk boundaries,
    then rerun with `--shots`. A chunk re-renders entirely if any of its frames is missing. Moving files was safer than shell `rm` on variables.
  - The final meta pass ran all shots in one process and stopped after the first shot in some scripts ("StructRNA removed" from objects created in
    shots): run `python -m studio meta <slug> <part> --shots <one>` per shot.
- **GPU driver timeouts (Windows TDR):** Blender exiting 0xC0000409 on heavy shots, nvlddmkm resets in Event Viewer, finally a 0x119 BSOD. Cause: a
  single Eevee sample job ~1.5 s vs Windows' 2 s TDR limit with an old driver. Fix: current driver + registry
  `HKLM\SYSTEM\CurrentControlSet\Control\GraphicsDrivers` `TdrDelay` and `TdrDdiDelay` = 60 (DWORD, admin) + reboot; then 1770 frames rendered in
  5.1 h with no reset. VRAM at 3.6-3.7 of 4 GB was stable.
- `lib.run` order per shot: frame range set, shot fn, `cut_hold`, render settings (applies `L.SHUTTER`, `L.VOL`, per-shot `samples`/`mb`), lint,
  then render. Anything you set on `scene.render`/`scene.eevee` inside the shot fn may be overwritten; use the globals/opts.
- A cache built under `--lowmem` once made the final render run at lowmem quality; non-lowmem runs now reset shadow pool/volume tile/samples. Verify
  settings in the log for the first chunk.
- Always pass absolute paths to Blender (`--out`, filepaths): relative paths were resolved against Blender's own directory or the drive root.
- `L.arg("--flag")` only reads the space form (`--hide x`); `--hide=x` silently returns None. A value starting with '-' is read as a flag: encode the
  minus (e.g. `m0.73`) in custom debug args.
- Debug aids in `lib`: `--stills` (3 frames per shot, `[qc]` clip/dark/mean line, `[lint]`), `--pick 1,40,...`, `--range a,b` (final-quality slice),
  `--lint` (build + lint only), `--sweep`, `--dump obj1,obj2` (state), `--near d`, `--metaonly`. `python -m studio sim` has no `--pick`; call Blender
  directly for that. Episode-level flags worth adding yourself: a `--hide <regex>` (hide objects to bisect a lighting/RAM/artefact problem in seconds; make
  set-switch helpers respect it), a debug shot with `--cam x,y,z,tx,ty,tz,lens`, a camera-frame ray (`cam.data.view_frame` corners -> NDC point ->
  `scene.ray_cast`) to name what is at a pixel, and a two-frame state diff.
- Stills runner logs only show `[ex]`, `[lint]`, `[qc]` lines: prefix debug prints with `[ex]`.
- Timing: `python -m studio timing <slug> <part>` writes voice-first frames (`ceil((sec + 0.4) x fps)`); `T = L.timing(slug, part)` in the script;
  `python -m studio scaffold <slug> <part>` writes a skeleton. Keep each shot's frames matched to its voice segment (short clips get slowed in build).
- Sound: you cannot listen; `studio check` measures voice vs SFX levels. Event sounds go through `L.sfx(frame, ...)`; a wrapper scaling all `L.sfx`
  volumes is the single knob (events ~8-11 dB under the voice read right; 22-28 dB under was effectively silent).

## 18. Windows host quirks

- **ffmpeg 9 removed `-vsync`.** `imageio-ffmpeg` installs whatever ffmpeg build is current, so a fresh install can
  get ffmpeg 9. Use `-fps_mode passthrough` (works on ffmpeg 5.1+) instead of `-vsync 0`.

- Large bash heredocs (100+ lines, quotes, `'''`, `\\n`) break with "unexpected EOF" or mangle escapes: write patch/script files with a file-write
  tool, then run them. Writing Python through some tools doubles backslashes: check line continuations and `"\\"` after writing.
- Python stdout is cp1252: set `PYTHONUTF8=1` (or `-X utf8`) before printing non-Latin text. `python -I` ignores `PYTHONUTF8` and user
  site-packages (PIL missing): use `-X utf8` and drop `-I` for scripts that need site-packages.
- Killing processes: a background uvicorn/python does not die by image name reliably; kill by PID (from the port, or `Stop-Process -Id` in PowerShell).
  In Git Bash, `taskkill /IM` arguments get path-converted (`MSYS_NO_PATHCONV=1`).
- Image viewers/agents may reject very large images: tile review sheets to ~1400 px JPEGs.
