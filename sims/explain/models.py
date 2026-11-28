"""Bahar ke 3D models (CC0/CC-BY, Sketchfab/BlenderKit) pipeline me: `.cache/blender/models/<name>/` (scene.gltf | *.glb | *.fbx |
*.obj | *.blend) + license.txt (credit line description me jaata hai).

    import models as MD
    car = MD.load("car_for_games_unity")            # Part (kind vehicle): root paon pe, +x aage, length CFG se
    car.place((0, 0, 0), rot_z=0); MD.spin_wheels(car, 1, n, speed_mps=8)
    MD.credits()                                     # saare load kiye models ki credit lines (CC-BY)

Loader: import -> saare meshes Part root ke neeche (hierarchy rakhte hue), auto scale (bbox ki sabse lambi horizontal
side = CFG length), forward axis CFG se (+x), neeche z=0, wheels naam se (wheel/tire/tyre/rim) + origin centre.
Materials: glTF Principled (textures saath); paint jaise materials pe coat. Koi brand badge ho to CFG "hide" se chhupao.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

import lib as L
import assets as A

MODELS = L.ROOT / ".cache" / "blender" / "models"
LOADED = {}      # name -> credit line

# per-model: length (m), forward = model ka aage kis world axis pe aata hai import ke baad ('+x','-x','+y','-y'),
# up ('+z' default), hide = object name regex jo chhupane hain (badges), kind, wheel regex override.
# Folder name = .cache/blender/models/<name>/ (glTF + license.txt). Add your own entries; e.g. a car exported with its
# nose on +y and wheels named 'wheel_*': {"length": 4.0, "forward": "+y", "kind": "sedan", "wheels": r"^wheel", "hide": r"badge|logo"}
CFG = {
    "car_for_games_unity": {"length": 4.3, "forward": "+x", "kind": "sedan"},
    "suv_car": {"length": 4.6, "forward": "+x", "kind": "suv"},
    "lct_3000_95_-_low_poly_model": {"length": 6.2, "forward": "+x", "kind": "truck", "hide": r"badge|logo"},
    "shvan_92_-_low_poly_model": {"length": 5.2, "forward": "+x", "kind": "van", "hide": r"badge|logo"},
    "spy-hypersport": {"length": 2.2, "forward": "+x", "kind": "bike", "flip": True},
    "three_cylinder_naked_street_bike": {"length": 2.1, "forward": "+x", "kind": "bike"},
    "generic_scooter": {"length": 1.85, "forward": "+x", "kind": "scooter", "flip": True},
    "free_sci-fi_vehicle_007_-_public_domain_cc0": {"length": 4.5, "forward": "+x", "kind": "concept"},
    "cng": {"length": 2.65, "forward": "+x", "kind": "auto", "names": True},
    "bus": {"length": 11.0, "forward": "+x", "kind": "bus"},
    "wap_7_new_design_low_poly": {"length": 20.56, "forward": "+x", "kind": "loco"},
    "wag_9_indian_locomotive_lowpoly_count": {"length": 20.56, "forward": "+x", "kind": "loco"},
    "indian_express_train__passenger_compartment": {"length": 22.3, "forward": "+x", "kind": "coach"},
    # pack: Bus Simulator India traffic set (low-poly game assets, background traffic ke liye)
    "traffic_hatchback": {"src": "bus_simulator_india_-_traffic_cars", "pick": r"^Traffic_Hatchback_01_", "length": 3.8, "forward": "+x", "kind": "hatchback"},
    "traffic_rickshaw": {"src": "bus_simulator_india_-_traffic_cars", "pick": r"^Traffick?_Rickshaw_01_", "length": 2.6, "forward": "+x", "kind": "auto"},
    "traffic_bus": {"src": "bus_simulator_india_-_traffic_cars", "pick": r"^Traffic_Bus_01_|^Traffic_Bus_Wheel_(Front|Rear)_[LR]_Traffic", "length": 10.5, "forward": "+x", "kind": "bus"},
    "traffic_motorbike": {"src": "bus_simulator_india_-_traffic_cars", "pick": r"^HDR_motorbike_01_1_", "length": 2.0, "forward": "+x", "kind": "bike"},
    "traffic_pack_all": {"src": "bus_simulator_india_-_traffic_cars", "length": 4.3, "forward": "+x", "kind": "pack", "names": True},
}
WHEEL_RE = re.compile(r"wheel|tire|tyre|rim|pneu|roda|koleso", re.I)


def _find_file(d: Path):
    for pat in ("*.blend", "*.glb", "*.gltf", "*.fbx", "*.obj"):
        fs = sorted(d.rglob(pat))
        if fs:
            return fs[0]
    return None


def _import(path: Path):
    before = set(bpy.data.objects)
    ext = path.suffix.lower()
    if ext in (".glb", ".gltf"):
        bpy.ops.import_scene.gltf(filepath=str(path), merge_vertices=True)
    elif ext == ".fbx":
        bpy.ops.import_scene.fbx(filepath=str(path))
    elif ext == ".obj":
        bpy.ops.wm.obj_import(filepath=str(path))
    elif ext == ".blend":
        with bpy.data.libraries.load(str(path), link=False) as (src, dst):
            dst.objects = list(src.objects)
        for o in dst.objects:
            if o is not None:
                bpy.context.scene.collection.objects.link(o)
    return [o for o in bpy.data.objects if o not in before]


def _bbox(objs):
    pts = []
    dg = bpy.context.evaluated_depsgraph_get()
    for o in objs:
        if o.type != "MESH":
            continue
        ev = o.evaluated_get(dg)
        pts += [ev.matrix_world @ Vector(c) for c in ev.bound_box]
    if not pts:
        return Vector((0, 0, 0)), Vector((0, 0, 0))
    return (Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts))),
            Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts))))


def _parents(o):
    out = []
    while o.parent is not None:
        o = o.parent
        out.append(o)
    return out


def credit_line(name):
    f = MODELS / CFG.get(name, {}).get("src", name) / "license.txt"
    if not f.exists():
        return None
    t = f.read_text(encoding="utf-8", errors="ignore")
    m = re.search(r"Credit line for description: (.+)", t) or re.search(r"(This work is based on .+)", t)
    return (m.group(1) if m else t.splitlines()[0]).strip()


def load(name, length=None, forward=None, loc=(0, 0, 0), rot_z=0.0, coat=0.35, kind=None):
    """Model -> Part (kind vehicle). Root paon ke beech (bbox centre xy, z=0), +x aage. P["wheels"] = wheel meshes (origin centre)."""
    cfg = CFG.get(name, {})
    d = MODELS / cfg.get("src", name)
    f = _find_file(d)
    if f is None:
        raise FileNotFoundError(f"models/{name}: koi .gltf/.glb/.fbx/.obj/.blend nahi")
    objs = _import(f)
    if cfg.get("names"):
        tops0 = [o for o in objs if o.parent is None or o.parent not in objs]

        def tree(o, depth=0, out=None):
            out = [] if out is None else out
            if depth <= 2 and (o.type == "EMPTY" or depth == 0):
                out.append("  " * depth + f"{o.name} [{o.type}] kids={len(o.children)}")
                for c in o.children:
                    tree(c, depth + 1, out)
            return out
        print(f"[models] {name} nodes:", flush=True)
        print(chr(10).join(sum((tree(t) for t in tops0), []))[:3000], flush=True)
    pick = cfg.get("pick")
    if pick:
        # pack me se ek vehicle: matching meshes + unke parents rakho, baaki hatao
        rx = re.compile(pick, re.I)
        keep = set()
        for o in objs:
            if o.type == "MESH" and (rx.search(o.name) or any(rx.search(p.name) for p in _parents(o))):
                keep.add(o)
                for p in _parents(o):
                    keep.add(p)
        for o in [o for o in objs if o not in keep]:
            bpy.data.objects.remove(o, do_unlink=True)
        objs = [o for o in objs if o in keep]
    meshes = [o for o in objs if o.type == "MESH"]
    if not meshes:
        raise RuntimeError(f"models/{name}: mesh nahi aaya (pick={pick})")
    hide = cfg.get("hide")
    if hide:
        rx = re.compile(hide, re.I)
        for o in meshes:
            if rx.search(o.name) or rx.search(o.data.name):
                o.hide_render = o.hide_viewport = True
                o["_hidden"] = True           # lib.set_vis / group show inhe dobara na dikhaye
    # top-level objects (jinka parent import ke bahar hai) -> ek carrier empty ke neeche
    tops = [o for o in objs if o.parent is None or o.parent not in objs]
    carrier = bpy.data.objects.new(name + "_carrier", None)
    bpy.context.scene.collection.objects.link(carrier)
    for o in tops:
        mw = o.matrix_world.copy()
        o.parent = carrier
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.matrix_world = mw
    bpy.context.view_layer.update()
    # forward axis -> +x, up +z (glTF importer already Y-up -> Z-up)
    fw = (forward or cfg.get("forward", "+x")).lower()
    rot = {"+x": 0.0, "+y": -90.0, "-x": 180.0, "-y": 90.0}[fw]
    carrier.rotation_euler = (0, 0, math.radians(rot))
    bpy.context.view_layer.update()
    lo, hi = _bbox(meshes)
    size = hi - lo
    if size.y > size.x * 1.05:              # lamba axis y pe hai -> x pe lao (model ka 'aage' phir CFG flip se)
        carrier.rotation_euler = (0, 0, math.radians(rot - 90.0))
        bpy.context.view_layer.update()
        lo, hi = _bbox(meshes)
        size = hi - lo
    if cfg.get("flip"):
        carrier.rotation_euler = (0, 0, carrier.rotation_euler.z + math.pi)
        bpy.context.view_layer.update()
        lo, hi = _bbox(meshes)
        size = hi - lo
    L_target = length or cfg.get("length") or max(size.x, size.y)
    s = L_target / max(size.x, 1e-6)
    carrier.scale = (s, s, s)
    bpy.context.view_layer.update()
    lo, hi = _bbox(meshes)
    carrier.location = (-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z)
    bpy.context.view_layer.update()
    P = A.Part(name, loc, kind="vehicle")
    P.set_kind("vehicle", cfg.get("kind", kind or "vehicle"), 1.0)
    P.add(carrier, "carrier")
    for o in objs:
        o["_part"] = name
        P["all"].append(o)
    # wheels: naam se; origin centre taaki ghoom sakein
    wheels = []
    rx = re.compile(cfg.get("wheels", WHEEL_RE.pattern), re.I)
    for o in meshes:
        if rx.search(o.name) or rx.search(o.data.name):
            if len(o.data.vertices) < 20:
                continue
            if o.data.users > 1:            # glTF me 4 pahiye ek hi mesh share karte hain: origin shift se pehle alag copy
                o.data = o.data.copy()
            bpy.context.view_layer.update()
            cs = [o.matrix_world @ Vector(c) for c in o.bound_box]
            centre = sum(cs, Vector((0, 0, 0))) / 8.0
            L.set_origin(o, centre)
            wheels.append(o)
    if not wheels:
        # naam nahi mile: geometry se (chapta cylinder y-axis pe, neeche, 4 jaise): 2+ mile to wheels
        cand = []
        for o in meshes:
            if o.hide_render:
                continue
            dd = o.dimensions
            big = sorted((dd.x, dd.y, dd.z))
            if big[2] < 1e-3 or len(o.data.vertices) < 20:
                continue
            if big[1] / big[2] > 0.85 and big[0] / big[2] < 0.6 and 0.3 * (L_target / 4.3) < big[2] < 1.0 * max(L_target / 4.3, 0.5):
                cz = (sum((o.matrix_world @ Vector(c)).z for c in o.bound_box) / 8.0)
                if cz < big[2] * 0.75:
                    cand.append(o)
        if len(cand) >= 2:
            for o in cand:
                if o.data.users > 1:
                    o.data = o.data.copy()
                bpy.context.view_layer.update()
                cs = [o.matrix_world @ Vector(c) for c in o.bound_box]
                L.set_origin(o, sum(cs, Vector((0, 0, 0))) / 8.0)
            wheels = cand
    P["wheels"] = wheels
    # materials: paint coat + glTF alpha fix
    for o in meshes:
        for slot in o.material_slots:
            m = slot.material
            if not m or not m.use_nodes:
                continue
            bs = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bs is None:
                continue
            nm = (m.name + " " + o.name).lower()
            if coat and any(k in nm for k in ("paint", "body", "car", "metal", "carro", "kuzov")) and "glass" not in nm:
                for sock in ("Coat Weight", "Clearcoat"):
                    if sock in bs.inputs:
                        bs.inputs[sock].default_value = coat
                        break
            if "glass" in nm or "window" in nm or "vidro" in nm:
                try:
                    m.surface_render_method = "BLENDED"
                except (AttributeError, TypeError):
                    pass
                m.blend_method = "BLEND" if hasattr(m, "blend_method") else m.blend_method
                m.show_transparent_back = False
                # glTF glass aksar opaque grey (alpha 1, transmission nahi) = raat me safed blown plane -> patla glass
                if not bs.inputs["Alpha"].links and bs.inputs["Alpha"].default_value >= 0.99:
                    bs.inputs["Alpha"].default_value = 0.12
                    bs.inputs["Roughness"].default_value = 0.05
                    if not bs.inputs["Base Color"].links:
                        bs.inputs["Base Color"].default_value = (0.75, 0.82, 0.88, 1.0)
                    if "Specular IOR Level" in bs.inputs:
                        bs.inputs["Specular IOR Level"].default_value = 0.45
    P.length = L_target
    P.dims = tuple(round(v, 2) for v in (hi - lo))
    LOADED[name] = credit_line(name)
    P.place(loc, rot_z)
    if cfg.get("names"):
        print(f"[models] {name} objects: {[(o.name, tuple(round(v, 2) for v in o.dimensions)) for o in meshes][:60]}", flush=True)
    # diorama base/sign (scooter ke saath zameen): kind scooter/bike me jo mesh model se zyada chauda/lamba ho, chhupao
    if cfg.get("kind") in ("scooter", "bike"):
        for o in meshes:
            dd = o.dimensions
            if max(dd.x, dd.y) > L_target * 1.15 or (dd.z < 0.08 * L_target and max(dd.x, dd.y) > L_target * 0.7):
                o.hide_render = o.hide_viewport = True
                print(f"[models] {name}: hide (base/diorama) {o.name} {tuple(round(v, 2) for v in dd)}", flush=True)
    print(f"[models] {name}: {f.name} meshes={len(meshes)} verts={sum(len(o.data.vertices) for o in meshes)} dims={P.dims} wheels={[w.name for w in wheels]}", flush=True)
    return P


def spin_wheels(P, f0, f1, speed_mps=8.0, r=None):
    """P["wheels"] ko apni sabse chhoti local axis ke around ghumao (origin centre hona chahiye)."""
    for w in P.get("wheels", []):
        dims = w.dimensions
        if max(dims) < 1e-4:
            continue
        axis = min(range(3), key=lambda i: dims[i])
        rad = r or max(dims) / 2 / max(1e-6, P.root.scale.x)
        w.rotation_mode = "XYZ"
        rot0 = w.rotation_euler.copy()
        w.keyframe_insert("rotation_euler", frame=f0)
        rot1 = rot0.copy()
        rot1[axis] += speed_mps / max(rad, 0.05) * (f1 - f0) / L.FPS * (-1 if axis == 1 else 1)
        w.rotation_euler = rot1
        w.keyframe_insert("rotation_euler", frame=f1)
        L.linear(w)


def credits():
    return [c for c in LOADED.values() if c]
