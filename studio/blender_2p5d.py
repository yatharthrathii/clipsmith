"""Blender ke andar chalta hai (bpy): ek image + depth map -> 2.5D parallax clip (PNG frames).

Usage (studio/parallax.py chalata hai):
  blender -b --python studio/blender_2p5d.py -- --image X.png --depth X_depth.png --out DIR \
      --dur 10 --fps 30 --w 1080 --h 1920 --depth-strength 0.35 --push 0.14 --sway 0.05 --dust 60 --save scene.blend

Live dekhna ho: wahi command bina `-b` chalao, Blender GUI khulega, scene ban ke render window dikhega.
"""
import argparse
import math
import random
import sys

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--image", required=True)
ap.add_argument("--depth", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--dur", type=float, default=10)
ap.add_argument("--fps", type=int, default=30)
ap.add_argument("--w", type=int, default=1080)
ap.add_argument("--h", type=int, default=1920)
ap.add_argument("--depth-strength", type=float, default=0.28)   # plane height 1.92 units ke hisaab se
ap.add_argument("--push", type=float, default=0.14)             # camera kitna aage jaaye (fraction of distance)
ap.add_argument("--sway", type=float, default=0.05)             # side me kitna hile (units)
ap.add_argument("--focus", type=float, nargs=2, default=[0.5, 0.45])
ap.add_argument("--dust", type=int, default=60)
ap.add_argument("--flicker", type=float, default=0.12)
ap.add_argument("--seed", type=int, default=7)
ap.add_argument("--save", default="")
ap.add_argument("--samples", type=int, default=16)
A = ap.parse_args(argv)
random.seed(A.seed)

# ---------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene
sc.render.resolution_x, sc.render.resolution_y = A.w, A.h
sc.render.resolution_percentage = 100
sc.render.fps = A.fps
sc.frame_start, sc.frame_end = 1, int(round(A.dur * A.fps))
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGB"
sc.render.filepath = A.out.rstrip("/\\") + "/f_"
sc.render.film_transparent = False
for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        sc.render.engine = eng
        break
    except TypeError:
        continue
if hasattr(sc, "eevee"):
    try:
        sc.eevee.taa_render_samples = A.samples
    except AttributeError:
        pass
try:
    sc.view_settings.view_transform = "Standard"   # AI image ke rang waise hi rahein
except TypeError:
    pass
sc.world = bpy.data.worlds.new("W")
sc.world.use_nodes = True
sc.world.node_tree.nodes["Background"].inputs[0].default_value = (0, 0, 0, 1)

# ---------------------------------------------------------------- image plane with depth displacement
img = bpy.data.images.load(A.image)
dep = bpy.data.images.load(A.depth)
dep.colorspace_settings.name = "Non-Color"
PH = 1.92
PW = PH * img.size[0] / img.size[1]
bpy.ops.mesh.primitive_grid_add(x_subdivisions=220, y_subdivisions=380, size=1)
plane = bpy.context.active_object
plane.name = "Photo"
plane.scale = (PW, PH, 1)
bpy.ops.object.transform_apply(scale=True)
bpy.ops.object.shade_smooth()

tex = bpy.data.textures.new("DepthTex", "IMAGE")
tex.image = dep
mod = plane.modifiers.new("Depth", "DISPLACE")
mod.texture = tex
mod.texture_coords = "UV"
mod.direction = "Z"
mod.mid_level = 0.0
mod.strength = A.depth_strength
smooth = plane.modifiers.new("Smooth", "SMOOTH")
smooth.factor = 0.6
smooth.iterations = 2

mat = bpy.data.materials.new("PhotoMat")
mat.use_nodes = True
nt = mat.node_tree
for n in list(nt.nodes):
    nt.nodes.remove(n)
out = nt.nodes.new("ShaderNodeOutputMaterial")
emis = nt.nodes.new("ShaderNodeEmission")
texn = nt.nodes.new("ShaderNodeTexImage")
texn.image = img
nt.links.new(texn.outputs["Color"], emis.inputs["Color"])
nt.links.new(emis.outputs["Emission"], out.inputs["Surface"])
plane.data.materials.append(mat)

# light flicker: emission strength keyframes (slow + fast noise)
if A.flicker > 0:
    for f in range(sc.frame_start, sc.frame_end + 1, 2):
        t = f / A.fps
        v = 1.0 + A.flicker * (0.5 * math.sin(t * 3.7) + 0.3 * math.sin(t * 11.3) + random.uniform(-0.4, 0.4))
        emis.inputs["Strength"].default_value = v
        emis.inputs["Strength"].keyframe_insert("default_value", frame=f)

# ---------------------------------------------------------------- camera
cam_data = bpy.data.cameras.new("Cam")
cam_data.sensor_fit = "VERTICAL"
cam_data.sensor_height = 24
cam_data.lens = 35
cam = bpy.data.objects.new("Cam", cam_data)
sc.collection.objects.link(cam)
sc.camera = cam
vfov = 2 * math.atan(cam_data.sensor_height / 2 / cam_data.lens)
margin = 0.80                                   # frame plane ke 80% ko dekhe (kinare + displacement ke baad bhi na dikhe)
d0 = (PH * margin / 2) / math.tan(vfov / 2) + A.depth_strength
fx = (A.focus[0] - 0.5) * PW
fy = (0.5 - A.focus[1]) * PH
d1 = d0 * (1 - A.push)
sx, sy = A.sway * random.choice((-1, 1)), A.sway * 0.5 * random.choice((-1, 1))


def look_at(obj, target):
    """Camera default -Z dekhta hai, up +Y. Sirf pitch/yaw, roll hamesha 0 (to_track_quat roll kar deta tha)."""
    d = target - obj.location
    dz = max(1e-6, -d.z)                       # camera plane ke saamne hai (z > 0), target z=0
    obj.rotation_euler = (math.atan2(d.y, dz), -math.atan2(d.x, dz), 0.0)


from mathutils import Vector  # noqa: E402

target = Vector((fx, fy, 0))
for frame, loc in ((sc.frame_start, Vector((fx * 0.3 - sx, fy * 0.3 - sy, d0))),
                   (sc.frame_end, Vector((fx * 0.6 + sx, fy * 0.6 + sy, d1)))):
    cam.location = loc
    look_at(cam, target)
    cam.keyframe_insert("location", frame=frame)
    cam.keyframe_insert("rotation_euler", frame=frame)


def _fcurves(obj):
    """Blender 4.x: action.fcurves; 5.x (slotted actions): layers -> strips -> channelbag."""
    act = obj.animation_data.action
    if hasattr(act, "fcurves"):
        return list(act.fcurves)
    out = []
    try:
        for layer in act.layers:
            for strip in layer.strips:
                for slot in act.slots:
                    cb = strip.channelbag(slot)
                    if cb:
                        out += list(cb.fcurves)
    except Exception:  # noqa: BLE001
        pass
    return out


for fc in _fcurves(cam):
    for kp in fc.keyframe_points:
        kp.interpolation = "BEZIER"
        kp.easing = "EASE_IN_OUT"

# ---------------------------------------------------------------- dust
if A.dust > 0:
    dmat = bpy.data.materials.new("Dust")
    dmat.use_nodes = True
    dnt = dmat.node_tree
    for n in list(dnt.nodes):
        dnt.nodes.remove(n)
    do = dnt.nodes.new("ShaderNodeOutputMaterial")
    de = dnt.nodes.new("ShaderNodeEmission")
    de.inputs["Color"].default_value = (1.0, 0.95, 0.85, 1)
    de.inputs["Strength"].default_value = 2.5
    dnt.links.new(de.outputs["Emission"], do.inputs["Surface"])
    dmat.blend_method = "BLEND" if hasattr(dmat, "blend_method") else dmat.blend_method
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
    proto = bpy.context.active_object
    proto.data.materials.append(dmat)
    proto.hide_render = True
    proto.hide_viewport = True
    for i in range(A.dust):
        o = bpy.data.objects.new(f"dust{i}", proto.data)
        sc.collection.objects.link(o)
        z = random.uniform(A.depth_strength + 0.1, d0 - 0.25)
        spread = 0.5 + (z / d0) * 0.9
        x0, y0 = random.uniform(-spread, spread), random.uniform(-spread * 1.6, spread * 1.6)
        r = random.uniform(0.0007, 0.002) * (1 + z / d0)
        o.scale = (r, r, r)
        drift = Vector((random.uniform(-0.08, 0.08), random.uniform(-0.12, 0.04), random.uniform(-0.03, 0.03)))
        o.location = Vector((x0, y0, z))
        o.keyframe_insert("location", frame=sc.frame_start)
        o.location = Vector((x0, y0, z)) + drift
        o.keyframe_insert("location", frame=sc.frame_end)

if A.save:
    bpy.ops.wm.save_as_mainfile(filepath=A.save)

# ---------------------------------------------------------------- render
print(f"[blender] rendering {sc.frame_end} frames -> {A.out}", flush=True)
bpy.ops.render.render(animation=True)
print("[blender] done", flush=True)
