"""ClipSmith Blender library (bpy, headless). Har episode script isko import karta hai:

    import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent)); import lib as L
    L.setup()                      # args, scene, render settings, world, sun, glare, camera
    ... scenes banao (L.box, L.cylinder, L.mat, L.detail, L.windows, L.text3d, L.seg_set ...)
    L.run({"name": (frames, shot_fn), ...}, reset_fn)   # --stills / render / ffmpeg encode

Sab procedural; koi external model nahi. Materials me procedural detail (noise), compositor glare, DOF, motion blur (final).
PBR: `pbr("steel_brushed", scale=0.3)` = CC0 photo-scanned textures (.cache/blender/pbr, ambientCG/Poly Haven, koi AI nahi),
box projection (UV nahi chahiye), `wear(m)` scratches/dust layer, `set_hdri("studio_small_09")`, `studio_lights(centre)`.
Args: --engine eevee|cycles --samples N --nomb --hdri <naam> --rebuild --nocache --lint --pick f1,f2.
Pipeline v2 (Oct 2026): bmesh primitives (koi bpy.ops nahi), `S = scene_cache(build, key)` (build .blend me cache),
`T = timing(slug, part)` (frames voice se), run() me lint (floating/camera-in-mesh/tags) + final QC, camera presets
(cam_push/orbit/rise/rack/hold), atmo(), lens_fx(). Per-shot opts: (frames, fn, {"samples", "mb", "zone", "lint"}).
"""
from __future__ import annotations

import math
import random
import subprocess
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector  # noqa: F401  (episodes use Matrix too)

# ----------------------------------------------------------------------------- args
argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default=None):
    if name in argv:
        i = argv.index(name)
        return argv[i + 1] if i + 1 < len(argv) else default
    return default


ROOT = Path(__file__).resolve().parents[2]
OUT = Path(arg("--out", ".cache/blender/out/ep")).resolve()
QUALITY = arg("--quality", "test")
FPS = int(arg("--fps", "30"))
FFMPEG = arg("--ffmpeg")
STILLS = "--stills" in argv
HDRI = ROOT / ".cache" / "blender" / "hdri"
PBR_DIR = ROOT / ".cache" / "blender" / "pbr"
_env_node = None
_env_map = None

scene = None
cam = None
sun = None
_tint = None
_bg = None
_moon = None
_stars = None
SHUTTER = 0.35                    # motion blur shutter (frames); render_settings() har shot pe lagata hai
VOL = {}                          # episode (shot fn me): L.VOL.update(tile="4", samples=128) -> volumetric tile/samples (default 8 / 64); reset me clear karo


# ----------------------------------------------------------------------------- scene / render settings
def setup(seed=7, exposure=0.0):
    global scene, cam, sun
    random.seed(seed)
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = FPS
    scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
    scene.render.resolution_percentage = 100 if QUALITY == "final" else 50
    render_settings()
    vt = [i.identifier for i in scene.view_settings.bl_rna.properties["view_transform"].enum_items]
    scene.view_settings.view_transform = "AgX" if "AgX" in vt else "Standard"
    if scene.view_settings.view_transform == "AgX":
        looks = [i.identifier for i in scene.view_settings.bl_rna.properties["look"].enum_items]
        for lk in ("AgX - Punchy", "AgX - Medium High Contrast"):
            if lk in looks:
                scene.view_settings.look = lk
                break
    scene.view_settings.exposure = exposure
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    _glare()
    _world()
    _camera()
    return scene


def render_settings(samples=None, motion_blur=None):
    """Engine/samples/motion blur (args ya per-shot override). setup() aur scene cache load dono isse call karte hain."""
    ENGINE = (arg("--engine", "eevee") or "eevee").lower()
    if ENGINE == "cycles":
        # Cycles GPU (CUDA/OptiX): --samples N (final 128 / test 32), denoise on. GTX 1650 4 GB pe chal jaata hai.
        scene.render.engine = "CYCLES"
        try:
            prefs = bpy.context.preferences.addons["cycles"].preferences
            for ct in ("OPTIX", "CUDA"):
                try:
                    prefs.compute_device_type = ct
                    prefs.get_devices()
                    if any(d.type != "CPU" for d in prefs.devices):
                        break
                except Exception:  # noqa: BLE001
                    continue
            for d in prefs.devices:
                d.use = d.type != "CPU"
            scene.cycles.device = "GPU"
            print(f"[ex] cycles {prefs.compute_device_type} {[d.name for d in prefs.devices if d.use]}", flush=True)
        except Exception as e:  # noqa: BLE001
            print("[ex] cycles GPU nahi:", e, flush=True)
        scene.cycles.samples = int(samples or arg("--samples", "128" if QUALITY == "final" else "32"))
        scene.cycles.use_denoising = True
        try:
            scene.cycles.use_adaptive_sampling = True
            scene.cycles.adaptive_threshold = 0.02
            scene.cycles.max_bounces = 6
            scene.cycles.transparent_max_bounces = 12
            scene.cycles.blur_glossy = 1.0
            scene.cycles.use_light_tree = True
        except AttributeError:
            pass
    else:
        for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
            try:
                scene.render.engine = eng
                break
            except TypeError:
                continue
    try:
        scene.eevee.taa_render_samples = int(samples or arg("--samples", "32" if QUALITY == "final" else "10"))
        scene.eevee.use_shadows = True
        scene.eevee.use_raytracing = True
        scene.eevee.shadow_ray_count = 2
        scene.eevee.shadow_step_count = 4
        scene.eevee.use_volumetric_shadows = True
        if "--lowmem" in argv:          # 8 GB laptop: shadow pool + volumetrics chhote (RAM/VRAM), quality thoda kam
            for attr, val in (("shadow_pool_size", "256"), ("volumetric_tile_size", "16"), ("volumetric_samples", 32), ("shadow_ray_count", 1)):
                try:
                    setattr(scene.eevee, attr, val)
                except (AttributeError, TypeError):
                    pass
            print("[ex] lowmem: shadow pool 256 MB, volumetric tile 16", flush=True)
        else:                           # scene cache lowmem run me bana ho to uske settings wapas default (warna final render lowmem quality)
            for attr, val in (("shadow_pool_size", "512"), ("volumetric_tile_size", str(VOL.get("tile", "8"))), ("volumetric_samples", int(VOL.get("samples", 64)))):
                try:
                    setattr(scene.eevee, attr, val)
                except (AttributeError, TypeError):
                    pass
    except AttributeError:
        pass
    scene.render.use_motion_blur = (QUALITY == "final" and "--nomb" not in argv) if motion_blur is None else bool(motion_blur)
    try:
        scene.render.motion_blur_shutter = SHUTTER      # episode L.SHUTTER badal sakta hai (shot fn ke andar bhi: run() fn ke baad padhta hai)
    except AttributeError:
        pass


def _glare(threshold=1.4, strength=0.28, size=0.5):
    try:
        if hasattr(scene, "compositing_node_group"):
            cnt = bpy.data.node_groups.new("Compositing", "CompositorNodeTree")
            scene.compositing_node_group = cnt
            cnt.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            comp = cnt.nodes.new("NodeGroupOutput")
        else:
            scene.use_nodes = True
            cnt = scene.node_tree
            for nd in list(cnt.nodes):
                cnt.nodes.remove(nd)
            comp = cnt.nodes.new("CompositorNodeComposite")
        rl = cnt.nodes.new("CompositorNodeRLayers")
        gl = cnt.nodes.new("CompositorNodeGlare")
        gl.name = "wm_glare"
        comp.name = "wm_out"
        for attr, val in (("glare_type", "FOG_GLOW"), ("threshold", threshold), ("mix", 0.0), ("size", 7), ("quality", "MEDIUM")):
            try:
                setattr(gl, attr, val)
            except (AttributeError, TypeError):
                pass
        for inp, val in (("Threshold", threshold), ("Strength", strength), ("Size", size), ("Smoothness", 0.1)):
            if inp in gl.inputs:
                gl.inputs[inp].default_value = val
        cnt.links.new(rl.outputs["Image"], gl.inputs["Image"])
        cnt.links.new(gl.outputs["Image"], comp.inputs[0])
        scene.render.use_compositing = True
        print("[ex] glare ok", flush=True)
    except Exception as e:  # noqa: BLE001
        print("[ex] glare skipped:", e, flush=True)


# ----------------------------------------------------------------------------- world + light
def _world():
    global sun, _tint, _bg, _stars
    world = bpy.data.worlds.new("World")
    scene.world = world
    world.use_nodes = True
    wn = world.node_tree
    _bg = wn.nodes["Background"]
    out_node = wn.nodes["World Output"]
    _tint = wn.nodes.new("ShaderNodeMix")
    _tint.name = "wm_tint"
    _tint.data_type = "RGBA"
    _tint.blend_type = "MULTIPLY"
    _tint.inputs["Factor"].default_value = 1.0
    global _env_node, _env_map
    hdris = sorted(HDRI.glob("*.hdr"))
    want = arg("--hdri")
    pick = None
    if hdris:
        pick = next((h for h in hdris if want and want in h.name), None) or next((h for h in hdris if "kloofendal" in h.name), None) or hdris[0]
    if pick:
        env = wn.nodes.new("ShaderNodeTexEnvironment")
        env.image = bpy.data.images.load(str(pick), check_existing=True)
        tcw0 = wn.nodes.new("ShaderNodeTexCoord")
        mpw = wn.nodes.new("ShaderNodeMapping")
        wn.links.new(tcw0.outputs["Generated"], mpw.inputs["Vector"])
        wn.links.new(mpw.outputs["Vector"], env.inputs["Vector"])
        wn.links.new(env.outputs["Color"], _tint.inputs[6])
        _env_node, _env_map = env, mpw
        env.name, mpw.name = "wm_env", "wm_envmap"
    else:
        _tint.inputs[6].default_value = (0.6, 0.78, 0.95, 1.0)
    # taare: generated direction -> snap -> white noise ^ 90 -> sirf horizon ke upar -> strength (set_time)
    tcw = wn.nodes.new("ShaderNodeTexCoord")
    sn = wn.nodes.new("ShaderNodeVectorMath")
    sn.operation = "SNAP"
    sn.inputs[1].default_value = (0.0022, 0.0022, 0.0022)
    wn.links.new(tcw.outputs["Generated"], sn.inputs[0])
    wnz = wn.nodes.new("ShaderNodeTexWhiteNoise")
    wnz.noise_dimensions = "3D"
    wn.links.new(sn.outputs["Vector"], wnz.inputs["Vector"])
    pw = wn.nodes.new("ShaderNodeMath")
    pw.operation = "POWER"
    pw.inputs[1].default_value = 700.0
    wn.links.new(wnz.outputs["Value"], pw.inputs[0])
    sep = wn.nodes.new("ShaderNodeSeparateXYZ")
    wn.links.new(tcw.outputs["Generated"], sep.inputs[0])
    hz = wn.nodes.new("ShaderNodeMath")
    hz.operation = "GREATER_THAN"
    hz.inputs[1].default_value = 0.03
    wn.links.new(sep.outputs["Z"], hz.inputs[0])
    m1 = wn.nodes.new("ShaderNodeMath")
    m1.operation = "MULTIPLY"
    wn.links.new(pw.outputs[0], m1.inputs[0])
    wn.links.new(hz.outputs[0], m1.inputs[1])
    _stars = wn.nodes.new("ShaderNodeMath")
    _stars.name = "wm_stars"
    _stars.operation = "MULTIPLY"
    _stars.inputs[1].default_value = 0.0
    wn.links.new(m1.outputs[0], _stars.inputs[0])
    add = wn.nodes.new("ShaderNodeMix")
    add.data_type = "RGBA"
    add.blend_type = "ADD"
    add.inputs["Factor"].default_value = 1.0
    wn.links.new(_tint.outputs[2], add.inputs[6])
    wn.links.new(_stars.outputs[0], add.inputs[7])
    wn.links.new(add.outputs[2], _bg.inputs["Color"])
    wn.links.new(_bg.outputs["Background"], out_node.inputs["Surface"])
    sun = light_obj("Sun", "SUN", (0, 0, 300))
    sun.data.angle = math.radians(3)
    set_time("day")


def set_time(mode, exposure=None):
    """day | sunset | night | dusk. Sky = HDRI * tint; sun ka rang/taqat; exposure."""
    if mode == "sunset":
        _tint.inputs[7].default_value = (1.0, 0.62, 0.40, 1.0)
        _bg.inputs["Strength"].default_value = 0.75
        sun.data.energy, sun.data.color = 2.4, (1.0, 0.68, 0.42)
        sun.rotation_euler = (math.radians(74), math.radians(-8), math.radians(-70))
        scene.view_settings.exposure = 0.1
    elif mode == "dusk":
        _tint.inputs[7].default_value = (0.45, 0.42, 0.62, 1.0)
        _bg.inputs["Strength"].default_value = 0.45
        sun.data.energy, sun.data.color = 1.0, (0.8, 0.7, 0.9)
        sun.rotation_euler = (math.radians(78), math.radians(0), math.radians(-60))
        scene.view_settings.exposure = 0.3
    elif mode == "night":
        _tint.inputs[7].default_value = (0.06, 0.10, 0.28, 1.0)
        _bg.inputs["Strength"].default_value = 0.25
        sun.data.energy, sun.data.color = 0.7, (0.55, 0.68, 1.0)
        sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(140))
        scene.view_settings.exposure = 0.55
    else:
        _tint.inputs[7].default_value = (1.0, 1.0, 1.0, 1.0)
        _bg.inputs["Strength"].default_value = 1.0
        sun.data.energy, sun.data.color = 2.8, (1.0, 0.96, 0.9)
        sun.rotation_euler = (math.radians(46), math.radians(-14), math.radians(28))
        scene.view_settings.exposure = 0.0
    if _stars is not None:
        _stars.inputs[1].default_value = {"night": 2.0, "dusk": 0.5}.get(mode, 0.0)
    if exposure is not None:
        scene.view_settings.exposure = exposure


def light_obj(name, kind, loc):
    """Light object bina bpy.ops (SUN/POINT/SPOT/AREA)."""
    lt = bpy.data.lights.new(name, kind)
    o = bpy.data.objects.new(name, lt)
    bpy.context.collection.objects.link(o)
    o.location = loc
    return o


def point_light(name, loc, energy=1000, color=(1, 1, 1), radius=0.5, spot=None):
    """Asli light (Eevee): spot=(target, angle_deg) de to spot light."""
    o = light_obj(name, "SPOT" if spot else "POINT", loc)
    o.data.energy = energy
    o.data.color = color
    o.data.shadow_soft_size = radius
    if spot:
        look_at(o, spot[0])
        o.data.spot_size = math.radians(spot[1])
        o.data.spot_blend = 0.4
    return o


# ----------------------------------------------------------------------------- materials
def mat(name, color, rough=0.55, metal=0.0, emit=0.0, emit_color=None, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1.0)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Emission Color"].default_value = (*(emit_color or color), 1.0)
    b.inputs["Emission Strength"].default_value = emit
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
        for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
            try:
                setattr(m, attr, val)
            except (AttributeError, TypeError):
                pass
    return m


def bsdf(m):
    return m.node_tree.nodes["Principled BSDF"]


def set_hdri(name, strength=None, rot_z=0.0, tint=(1.0, 1.0, 1.0)):
    """World ka HDRI badlo (.cache/blender/hdri me naam ka hissa): sky vs studio. rot_z degrees."""
    if _env_node is None:
        return None
    hit = next((h for h in sorted(HDRI.glob("*.hdr")) if name in h.name), None)
    if not hit:
        print(f"[ex] hdri {name} nahi mila", flush=True)
        return None
    _env_node.image = bpy.data.images.load(str(hit), check_existing=True)
    _env_map.inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rot_z))
    _tint.inputs[7].default_value = (*tint, 1.0)
    if strength is not None:
        _bg.inputs["Strength"].default_value = strength
    return hit


def studio_lights(centre, dist=1.5, key=26, fill=16, rim=30, key_color=(1.0, 0.97, 0.93), fill_color=(0.85, 0.9, 1.0), prefix="st"):
    """3-point area lights (10-30 cm object ke liye tuned; bade object pe dist/energy scale karo). Return [key, fill, rim]."""
    c = Vector(centre)
    out = []
    for nm, off, size, en, col in (("key", (-0.6, -0.75, 0.9), 1.6, key, key_color), ("fill", (0.8, -0.85, 0.35), 2.0, fill, fill_color),
                                   ("rim", (0.4, 0.6, 0.75), 0.6, rim, (1.0, 1.0, 1.0))):
        o = light_obj(f"{prefix}_{nm}", "AREA", c + Vector(off) * dist)
        o.data.energy = en * (dist / 1.5) ** 2
        o.data.color = col
        o.data.shape = "SQUARE"
        o.data.size = size * dist / 1.5
        look_at(o, c)
        out.append(o)
    return out


_PBR_CACHE = {}


def pbr_list():
    return sorted(d.name for d in PBR_DIR.iterdir() if (d / "manifest.json").exists()) if PBR_DIR.exists() else []


def pbr(name, scale=1.0, tint=None, rough=1.0, metal=None, bump=0.35, bump_dist=None, blend=0.3, coords="Object",
        mat_name=None, alpha=1.0):
    """CC0 photo texture material (box projection, UV nahi chahiye). scale = metre per tile; tint = (r,g,b) multiply;
    rough = roughness multiplier; metal = None (map ya 0) | 0..1; bump = height map strength."""
    import json
    d = PBR_DIR / name
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    m = bpy.data.materials.new(mat_name or f"pbr_{name}")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / scale, 1.0 / scale, 1.0 / scale)
    nt.links.new(tc.outputs[coords], mp.inputs["Vector"])

    def img(key, non_color=True):
        fn = man.get(key)
        if not fn:
            return None
        path = str(d / fn)
        im = _PBR_CACHE.get(path)
        if im is None:
            im = bpy.data.images.load(path, check_existing=True)
            if non_color:
                try:
                    im.colorspace_settings.name = "Non-Color"
                except TypeError:
                    pass
            _PBR_CACHE[path] = im
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = im
        n.projection = "BOX"
        n.projection_blend = blend
        n.interpolation = "Linear"
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    col = img("color", non_color=False)
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    mx.inputs["Factor"].default_value = 1.0
    mx.inputs[7].default_value = (*(tint or (1.0, 1.0, 1.0)), 1.0)
    if col:
        nt.links.new(col.outputs["Color"], mx.inputs[6])
    else:
        mx.inputs[6].default_value = (0.5, 0.5, 0.5, 1.0)
    _set_base(m, mx, 7)          # color_key() tint pe lagegi
    ao = img("ao")
    if ao:
        mx2 = nt.nodes.new("ShaderNodeMix")
        mx2.data_type = "RGBA"
        mx2.blend_type = "MULTIPLY"
        mx2.inputs["Factor"].default_value = 0.8
        nt.links.new(mx.outputs[2], mx2.inputs[6])
        nt.links.new(ao.outputs["Color"], mx2.inputs[7])
        nt.links.new(mx2.outputs[2], b.inputs["Base Color"])
    else:
        nt.links.new(mx.outputs[2], b.inputs["Base Color"])
    rg = img("rough")
    if rg:
        ml = nt.nodes.new("ShaderNodeMath")
        ml.operation = "MULTIPLY"
        ml.use_clamp = True
        ml.inputs[1].default_value = rough
        nt.links.new(rg.outputs["Color"], ml.inputs[0])
        nt.links.new(ml.outputs[0], b.inputs["Roughness"])
    else:
        b.inputs["Roughness"].default_value = min(1.0, 0.5 * rough)
    mt = img("metal") if metal is None else None
    if mt:
        nt.links.new(mt.outputs["Color"], b.inputs["Metallic"])
    else:
        b.inputs["Metallic"].default_value = float(metal or 0.0)
    dp = img("disp")
    if dp and bump:
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        bp.inputs["Distance"].default_value = bump_dist if bump_dist is not None else 0.02 * scale
        nt.links.new(dp.outputs["Color"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    if alpha < 1.0:
        b.inputs["Alpha"].default_value = alpha
        for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
            try:
                setattr(m, attr, val)
            except (AttributeError, TypeError):
                pass
    m["pbr"] = name
    return m


def wear(m, scratches=0.35, dust=0.0, scale=1.0, dust_color=(0.42, 0.38, 0.32), coords="Object"):
    """Kisi bhi material pe (pbr ya mat) edge-less procedural wear: patli scratches (roughness upar + halki chamak) +
    dust upar wali (world +Z) surfaces pe. Eevee-safe (koi Pointiness/Bevel nahi)."""
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (18.0 / scale, 1.5 / scale, 18.0 / scale)      # lambi patli streaks
    nt.links.new(tc.outputs[coords], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 4.0
    nz.inputs["Roughness"].default_value = 0.7
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    gt = nt.nodes.new("ShaderNodeMapRange")
    gt.inputs["From Min"].default_value, gt.inputs["From Max"].default_value = 0.62, 0.70
    gt.inputs["To Min"].default_value, gt.inputs["To Max"].default_value = 0.0, scratches
    nt.links.new(nz.outputs["Fac"], gt.inputs["Value"])
    # roughness += mask
    cur = b.inputs["Roughness"]
    add = nt.nodes.new("ShaderNodeMath")
    add.operation = "ADD"
    add.use_clamp = True
    if cur.is_linked:
        src = cur.links[0].from_socket
        nt.links.remove(cur.links[0])
        nt.links.new(src, add.inputs[0])
    else:
        add.inputs[0].default_value = cur.default_value
    nt.links.new(gt.outputs["Result"], add.inputs[1])
    nt.links.new(add.outputs[0], cur)
    # base colour: scratches lighten, dust mix
    bc = b.inputs["Base Color"]
    src = bc.links[0].from_socket if bc.is_linked else None
    base_val = tuple(bc.default_value)
    if bc.is_linked:
        nt.links.remove(bc.links[0])
    lt = nt.nodes.new("ShaderNodeMix")
    lt.data_type = "RGBA"
    lt.blend_type = "MIX"
    lt.inputs[7].default_value = (0.85, 0.85, 0.85, 1.0)
    if src:
        nt.links.new(src, lt.inputs[6])
    else:
        lt.inputs[6].default_value = base_val
    f1 = nt.nodes.new("ShaderNodeMath")
    f1.operation = "MULTIPLY"
    f1.inputs[1].default_value = 0.6
    nt.links.new(gt.outputs["Result"], f1.inputs[0])
    nt.links.new(f1.outputs[0], lt.inputs["Factor"])
    last = lt.outputs[2]
    if dust > 0:
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(geo.outputs["Normal"], sep.inputs[0])
        up = nt.nodes.new("ShaderNodeMapRange")
        up.inputs["From Min"].default_value, up.inputs["From Max"].default_value = 0.3, 0.95
        up.inputs["To Min"].default_value, up.inputs["To Max"].default_value = 0.0, dust
        nt.links.new(sep.outputs["Z"], up.inputs["Value"])
        nz2 = nt.nodes.new("ShaderNodeTexNoise")
        nz2.inputs["Scale"].default_value = 6.0 / scale
        nz2.inputs["Detail"].default_value = 3.0
        nt.links.new(tc.outputs[coords], nz2.inputs["Vector"])
        dm = nt.nodes.new("ShaderNodeMath")
        dm.operation = "MULTIPLY"
        nt.links.new(up.outputs["Result"], dm.inputs[0])
        nt.links.new(nz2.outputs["Fac"], dm.inputs[1])
        dmix = nt.nodes.new("ShaderNodeMix")
        dmix.data_type = "RGBA"
        dmix.blend_type = "MIX"
        dmix.inputs[7].default_value = (*dust_color, 1.0)
        nt.links.new(last, dmix.inputs[6])
        nt.links.new(dm.outputs[0], dmix.inputs["Factor"])
        last = dmix.outputs[2]
        # dust = rough
        add2 = nt.nodes.new("ShaderNodeMath")
        add2.operation = "ADD"
        add2.use_clamp = True
        nt.links.new(add.outputs[0], add2.inputs[0])
        nt.links.new(dm.outputs[0], add2.inputs[1])
        nt.links.new(add2.outputs[0], cur)
    nt.links.new(last, bc)
    return m


BASE_SOCKET = {}   # material name -> socket jo asli base colour rakhta hai (detail() ke baad Mix node ka input 6)


def _set_base(m, node, idx):
    BASE_SOCKET[m.name] = node.inputs[idx]
    m["_base"] = f"{node.name}|{idx}"


def base_socket(m):
    """Base colour wala socket: detail()/pbr() ke baad BSDF ka Base Color linked hota hai, key Mix node pe lagti hai.
    Scene cache se load hui material pe prop `_base` se dobara milta hai."""
    sk = BASE_SOCKET.get(m.name)
    if sk is None and m.get("_base"):
        nn, _, idx = str(m["_base"]).rpartition("|")
        nd = m.node_tree.nodes.get(nn)
        if nd is not None:
            sk = BASE_SOCKET[m.name] = nd.inputs[int(idx)]
    return sk or bsdf(m).inputs["Base Color"]


def detail(m, scale=0.3, color_var=0.12, rough_var=0.25, bump=0.0, coords="Object"):
    """Procedural noise: halka color patch + roughness variation (+ bump). Returns Mapping node (animate ke liye)."""
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale, scale, scale)
    nt.links.new(tc.outputs[coords], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 7.0
    nz.inputs["Roughness"].default_value = 0.6
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    base = tuple(b.inputs["Base Color"].default_value)
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.3, 0.7
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1 - color_var, 1 + color_var
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    mx.inputs["Factor"].default_value = 1.0
    mx.inputs[6].default_value = base
    _set_base(m, mx, 6)
    nt.links.new(mr.outputs["Result"], mx.inputs[7])
    nt.links.new(mx.outputs[2], b.inputs["Base Color"])
    rough = b.inputs["Roughness"].default_value
    rr = nt.nodes.new("ShaderNodeMapRange")
    rr.inputs["From Min"].default_value, rr.inputs["From Max"].default_value = 0.3, 0.7
    rr.inputs["To Min"].default_value = max(0.02, rough - rough_var)
    rr.inputs["To Max"].default_value = min(1.0, rough + rough_var)
    nt.links.new(nz.outputs["Fac"], rr.inputs["Value"])
    nt.links.new(rr.outputs["Result"], b.inputs["Roughness"])
    if bump:
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        bp.inputs["Distance"].default_value = 0.3
        nt.links.new(nz.outputs["Fac"], bp.inputs["Height"])
        nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    return mp


def windows(m, size=1.0, dark=0.8, glow=(1.0, 0.78, 0.45), lit=0.52, snap=True):
    """Building: checker windows; Emission Strength badhao to sirf (random) windows jalein.
    snap=True: har window cell poori jalti/bujhti hai (white noise per cell), dhabbe nahi."""
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    ck = nt.nodes.new("ShaderNodeTexChecker")
    ck.inputs["Scale"].default_value = 1.0 / size
    nt.links.new(tc.outputs["Object"], ck.inputs["Vector"])
    base = tuple(b.inputs["Base Color"].default_value)
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.inputs[6].default_value = base
    mx.inputs[7].default_value = (base[0] * dark, base[1] * dark, base[2] * dark, 1.0)
    nt.links.new(ck.outputs["Fac"], mx.inputs["Factor"])
    nt.links.new(mx.outputs[2], b.inputs["Base Color"])
    if snap:
        sn = nt.nodes.new("ShaderNodeVectorMath")
        sn.operation = "SNAP"
        sn.inputs[1].default_value = (size, size, size)
        nt.links.new(tc.outputs["Object"], sn.inputs[0])
        nz = nt.nodes.new("ShaderNodeTexWhiteNoise")
        nz.noise_dimensions = "3D"
        nt.links.new(sn.outputs["Vector"], nz.inputs["Vector"])
        src = nz.outputs["Value"]
    else:
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 0.6
        nz.inputs["Detail"].default_value = 1.0
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        src = nz.outputs["Fac"]
    gt = nt.nodes.new("ShaderNodeMath")
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = lit
    nt.links.new(src, gt.inputs[0])
    ml = nt.nodes.new("ShaderNodeMath")
    ml.operation = "MULTIPLY"
    nt.links.new(ck.outputs["Fac"], ml.inputs[0])
    nt.links.new(gt.outputs[0], ml.inputs[1])
    em = nt.nodes.new("ShaderNodeMix")
    em.data_type = "RGBA"
    em.inputs[6].default_value = (0, 0, 0, 1)
    em.inputs[7].default_value = (*glow, 1.0)
    nt.links.new(ml.outputs[0], em.inputs["Factor"])
    nt.links.new(em.outputs[2], b.inputs["Emission Color"])


def emit_key(m, strength, frame, color=None):
    b = bsdf(m)
    if color is not None:
        b.inputs["Emission Color"].default_value = (*color, 1.0)
        b.inputs["Emission Color"].keyframe_insert("default_value", frame=frame)
    b.inputs["Emission Strength"].default_value = strength
    b.inputs["Emission Strength"].keyframe_insert("default_value", frame=frame)


def color_key(m, color, frame):
    sock = base_socket(m)
    sock.default_value = (*color, 1.0)
    sock.keyframe_insert("default_value", frame=frame)


def mat_reset(mats, emit=0.0):
    for m in mats:
        if m.node_tree.animation_data:
            m.node_tree.animation_data_clear()
        bsdf(m).inputs["Emission Strength"].default_value = emit


# ----------------------------------------------------------------------------- geometry (bmesh, koi bpy.ops nahi)
# Pehle har primitive bpy.ops se banta tha: select_all + transform_apply har object pe = O(N) per call -> 5k objects me
# 30-50 min build. Ab bmesh + data API: koi depsgraph update nahi, build seconds me. Signatures same.
import bmesh  # noqa: E402

SHARP_ANGLE = math.radians(42)   # smooth mesh me is angle se tez edges sharp (cylinder caps, cone base): 4.1+ bina modifier


def _bm_obj(name, bm, material=None, loc=(0, 0, 0), rot=(0, 0, 0), smooth=False, bevel=0.0, sharp=True):
    if smooth and sharp:
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > SHARP_ANGLE:
                e.smooth = False
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = rot
    if material:
        me.materials.append(material)
    if bevel > 0:
        md = o.modifiers.new("Bevel", "BEVEL")
        md.width = bevel
        md.segments = 2
        md.limit_method = "ANGLE"
    return o


def _new(o, name, material, bevel=0.0):
    o.name = name
    if material:
        o.data.materials.append(material)
    if bevel > 0:
        md = o.modifiers.new("Bevel", "BEVEL")
        md.width = bevel
        md.segments = 2
        md.limit_method = "ANGLE"
    return o


def shade_smooth(o, smooth=True, sharp=True):
    """Mesh faces smooth (+ tez edges sharp) bina bpy.ops."""
    me = o.data
    me.polygons.foreach_set("use_smooth", [smooth] * len(me.polygons))
    if smooth and sharp:
        bm = bmesh.new()
        bm.from_mesh(me)
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > SHARP_ANGLE:
                e.smooth = False
        bm.to_mesh(me)
        bm.free()
    me.update()
    return o


def box(name, size, loc, material=None, bevel=0.0, rot=(0, 0, 0)):
    bm = bmesh.new()
    r = bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=size, verts=r["verts"])
    return _bm_obj(name, bm, material, loc, rot, bevel=bevel)


def set_origin(o, where):
    """Origin world point `where` pe (mesh verts shift), bina cursor/bpy.ops. Parent se pehle call karo."""
    where = Vector(where)
    mw = o.matrix_world
    d_world = where - mw.translation
    d_local = mw.to_3x3().inverted() @ d_world
    me = o.data
    co = [0.0] * (len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    for i in range(0, len(co), 3):
        co[i] -= d_local.x
        co[i + 1] -= d_local.y
        co[i + 2] -= d_local.z
    me.vertices.foreach_set("co", co)
    me.update()
    if o.parent:
        o.matrix_world = Matrix.Translation(d_world) @ mw
    else:
        o.location = o.location + d_world
    return o


def box_base(name, size, base, material=None, bevel=0.0):
    o = box(name, size, (base[0], base[1], base[2] + size[2] / 2), material, bevel)
    return set_origin(o, base)


def cylinder(name, r, depth, loc, rot=(0, 0, 0), material=None, verts=16, smooth=True):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r, radius2=r, depth=depth)
    return _bm_obj(name, bm, material, loc, rot, smooth=smooth)


def cone(name, r1, r2, depth, loc, rot=(0, 0, 0), material=None, verts=16):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r1, radius2=max(r2, 0.0), depth=depth)
    return _bm_obj(name, bm, material, loc, rot, smooth=False)


def sphere(name, r, loc, material=None, seg=16):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=max(seg // 2, 6), radius=r)
    return _bm_obj(name, bm, material, loc, (0, 0, 0), smooth=True, sharp=False)


def torus(name, R_, r_, loc, rot=(0, 0, 0), material=None, seg=24):
    bm = bmesh.new()
    minor = 8
    ring = []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        ca, sa = math.cos(a), math.sin(a)
        row = []
        for j in range(minor):
            b = 2 * math.pi * j / minor
            x = (R_ + r_ * math.cos(b))
            row.append(bm.verts.new((x * ca, x * sa, r_ * math.sin(b))))
        ring.append(row)
    for i in range(seg):
        for j in range(minor):
            a0, a1 = ring[i][j], ring[i][(j + 1) % minor]
            b0, b1 = ring[(i + 1) % seg][j], ring[(i + 1) % seg][(j + 1) % minor]
            bm.faces.new((a0, b0, b1, a1))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _bm_obj(name, bm, material, loc, rot, smooth=True, sharp=False)


def plane(name, size, loc, material=None, rot=(0, 0, 0)):
    bm = bmesh.new()
    hx, hy = size[0] / 2, size[1] / 2
    vs = [bm.verts.new(p) for p in ((-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0))]
    bm.faces.new(vs)
    return _bm_obj(name, bm, material, loc, rot)


def unit_cyl(name, r, material, verts=10):
    """Cylinder z 0..1 (origin bottom): seg_set() se do points ke beech."""
    o = cylinder(name, r, 1.0, (0, 0, 0.5), material=material, verts=verts)
    return set_origin(o, (0, 0, 0))


def seg_set(o, p0, p1, frame=None):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    L = max(d.length, 1e-4)
    o.location = p0
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    o.scale = (1, 1, L)
    if frame is not None:
        o.keyframe_insert("location", frame=frame)
        o.keyframe_insert("rotation_euler", frame=frame)
        o.keyframe_insert("scale", frame=frame)


def join(objs, name):
    """Objects ek mesh me (pehle wale ke transform/modifiers/parent rahte hain), baaki delete. bpy.ops.join ke barabar."""
    base = objs[0]
    mats = []
    for o in objs:
        for m in o.data.materials:
            if m is not None and m not in mats:
                mats.append(m)
    inv = base.matrix_world.inverted()
    bm = bmesh.new()
    for o in objs:
        me = o.data
        idx = [mats.index(m) if m is not None else 0 for m in me.materials] or [0]
        tmp = bmesh.new()
        tmp.from_mesh(me)
        bmesh.ops.transform(tmp, matrix=inv @ o.matrix_world, verts=tmp.verts[:])
        for f in tmp.faces:
            f.material_index = idx[f.material_index] if f.material_index < len(idx) else 0
        tme = bpy.data.meshes.new("_join_tmp")
        tmp.to_mesh(tme)
        tmp.free()
        bm.from_mesh(tme)
        bpy.data.meshes.remove(tme)
    me_new = bpy.data.meshes.new(name)
    bm.to_mesh(me_new)
    bm.free()
    for m in mats:
        me_new.materials.append(m)
    old = base.data
    base.data = me_new
    if old.users == 0:
        bpy.data.meshes.remove(old)
    for o in objs[1:]:
        od = o.data
        bpy.data.objects.remove(o)
        if od and od.users == 0:
            bpy.data.meshes.remove(od)
    base.name = name
    return base


def arrow(name, material, r=1.0):
    shaft = cylinder(name + "_s", r, 0.70, (0, 0, 0.35), material=material, verts=16)
    head = cone(name + "_h", r * 2.4, 0, 0.30, (0, 0, 0.85), material=material, verts=24)
    o = join([shaft, head], name)
    return set_origin(o, (0, 0, 0))


def text3d(name, body, size, loc, rot, material, align="CENTER"):
    cu = bpy.data.curves.new(name, "FONT")
    o = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = rot
    o.data.body = body
    o.data.size = size
    o.data.extrude = size * 0.05
    o.data.align_x = align
    o.data.align_y = "CENTER"
    try:
        o.visible_shadow = False
    except AttributeError:
        pass
    return _new(o, name, material)


def face_cam(o, cam_loc):
    d = Vector(cam_loc) - o.location
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()


def person(name, loc, shirt, skin, scale=1.0, hat=None):
    """Capsule aadmi (body + head), origin paon pe."""
    b = cylinder(name + "_b", 0.26 * scale, 1.15 * scale, (0, 0, 0.58 * scale), material=shirt, verts=10)
    h = sphere(name + "_h", 0.21 * scale, (0, 0, 1.38 * scale), skin, seg=10)
    parts = [b, h]
    if hat:
        hh = sphere(name + "_hat", 0.24 * scale, (0, 0, 1.46 * scale), hat, seg=10)
        hh.scale = (1, 1, 0.7)
        parts.append(hh)
    o = join(parts, name)
    set_origin(o, (0, 0, 0))
    o.location = loc
    return o


def poly_mesh(name, pts, material, extrude=0.0):
    """XY polygon (list of (x, y)) -> flat mesh (optionally extruded)."""
    import bmesh
    bm = bmesh.new()
    verts = [bm.verts.new((x, y, 0.0)) for x, y in pts]
    bm.faces.new(verts)
    bm.faces.ensure_lookup_table()
    if extrude:
        r = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
        up = [v for v in r["geom"] if isinstance(v, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, vec=(0, 0, extrude), verts=up)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    return o


def ribbon(name, pts, width, z, material, closed=True, thick=0.0):
    """Polyline (x, y) -> ek flat strip mesh (bmesh, koi bpy.ops nahi): hazaron points wali outline ke liye tez.
    Upar se dekhne pe cylinder jaisi dikhti hai; thick > 0 to box jaisi (extrude)."""
    import bmesh
    bm = bmesh.new()
    n = len(pts)
    P = [Vector((x, y, z)) for x, y in pts]
    left, right = [], []
    for i in range(n):
        a = P[i - 1] if (closed or i > 0) else P[i]
        b = P[(i + 1) % n] if (closed or i < n - 1) else P[i]
        d = (b - a)
        d.z = 0
        if d.length < 1e-6:
            d = Vector((1, 0, 0))
        nrm = Vector((-d.y, d.x, 0)).normalized() * (width / 2)
        left.append(bm.verts.new(P[i] + nrm))
        right.append(bm.verts.new(P[i] - nrm))
    segs = n if closed else n - 1
    faces = []
    for i in range(segs):
        j = (i + 1) % n
        faces.append(bm.faces.new((left[i], right[i], right[j], left[j])))
    if thick:
        r = bmesh.ops.extrude_face_region(bm, geom=faces)
        up = [v for v in r["geom"] if isinstance(v, bmesh.types.BMVert)]
        bmesh.ops.translate(bm, vec=(0, 0, thick), verts=up)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    return o


def look_at(obj, target):
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


# ----------------------------------------------------------------------------- anim helpers
def key_hide(o, frame, hidden):
    if not hidden and o.get("_hidden"):
        return                       # hidden cutters kabhi unhide nahi (render me safed disc/blob)
    o.hide_render = hidden
    o.hide_viewport = hidden
    o.keyframe_insert("hide_render", frame=frame)
    o.keyframe_insert("hide_viewport", frame=frame)


def set_vis(objs, hidden):
    for o in objs:
        if not hidden and o.get("_hidden"):
            continue
        o.hide_render = hidden
        o.hide_viewport = hidden


def clear_anim(objs):
    for o in objs:
        if o.animation_data:
            o.animation_data_clear()
        if getattr(o, "data", None) is not None and getattr(o.data, "animation_data", None):
            o.data.animation_data_clear()


def ease(t):
    t = min(max(t, 0.0), 1.0)
    return t * t * (3 - 2 * t)


def ease_out_back(t):
    t = min(max(t, 0.0), 1.0)
    s = 1.3
    return 1 + (s + 1) * (t - 1) ** 3 + s * (t - 1) ** 2


def key_scale(o, frame, s):
    o.scale = s if isinstance(s, tuple) else (s, s, s)
    o.keyframe_insert("scale", frame=frame)


def key_loc(o, frame, loc):
    o.location = loc
    o.keyframe_insert("location", frame=frame)


def key_rot(o, frame, rot):
    o.rotation_euler = rot
    o.keyframe_insert("rotation_euler", frame=frame)


def linear(o):
    act = o.animation_data.action if o.animation_data else None
    if not act:
        return
    fcs = []
    if hasattr(act, "fcurves"):
        fcs = list(act.fcurves)
    else:
        try:
            for layer in act.layers:
                for strip in layer.strips:
                    for slot in act.slots:
                        cb = strip.channelbag(slot)
                        if cb:
                            fcs += list(cb.fcurves)
        except Exception:  # noqa: BLE001
            pass
    for fc in fcs:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


# ----------------------------------------------------------------------------- camera
def _camera():
    global cam
    cd = bpy.data.cameras.new("Camera")
    cam = bpy.data.objects.new("Camera", cd)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    cam.data.sensor_fit = "VERTICAL"
    cam.data.sensor_height = 36
    cam.data.lens = 35
    cam.data.clip_end = 8000
    cam.data.dof.use_dof = False


def cam_path(frames, loc0, loc1, tgt0, tgt1, lens=35, sway=0.0, lens1=None, dof=None, ease_fn=None, start=1):
    """Per-frame eased camera move for frames start..start+frames-1. dof=(focus_dist, fstop). sway = halka handheld."""
    ease_fn = ease_fn or ease
    cam.data.dof.use_dof = bool(dof)
    if dof:
        cam.data.dof.focus_distance, cam.data.dof.aperture_fstop = dof
        cam.data.dof.keyframe_insert("focus_distance", frame=start)
    for f in range(start, start + frames):
        u = ease_fn((f - start) / max(frames - 1, 1))
        t = (f - 1) / FPS
        loc = Vector(loc0).lerp(Vector(loc1), u)
        if sway:
            loc += Vector((sway * math.sin(t * 1.3), sway * math.sin(t * 1.9), sway * 0.6 * math.sin(t * 1.1)))
        cam.location = loc
        look_at(cam, Vector(tgt0).lerp(Vector(tgt1), u))
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
        cam.data.lens = lens + ((lens1 - lens) * u if lens1 else 0)
        cam.data.keyframe_insert("lens", frame=f)


# ----------------------------------------------------------------------------- scene groups (har shot apni duniya)
class Group:
    """Ek shot ki saari cheezein (objects + lights + materials jo glow karte hain). Render me sirf wahi dikhe."""

    def __init__(self, name, origin=(0, 0, 0)):
        self.name = name
        self.origin = Vector(origin)
        self.objs: list = []
        self.mats: list = []

    def add(self, *objs):
        for o in objs:
            for x in (list(o) if isinstance(o, (list, tuple)) else [o]):
                self.objs.append(x)
                try:
                    x["_grp"] = self.name
                except (TypeError, AttributeError):
                    pass
        return objs[0] if len(objs) == 1 and not isinstance(objs[0], (list, tuple)) else objs

    def hide(self, hidden=True):
        set_vis(self.objs, hidden)


GROUPS: list[Group] = []


def group(name, origin=(0, 0, 0)):
    g = Group(name, origin)
    GROUPS.append(g)
    return g


def show_only(g):
    for other in GROUPS:
        other.hide(other is not g)


# ----------------------------------------------------------------------------- render loop
def _qc(path, name, f):
    """Still ka exposure check: clipped % (>0.98) + mean luminance + dark % (<0.02). Warning jab blown ya kaala ho."""
    try:
        import numpy as np
        im = bpy.data.images.load(path, check_existing=False)
        px = np.empty(len(im.pixels), dtype=np.float32)
        im.pixels.foreach_get(px)
        bpy.data.images.remove(im)
        rgb = px.reshape(-1, 4)[:, :3]
        lum = rgb @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        clip = float((lum > 0.98).mean() * 100)
        dark = float((lum < 0.02).mean() * 100)
        flag = "  <-- BLOWN" if clip > 6 else ("  <-- KAALA" if dark > 45 else "")
        print(f"[qc] {name} f{f}: clip {clip:.1f}%  dark {dark:.1f}%  mean {float(lum.mean()):.2f}{flag}", flush=True)
    except Exception as e:  # noqa: BLE001
        print("[qc] skip:", e, flush=True)


# ----------------------------------------------------------------------------- shot options + QC
def _shot_entry(v):
    """SHOTS value: (frames, fn) ya (frames, fn, {opts}). opts: samples, mb (bool), zone ('top'|'bottom'|None), lint (bool)."""
    n, fn = int(v[0]), v[1]
    opts = dict(v[2]) if len(v) > 2 and v[2] else {}
    return n, fn, opts


def _qc_frames(fdir, name, n):
    """Final render ke baad 3 frames ka exposure QC (blown/kaala render encode se pehle pakdo)."""
    for f in (1, max(1, n // 2), n):
        pth = fdir / f"f_{f:04d}.png"
        if pth.exists():
            _qc(str(pth), name, f)


# ----------------------------------------------------------------------------- lint (render se pehle galtiyan)
LINT_HOOKS = []          # fn(shot_name, frame, opts) -> list[str]; assets.py apne hooks register karta hai (rest check)
LINT_LOG = []


def _warn(msg):
    LINT_LOG.append(msg)
    print("[lint] " + msg, flush=True)


def _ndc(world_pt):
    from bpy_extras.object_utils import world_to_camera_view
    v = world_to_camera_view(scene, cam, Vector(world_pt))
    return v.x, v.y, v.z


def _world_bbox(o, ev=None):
    ev = ev or o
    mw = ev.matrix_world
    return [mw @ Vector(c) for c in ev.bound_box]


def _is_volume(o):
    for m in o.data.materials if getattr(o.data, "materials", None) else []:
        if m and m.use_nodes and any(nd.type == "VOLUME_PRINCIPLED" or nd.bl_idname == "ShaderNodeVolumePrincipled" for nd in m.node_tree.nodes):
            return True
    return False


def lint_camera(name, f, opts):
    """Camera kisi mesh ke andar / chhoo raha? (planes, volumes, _nolint skip)."""
    out = []
    dg = bpy.context.evaluated_depsgraph_get()
    cl = cam.matrix_world.translation
    for o in scene.objects:
        if o.type != "MESH" or o.get("_nolint") or o.get("_tag"):
            continue
        ev = o.evaluated_get(dg)
        if ev.hide_render or min(ev.dimensions) < 0.012 or _is_volume(o):
            continue
        bb = _world_bbox(o, ev)
        xs, ys, zs = [v.x for v in bb], [v.y for v in bb], [v.z for v in bb]
        if not (min(xs) - 0.05 <= cl.x <= max(xs) + 0.05 and min(ys) - 0.05 <= cl.y <= max(ys) + 0.05 and min(zs) - 0.05 <= cl.z <= max(zs) + 0.05):
            continue
        inv = ev.matrix_world.inverted()
        lc = inv @ cl
        try:
            ok, loc, nrm, idx = ev.closest_point_on_mesh(lc, distance=1.0)
        except (RuntimeError, TypeError):
            ok = False
        if ok:
            d = (ev.matrix_world @ loc - cl).length
            if d < 0.03:
                out.append(f"{name} f{f}: camera '{o.name}' ko chhoo raha hai (d={d * 100:.1f} cm)")
                continue
        # parity sirf closed mesh pe (open shell/backdrop pe galat): ek baar check, prop me cache
        if o.get("_open") is None:
            try:
                import bmesh as _bm
                bm = _bm.new()
                bm.from_mesh(o.data)
                o["_open"] = 1 if any(len(e.link_faces) != 2 for e in bm.edges) else 0
                bm.free()
            except Exception:  # noqa: BLE001
                o["_open"] = 1
        if o.get("_open"):
            continue
        # parity: +X local ray hits
        hits, org, dirn = 0, lc.copy(), Vector((1, 0, 0))
        for _ in range(64):
            ok, loc, nrm, idx = ev.ray_cast(org, dirn)
            if not ok:
                break
            hits += 1
            org = loc + dirn * 1e-4
        if hits % 2 == 1:
            out.append(f"{name} f{f}: camera '{o.name}' ke ANDAR hai ({tuple(round(v, 2) for v in cl)})")
    return out


def lint_tags(name, f, opts):
    """Tags/3D text frame ke bahar ya caption zone me? (ek tag ke saare kids ka union)."""
    out = []
    dg = bpy.context.evaluated_depsgraph_get()
    zone = opts.get("zone")
    acc = {}
    tag_labels = set()
    for o in scene.objects:
        if not (o.get("_tag") or o.type == "FONT") or o.get("_nolint") or o.get("_brand"):
            continue
        ev = o.evaluated_get(dg)
        if ev.hide_render or o.type not in ("MESH", "FONT"):
            continue
        pts = [_ndc(v) for v in _world_bbox(o, ev)]
        if any(z <= 0 for _, _, z in pts):
            continue
        label = o.get("_tag") or o.name
        if o.get("_tag"):
            tag_labels.add(label)
        xs, ys = acc.setdefault(label, ([], []))
        xs += [x for x, _, _ in pts]
        ys += [y for _, y, _ in pts]
    for label, (xs, ys) in acc.items():
        fully_out = max(xs) < 0 or min(xs) > 1 or max(ys) < 0 or min(ys) > 1
        cut = min(xs) < 0.02 or max(xs) > 0.98 or min(ys) < 0.03 or max(ys) > 0.97
        if fully_out and label in tag_labels:
            out.append(f"{name} f{f}: tag '{label}' dikh raha hai par frame ke bahar (x {min(xs):.2f}..{max(xs):.2f}, y {min(ys):.2f}..{max(ys):.2f})")
        elif cut and not fully_out:
            out.append(f"{name} f{f}: '{label}' frame ke kinare kat raha hai (x {min(xs):.2f}..{max(xs):.2f}, y {min(ys):.2f}..{max(ys):.2f})")
        elif zone == "top" and max(ys) > 0.72:
            out.append(f"{name} f{f}: tag '{label}' {{top}} caption zone me (y max {max(ys):.2f})")
        elif zone == "bottom" and min(ys) < 0.22:
            out.append(f"{name} f{f}: tag '{label}' {{bottom}} caption zone me (y min {min(ys):.2f})")
        if label in tag_labels and (max(ys) - min(ys)) * 1920 < 30:
            out.append(f"{name} f{f}: tag '{label}' bahut chhota ({(max(ys) - min(ys)) * 1920:.0f} px oonchai, phone pe nahi padhega)")
    return out


def _cam_sweep(name, n, opts, force_all=False):
    """Camera lint HAR frame pe (sirf camera: sasta, ~0.1 s/frame). Render me --range ke frames hi; stills me --sweep se poora shot.
    Wajah: pick frames (1, n/2, n-2) pe OHE mast camera se guzarna (1-2 frame dark) pakda nahi gaya tha."""
    if "--nosweep" in argv:
        return 0
    a, b = 1, n
    if not force_all and arg("--range"):
        a, b = [int(x) for x in arg("--range").split(",")]
        a, b = max(1, a), min(n, b)
    t0 = time.time()
    hits = 0
    for f in range(a, b + 1):
        scene.frame_set(f)
        bpy.context.view_layer.update()
        for m in lint_camera(name, f, opts):
            _warn(m)
            hits += 1
    print(f"[lint] camera sweep {name} f{a}-{b}: {hits} hit(s) ({time.time() - t0:.0f}s)", flush=True)
    return hits


BRAND_SEEN = {}          # shot -> sabse bada naam (px chaudai, 1080 frame) pick frames pe


def _brand_scan(name):
    """Brand naam (objects jinpe `_brand`) is frame me kitna chauda dikh raha hai (occlusion nahi dekhta)."""
    dg = bpy.context.evaluated_depsgraph_get()
    best = BRAND_SEEN.get(name, 0.0)
    for o in scene.objects:
        if not o.get("_brand") or o.type != "FONT":
            continue
        ev = o.evaluated_get(dg)
        if ev.hide_render:
            continue
        pts = [_ndc(v) for v in _world_bbox(o, ev)]
        if any(z <= 0 for _, _, z in pts):
            continue
        xs = [x for x, _, _ in pts]
        ys = [y for _, y, _ in pts]
        if min(xs) < 0.02 or max(xs) > 0.98 or min(ys) < 0.03 or max(ys) > 0.97:
            continue
        best = max(best, (max(xs) - min(xs)) * 1080.0)
    BRAND_SEEN[name] = best


def lint_frame(name, f, opts):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    _brand_scan(name)
    msgs = lint_camera(name, f, opts) + lint_tags(name, f, opts)
    for hook in LINT_HOOKS:
        try:
            msgs += hook(name, f, opts) or []
        except Exception as e:  # noqa: BLE001
            msgs.append(f"{name} f{f}: lint hook {hook.__name__} fail: {e}")
    for m in msgs:
        _warn(m)
    return msgs


# ----------------------------------------------------------------------------- timing (voice-first frames)
def timing(slug, part, margin=0.4, default=150):
    """studio ka timing JSON (sims/explain/timing/<slug>_pNN.json, `studio timing`/`studio sim` likhta hai) ->
    {shot_index: frames}. frames = ceil((voice + gap + pause + margin) * FPS). File na ho to default."""
    import json
    pth = ROOT / "sims" / "explain" / "timing" / f"{slug}_p{int(part):02d}.json"
    if not pth.exists():
        print(f"[ex] timing file nahi: {pth.name} (default {default} frames)", flush=True)
        return _Timing({}, default, margin)
    d = json.loads(pth.read_text(encoding="utf-8"))
    out = {}
    for sh in d.get("shots", []):
        out[int(sh["i"])] = max(24, int(math.ceil((float(sh["sec"]) + margin) * FPS)))
    print(f"[ex] timing {pth.name}: " + ", ".join(f"{k}:{v}" for k, v in sorted(out.items())), flush=True)
    return _Timing(out, default, margin)


class _Timing(dict):
    def __init__(self, d, default, margin):
        super().__init__(d)
        self.default = default
        self.margin = margin

    def __missing__(self, k):
        print(f"[ex] timing: shot {k} nahi mila, default {self.default}", flush=True)
        return self.default


# ----------------------------------------------------------------------------- camera presets
def _sph(tgt, d, az, el):
    az, el = math.radians(az), math.radians(el)
    return Vector(tgt) + Vector((d * math.cos(el) * math.sin(az), -d * math.cos(el) * math.cos(az), d * math.sin(el)))


def cam_fn(frames, loc_fn, tgt_fn, lens=35, lens1=None, dof=None, dof1=None, start=1, ease_fn=None, sway=0.0):
    """Generic per-frame camera: loc_fn(u)/tgt_fn(u) u=0..1 (eased). dof=(focus_dist, fstop) -> dof1 tak lerp."""
    ease_fn = ease_fn or ease
    cam.data.dof.use_dof = bool(dof)
    prev = None
    for f in range(start, start + frames):
        u = ease_fn((f - start) / max(frames - 1, 1))
        t = (f - 1) / FPS
        loc = Vector(loc_fn(u))
        if sway:
            loc += Vector((sway * math.sin(t * 1.3), sway * math.sin(t * 1.9), sway * 0.6 * math.sin(t * 1.1)))
        cam.location = loc
        # euler pichhle frame ke saath lagataar (warna +179 -> -181 ka wrap: motion blur ke subframe me camera poora ghoom jaata hai = ek smear frame)
        q = (Vector(tgt_fn(u)) - loc).to_track_quat("-Z", "Y")
        prev = q.to_euler("XYZ", prev) if prev is not None else q.to_euler("XYZ")
        cam.rotation_euler = prev
        cam.keyframe_insert("location", frame=f)
        cam.keyframe_insert("rotation_euler", frame=f)
        cam.data.lens = lens + ((lens1 - lens) * u if lens1 else 0)
        cam.data.keyframe_insert("lens", frame=f)
        if dof:
            d1 = dof1 or dof
            cam.data.dof.focus_distance = dof[0] + (d1[0] - dof[0]) * u
            cam.data.dof.aperture_fstop = dof[1] + (d1[1] - dof[1]) * u
            cam.data.dof.keyframe_insert("focus_distance", frame=f)
            cam.data.dof.keyframe_insert("aperture_fstop", frame=f)


def cam_push(frames, tgt, d0, d1, az=-35, el=12, lens=35, lens1=None, dof=None, dof1=None, start=1, tgt1=None, sway=0.0):
    """Dolly in/out: target ki taraf d0 -> d1 (m), az deg (0 = -y se dekhna, +ve = right), el deg upar."""
    t0, t1 = Vector(tgt), Vector(tgt1 or tgt)
    return cam_fn(frames, lambda u: _sph(t0.lerp(t1, u), d0 + (d1 - d0) * u, az, el), lambda u: t0.lerp(t1, u),
                  lens, lens1, dof, dof1, start, sway=sway)


def cam_orbit(frames, tgt, d, az0, az1, el=12, el1=None, lens=35, lens1=None, dof=None, dof1=None, start=1, sway=0.0):
    """Arc around target: azimuth az0 -> az1 deg, elevation el -> el1."""
    t = Vector(tgt)
    e1 = el if el1 is None else el1
    return cam_fn(frames, lambda u: _sph(t, d, az0 + (az1 - az0) * u, el + (e1 - el) * u), lambda u: t,
                  lens, lens1, dof, dof1, start, sway=sway)


def cam_rise(frames, tgt, d, az, el0, el1, lens=35, lens1=None, dof=None, dof1=None, start=1, tgt1=None):
    """Crane: elevation el0 -> el1 (aur optional target shift)."""
    t0, t1 = Vector(tgt), Vector(tgt1 or tgt)
    return cam_fn(frames, lambda u: _sph(t0.lerp(t1, u), d, az, el0 + (el1 - el0) * u), lambda u: t0.lerp(t1, u),
                  lens, lens1, dof, dof1, start)


def cam_rack(frames, loc, tgt, lens, focus0, focus1, fstop=2.8, start=1, hold=0.25):
    """Static camera, focus pull focus0 -> focus1 (m), pehle `hold` hissa ruk ke."""
    def e(u):
        return ease(max(0.0, (u - hold) / (1 - hold)))
    return cam_fn(frames, lambda u: Vector(loc), lambda u: Vector(tgt), lens, None, (focus0, fstop), (focus1, fstop), start, ease_fn=e)


def cam_hold(frames, loc, tgt, lens=35, dof=None, start=1, drift=0.0):
    """Locked-off shot (optional halka drift)."""
    return cam_fn(frames, lambda u: Vector(loc) + Vector((drift * u, 0, drift * 0.3 * u)), lambda u: Vector(tgt), lens, None, dof, None, start)


# ----------------------------------------------------------------------------- atmosphere + lens
def atmo(name, center, size, density=0.015, color=(1.0, 1.0, 1.0), anisotropy=0.35, emission=0.0):
    """Halka haze/dust volume (box): depth + god rays (sun ke saath). Eevee volumes ok. Lint skip karta hai."""
    m = bpy.data.materials.new(name + "_vol")
    m.use_nodes = True
    nt = m.node_tree
    for nd in list(nt.nodes):
        nt.nodes.remove(nd)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    vol.inputs["Density"].default_value = density
    vol.inputs["Color"].default_value = (*color, 1.0)
    vol.inputs["Anisotropy"].default_value = anisotropy
    if emission:
        vol.inputs["Emission Strength"].default_value = emission
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    o = box(name, size, center, m)
    o["_nolint"] = 1
    try:
        o.visible_shadow = False
    except AttributeError:
        pass
    o.display_type = "WIRE"
    return o


def atmo_key(o, density, frame):
    vol = [nd for nd in o.data.materials[0].node_tree.nodes if nd.type == "VOLUME_PRINCIPLED"][0]
    vol.inputs["Density"].default_value = density
    vol.inputs["Density"].keyframe_insert("default_value", frame=frame)


def lens_fx(dispersion=0.0, distortion=0.0, vignette=0.0):
    """Compositor: halki chromatic aberration (dispersion 0.005-0.02) + distortion + vignette (0-1). Glare ke baad.
    Koi node type na mile to glare->output wapas jod deta hai (kaala frame nahi)."""
    cnt = scene.compositing_node_group if hasattr(scene, "compositing_node_group") else scene.node_tree
    gl, comp = cnt.nodes.get("wm_glare"), cnt.nodes.get("wm_out")
    if gl is None or comp is None:
        print("[ex] lens_fx: glare nodes nahi", flush=True)
        return
    added = []

    def node(*ids):
        for i in ids:
            try:
                nd = cnt.nodes.new(i)
                added.append(nd)
                return nd
            except RuntimeError:
                continue
        raise RuntimeError(f"node nahi: {ids}")

    def relink(src):
        for lk in list(cnt.links):
            if lk.to_node == comp:
                cnt.links.remove(lk)
        cnt.links.new(src, comp.inputs[0])

    try:
        src = gl.outputs["Image"]
        if dispersion or distortion:
            ld = node("CompositorNodeLensdist", "CompositorNodeLensDistortion")
            for inp, val in (("Dispersion", dispersion), ("Distortion", distortion)):
                if inp in ld.inputs:
                    ld.inputs[inp].default_value = val
            for attr, val in (("use_fit", True), ("use_jitter", False)):
                try:
                    setattr(ld, attr, val)
                except (AttributeError, TypeError):
                    pass
            cnt.links.new(src, ld.inputs["Image"])
            src = ld.outputs["Image"]
        if vignette:
            el = node("CompositorNodeEllipseMask")
            for attr, val in (("width", 1.3), ("height", 1.2), ("x", 0.5), ("y", 0.5)):
                try:
                    setattr(el, attr, val)
                except (AttributeError, TypeError):
                    pass
            for inp, val in (("Size X", 1.3), ("Size Y", 1.2)):
                if inp in el.inputs:
                    el.inputs[inp].default_value = val
            bl = node("CompositorNodeBlur")
            try:
                bl.filter_type = "FAST_GAUSS"
            except (AttributeError, TypeError):
                pass
            if "Size" in bl.inputs:
                try:
                    bl.inputs["Size"].default_value = 300
                except (TypeError, ValueError):
                    pass
            for attr, val in (("size_x", 300), ("size_y", 300), ("use_relative", False)):
                try:
                    setattr(bl, attr, val)
                except (AttributeError, TypeError):
                    pass
            mx = node("ShaderNodeMix", "CompositorNodeMixRGB")
            if mx.bl_idname == "ShaderNodeMix":
                mx.data_type = "RGBA"
                mx.blend_type = "MULTIPLY"
                mx.inputs[0].default_value = vignette
                a_in, b_in, m_out = mx.inputs[6], mx.inputs[7], mx.outputs[2]
            else:
                mx.blend_type = "MULTIPLY"
                mx.inputs[0].default_value = vignette
                a_in, b_in, m_out = mx.inputs[1], mx.inputs[2], mx.outputs[0]
            cnt.links.new(el.outputs["Mask"], bl.inputs["Image"])
            cnt.links.new(src, a_in)
            cnt.links.new(bl.outputs["Image"], b_in)
            src = m_out
        relink(src)
        print(f"[ex] lens_fx disp={dispersion} dist={distortion} vig={vignette}", flush=True)
    except Exception as e:  # noqa: BLE001
        for nd in added:
            cnt.nodes.remove(nd)
        relink(gl.outputs["Image"])
        print("[ex] lens_fx skipped (glare->out wapas):", e, flush=True)


# ----------------------------------------------------------------------------- shot meta: 2D labels, frame-sync sfx, cuts -> <shot>.meta.json
# Studio build inhe video ke upar banata hai (crisp text, patli line, caption se khud bachta hai). Label/sound badalna =
# `--metaonly` (ya `studio meta`), re-render nahi.
LABELS = []
SFX = []


def label(text, fx=0.0, fy=0.0, f0=1, f1=None, kind=None, at=None, id=None):
    """2D callout (Blender render me nahi dikhta, build me banta hai). fx, fy = label ka centre, -1..1 (+x daayein, +y upar).
    at = world point / Object / fn(frame)->point: us cheez tak patli line + ring (har frame track). kind: txt | num | note
    (None: number se shuru = num). f1 None = shot ke ant tak."""
    import re
    if kind is None:
        kind = "num" if re.match(r"^[+\-]?\d", str(text).strip()) else "txt"
    d = {"id": id or f"l{len(LABELS) + 1}", "text": str(text), "kind": kind, "fx": float(fx), "fy": float(fy),
         "f0": int(f0), "f1": int(f1) if f1 else None, "_at": at}
    LABELS.append(d)
    return d


def sfx(frame, name, vol=0.5, dur=None):
    """Frame-sync sound: is shot ke frame `frame` pe `name` (studio sfx library/alias) bajega. dur (sec) = itni der baad
    fade ho ke band (lambi awaaz jaise helicopter/motor ko shot ke hisse tak rakhne ke liye)."""
    e = {"f": int(frame), "name": str(name), "vol": float(vol)}
    if dur:
        e["dur"] = round(float(dur), 3)
    SFX.append(e)


def _at_point(at, f):
    if callable(at):
        return Vector(at(f))
    if isinstance(at, bpy.types.Object):
        return at.matrix_world.translation.copy()
    return Vector(at)


def _write_meta(name, n, frames=None):
    """<OUT>/<shot>.meta.json likho. frames = sirf in frames pe track (stills); None = label ke saare frames."""
    import json
    tracked = [l for l in LABELS if l.get("_at") is not None]
    tracks = {id(l): {} for l in tracked}
    if tracked:
        if frames is None:
            fs = sorted({f for l in tracked for f in range(max(1, l["f0"]), min(n, l["f1"] or n) + 1)})
        else:
            fs = sorted({min(max(1, int(f)), n) for f in frames})
        t0 = time.time()
        for f in fs:
            scene.frame_set(f)
            bpy.context.view_layer.update()
            for l in tracked:
                if frames is None and not (l["f0"] <= f <= (l["f1"] or n)):
                    continue
                try:
                    x, y, z = _ndc(_at_point(l["_at"], f))
                except Exception:  # noqa: BLE001
                    continue
                if z > 0:
                    tracks[id(l)][str(f)] = [round(x, 4), round(1.0 - y, 4)]
        print(f"[ex] meta {name}: {len(tracked)} tracked label(s), {len(fs)} frames ({time.time() - t0:.0f}s)", flush=True)
    data = {"v": 1, "fps": FPS, "frames": n,
            "cuts": sorted({int(c) for c in CUTS if 1 < int(c) <= n}),
            "sfx": sorted(SFX, key=lambda e: e["f"]),
            "labels": [{**{k: v for k, v in l.items() if k != "_at"}, "track": tracks.get(id(l)) or None} for l in LABELS]}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.meta.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print(f"[ex] meta {name}: {len(LABELS)} labels, {len(SFX)} sfx, {len(data['cuts'])} cuts", flush=True)


# ----------------------------------------------------------------------------- cut rhythm: hard cuts, punch, shake, speed ramp, match cut
CUTS = []


def fcurves(idblock):
    """Blender 5 layered actions: idblock (object / camera data / scene) ke fcurves."""
    ad = getattr(idblock, "animation_data", None)
    if not ad or not ad.action:
        return []
    try:
        return list(ad.action.layers[0].strips[0].channelbag(ad.action_slot).fcurves)
    except Exception:  # noqa: BLE001
        return list(getattr(ad.action, "fcurves", []))


def hard_cut(f):
    """Frame f pe camera jump (pichhla segment f-1 tak). f-1 ki keys CONSTANT + shutter START: cut frame pe motion blur smear nahi."""
    CUTS.append(int(f))
    try:
        scene.render.motion_blur_position = "START"
    except (AttributeError, TypeError):
        pass
    for idb in (cam, cam.data):
        for fc in fcurves(idb):
            for kp in fc.keyframe_points:
                if abs(kp.co.x - (f - 1)) < 0.5:
                    kp.interpolation = "CONSTANT"


def _action_fcurves(act):
    out = []
    try:
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    out.extend(cb.fcurves)
    except Exception:  # noqa: BLE001
        out = list(getattr(act, "fcurves", []))
    return out


def cut_hold(min_jump=0.02, ratio=4.0):
    """Har hard cut (CUTS) pe: camera ke alawa jo bhi cheez frame c-1 -> c me 'koodti' hai (gaadi doosri jagah, set badla, roshni),
    uski c-1 ki key CONSTANT. Warna motion blur ke sub-frame (c-1 .. c-1+shutter) me wo beech ki jagah pe dikhti hai = cut se pehle
    ek frame ka smear / gayab gaadi. Lagataar chaal (duniya, pahiye) nahi chhedta."""
    if not CUTS:
        return 0
    acts = {}

    def take(idb):
        ad = getattr(idb, "animation_data", None)
        if ad and ad.action:
            acts[ad.action.name] = ad.action

    for o in bpy.data.objects:
        take(o)
        d = getattr(o, "data", None)
        if d is not None:
            take(d)
            sk = getattr(d, "shape_keys", None)
            if sk is not None:
                take(sk)
    for coll in (bpy.data.materials, bpy.data.worlds):
        for m in coll:
            take(m)
            nt = getattr(m, "node_tree", None)
            if nt is not None:
                take(nt)
    take(scene)
    nfix = 0
    for act in acts.values():
        for fc in _action_fcurves(act):
            if len(fc.keyframe_points) < 2:
                continue
            for c in sorted(set(CUTS)):
                if c < 2:
                    continue
                v0, v1 = fc.evaluate(c - 1), fc.evaluate(c)
                jump = abs(v1 - v0)
                if jump < min_jump:
                    continue
                prev = abs(v0 - fc.evaluate(c - 2)) if c > 2 else 0.0
                if jump < ratio * prev:
                    continue
                # c ke baad wali chaal na toote (jaise c-1 se shuru hoti slide): c pe key na ho to pehle wahan asli maan ki key
                if not any(abs(k.co.x - c) < 0.5 for k in fc.keyframe_points):
                    fc.keyframe_points.insert(c, v1)
                kp = next((k for k in fc.keyframe_points if abs(k.co.x - (c - 1)) < 0.5), None)
                if kp is None:
                    kp = fc.keyframe_points.insert(c - 1, v0)
                if kp.interpolation != "CONSTANT":
                    kp.interpolation = "CONSTANT"
                    nfix += 1
            fc.update()
    if nfix:
        print(f"[ex] cut_hold: {nfix} key CONSTANT ({len(set(CUTS))} cut)", flush=True)
    return nfix


def cam_cut(frames, segs, start=1):
    """Ek shot me hard cuts. segs = [(dur, fn), ...]; dur = frames (int > 1) ya fraction (<= 1.0, sum ~1); aakhri bachi hui
    frames leta hai. fn(n, s) apna camera preset call kare: lambda n, s: cam_push(n, ..., start=s). Return cut frames."""
    fr = []
    if not segs:
        raise ValueError("cam_cut: segs khaali")
    if all(isinstance(d, float) and d <= 1.0 for d, _ in segs):
        tot = sum(d for d, _ in segs) or 1.0
        fr = [max(2, int(round(frames * d / tot))) for d, _ in segs]
    else:
        fr = [int(d) for d, _ in segs]
    if sum(fr[:-1]) > frames - 2:
        k = (frames - 2) / float(sum(fr[:-1]))
        fr = [max(2, int(d * k)) for d in fr[:-1]] + [2]
    fr[-1] = max(2, frames - sum(fr[:-1]))
    f = start
    cuts = []
    for i, ((_, fn), n) in enumerate(zip(segs, fr)):
        fn(n, f)
        if i:
            cuts.append(f)
        f += n
    for c in cuts:
        hard_cut(c)
    return cuts


def beats(frames, period=2.4, offset=0.0, start=1):
    """Har `period` sec pe cut frames (beat cuts): [start+..]."""
    step = max(2, int(round(period * FPS)))
    f0 = start + int(round(offset * FPS))
    return [f for f in range(f0 + step, start + frames - 2, step)]


def punch(f, amt=0.08, dur=6, hold=False, shake_amt=0.0):
    """Punch zoom: frame f pe lens * (1+amt), phir `dur` frames me wapas (hold=True: rehta hai = zoom cut). shake_amt (m) = jhatka.
    Camera keys per-frame hone chahiye (cam_* presets) ya cam_hold; evaluated lens pe multiply hota hai."""
    rng = random.Random(int(f))
    last = f + (dur if not hold else 0)
    frames_ = list(range(int(f), int(f + max(dur, 1)) + 1))
    base = {}
    for ff in frames_:                      # pehle sab evaluated values padho (keys daalte hi agle frame ka value badal jaata)
        scene.frame_set(ff)
        base[ff] = (cam.data.lens, cam.location.copy())
    for ff in frames_:
        u = 0.0 if dur <= 0 else (ff - f) / float(dur)
        env = 1.0 if hold else max(0.0, 1.0 - ease(min(1.0, u)))
        lens0, loc0 = base[ff]
        cam.data.lens = lens0 * (1.0 + amt * env)
        cam.data.keyframe_insert("lens", frame=ff)
        if shake_amt:
            cam.location = loc0 + Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))) * shake_amt * env
            cam.keyframe_insert("location", frame=ff)
    if hold:
        # aage ke saare lens keys bhi scale
        for fc in fcurves(cam.data):
            if fc.data_path == "lens":
                for kp in fc.keyframe_points:
                    if kp.co.x > f + dur:
                        kp.co.y *= (1.0 + amt)
                        kp.handle_left.y *= (1.0 + amt)
                        kp.handle_right.y *= (1.0 + amt)
    return last


def shake(f0, f1, amt=0.01, freq=1.0, decay=True):
    """Camera handheld jhatka f0..f1 (impact pe): location noise, decay = dheere khatam."""
    rng = random.Random(int(f0) * 7)
    base = {}
    for ff in range(int(f0), int(f1) + 1):
        scene.frame_set(ff)
        base[ff] = cam.location.copy()
    for ff in range(int(f0), int(f1) + 1):
        u = (ff - f0) / max(1, f1 - f0)
        env = (1.0 - u) if decay else 1.0
        cam.location = base[ff] + Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.5, 0.5))) * amt * env
        cam.keyframe_insert("location", frame=ff)


def speed_ramp(ids, f0, f1, factor):
    """Keyframed animation ko f0..f1 me `factor` x dheema (2.0 = aadhi speed), baad ki keys aage khisak jaati hain.
    ids = objects/data/scene jinke keys retime karne hain (camera bhi). Return extra frames = (f1-f0)*(factor-1).
    Sirf fcurve keys: NLA strips (A.anim humans), rigid body sim (PH.slowmo use karo) aur CUTS isse nahi badalte."""
    extra = (f1 - f0) * (factor - 1.0)

    def warp(x):
        if x <= f0:
            return x
        if x <= f1:
            return f0 + (x - f0) * factor
        return x + extra
    for idb in ids:
        for fc in fcurves(idb):
            for kp in fc.keyframe_points:
                x = kp.co.x
                kp.co.x = warp(x)
                kp.handle_left.x = kp.co.x - (x - kp.handle_left.x) * (factor if f0 < x <= f1 else 1.0)
                kp.handle_right.x = kp.co.x + (kp.handle_right.x - x) * (factor if f0 < x <= f1 else 1.0)
            fc.update()
    return int(round(extra))


def match_cam(loc, tgt, pa, pb, scale=1.0):
    """Match cut: shot A me camera (loc, tgt) object point pa dekh raha tha; shot B me point pb usi frame jagah/size pe
    dikhe (object B `scale` x bada ho to utni door). Return (loc_b, tgt_b)."""
    loc, tgt, pa, pb = Vector(loc), Vector(tgt), Vector(pa), Vector(pb)
    return pb + (loc - pa) * scale, pb + (tgt - pa) * scale


# ----------------------------------------------------------------------------- grade (per-episode look)
GRADES = {
    "neutral": {},
    "doc_warm": {"lift": (1.01, 1.0, 0.985), "gamma": (1.0, 0.995, 0.975), "gain": (1.03, 1.0, 0.95), "sat": 1.04},
    "lab_cool": {"lift": (0.985, 1.0, 1.02), "gamma": (0.99, 1.0, 1.01), "gain": (0.98, 1.0, 1.04), "sat": 0.94, "contrast": 1.04},
    "clinical": {"lift": (1.0, 1.0, 1.01), "gamma": (1.0, 1.0, 1.0), "gain": (1.0, 1.01, 1.03), "sat": 0.88, "contrast": 1.06},
    "golden": {"lift": (1.02, 1.0, 0.97), "gamma": (1.02, 1.0, 0.96), "gain": (1.06, 1.0, 0.90), "sat": 1.08},
    "night": {"lift": (0.97, 0.99, 1.04), "gamma": (0.97, 0.99, 1.03), "gain": (0.95, 0.98, 1.06), "sat": 0.9, "contrast": 1.05},
    "punchy": {"lift": (0.99, 0.99, 0.99), "gamma": (1.0, 1.0, 1.0), "gain": (1.02, 1.02, 1.02), "sat": 1.1, "contrast": 1.08},
}


def grade(preset="neutral", **over):
    """Compositor colour grade (glare/lens_fx ke baad): lift/gamma/gain (RGB), sat, contrast. Episode build me ek baar.
    Grain/vignette/sharpen studio render me hain (defaults.fx grain/vignette/sharpen) taaki purani videos pe bhi lage."""
    cnt = scene.compositing_node_group if hasattr(scene, "compositing_node_group") else scene.node_tree
    comp = cnt.nodes.get("wm_out")
    if comp is None:
        print("[ex] grade: compositor nahi", flush=True)
        return
    for nd in [n for n in cnt.nodes if n.name.startswith("wm_grade")]:
        cnt.nodes.remove(nd)
    prm = {**GRADES.get(preset, {}), **over}
    if not prm:
        return
    src_link = next((lk for lk in cnt.links if lk.to_node == comp), None)
    if src_link is None:
        return
    src = src_link.from_socket
    orig = src
    cnt.links.remove(src_link)
    added = []
    try:
        if any(k in prm for k in ("lift", "gamma", "gain")):
            cb = cnt.nodes.new("CompositorNodeColorBalance")
            cb.name = "wm_grade_cb"
            added.append(cb)
            try:
                cb.correction_method = "LIFT_GAMMA_GAIN"
            except (AttributeError, TypeError):
                pass
            for attr, key in (("lift", "lift"), ("gamma", "gamma"), ("gain", "gain")):
                v = prm.get(key)
                if v is None:
                    continue
                ok = False
                try:
                    setattr(cb, attr, (*v, 1.0) if len(v) == 3 else v)
                    ok = True
                except (AttributeError, TypeError, ValueError):
                    pass
                if not ok:
                    for inp in cb.inputs:
                        if inp.name.lower() == attr and hasattr(inp, "default_value"):
                            try:
                                inp.default_value = (*v, 1.0)
                                ok = True
                                break
                            except (TypeError, ValueError):
                                continue
            cnt.links.new(src, cb.inputs["Image"])
            src = cb.outputs["Image"]
        if "sat" in prm:
            hs = cnt.nodes.new("CompositorNodeHueSat")
            hs.name = "wm_grade_hs"
            added.append(hs)
            hs.inputs["Saturation"].default_value = float(prm["sat"])
            cnt.links.new(src, hs.inputs["Image"])
            src = hs.outputs["Image"]
        if "contrast" in prm:
            bc = cnt.nodes.new("CompositorNodeBrightContrast")
            bc.name = "wm_grade_bc"
            added.append(bc)
            bc.inputs["Contrast"].default_value = (float(prm["contrast"]) - 1.0) * 100.0
            cnt.links.new(src, bc.inputs["Image"])
            src = bc.outputs["Image"]
        cnt.links.new(src, comp.inputs[0])
        print(f"[ex] grade {preset} {prm}", flush=True)
    except Exception as e:  # noqa: BLE001
        for nd in added:
            cnt.nodes.remove(nd)
        cnt.links.new(orig, comp.inputs[0])
        print("[ex] grade skipped:", e, flush=True)


# ----------------------------------------------------------------------------- decals (procedural, koi image nahi)
def decal(name, parent, loc, rot=(0, 0, 0), size=(0.2, 0.1), kind="scratches", strength=0.6, color=None, text=None, seed=1):
    """Surface pe patla plane (0.5 mm upar) procedural alpha ke saath: scratches | dirt | rust | drips | label(text) | warning(text).
    loc/rot parent ke local me; plane +z surface normal ki taraf. Return object."""
    o = plane(name, size, loc, None, rot=rot)
    o.parent = parent
    o["_nolint"] = 1
    m = bpy.data.materials.new(name + "_m")
    m.use_nodes = True
    nt = m.node_tree
    bs = nt.nodes["Principled BSDF"]
    out = nt.nodes["Material Output"]
    try:
        m.blend_method = "BLEND"
        m.shadow_method = "NONE"
    except (AttributeError, TypeError):
        pass
    try:
        m.surface_render_method = "BLENDED"
    except (AttributeError, TypeError):
        pass
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / size[0], 1.0 / size[1], 1.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    rng = random.Random(seed)
    base = {"scratches": (0.75, 0.75, 0.78), "dirt": (0.12, 0.10, 0.08), "rust": (0.42, 0.18, 0.08), "drips": (0.1, 0.09, 0.08),
            "label": (0.92, 0.9, 0.85), "warning": (0.95, 0.75, 0.05)}.get(kind, (0.5, 0.5, 0.5))
    col = color or base
    bs.inputs["Base Color"].default_value = (*col, 1.0)
    bs.inputs["Roughness"].default_value = 0.8 if kind != "scratches" else 0.35
    bs.inputs["Specular IOR Level"].default_value = 0.3
    if kind in ("scratches", "drips"):
        n1 = nt.nodes.new("ShaderNodeTexNoise")
        n1.inputs["Scale"].default_value = 40.0 if kind == "scratches" else 12.0
        n1.inputs["Detail"].default_value = 6.0
        n1.inputs["Distortion"].default_value = 1.5
        mp2 = nt.nodes.new("ShaderNodeMapping")
        mp2.inputs["Scale"].default_value = (1.0, 18.0, 1.0) if kind == "scratches" else (14.0, 1.0, 1.0)
        mp2.inputs["Rotation"].default_value = (0, 0, rng.uniform(-0.4, 0.4))
        nt.links.new(mp.outputs["Vector"], mp2.inputs["Vector"])
        nt.links.new(mp2.outputs["Vector"], n1.inputs["Vector"])
        rm = nt.nodes.new("ShaderNodeValToRGB")
        rm.color_ramp.elements[0].position = 0.62
        rm.color_ramp.elements[1].position = 0.70
        nt.links.new(n1.outputs["Fac"], rm.inputs["Fac"])
        mask = rm.outputs["Color"]
    elif kind in ("dirt", "rust"):
        n1 = nt.nodes.new("ShaderNodeTexNoise")
        n1.inputs["Scale"].default_value = 6.0
        n1.inputs["Detail"].default_value = 8.0
        n1.inputs["Roughness"].default_value = 0.7
        nt.links.new(mp.outputs["Vector"], n1.inputs["Vector"])
        rm = nt.nodes.new("ShaderNodeValToRGB")
        rm.color_ramp.elements[0].position = 0.45
        rm.color_ramp.elements[1].position = 0.75
        nt.links.new(n1.outputs["Fac"], rm.inputs["Fac"])
        mask = rm.outputs["Color"]
    else:
        mask = None
    # kinare feather (plane ke border pe alpha 0)
    gr = nt.nodes.new("ShaderNodeTexGradient")
    gr.gradient_type = "SPHERICAL"
    mp3 = nt.nodes.new("ShaderNodeMapping")
    mp3.inputs["Location"].default_value = (0.0, 0.0, 0.0)
    mp3.inputs["Scale"].default_value = (1.0, 1.0, 1.0)
    nt.links.new(mp.outputs["Vector"], mp3.inputs["Vector"])
    nt.links.new(mp3.outputs["Vector"], gr.inputs["Vector"])
    fe = nt.nodes.new("ShaderNodeMath")
    fe.operation = "MULTIPLY"
    fe.inputs[1].default_value = 2.2
    nt.links.new(gr.outputs["Fac"], fe.inputs[0])
    fe2 = nt.nodes.new("ShaderNodeMath")
    fe2.operation = "MINIMUM"
    fe2.inputs[1].default_value = 1.0
    nt.links.new(fe.outputs[0], fe2.inputs[0])
    st = nt.nodes.new("ShaderNodeMath")
    st.operation = "MULTIPLY"
    st.inputs[1].default_value = float(strength)
    if mask is not None:
        mm = nt.nodes.new("ShaderNodeMath")
        mm.operation = "MULTIPLY"
        nt.links.new(mask, mm.inputs[0])
        nt.links.new(fe2.outputs[0], mm.inputs[1])
        nt.links.new(mm.outputs[0], st.inputs[0])
    else:
        st.inputs[0].default_value = 1.0      # label/warning: sticker, kinare seedhe
    nt.links.new(st.outputs[0], bs.inputs["Alpha"])
    o.data.materials.append(m)
    if text and kind in ("label", "warning"):
        tcol = (0.08, 0.08, 0.08) if kind == "warning" else (0.1, 0.1, 0.12)
        t = text3d(name + "_t", text, size[1] * 0.42, (0, 0, 0.0008), (0, 0, 0), mat(name + "_tm", tcol, rough=0.6))
        t.parent = o
        t["_nolint"] = 1
        bpy.context.view_layer.update()
        if t.dimensions.x > size[0] * 0.88:          # sticker se bahar na jaaye
            k = size[0] * 0.88 / t.dimensions.x
            t.scale = (k, k, k)
        t.location = (0, -t.dimensions.y * 0.5 * (t.scale.y if t.dimensions.x > 0 else 1), 0.0008)
    return o


# ----------------------------------------------------------------------------- scene cache (build / render alag)
ON_LOAD = []             # callbacks jab .blend cache se scene load ho (assets.py apna rebind register karta hai)
PART_FACTORY = None      # assets.Part ko handles se wapas banane ke liye
SCENE_DIR = ROOT / ".cache" / "blender" / "scenes"


def _ser(v):
    import mathutils
    if isinstance(v, bpy.types.Object):
        return {"o": v.name}
    if isinstance(v, bpy.types.Material):
        return {"m": v.name}
    if isinstance(v, Group):
        return {"g": v.name}
    if PART_FACTORY and getattr(v, "_is_part", False):
        return {"P": v.name, "d": {k: _ser(x) for k, x in v.items()}}
    if isinstance(v, dict):
        return {"d": {str(k): _ser(x) for k, x in v.items()}}
    if isinstance(v, (list, tuple)):
        return {"l": [_ser(x) for x in v]}
    if isinstance(v, (mathutils.Vector, mathutils.Color)):
        return {"v": list(v)}
    if isinstance(v, (int, float, str, bool)) or v is None:
        return {"x": v}
    return {"x": str(v), "lost": type(v).__name__}


def _de(v):
    if "o" in v:
        return bpy.data.objects.get(v["o"])
    if "m" in v:
        return bpy.data.materials.get(v["m"])
    if "g" in v:
        return next((g for g in GROUPS if g.name == v["g"]), None)
    if "P" in v:
        return PART_FACTORY(v["P"], {k: _de(x) for k, x in v["d"].items()})
    if "d" in v:
        return {k: _de(x) for k, x in v["d"].items()}
    if "l" in v:
        return [_de(x) for x in v["l"]]
    if "v" in v:
        return Vector(v["v"])
    return v.get("x")


def _cache_hash(script_path):
    import hashlib
    h = hashlib.sha1()
    txt = Path(script_path).read_text(encoding="utf-8")
    cut = txt.find("\ndef shot_")
    h.update((txt[:cut] if cut > 0 else txt).encode("utf-8"))
    for nm in ("lib.py", "assets.py"):
        h.update((Path(__file__).parent / nm).read_bytes())
    # which assets are installed: a scene built before `assets_fetch` (fallback materials) must rebuild once the
    # textures / HDRIs / models / humans exist, otherwise the cached fallback look sticks forever
    cache = ROOT / ".cache" / "blender"
    inv = []
    for sub, pat in (("pbr", "*/manifest.json"), ("hdri", "*.hdr"), ("models", "*/"), ("humans", "*.blend"), ("tex", "**/*.*")):
        d = cache / sub
        if d.exists():
            inv += sorted(f"{sub}/{q.relative_to(d).as_posix()}" for q in d.glob(pat))
    h.update(chr(10).join(inv).encode("utf-8"))
    return h.hexdigest()[:16]


def _rebind_after_load():
    global scene, cam, sun, _tint, _bg, _stars, _env_node, _env_map
    scene = bpy.context.scene
    cam = scene.camera
    sun = bpy.data.objects.get("Sun")
    wn = scene.world.node_tree if scene.world else None
    if wn:
        _tint, _bg, _stars = wn.nodes.get("wm_tint"), wn.nodes.get("Background"), wn.nodes.get("wm_stars")
        _env_node, _env_map = wn.nodes.get("wm_env"), wn.nodes.get("wm_envmap")
    GROUPS.clear()
    import json
    for name, origin in json.loads(scene.get("_groups", "[]")):
        g = Group(name, origin)
        GROUPS.append(g)
    by = {g.name: g for g in GROUPS}
    for o in scene.objects:
        gn = o.get("_grp")
        if gn and gn in by:
            by[gn].objs.append(o)
    BASE_SOCKET.clear()
    scene.render.fps = FPS
    scene.render.resolution_percentage = 100 if QUALITY == "final" else 50
    render_settings()
    for cb in ON_LOAD:
        cb()


def scene_cache(build_fn, key, force=None):
    """Build/render split. build_fn() poori scene banata hai aur handles (dict: Parts/objects/materials/groups/lists)
    return karta hai. Pehli baar: build + .cache/blender/scenes/<key>.blend save. Agli baar (script ka build hissa,
    lib.py, assets.py same): .blend load (seconds) + handles naam se wapas. Flags: --rebuild (dobara banao), --nocache.
    Episode me: L.setup(); S = L.scene_cache(build, "ep01_demo"); phir shots S[...] use karein. Shot functions (def shot_*)
    ke baad ka code cache invalidate nahi karta."""
    import json
    script = sys.argv[sys.argv.index("--python") + 1] if "--python" in sys.argv else None
    use = "--nocache" not in argv and script is not None
    SCENE_DIR.mkdir(parents=True, exist_ok=True)
    blend = SCENE_DIR / f"{key}.blend"
    meta = SCENE_DIR / f"{key}.json"
    h = _cache_hash(script) if script else ""
    if use and force is None and "--rebuild" not in argv and blend.exists() and meta.exists():
        md = json.loads(meta.read_text(encoding="utf-8"))
        if md.get("hash") == h:
            t0 = time.time()
            bpy.ops.wm.open_mainfile(filepath=str(blend), load_ui=False)
            _rebind_after_load()
            handles = _de({"d": json.loads(scene.get("_handles", "{}"))})
            print(f"[ex] scene cache load {blend.name} ({time.time() - t0:.1f}s, {len(bpy.data.objects)} objects)", flush=True)
            return handles
        print(f"[ex] scene cache purana (hash badla) -> rebuild", flush=True)
    t0 = time.time()
    handles = build_fn() or {}
    print(f"[ex] scene build {time.time() - t0:.0f}s ({len(bpy.data.objects)} objects)", flush=True)
    if use:
        scene["_groups"] = json.dumps([(g.name, list(g.origin)) for g in GROUPS])
        scene["_handles"] = json.dumps({k: _ser(v) for k, v in handles.items()})
        for cb in ON_SAVE:
            cb()
        t1 = time.time()
        try:
            bpy.context.preferences.filepaths.save_version = 0      # .blend1 backup nahi
        except AttributeError:
            pass
        bpy.ops.wm.save_as_mainfile(filepath=str(blend), copy=True, compress=False)
        meta.write_text(json.dumps({"hash": h, "script": str(script), "saved": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
        print(f"[ex] scene cache save {blend.name} ({blend.stat().st_size / 1e6:.0f} MB, {time.time() - t1:.1f}s)", flush=True)
    return handles


ON_SAVE = []             # callbacks save se pehle (assets: KEYED/HIDDEN flags objects/materials pe)


# ----------------------------------------------------------------------------- render loop
def run(shots, reset_fn):
    """shots = {"name": (frames, fn[, opts])}; fn(n) sets up the animation for frames 1..n. reset_fn() clears state.
    opts: samples (per-shot Eevee/Cycles samples), mb (motion blur on/off), zone ('top'/'bottom' caption lint), lint (False = skip).
    Modes: --stills (3 frames + lint + qc), --lint (sirf lint, render nahi), warna render + 3-frame QC + ffmpeg."""
    want = [s for s in (arg("--shots") or ",".join(shots)).split(",") if s]
    only_lint = "--lint" in argv
    meta_only = "--metaonly" in argv
    print(f"[ex] objects: {len(bpy.data.objects)}", flush=True)
    base_samples = scene.eevee.taa_render_samples if scene.render.engine != "CYCLES" else scene.cycles.samples
    base_mb = scene.render.use_motion_blur
    for name in want:
        n, fn, opts = _shot_entry(shots[name])
        reset_fn()
        LABELS.clear()
        SFX.clear()
        CUTS.clear()
        scene.frame_start, scene.frame_end = 1, n      # fn() se PEHLE: particle cache bake range scene end tak hi hoti hai
        scene.frame_set(1)
        fn(n)
        scene.frame_start, scene.frame_end = 1, n
        if "--nocuthold" not in argv:
            cut_hold()
        if meta_only:
            _write_meta(name, n)
            continue
        if opts.get("samples") or opts.get("mb") is not None:
            render_settings(samples=opts.get("samples"), motion_blur=opts.get("mb"))
        else:
            render_settings(samples=base_samples, motion_blur=base_mb)
        t1 = time.time()
        pick = [int(x) for x in arg("--pick", "").split(",") if x] or [1, n // 2, n - 2]
        if STILLS:
            _write_meta(name, n, frames=pick)          # stills sheet pe labels dikhane ke liye (sirf pick frames track)
        elif not only_lint and not arg("--range"):
            _write_meta(name, n)                       # poora render: meta saath me (chunks me `--metaonly` pass alag)
        if STILLS or only_lint:
            if "--sweep" in argv:
                _cam_sweep(name, n, opts, force_all=True)
            for f in pick:
                f = min(max(1, f), n)
                scene.frame_set(f)
                for nm in (arg("--dump") or "").split(","):
                    o = bpy.data.objects.get(nm)
                    if o:
                        dg = bpy.context.evaluated_depsgraph_get()
                        ev = o.evaluated_get(dg)
                        npoly = len(ev.data.polygons) if o.type == "MESH" else -1
                        mods = [(m.name, getattr(m, "solver", ""), getattr(getattr(m, "object", None), "name", None)) for m in o.modifiers]
                        print(f"[dump] f{f} {nm} loc={tuple(round(v, 2) for v in ev.matrix_world.translation)} hide_render={ev.hide_render} parent={o.parent.name if o.parent else None} polys={npoly} mods={mods}", flush=True)
                if arg("--near"):
                    cl = cam.matrix_world.translation
                    dg = bpy.context.evaluated_depsgraph_get()
                    for o in scene.objects:
                        ev = o.evaluated_get(dg)
                        if o.type == "MESH" and not ev.hide_render and (ev.matrix_world.translation - cl).length < float(arg("--near")):
                            print(f"[near] f{f} {o.name} d={(ev.matrix_world.translation - cl).length:.1f} dims={tuple(round(v,1) for v in o.dimensions)}", flush=True)
                    print(f"[near] cam={tuple(round(v, 2) for v in cl)}", flush=True)
                if opts.get("lint", True):
                    lint_frame(name, f, opts)
                if only_lint:
                    continue
                scene.render.filepath = str(OUT / f"still_{name}_{f:04d}.png")
                bpy.ops.render.render(write_still=True)
                _qc(scene.render.filepath, name, f)
            print(f"[ex] {'lint' if only_lint else 'stills'} {name} ({time.time() - t1:.0f}s)", flush=True)
            continue
        if opts.get("lint", True):
            for f in pick:
                lint_frame(name, min(max(1, f), n), opts)
            _cam_sweep(name, n, opts)
        fdir = OUT / f"{name}_frames"
        fdir.mkdir(parents=True, exist_ok=True)
        for f in fdir.glob("*.png"):
            f.unlink()
        scene.render.filepath = str(fdir / "f_")
        rng_arg = arg("--range")
        if rng_arg:
            a, b = [int(x) for x in rng_arg.split(",")]
            scene.frame_start, scene.frame_end = max(1, a), min(n, b)
        print(f"[ex] render {name} {scene.frame_start}-{scene.frame_end}", flush=True)
        bpy.ops.render.render(animation=True)
        if rng_arg:
            print(f"[ex] range test frames in {fdir}", flush=True)
            continue
        print(f"[ex] rendered {name} ({time.time() - t1:.0f}s)", flush=True)
        _qc_frames(fdir, name, n)
        if FFMPEG:
            out = OUT / f"{name}.mp4"
            subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(fdir / "f_%04d.png"),
                            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-movflags", "+faststart", str(out)],
                           check=True)
            for f in fdir.glob("*.png"):
                f.unlink()
            fdir.rmdir()
            print("[ex] encoded", out, flush=True)
    if BRAND_SEEN:
        seen = {k: v for k, v in BRAND_SEEN.items() if v >= 70}
        if seen:
            print("[lint] brand naam padhne layak (pick frames): " + ", ".join(f"{k} {v:.0f}px" for k, v in seen.items()), flush=True)
        elif any(o.get("_brand") for o in scene.objects):
            _warn("brand naam kisi pick frame me 70 px se chauda nahi dikha: hook ya aakhri shot me padhne layak rakho (--pick se jaancho)")
        else:
            print("[lint] brand: scene me koi `_brand` object nahi (A.brand() se naam kisi cheez pe lagao; watermark overlay nahi hai)", flush=True)
    if LINT_LOG:
        print(f"[lint] kul {len(LINT_LOG)} warning(s) upar dekho", flush=True)
    else:
        print("[lint] clean", flush=True)
    print("[ex] done", flush=True)
