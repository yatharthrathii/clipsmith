"""ClipSmith reusable 3D assets (bpy, procedural, Eevee). Episodes: `import assets as A` (lib ke baad).

Geometry helpers: empty/inst/lathe_x/lathe_z/tube/helix/bool_cut/to_mesh/hidden_cutter/area_light/cpath
Materials (lazy, PBR CC0 textures + procedural): A.M("asphalt"), A.M("paint", color=...), A.M("steel") ...
Figures (stylised log, koi chehra detail nahi, helmet/cap/gloves): A.figure(name, pose="stand"|"ride"|"hold"|"crouch")
Vehicles: A.car(name, color, cutaway=False) (EV hatchback: battery pack, motor, inverter, HV cables),
          A.scooter(name, color, cutaway=False) (EV: battery under seat, hub motor), A.motorcycle(name, color)
City: A.road(...), A.footpath(...), A.building(...), A.tree(...), A.lamp(...), A.signal(...)
Station: A.dispenser(name), A.canopy(...), A.charger_ac(name), A.charger_dc(name)
Grid: A.transformer(name, scale), A.insulator(...), A.busbar(...), A.fence(...)
Battery: A.battery_pack(name, lid=False); Generation: A.thermal_plant(name), A.solar_array(...), A.wind_turbine(name)
Sab objects ek root empty ke neeche (dict return: root + named parts + all). Vehicles me "wheels" list (rotate for motion).
"""
from __future__ import annotations

import math
import os
import random

import bmesh
import bpy
import re
from pathlib import Path
from mathutils import Matrix, Vector

import lib as L
from lib import box, cone, cylinder, mat, pbr, plane, sphere, torus, wear

R = random.Random(21)


# ----------------------------------------------------------------------------- generic helpers
def noshadow(o):
    try:
        o.visible_shadow = False
    except AttributeError:
        pass


def empty(name, loc=(0, 0, 0), parent=None, rot=(0, 0, 0)):
    e = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(e)
    e.location = loc
    e.rotation_euler = rot
    if parent:
        e.parent = parent
    return e


def inst(src, name, loc=(0, 0, 0), rot=(0, 0, 0), scale=None, parent=None):
    o = src.copy()
    o.name = name
    bpy.context.collection.objects.link(o)
    o.location = loc
    o.rotation_euler = rot
    if scale:
        o.scale = scale if isinstance(scale, tuple) else (scale, scale, scale)
    if parent:
        o.parent = parent
    return o


def _mesh_obj(name, bm, material, smooth=True):
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if material:
        o.data.materials.append(material)
    return o


def lathe_x(name, prof, material, steps=48, close=True, smooth=True):
    bm = bmesh.new()
    pts = list(prof) + ([prof[0]] if close else [])
    vs = [bm.verts.new((x, 0.0, r)) for x, r in pts]
    es = [bm.edges.new((vs[i], vs[i + 1])) for i in range(len(vs) - 1)]
    bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, 0), axis=(1, 0, 0), angle=math.pi * 2, steps=steps, use_duplicate=False)
    return _mesh_obj(name, bm, material, smooth)


def lathe_z(name, prof, material, steps=48, close=True, smooth=True):
    bm = bmesh.new()
    pts = list(prof) + ([prof[0]] if close else [])
    vs = [bm.verts.new((r, 0.0, z)) for r, z in pts]
    es = [bm.edges.new((vs[i], vs[i + 1])) for i in range(len(vs) - 1)]
    bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, 0), axis=(0, 0, 1), angle=math.pi * 2, steps=steps, use_duplicate=False)
    return _mesh_obj(name, bm, material, smooth)


def multi_box(name, items, material, smooth=False):
    """Bahut saare boxes ek mesh me: items = [((cx,cy,cz),(sx,sy,sz)[,rot_z]), ...]."""
    bm = bmesh.new()
    for it in items:
        c, s = it[0], it[1]
        rz = it[2] if len(it) > 2 else 0.0
        r = bmesh.ops.create_cube(bm, size=1.0)
        vs = r["verts"]
        bmesh.ops.scale(bm, vec=s, verts=vs)
        if rz:
            bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(rz, 3, "Z"), verts=vs)
        bmesh.ops.translate(bm, vec=c, verts=vs)
    return _mesh_obj(name, bm, material, smooth)


def tube(name, pts, r, material, res=3, smooth=True, caps=True):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = res
    cu.use_fill_caps = caps
    sp = cu.splines.new("NURBS" if (smooth and len(pts) > 2) else "POLY")
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (p[0], p[1], p[2], 1.0)
    if sp.type == "NURBS":
        sp.order_u = min(4, len(pts))
        sp.use_endpoint_u = True
    o = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    return o


def helix(name, r, length, turns, wire, material, ppt=14):
    n = int(turns * ppt)
    pts = [(r * math.cos(2 * math.pi * i / ppt), r * math.sin(2 * math.pi * i / ppt), length * i / n) for i in range(n + 1)]
    return tube(name, pts, wire, material, res=2, smooth=True)


def to_mesh(o):
    """Curve/text -> mesh object (same name/parent/transform), bina bpy.ops.convert."""
    if o.type == "MESH":
        return o
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    for m in o.data.materials:
        if m is not None and m.name not in me.materials:
            me.materials.append(m)
    old = o.data
    n = bpy.data.objects.new(o.name + "_m", me)
    bpy.context.collection.objects.link(n)
    n.matrix_world = o.matrix_world.copy()
    n.parent = o.parent
    if o.parent:
        n.matrix_parent_inverse = o.matrix_parent_inverse.copy()
    n.hide_render = o.hide_render
    for ch in list(o.children):
        ch.parent = n
    nm = o.name
    bpy.data.objects.remove(o)
    n.name = nm
    o = n
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.to_mesh(o.data)
    bm.free()
    return o


def nonmanifold(o):
    bm = bmesh.new()
    bm.from_mesh(o.data)
    n = sum(1 for e in bm.edges if len(e.link_faces) != 2)
    bm.free()
    return n


HIDDEN = []


def hidden_cutter(o):
    o["_hidden"] = 1
    o.hide_render = True
    o.display_type = "WIRE"
    noshadow(o)
    HIDDEN.append(o)
    return o


def rehide():
    """show_only ke baad hidden cutters dobara render se bahar."""
    for o in HIDDEN:
        try:
            o.hide_render = True
            o.hide_viewport = False
        except ReferenceError:
            pass


def bool_cut(target, cutter, name="Cut", op="DIFFERENCE", apply=False, solver="EXACT"):
    md = target.modifiers.new(name, "BOOLEAN")
    md.operation = op
    md.object = cutter
    try:
        md.solver = solver
    except TypeError:
        pass
    if apply:
        apply_mods(target)
        return None
    return md


def apply_mods(o):
    """Saare modifiers bake (evaluated mesh -> object data), bina bpy.ops."""
    if not o.modifiers:
        return o
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(o.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    for m in o.data.materials:
        if m is not None and m.name not in me.materials:
            me.materials.append(m)
    old = o.data
    o.data = me
    o.modifiers.clear()
    if old.users == 0:
        bpy.data.meshes.remove(old)
    return o


def area_light(name, loc, size, energy, color=(1, 1, 1), target=None, size_y=None):
    o = L.light_obj(name, "AREA", loc)
    o.data.energy = energy
    o.data.color = color
    o.data.shape = "RECTANGLE" if size_y else "SQUARE"
    o.data.size = size
    if size_y:
        o.data.size_y = size_y
    if target is not None:
        L.look_at(o, target)
    return o


def cpath(frames, loc0, loc1, tgt0, tgt1, lens=35, lens1=None, dof=None, dof1=None, sway=0.0, start=1, ease_fn=None):
    L.cam_path(frames, loc0, loc1, tgt0, tgt1, lens=lens, sway=sway, lens1=lens1, dof=dof or (50, 16), start=start, ease_fn=ease_fn)
    if dof and dof1:
        for f in range(start, start + frames):
            u = L.ease((f - start) / max(frames - 1, 1))
            L.cam.data.dof.focus_distance = dof[0] + (dof1[0] - dof[0]) * u
            L.cam.data.dof.aperture_fstop = dof[1] + (dof1[1] - dof[1]) * u
            L.cam.data.dof.keyframe_insert("focus_distance", frame=f)
            L.cam.data.dof.keyframe_insert("aperture_fstop", frame=f)


def light_key(lt, energy, frame):
    lt.data.energy = energy
    lt.data.keyframe_insert("energy", frame=frame)


def alpha_key(m, a, frame):
    s = L.bsdf(m).inputs["Alpha"]
    s.default_value = a
    s.keyframe_insert("default_value", frame=frame)


def coat(m, w=0.5, rough=0.06):
    b = L.bsdf(m)
    for k, v in (("Coat Weight", w), ("Coat Roughness", rough), ("Clearcoat", w)):
        if k in b.inputs:
            b.inputs[k].default_value = v
    return m


PARTS = []          # saare Parts (lint + scene cache ke liye)
AUTO_SETTLE = False  # True: Part.place() figures/vehicles ko ray se surface pe snap kare (shots me, jab sirf apna group visible ho)


class Part(dict):
    """root + parts; .add(o, key) parent karta hai; .all list. kind: 'prop'|'figure'|'vehicle' (lint rest check figure/vehicle pe)."""
    _is_part = True

    def __init__(self, name, loc=(0, 0, 0), rot=(0, 0, 0), kind="prop"):
        super().__init__()
        self["root"] = empty(name + "_root", loc, rot=rot)
        self["all"] = []
        self.name = name
        self.kind = kind
        self.pose = None
        self.scale = 1.0
        self["root"]["_part"] = name
        PARTS.append(self)

    @classmethod
    def _from_dict(cls, name, d):
        """Scene cache load: handles se Part wapas (naya empty nahi banta)."""
        P = cls.__new__(cls)
        dict.__init__(P)
        P.update(d)
        P.name = name
        root = d.get("root")
        P.kind = (root.get("_kind") if root else None) or "prop"
        P.pose = root.get("_pose") if root else None
        P.scale = float(root.get("_scale", 1.0)) if root else 1.0
        PARTS.append(P)
        return P

    @property
    def root(self):
        return self["root"]

    def set_kind(self, kind, pose=None, scale=1.0):
        self.kind, self.pose, self.scale = kind, pose, scale
        self["root"]["_kind"] = kind
        if pose:
            self["root"]["_pose"] = pose
        self["root"]["_scale"] = scale
        return self

    def add(self, o, key=None, parent=None):
        o.parent = parent or self["root"]
        if key:
            self[key] = o
        try:
            o["_part"] = self.name
            if key:
                o["_key"] = key
        except (TypeError, AttributeError):
            pass
        self["all"].append(o)
        return o

    def place(self, loc, rot_z=0.0, settle=None):
        """Root rakho. settle (ya AUTO_SETTLE) + kind figure/vehicle: ray se neeche wali surface pe snap (z guess nahi)."""
        loc = tuple(loc) + ((0.0,) if len(loc) == 2 else ())
        self["root"].location = loc
        self["root"].rotation_euler = (0, 0, math.radians(rot_z))
        if (AUTO_SETTLE if settle is None else settle) and self.kind in ("figure", "vehicle"):
            globals()["settle"](self)
        return self

    def meshes(self):
        return [o for o in self["all"] if getattr(o, "type", None) == "MESH"]


L.PART_FACTORY = Part._from_dict


def _bbox_in(o, space_inv):
    """Object ke bbox corners kisi space me (space_inv = target.matrix_world.inverted())."""
    return [space_inv @ (o.matrix_world @ Vector(c)) for c in o.bound_box]


def stand_on(P, z=0.0, surface=None):
    """Part ka sabse neecha point z (ya surface object ka top) pe rakho: haath se z guess nahi."""
    bpy.context.view_layer.update()
    if surface is not None:
        z = max(v.z for v in _bbox_in(surface, Matrix.Identity(4)))
    ms = [o for o in P.meshes() if not o.hide_render and not o.get("_hidden")]
    if not ms:
        return P
    lo = min(v.z for o in ms for v in _bbox_in(o, Matrix.Identity(4)))
    P.root.location.z += (z - lo)
    bpy.context.view_layer.update()
    return P


def sit_on(fig, seat, dx=0.0, dy=0.0, rot_z=90.0, parent=None, lift=0.005):
    """Figure (pose sit/ride) ko seat object ke top pe bithao: hips ka neecha = seat top. Figure ka root seat ke parent
    (vehicle root) ke neeche parent hota hai; rot_z 90 = figure +x dekhta hai (vehicle ki taraf)."""
    bpy.context.view_layer.update()
    par = parent or seat.parent
    inv = par.matrix_world.inverted() if par else Matrix.Identity(4)
    bb = _bbox_in(seat, inv)
    top = max(v.z for v in bb)
    cx = (min(v.x for v in bb) + max(v.x for v in bb)) / 2
    cy = (min(v.y for v in bb) + max(v.y for v in bb)) / 2
    s = getattr(fig, "scale", 1.0) or 1.0
    fig.root.parent = par
    fig.root.matrix_parent_inverse = Matrix.Identity(4)
    hz = 0.85 * s
    if fig.get("arm") is not None:
        # rigged human: current frame ke pose me hips bone root se kitna upar (pehle anim() + frame_set(sitting frame))
        bpy.context.view_layer.update()
        arm = fig["arm"]
        hips = arm.matrix_world @ arm.pose.bones["mixamorig:Hips"].head
        hz = hips.z - fig.root.matrix_world.translation.z - 0.09
    fig.root.location = (cx + dx, cy + dy, top - hz + lift)
    fig.root.rotation_euler = (0, 0, math.radians(rot_z))
    # vehicle ke P["all"] me rider ke objects bhi: hide/show vehicle = rider bhi (warna bike chhupne pe rider hawa me reh jaata hai)
    for Q in PARTS:
        if Q.get("root") is par and Q is not fig:
            for o in list(fig["all"]) + [fig.root]:
                if o not in Q["all"]:
                    Q["all"].append(o)
            break
    bpy.context.view_layer.update()
    return fig


def _rest_gap(objs, dg, own=(), max_hits=6, skip_parts=False):
    """objs ka world min-z point se seedha neeche sabse paas wali surface (apne objects, volumes, _nolint, tags skip)
    -> (gap, hit_name). Per-object ray cast (scene ray apne pair se hi takrata tha). hit nahi -> (None, None)."""
    lo, lo_c = None, None
    for o in objs:
        ev = o.evaluated_get(dg)
        if ev.hide_render:
            continue
        mw = ev.matrix_world
        me = ev.data
        if me is not None and len(me.vertices) and len(me.vertices) < 20000:
            # asli vertices (rotated tyre ka AABB 13 cm neeche tak jaata tha)
            co = [0.0] * (len(me.vertices) * 3)
            me.vertices.foreach_get("co", co)
            zmin, cmin = None, None
            for i in range(0, len(co), 3):
                w = mw @ Vector((co[i], co[i + 1], co[i + 2]))
                if zmin is None or w.z < zmin:
                    zmin, cmin = w.z, w
            bb = [mw @ Vector(cc) for cc in ev.bound_box]
            z = zmin
            c = Vector(((min(v.x for v in bb) + max(v.x for v in bb)) / 2, (min(v.y for v in bb) + max(v.y for v in bb)) / 2, z))
        else:
            bb = [mw @ Vector(cc) for cc in ev.bound_box]
            z = min(v.z for v in bb)
            c = Vector(((min(v.x for v in bb) + max(v.x for v in bb)) / 2, (min(v.y for v in bb) + max(v.y for v in bb)) / 2, z))
        if lo is None or z < lo:
            lo = z
            lo_c = Vector((c.x, c.y, z))          # ray object ke bbox centre xy se (sabse neeche wala vertex kinare pe ho sakta hai)
    if lo is None:
        return None, None
    own_names = {o.name for o in own}
    org = lo_c + Vector((0, 0, 0.25))        # pair se kaafi upar se neeche dekho (slab ke andar se ray galat jaati thi)
    best, best_name = None, None
    if "--lintdbg" in L.argv and own:
        for nm in ("c_bike0_seat", "c_car0_seat_fl"):
            so = bpy.data.objects.get(nm)
            if so:
                sev = so.evaluated_get(dg)
                sb = [sev.matrix_world @ Vector(c) for c in sev.bound_box]
                print(f"[lintdbg] {nm}: hide_render={sev.hide_render} hide_vp={so.hide_viewport} bbox x {min(v.x for v in sb):.2f}..{max(v.x for v in sb):.2f} y {min(v.y for v in sb):.2f}..{max(v.y for v in sb):.2f} z {min(v.z for v in sb):.2f}..{max(v.z for v in sb):.2f} | org {tuple(round(v, 2) for v in org)} own0={own[0].name}", flush=True)
    skip_names = set()
    if skip_parts:
        for Q in PARTS:
            if Q.kind in ("figure", "vehicle"):
                skip_names.update(x.name for x in Q["all"])
    for o in bpy.context.scene.objects:
        if o.type != "MESH" or o.name in own_names or o.get("_nolint") or o.get("_tag") or o.name in skip_names:
            continue
        ev = o.evaluated_get(dg)
        if ev.hide_render:
            continue
        bb = [ev.matrix_world @ Vector(c) for c in ev.bound_box]
        if not (min(v.x for v in bb) - 0.01 <= org.x <= max(v.x for v in bb) + 0.01 and min(v.y for v in bb) - 0.01 <= org.y <= max(v.y for v in bb) + 0.01):
            continue
        if min(v.z for v in bb) > org.z or max(v.z for v in bb) < org.z - 6.0:
            continue
        if L._is_volume(o):
            continue
        inv = ev.matrix_world.inverted()
        lo_org = inv @ org
        lo_dir = (inv.to_3x3() @ Vector((0, 0, -1))).normalized()
        ok, loc, nrm, idx = ev.ray_cast(lo_org, lo_dir, distance=50.0)
        if "--lintdbg" in L.argv and own and "hips" in own[0].name[:0] + str([x.name for x in own if "hips" in x.name]):
            print(f"[lintdbg] {own[0].name.rsplit('_', 1)[0]} org={tuple(round(v, 2) for v in org)} cand={o.name} hit={ok} z={(ev.matrix_world @ loc).z if ok else None}", flush=True)
        if not ok:
            continue
        z = (ev.matrix_world @ loc).z
        if z <= org.z and (best is None or z > best):
            best, best_name = z, o.name
    if best is None:
        return None, None
    return lo - best, best_name


def lint_rest(name, f, opts):
    """Figures/vehicles zameen ya seat pe tike hain? (hawa me = warning). Hips bhi seat pe (sit/ride pose)."""
    out = []
    dg = bpy.context.evaluated_depsgraph_get()
    for P in PARTS:
        if P.kind not in ("figure", "vehicle"):
            continue
        root = P.get("root")
        if root is None:
            continue
        try:
            if root.evaluated_get(dg).hide_render:
                continue
        except ReferenceError:
            continue
        ms = [o for o in P.meshes() if not o.evaluated_get(dg).hide_render]
        if not ms:
            continue
        mounted = P.kind == "figure" and root.parent is not None          # rider/driver: pair latak sakte hain, hips check kaafi
        gap, under = (None, None) if mounted else _rest_gap(ms, dg, own=P["all"])
        tol = 0.08 if (P.kind == "figure" and P.pose in ("sit", "ride")) else 0.03
        if mounted:
            pass
        elif gap is None:
            out.append(f"{name} f{f}: '{P.name}' ({P.kind}) ke neeche 6 m tak kuch nahi")
        elif gap < -0.06:
            out.append(f"{name} f{f}: '{P.name}' ({P.kind}) {-gap * 100:.0f} cm '{under}' ke ANDAR dhansa")
        elif gap > tol:
            out.append(f"{name} f{f}: '{P.name}' ({P.kind}) hawa me: {gap * 100:.0f} cm upar '{under}' se")
        if P.kind == "figure" and (P.pose in ("sit", "ride", "ride_bike", "drive") or mounted) and P.get("hips") is not None:
            g2, u2 = _rest_gap([P["hips"]], dg, own=P["all"])
            if g2 is not None and g2 > 0.06:
                out.append(f"{name} f{f}: '{P.name}' hips seat se {g2 * 100:.0f} cm upar ('{u2}')")
    return out


L.LINT_HOOKS.append(lint_rest)


def _on_save():
    for o in HIDDEN:
        try:
            o["_hidden"] = 1
        except ReferenceError:
            pass


def _on_load():
    """Scene cache load: lazy material cache + hidden cutters + Parts registry wapas."""
    _MAT.clear()
    for m in bpy.data.materials:
        k = m.get("_mkey")
        if k:
            try:
                _MAT[_mkey_load(k)] = m
            except Exception:  # noqa: BLE001
                pass
    HIDDEN.clear()
    for o in bpy.data.objects:
        if o.get("_hidden"):
            HIDDEN.append(o)
    PARTS.clear()


def _mkey_dump(k):
    import json
    return json.dumps(k)


def _mkey_load(sk):
    import json

    def tup(v):
        return tuple(tup(x) for x in v) if isinstance(v, list) else v
    return tup(json.loads(sk))


L.ON_SAVE.append(_on_save)
L.ON_LOAD.append(_on_load)


# ----------------------------------------------------------------------------- materials (lazy cache)
_MAT = {}


def M(kind, color=None, key=None, **kw):
    """Shared materials. kind: asphalt, concrete, concrete_smooth, paint(color), glass, tyre, rim, plastic, plastic_white,
    steel, steel_brushed, alu, metal_black, rubber, brass, skin(color), cloth(color), hair, orange_hv, copper, led(color),
    grass, trunk, leaf, yellow, white_line, sign(color), backdrop."""
    k = key or (kind, tuple(color) if color else None)
    if k in _MAT:
        return _MAT[k]
    c = color
    if kind == "asphalt":
        m = pbr("asphalt", scale=3.0, tint=(0.8, 0.8, 0.82), rough=1.0, bump=0.4, bump_dist=0.02, mat_name="asphalt")
    elif kind == "concrete":
        m = pbr("concrete_floor_worn", scale=2.4, tint=(0.95, 0.94, 0.92), rough=1.0, bump=0.35, bump_dist=0.012, mat_name="concrete")
    elif kind == "concrete_smooth":
        m = pbr("concrete_smooth", scale=1.6, tint=c or (0.9, 0.88, 0.85), rough=1.0, bump=0.3, bump_dist=0.01, mat_name="concrete_smooth")
    elif kind == "paint":
        m = mat(f"paint_{k}", c or (0.7, 0.7, 0.72), rough=0.35, metal=0.4)
        coat(m, 0.7, 0.05)
        L.detail(m, scale=3, color_var=0.02, rough_var=0.06)
    elif kind == "glass":
        m = mat("car_glass", (0.04, 0.06, 0.08), rough=0.05, metal=0.3)
    elif kind == "glass_ws":
        m = glass_mat("glass_ws", 0.08, tint=(0.80, 0.88, 0.94))
    elif kind == "glass_side":
        m = glass_mat("glass_side", 0.14, tint=(0.72, 0.80, 0.86))
    elif kind == "glass_head":
        m = glass_mat("glass_head", 0.5, tint=(0.9, 0.92, 0.95), rough=0.1)
    elif kind == "tail_lamp":
        m = mat("tail_lamp", (0.8, 0.08, 0.05), rough=0.2, emit=0.15, emit_color=(1.0, 0.1, 0.05))
        L.bsdf(m).inputs["Alpha"].default_value = 0.9
        for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
            try:
                setattr(m, attr, val)
            except (AttributeError, TypeError):
                pass
    elif kind == "chrome":
        m = mat("chrome", (0.85, 0.86, 0.88), rough=0.12, metal=1.0)
    elif kind == "tyre":
        m = pbr("rubber", scale=0.35, tint=(0.75, 0.75, 0.75), rough=1.1, bump=0.3, bump_dist=0.003, mat_name="tyre")
    elif kind == "rim":
        m = mat("rim", (0.6, 0.61, 0.63), rough=0.35, metal=0.9)
    elif kind == "plastic":
        m = pbr("plastic_black", scale=0.3, tint=c or (1.0, 1.0, 1.0), rough=1.0, bump=0.2, bump_dist=0.002, mat_name=f"plastic_{k}")
    elif kind == "plastic_white":
        m = pbr("plastic_white", scale=0.6, tint=c or (0.95, 0.96, 0.97), rough=1.1, bump=0.15, bump_dist=0.002, mat_name=f"plasticw_{k}")
    elif kind == "steel":
        m = pbr("steel_scratched", scale=0.25, tint=c or (0.9, 0.9, 0.92), rough=1.0, bump=0.25, bump_dist=0.0006, mat_name=f"steel_{k}")
    elif kind == "steel_brushed":
        m = pbr("steel_brushed", scale=0.2, tint=(0.95, 0.95, 0.97), rough=1.0, bump=0.3, bump_dist=0.0005, mat_name="steel_brushed")
    elif kind == "alu":
        m = pbr("alu_cast", scale=0.3, tint=(1.4, 1.34, 1.24), rough=0.95, metal=0.55, bump=0.25, bump_dist=0.001, mat_name="alu")
        wear(m, scratches=0.25, dust=0.1, scale=0.3)
    elif kind == "metal_black":
        m = pbr("metal_powder_black", scale=0.6, tint=c or (1.0, 1.0, 1.05), rough=1.0, bump=0.2, bump_dist=0.002, mat_name=f"metalb_{k}")
    elif kind == "metal_painted":
        m = pbr("metal_painted_blue", scale=0.8, tint=c or (1.0, 1.0, 1.0), rough=1.0, bump=0.3, bump_dist=0.003, mat_name=f"metalp_{k}")
    elif kind == "rubber":
        m = pbr("rubber", scale=0.12, tint=(0.9, 0.9, 0.92), rough=1.0, bump=0.3, bump_dist=0.0006, mat_name="rubber")
    elif kind == "brass":
        m = pbr("brass", scale=0.1, tint=(1.0, 0.92, 0.8), rough=1.3, bump=0.2, bump_dist=0.0002, mat_name="brass")
    elif kind == "skin":
        m = mat(f"skin_{k}", c or (0.55, 0.36, 0.25), rough=0.6)
        L.detail(m, scale=8, color_var=0.04, rough_var=0.1)
    elif kind == "cloth":
        m = mat(f"cloth_{k}", c or (0.8, 0.8, 0.78), rough=0.9)
        L.detail(m, scale=30, color_var=0.05, rough_var=0.05, bump=0.1)
    elif kind == "hair":
        m = mat("hair", (0.04, 0.03, 0.025), rough=0.7)
    elif kind == "orange_hv":
        m = mat("hv_orange", (0.95, 0.38, 0.05), rough=0.5)
    elif kind == "copper":
        m = mat("copper", (0.85, 0.5, 0.3), rough=0.35, metal=1.0)
    elif kind == "led":
        m = mat(f"led_{k}", c or (0.3, 1.0, 0.4), rough=0.4, emit=4.0, emit_color=c or (0.3, 1.0, 0.4))
    elif kind == "grass":
        m = mat("grass", (0.16, 0.30, 0.10), rough=0.95)
        L.detail(m, scale=1.5, color_var=0.18, rough_var=0.05, bump=0.3)
    elif kind == "trunk":
        m = mat("trunk", (0.22, 0.16, 0.11), rough=0.9)
        L.detail(m, scale=6, color_var=0.15, rough_var=0.1, bump=0.4)
    elif kind == "leaf":
        m = mat(f"leaf_{k}", c or (0.14, 0.32, 0.12), rough=0.85)
        L.detail(m, scale=4, color_var=0.2, rough_var=0.1, bump=0.5)
    elif kind == "yellow":
        m = mat("yellow_paint", (0.9, 0.7, 0.1), rough=0.6)
        L.detail(m, scale=4, color_var=0.06, rough_var=0.1)
    elif kind == "white_line":
        m = mat("white_line", (0.85, 0.85, 0.8), rough=0.8)
    elif kind == "sign":
        m = mat(f"sign_{k}", c or (0.9, 0.9, 0.9), rough=0.5)
    elif kind == "backdrop":
        m = mat("backdrop", c or (0.2, 0.205, 0.21), rough=0.9)
    elif kind == "emissive":
        m = mat(f"emit_{k}", c or (1, 1, 1), rough=0.5, emit=kw.get("emit", 2.0), emit_color=c or (1, 1, 1))
    elif kind == "cell":
        m = mat("cell_blue", (0.12, 0.25, 0.55), rough=0.45, metal=0.2)
        L.detail(m, scale=40, color_var=0.05, rough_var=0.1)
    elif kind == "pcb":
        m = mat("pcb", (0.05, 0.25, 0.12), rough=0.5)
    else:
        m = mat(f"gen_{k}", c or (0.5, 0.5, 0.5), rough=0.6)
    _MAT[k] = m
    try:
        m["_mkey"] = _mkey_dump(k)
    except (TypeError, ValueError):
        pass
    return m


# ----------------------------------------------------------------------------- stylised figure
POSES = {
    # (torso_lean_x, head_x, armL(sh_x, sh_z, el), armR(sh_x, sh_z, el), legL(hip_x, knee), legR(hip_x, knee))  degrees
    "stand": (0, 0, (8, 6, 15), (8, -6, 15), (0, 0), (0, 0)),
    "walk": (3, 0, (30, 4, 25), (-28, -4, 20), (-22, 10), (24, 35)),
    "hold": (6, 10, (-50, 12, 70), (-62, -16, 55), (4, 0), (-4, 0)),        # dono haath saamne, nozzle/connector
    "ride": (18, -5, (-45, 14, 40), (-45, -14, 40), (-85, 95), (-85, 95)),  # scooter pe baitha
    "ride_bike": (25, -8, (-30, 16, 35), (-30, -16, 35), (-80, 100), (-80, 100)),
    "crouch": (35, 5, (-40, 10, 60), (-40, -10, 60), (-95, 110), (-95, 110)),
    "phone": (4, 25, (-70, 10, 110), (8, -6, 15), (0, 0), (0, 0)),
    "point": (2, 0, (8, 6, 15), (-75, -20, 10), (0, 0), (0, 0)),
    "sit": (5, 0, (-20, 8, 40), (-20, -8, 40), (-88, 90), (-88, 90)),
    "drive": (4, 0, (-50, 8, 30), (-50, -8, 30), (-95, 40), (-95, 40)),   # car seat (neecha): ghutne upar, pair pedals tak
}


def figure(name, pose="stand", shirt=(0.8, 0.8, 0.78), pants=(0.16, 0.18, 0.24), skin=(0.55, 0.36, 0.25), helmet=None,
           cap=None, gloves=None, glasses=False, scale=1.0, hair=True):
    """Stylised insaan (~1.72 m * scale), origin paon ke beech. helmet=(r,g,b) full-face, cap=(r,g,b).
    Return Part with joints: pelvis, torso, head, upL/foreL/handL, upR/foreR/handR, thighL/shinL, thighR/shinR."""
    P = Part(name)
    P.set_kind("figure", pose, scale)
    s = scale
    M_skin = M("skin", skin)
    M_sh = M("cloth", shirt)
    M_pt = M("cloth", pants)
    tl, hx, (als, alz, ale), (ars, arz, are), (hlx, klx), (hrx, krx) = POSES.get(pose, POSES["stand"])
    pelvis = empty(name + "_pelvis", (0, 0, 0.96 * s), P.root, rot=(0, 0, 0))
    P["pelvis"] = pelvis
    hips = cylinder(name + "_hips", 0.17 * s, 0.22 * s, (0, 0, 0.0), material=M_pt, verts=20)
    hips.scale = (1.0, 0.75, 1.0)
    P.add(hips, "hips", pelvis)
    torso_e = empty(name + "_torso", (0, 0, 0.10 * s), pelvis, rot=(math.radians(tl), 0, 0))
    P["torso"] = torso_e
    chest = cylinder(name + "_chest", 0.19 * s, 0.50 * s, (0, 0, 0.25 * s), material=M_sh, verts=24)
    chest.scale = (1.0, 0.68, 1.0)
    P.add(chest, "chest", torso_e)
    sh = sphere(name + "_shoulders", 0.21 * s, (0, 0, 0.50 * s), M_sh, seg=16)
    sh.scale = (1.0, 0.65, 0.35)
    P.add(sh, None, torso_e)
    neck = cylinder(name + "_neck", 0.055 * s, 0.10 * s, (0, 0, 0.55 * s), material=M_skin, verts=12)
    P.add(neck, None, torso_e)
    head_e = empty(name + "_head", (0, 0, 0.60 * s), torso_e, rot=(math.radians(hx), 0, 0))
    P["head"] = head_e
    head = sphere(name + "_skull", 0.105 * s, (0, 0, 0.10 * s), M_skin, seg=20)
    head.scale = (0.92, 1.0, 1.12)
    P.add(head, "skull", head_e)
    if hair and not helmet:
        hr = sphere(name + "_hair", 0.108 * s, (0, 0.012 * s, 0.125 * s), M("hair"), seg=16)
        hr.scale = (0.94, 0.95, 0.85)
        P.add(hr, None, head_e)
    if cap and not helmet:
        cp = sphere(name + "_cap", 0.112 * s, (0, 0.01 * s, 0.13 * s), M("cloth", cap), seg=16)
        cp.scale = (0.95, 0.95, 0.7)
        P.add(cp, None, head_e)
        pk = box(name + "_peak", (0.16 * s, 0.09 * s, 0.012 * s), (0, -0.12 * s, 0.14 * s), M("cloth", cap), bevel=0.004)
        P.add(pk, None, head_e)
    if helmet:
        hm = sphere(name + "_helmet", 0.125 * s, (0, 0.0, 0.11 * s), M("plastic", helmet), seg=24)
        hm.scale = (0.98, 1.05, 1.0)
        P.add(hm, "helmet", head_e)
        vis = box(name + "_visor", (0.17 * s, 0.03 * s, 0.075 * s), (0, -0.115 * s, 0.11 * s), M("glass"), bevel=0.01)
        P.add(vis, None, head_e)
    if glasses:
        gl = box(name + "_glasses", (0.15 * s, 0.02 * s, 0.035 * s), (0, -0.10 * s, 0.11 * s), M("glass"), bevel=0.006)
        P.add(gl, None, head_e)
    # arms
    for side, sx, (shx, shz, el) in (("L", 1, (als, alz, ale)), ("R", -1, (ars, arz, are))):
        up_e = empty(f"{name}_up{side}", (sx * 0.23 * s, 0, 0.48 * s), torso_e, rot=(math.radians(shx), 0, math.radians(sx * shz)))
        P[f"up{side}"] = up_e
        ua = cylinder(f"{name}_ua{side}", 0.048 * s, 0.30 * s, (0, 0, -0.15 * s), material=M_sh, verts=12)
        P.add(ua, None, up_e)
        P.add(sphere(f"{name}_elb{side}", 0.046 * s, (0, 0, -0.30 * s), M_skin, seg=10), None, up_e)
        fo_e = empty(f"{name}_fore{side}", (0, 0, -0.30 * s), up_e, rot=(math.radians(-el), 0, 0))
        P[f"fore{side}"] = fo_e
        fa = cylinder(f"{name}_fa{side}", 0.040 * s, 0.27 * s, (0, 0, -0.135 * s), material=M_skin, verts=12)
        P.add(fa, None, fo_e)
        hd = sphere(f"{name}_hand{side}", 0.045 * s, (0, 0, -0.29 * s), M("cloth", gloves) if gloves else M_skin, seg=10)
        hd.scale = (0.8, 0.5, 1.1)
        P.add(hd, f"hand{side}", fo_e)
        P[f"grip{side}"] = empty(f"{name}_grip{side}", (0, -0.02 * s, -0.30 * s), fo_e)   # props yahan parent karo (uniform scale)
    # legs
    for side, sx, (hpx, kn) in (("L", 1, (hlx, klx)), ("R", -1, (hrx, krx))):
        th_e = empty(f"{name}_thigh{side}", (sx * 0.095 * s, 0, -0.08 * s), pelvis, rot=(math.radians(hpx), 0, 0))
        P[f"thigh{side}"] = th_e
        th = cylinder(f"{name}_th{side}", 0.075 * s, 0.44 * s, (0, 0, -0.22 * s), material=M_pt, verts=14)
        P.add(th, None, th_e)
        P.add(sphere(f"{name}_knee{side}", 0.066 * s, (0, 0, -0.44 * s), M_pt, seg=10), None, th_e)
        sh_e = empty(f"{name}_shin{side}", (0, 0, -0.44 * s), th_e, rot=(math.radians(kn), 0, 0))
        P[f"shin{side}"] = sh_e
        shn = cylinder(f"{name}_sh{side}", 0.058 * s, 0.42 * s, (0, 0, -0.21 * s), material=M_pt, verts=14)
        P.add(shn, None, sh_e)
        shoe = box(f"{name}_shoe{side}", (0.10 * s, 0.26 * s, 0.07 * s), (0, -0.04 * s, -0.445 * s), M("plastic", (0.3, 0.3, 0.3)), bevel=0.02)
        P.add(shoe, None, sh_e)
    for o in P["all"]:
        noshadow(o) if o.type == "EMPTY" else None
    return P


def mount(fig, vehicle, loc=None, dx=0.08):
    """Figure ko vehicle pe bithao (figure -y ko dekhta hai -> +x facing). loc None = vehicle['seat'] ke top pe
    geometry se (sit_on); loc do to purana haath wala tareeka (isi se ek baar rider 47 cm upar tha)."""
    if loc is None and vehicle.get("seat") is not None:
        return sit_on(fig, vehicle["seat"], dx=dx, parent=vehicle.root)
    fig.root.parent = vehicle.root
    fig.root.location = loc or (-0.2, 0, 0.47)
    fig.root.rotation_euler = (0, 0, math.radians(90))
    return fig


def hold(fig, prop_root, side="R", rot=(0, -90, 0), loc=(0, 0, 0)):
    """Prop ko haath (grip empty) me parent karo."""
    prop_root.parent = fig[f"grip{side}"]
    prop_root.location = loc
    prop_root.rotation_euler = tuple(math.radians(a) for a in rot)
    return prop_root


def figure_walk_cycle(P, f0, f1, period=24, amp=28.0):
    """Walk: thighs/arms oscillate (hip rotation), f0..f1."""
    for f in range(f0, f1 + 1, 2):
        ph = 2 * math.pi * (f - f0) / period
        a = amp * math.sin(ph)
        for side, sgn in (("L", 1), ("R", -1)):
            th = P[f"thigh{side}"]
            th.rotation_euler = (math.radians(sgn * a), 0, 0)
            th.keyframe_insert("rotation_euler", frame=f)
            sh = P[f"shin{side}"]
            sh.rotation_euler = (math.radians(max(0.0, sgn * a) * 1.2 + 8), 0, 0)
            sh.keyframe_insert("rotation_euler", frame=f)
            up = P[f"up{side}"]
            up.rotation_euler = (math.radians(-sgn * a * 0.8), 0, math.radians(sgn * 6))
            up.keyframe_insert("rotation_euler", frame=f)


# ----------------------------------------------------------------------------- wheels + vehicles
def wheel(name, r=0.31, w=0.20, rim_r=0.19, parent=None, spokes=5):
    """Tyre (torus-ish lathe) + rim disc + spokes; axis along Y (car ke liye). Root empty = wheel centre."""
    e = empty(name + "_e", (0, 0, 0), parent)
    ty = lathe_z(name + "_tyre", [(r, w / 2 - 0.03), (r - 0.02, w / 2), (rim_r + 0.03, w / 2), (rim_r + 0.03, -w / 2),
                                  (r - 0.02, -w / 2), (r, -w / 2 + 0.03)], M("tyre"), steps=40)
    ty.rotation_euler = (math.pi / 2, 0, 0)
    ty.parent = e
    rim = cylinder(name + "_rim", rim_r, w * 0.5, (0, 0, 0), rot=(math.pi / 2, 0, 0), material=M("rim"), verts=32)
    rim.parent = e
    hub = cylinder(name + "_hub", rim_r * 0.35, w * 0.55, (0, 0, 0), rot=(math.pi / 2, 0, 0), material=M("metal_black"), verts=16)
    hub.parent = e
    sp = []
    for k in range(spokes):
        a = 2 * math.pi * k / spokes
        sp.append(((rim_r * 0.55 * math.cos(a), 0, rim_r * 0.55 * math.sin(a)), (rim_r * 0.9, w * 0.3, rim_r * 0.22), 0))
    # spokes as boxes rotated around Y: build with multi_box on XZ then rotate each -> simpler: separate boxes
    objs = [ty, rim, hub]
    for k in range(spokes):
        a = 2 * math.pi * k / spokes
        b = box(f"{name}_sp{k}", (rim_r * 0.22, w * 0.3, rim_r * 0.95), (0, 0, 0), M("metal_black"), bevel=0.01)
        b.rotation_euler = (0, a, 0)
        b.parent = e
        objs.append(b)
    return e, objs


def spin_wheels(wheels, f0, f1, speed_mps, r=0.31, reverse=False):
    """Wheel roots ko Y-axis pe ghumao: angle = dist / r."""
    for e in wheels:
        for f in (f0, f1):
            ang = speed_mps * (f - f0) / L.FPS / r * (-1 if reverse else 1)
            e.rotation_euler = (0, ang, 0)
            e.keyframe_insert("rotation_euler", frame=f)
        L.linear(e)


def car(name, color=(0.75, 0.76, 0.78), cutaway=False, charge_port=True, hatch=True):
    """EV hatchback ~3.95 m lamba, +X aage, origin zameen pe gaadi ke beech. Parts: body, glass, wheels(list), port_flap,
    cutaway=True: battery (modules), motor, gearbox, inverter, hv cables, coolant, struts + 'cutter' (half, +y side hat-ta hai)."""
    P = Part(name)
    P.set_kind("vehicle")
    Mp = M("paint", color)
    # body shell: lower box + nose + cabin glass + roof; arches boolean
    body = box(name + "_body", (3.95, 1.72, 0.60), (0.0, 0, 0.52), Mp, bevel=0.09)
    nose = box(name + "_nose", (0.95, 1.55, 0.36), (1.95, 0, 0.56), Mp, bevel=0.08)
    tail = box(name + "_tail", (0.5, 1.6, 0.5), (-1.75, 0, 0.62), Mp, bevel=0.08)
    glass = box(name + "_glass", (2.3, 1.58, 0.52), (0.1, 0, 1.06), M("glass"), bevel=0.16)
    roof = box(name + "_roof", (1.9, 1.52, 0.05), (0.05, 0, 1.33), Mp, bevel=0.02)
    for o in (body, nose, tail, glass, roof):
        P.add(o, o.name.split("_")[-1])
    for k, (xo, yo, rz) in enumerate(((1.05, 0.78, -18), (-1.12, 0.78, 22), (1.05, -0.78, -18), (-1.12, -0.78, 22))):
        p = box(f"{name}_pill{k}", (0.07, 0.05, 0.52), (xo, yo, 1.06), M("plastic", (0.15, 0.15, 0.15)))
        p.rotation_euler = (0, math.radians(rz), 0)
        P.add(p)
    for k, (xo, yo) in enumerate(((1.25, 0.82), (-1.25, 0.82), (1.25, -0.82), (-1.25, -0.82))):
        ac = cylinder(f"{name}_arch{k}", 0.37, 0.5, (xo, yo, 0.33), rot=(math.pi / 2, 0, 0), material=None, verts=32)
        hidden_cutter(ac)
        bool_cut(body, ac, f"Arch{k}", apply=True)
        bpy.data.objects.remove(ac)
    # wheel wells (dark) + wheels
    P["wheels"] = []
    for k, (xo, yo) in enumerate(((1.25, 0.80), (-1.25, 0.80), (1.25, -0.80), (-1.25, -0.80))):
        well = cylinder(f"{name}_well{k}", 0.36, 0.24, (xo, yo * 0.72, 0.33), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.08, 0.08, 0.08)), verts=24)
        P.add(well)
        we, objs = wheel(f"{name}_w{k}", parent=P.root)
        we.location = (xo, yo, 0.31)
        P["wheels"].append(we)
        P["all"].extend(objs + [we])
    # bumpers, skirts, lights, mirrors, handles, grille-less EV front
    P["trim"] = []
    _n0 = len(P["all"])
    P.add(box(name + "_bump_f", (0.3, 1.74, 0.26), (2.3, 0, 0.36), M("plastic", (0.2, 0.2, 0.2)), bevel=0.05))
    P.add(box(name + "_bump_r", (0.3, 1.74, 0.24), (-1.95, 0, 0.36), M("plastic", (0.2, 0.2, 0.2)), bevel=0.05))
    for yo in (0.86, -0.86):
        P.add(box(f"{name}_skirt{yo}", (2.4, 0.05, 0.08), (0.0, yo, 0.25), M("plastic", (0.2, 0.2, 0.2)), bevel=0.01))
        P.add(box(f"{name}_handle{yo}", (0.14, 0.03, 0.03), (-0.65, yo + (0.01 if yo > 0 else -0.01), 0.88), Mp, bevel=0.008))
        P.add(box(f"{name}_handle2{yo}", (0.14, 0.03, 0.03), (0.45, yo + (0.01 if yo > 0 else -0.01), 0.88), Mp, bevel=0.008))
        P.add(box(f"{name}_crease{yo}", (3.2, 0.012, 0.025), (0.0, yo, 0.92), M("plastic", (0.1, 0.1, 0.1))))
        P.add(box(f"{name}_dl{yo}", (0.006, 0.02, 0.55), (0.0, yo, 0.72), M("plastic", (0.05, 0.05, 0.05))))
        P.add(box(f"{name}_dl2{yo}", (0.006, 0.02, 0.55), (-1.05, yo, 0.72), M("plastic", (0.05, 0.05, 0.05))))
        mr = box(f"{name}_mirror{yo}", (0.12, 0.18, 0.09), (0.95, yo + (0.1 if yo > 0 else -0.1), 1.0), Mp, bevel=0.02)
        P.add(mr)
        hl = box(f"{name}_hl{yo}", (0.12, 0.36, 0.14), (2.38, yo * 0.72, 0.68), M("emissive", (0.9, 0.95, 1.0), key=f"hl", emit=1.2), bevel=0.03)
        P.add(hl)
        tl = box(f"{name}_tl{yo}", (0.06, 0.34, 0.16), (-1.98, yo * 0.7, 0.78), M("emissive", (0.8, 0.05, 0.03), key="tl", emit=1.5), bevel=0.02)
        P.add(tl)
    P["trim"] = P["all"][_n0:]
    P.add(box(name + "_plate_f", (0.02, 0.5, 0.11), (2.46, 0, 0.42), M("plastic_white"), bevel=0.004))
    P.add(box(name + "_plate_r", (0.02, 0.5, 0.11), (-2.1, 0, 0.5), M("plastic_white"), bevel=0.004))
    if charge_port:
        # rear quarter, camera side -y
        fl = cylinder(name + "_portcut", 0.075, 0.1, (-1.35, -0.86, 0.78), rot=(math.pi / 2, 0, 0), material=None, verts=24)
        hidden_cutter(fl)
        bool_cut(body, fl, "Port", apply=True)
        bpy.data.objects.remove(fl)
        P.add(cylinder(name + "_portcup", 0.074, 0.08, (-1.35, -0.82, 0.78), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.1, 0.1, 0.1)), verts=24), "portcup")
        # CCS2 socket face: top round (Type 2, 7 pins) + bottom two DC pins
        sock = cylinder(name + "_sock", 0.034, 0.02, (-1.35, -0.845, 0.80), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.25, 0.25, 0.25)), verts=24)
        P.add(sock, "socket")
        for k in range(7):
            a = 2 * math.pi * k / 7
            P.add(cylinder(f"{name}_pin{k}", 0.004, 0.012, (-1.35 + 0.02 * math.cos(a), -0.855, 0.80 + 0.02 * math.sin(a)), rot=(math.pi / 2, 0, 0), material=M("brass"), verts=8))
        for xo in (-0.018, 0.018):
            P.add(cylinder(f"{name}_dcpin{xo}", 0.008, 0.012, (-1.35 + xo, -0.855, 0.752), rot=(math.pi / 2, 0, 0), material=M("brass"), verts=10))
        fe = empty(name + "_flap_e", (-1.35 + 0.08, -0.86, 0.78), P.root, rot=(0, 0, math.radians(-110)))
        P["flap_e"] = fe
        flap = cylinder(name + "_flap", 0.078, 0.008, (-0.08, 0, 0), rot=(math.pi / 2, 0, 0), material=Mp, verts=24)
        P.add(flap, "flap", fe)
    if cutaway:
        # body + glass hollow (shell ~8 cm) taaki cut me andar dikhe; cabin floor + seats + dash
        cav = box(name + "_cav", (3.7, 1.56, 0.52), (0.0, 0, 0.56), None)
        hidden_cutter(cav)
        bool_cut(body, cav, "Cavity", apply=True)
        bpy.data.objects.remove(cav)
        cav2 = box(name + "_cav2", (2.14, 1.42, 0.44), (0.1, 0, 1.04), None)
        hidden_cutter(cav2)
        bool_cut(glass, cav2, "Cavity", apply=True)
        bpy.data.objects.remove(cav2)
        P.add(box(name + "_cabfloor", (2.2, 0.72, 0.03), (-0.1, 0.39, 0.42), M("plastic", (0.2, 0.2, 0.22)), bevel=0.004), "cabfloor")
        for xo, yo in ((0.55, 0.38), (-0.55, 0.38)):
            sw = 0.5
            P.add(box(f"{name}_seat{xo}{yo}", (0.5, sw, 0.12), (xo, yo, 0.62), M("cloth", (0.18, 0.18, 0.2)), bevel=0.03))
            P.add(box(f"{name}_seatb{xo}{yo}", (0.12, sw, 0.55), (xo - 0.22, yo, 0.92), M("cloth", (0.18, 0.18, 0.2)), bevel=0.03))
        P.add(box(name + "_dash", (0.5, 1.4, 0.3), (1.25, 0, 0.98), M("plastic", (0.15, 0.15, 0.16)), bevel=0.04), "dash")
        P.add(cylinder(name + "_wheel", 0.18, 0.02, (0.85, 0.38, 0.98), rot=(0, math.radians(70), 0), material=M("plastic", (0.1, 0.1, 0.1)), verts=24))
        # battery pack: tray + 8 modules (cells visible) under the floor
        tray = box(name + "_tray", (2.3, 1.45, 0.12), (0.0, 0, 0.24), M("alu"), bevel=0.01)
        P.add(tray, "tray")
        items = []
        for i in range(4):
            for j in range(2):
                items.append(((-0.85 + i * 0.57, -0.36 + j * 0.72, 0.31), (0.52, 0.66, 0.11)))
        mods = multi_box(name + "_modules", items, M("cell"))
        P.add(mods, "modules")
        bus = multi_box(name + "_busbars", [((-0.85 + i * 0.57, 0.0, 0.372), (0.5, 0.05, 0.012)) for i in range(4)]
                        + [((0.0, -0.36 + j * 0.72, 0.372), (2.25, 0.04, 0.012)) for j in range(2)], M("copper"))
        P.add(bus, "busbars")
        P.add(box(name + "_bms", (0.3, 0.2, 0.03), (-1.0, 0.0, 0.38), M("pcb"), bevel=0.004), "bms")
        # motor + reduction gear at front axle, inverter above
        mot = cylinder(name + "_motor", 0.17, 0.42, (1.25, 0.05, 0.42), rot=(math.pi / 2, 0, 0), material=M("alu"), verts=32)
        P.add(mot, "motor")
        P.add(cylinder(name + "_motor_fins", 0.185, 0.3, (1.25, 0.05, 0.42), rot=(math.pi / 2, 0, 0), material=M("metal_black"), verts=48), None)
        gb = box(name + "_gearbox", (0.3, 0.22, 0.34), (1.25, -0.28, 0.42), M("alu"), bevel=0.03)
        P.add(gb, "gearbox")
        for yo in (0.78, -0.78):
            P.add(cylinder(f"{name}_shaft{yo}", 0.025, 0.55, (1.25, yo * 0.6, 0.33), rot=(math.pi / 2, 0, 0), material=M("steel"), verts=12))
        inv = box(name + "_inverter", (0.42, 0.44, 0.16), (1.3, 0.0, 0.72), M("metal_black", (1.3, 1.3, 1.4)), bevel=0.015)
        P.add(inv, "inverter")
        P.add(box(name + "_inv_lid", (0.40, 0.42, 0.01), (1.3, 0.0, 0.805), M("alu"), bevel=0.004))
        # HV cables (orange): battery front -> inverter -> motor; charge port -> battery rear
        hv1 = tube(name + "_hv1", [(1.1, 0.2, 0.33), (1.2, 0.3, 0.55), (1.3, 0.22, 0.64)], 0.014, M("orange_hv"))
        hv2 = tube(name + "_hv2", [(1.3, -0.18, 0.64), (1.38, -0.2, 0.52), (1.3, -0.1, 0.44)], 0.014, M("orange_hv"))
        hv3 = tube(name + "_hv3", [(-1.35, -0.8, 0.76), (-1.3, -0.6, 0.5), (-1.15, -0.4, 0.36)], 0.014, M("orange_hv"))
        for o in (hv1, hv2, hv3):
            P.add(o)
        # coolant lines + small radiator
        cl = tube(name + "_cool1", [(2.1, 0.3, 0.45), (1.6, 0.35, 0.5), (1.3, 0.3, 0.62)], 0.012, M("plastic", (0.1, 0.1, 0.12)))
        cl2 = tube(name + "_cool2", [(2.1, -0.3, 0.45), (1.6, -0.3, 0.45), (1.2, -0.5, 0.36), (0.0, -0.7, 0.31)], 0.012, M("plastic", (0.1, 0.1, 0.12)))
        P.add(cl)
        P.add(cl2)
        P.add(box(name + "_rad", (0.06, 0.9, 0.42), (2.15, 0, 0.5), M("metal_black"), bevel=0.01), "rad")
        # struts
        for xo, yo in ((1.25, 0.6), (1.25, -0.6), (-1.25, 0.6), (-1.25, -0.6)):
            P.add(cylinder(f"{name}_strut{xo}{yo}", 0.03, 0.45, (xo, yo, 0.55), material=M("metal_black"), verts=10))
            P.add(helix(f"{name}_spring{xo}{yo}", 0.07, 0.3, 5, 0.012, M("steel")).__setattr__("location", (xo, yo, 0.38)) or bpy.data.objects[f"{name}_spring{xo}{yo}"])
        # cutter: +y half of body/glass/roof/tray/modules removed (camera -y)
        cut = box(name + "_cut", (6.0, 2.0, 3.0), (0, -1.0 - 3.0, 0.8), None)
        hidden_cutter(cut)
        cut.parent = P.root
        P["cutter"] = cut
        print(f"[ex] {name} body nm={nonmanifold(P['body'])} glass nm={nonmanifold(P['glass'])}", flush=True)
        for key in ("body", "glass", "roof", "nose", "tail", "tray", "modules", "cabfloor", "dash"):
            o = P[key]
            bool_cut(o, cut, "CutHalf", solver="MANIFOLD" if key in ("body", "glass") else "EXACT")
        for o in P["trim"]:
            if o.type == "MESH":
                bool_cut(o, cut, "CutHalf")
    return P


def car_cut(P, f0, f1):
    """Cutaway: cutter slides -y (0.0 = body ka +y aadha hat-ta hai)."""
    c = P["cutter"]
    c.location = (0, -4.0, 0.8)
    c.keyframe_insert("location", frame=f0)
    c.location = (0, -1.0, 0.8)
    c.keyframe_insert("location", frame=f1)


def scooter(name, color=(0.85, 0.2, 0.15), cutaway=False):
    """EV scooter ~1.85 m, +X aage. Parts: floor, apron, seat, wheels(list), rear hub motor, battery (cutaway)."""
    P = Part(name)
    P.set_kind("vehicle")
    Mp = M("paint", color)
    Mb = M("plastic", (0.12, 0.12, 0.12))
    P.add(box(name + "_floor", (0.62, 0.36, 0.06), (0.15, 0, 0.26), Mb, bevel=0.01), "floor")
    P.add(box(name + "_floor_mat", (0.56, 0.3, 0.012), (0.15, 0, 0.295), M("rubber"), bevel=0.004))
    apron = box(name + "_apron", (0.22, 0.44, 0.62), (0.62, 0, 0.62), Mp, bevel=0.07)
    apron.rotation_euler = (0, math.radians(-12), 0)
    P.add(apron, "apron")
    P.add(box(name + "_apron_in", (0.12, 0.40, 0.55), (0.52, 0, 0.60), Mb, bevel=0.05))
    # steering column + handlebar + mirrors + headlamp
    col = cylinder(name + "_col", 0.03, 0.55, (0.66, 0, 0.88), rot=(0, math.radians(-14), 0), material=M("steel"), verts=12)
    P.add(col)
    hb = cylinder(name + "_bar", 0.016, 0.62, (0.60, 0, 1.08), rot=(math.pi / 2, 0, 0), material=M("steel"), verts=10)
    P.add(hb, "bar")
    for yo in (0.3, -0.3):
        P.add(cylinder(f"{name}_grip{yo}", 0.022, 0.13, (0.60, yo, 1.08), rot=(math.pi / 2, 0, 0), material=M("rubber"), verts=10))
        P.add(cylinder(f"{name}_mstem{yo}", 0.008, 0.2, (0.6, yo * 0.9, 1.18), material=M("steel"), verts=8))
        mr = sphere(f"{name}_mirror{yo}", 0.05, (0.6, yo * 0.9, 1.28), Mb, seg=12)
        mr.scale = (0.3, 1.0, 1.0)
        P.add(mr)
    P.add(box(name + "_dash", (0.12, 0.26, 0.08), (0.56, 0, 1.0), Mb, bevel=0.015))
    P.add(box(name + "_screen", (0.015, 0.16, 0.05), (0.50, 0, 1.01), M("emissive", (0.2, 0.6, 1.0), key="dash", emit=1.0), bevel=0.004))
    P.add(box(name + "_lamp", (0.06, 0.18, 0.07), (0.73, 0, 0.78), M("emissive", (0.95, 0.95, 1.0), key="hl2", emit=1.2), bevel=0.02))
    # seat + rear body + battery (under seat)
    seat = box(name + "_seat", (0.66, 0.30, 0.09), (-0.28, 0, 0.80), M("plastic", (0.1, 0.1, 0.1)), bevel=0.035)
    P.add(seat, "seat")
    rb = box(name + "_rear", (0.72, 0.36, 0.36), (-0.3, 0, 0.56), Mp, bevel=0.07)
    P.add(rb, "rear")
    P.add(box(name + "_tail", (0.06, 0.2, 0.06), (-0.68, 0, 0.62), M("emissive", (0.8, 0.05, 0.03), key="tl", emit=1.5), bevel=0.015))
    P.add(box(name + "_grab", (0.3, 0.34, 0.02), (-0.45, 0, 0.86), M("steel"), bevel=0.006))
    # charge port on the side (-y), small flap
    P.add(cylinder(name + "_cport", 0.028, 0.02, (-0.15, -0.185, 0.6), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.25, 0.25, 0.25)), verts=16), "cport")
    # wheels (r 0.25)
    P["wheels"] = []
    for k, xo in enumerate((0.72, -0.56)):
        we, objs = wheel(f"{name}_w{k}", r=0.25, w=0.10, rim_r=0.13, parent=P.root, spokes=6)
        we.location = (xo, 0, 0.25)
        P["wheels"].append(we)
        P["all"].extend(objs + [we])
    # hub motor in rear wheel (disc) + fork + swingarm
    hm = cylinder(name + "_hubmotor", 0.12, 0.14, (-0.56, 0.0, 0.25), rot=(math.pi / 2, 0, 0), material=M("alu"), verts=32)
    P.add(hm, "hubmotor")
    P.add(cylinder(name + "_hubfins", 0.125, 0.10, (-0.56, 0, 0.25), rot=(math.pi / 2, 0, 0), material=M("metal_black"), verts=48))
    P.add(box(name + "_swing", (0.45, 0.04, 0.05), (-0.35, 0.12, 0.3), M("metal_black"), bevel=0.01))
    for yo in (0.08, -0.08):
        fk = cylinder(f"{name}_fork{yo}", 0.014, 0.5, (0.70, yo, 0.5), rot=(0, math.radians(-14), 0), material=M("steel"), verts=8)
        P.add(fk)
    P.add(box(name + "_stand", (0.03, 0.03, 0.22), (-0.1, 0.17, 0.12), M("metal_black")))
    if cutaway:
        cav = box(name + "_cav", (0.64, 0.30, 0.30), (-0.3, 0, 0.56), None)
        hidden_cutter(cav)
        bool_cut(rb, cav, "Cavity", apply=True)
        bpy.data.objects.remove(cav)
        bat = box(name + "_battery", (0.42, 0.26, 0.2), (-0.28, 0, 0.56), M("plastic", (0.2, 0.2, 0.22)), bevel=0.01)
        P.add(bat, "battery")
        cells = multi_box(name + "_cells", [((-0.44 + i * 0.062, -0.09 + j * 0.06, 0.56), (0.05, 0.05, 0.17)) for i in range(6) for j in range(4)], M("cell"))
        P.add(cells, "cells")
        P.add(box(name + "_ctrl", (0.16, 0.16, 0.05), (0.0, 0.0, 0.42), M("alu"), bevel=0.008), "controller")
        P.add(tube(name + "_hv", [(-0.1, 0.0, 0.5), (-0.3, 0.05, 0.36), (-0.52, 0.06, 0.27)], 0.008, M("orange_hv")))
        cut = box(name + "_cut", (3.0, 1.0, 2.0), (0, -0.5 - 2.0, 0.6), None)
        hidden_cutter(cut)
        cut.parent = P.root
        P["cutter"] = cut
        for key in ("rear", "seat", "battery"):
            bool_cut(P[key], cut, "CutHalf", solver="MANIFOLD" if key == "rear" else "EXACT")
    return P


def scooter_cut(P, f0, f1):
    c = P["cutter"]
    c.location = (0, -2.5, 0.6)
    c.keyframe_insert("location", frame=f0)
    c.location = (0, -0.5, 0.6)
    c.keyframe_insert("location", frame=f1)


def motorcycle(name, color=(0.1, 0.1, 0.12)):
    """Petrol bike ~2.0 m, +X aage; tank with filler cap on top (x 0.25, z 0.86)."""
    P = Part(name)
    P.set_kind("vehicle")
    Mp = M("paint", color)
    Mb = M("metal_black")
    P["wheels"] = []
    for k, xo in enumerate((0.72, -0.68)):
        we, objs = wheel(f"{name}_w{k}", r=0.30, w=0.11, rim_r=0.19, parent=P.root, spokes=6)
        we.location = (xo, 0, 0.30)
        P["wheels"].append(we)
        P["all"].extend(objs + [we])
    # frame + engine + tank + seat + bars + exhaust
    P.add(box(name + "_frame", (1.0, 0.06, 0.08), (0.0, 0, 0.55), Mb, bevel=0.01))
    eng = box(name + "_engine", (0.42, 0.32, 0.36), (0.05, 0, 0.42), M("alu"), bevel=0.03)
    P.add(eng, "engine")
    P.add(multi_box(name + "_fins", [((0.05, 0, 0.30 + i * 0.045), (0.46, 0.36, 0.012)) for i in range(6)], Mb))
    tank = sphere(name + "_tank", 0.22, (0.28, 0, 0.78), Mp, seg=20)
    tank.scale = (1.5, 0.9, 0.7)
    P.add(tank, "tank")
    P.add(cylinder(name + "_cap", 0.035, 0.02, (0.25, 0, 0.935), material=M("steel"), verts=16), "cap")
    seat = box(name + "_seat", (0.62, 0.28, 0.08), (-0.35, 0, 0.78), M("plastic", (0.1, 0.1, 0.1)), bevel=0.03)
    P.add(seat, "seat")
    P.add(box(name + "_tailp", (0.3, 0.3, 0.14), (-0.65, 0, 0.72), Mp, bevel=0.03))
    P.add(cylinder(name + "_exh", 0.035, 1.0, (-0.2, -0.17, 0.33), rot=(0, math.pi / 2, 0), material=M("steel_brushed"), verts=12))
    for yo in (0.07, -0.07):
        P.add(cylinder(f"{name}_fork{yo}", 0.018, 0.75, (0.66, yo, 0.62), rot=(0, math.radians(-25), 0), material=M("steel"), verts=8))
    P.add(cylinder(name + "_bar", 0.016, 0.7, (0.5, 0, 1.0), rot=(math.pi / 2, 0, 0), material=M("steel"), verts=10), "bar")
    P.add(cylinder(name + "_lamp", 0.09, 0.08, (0.72, 0, 0.9), rot=(0, math.pi / 2, 0), material=M("emissive", (0.95, 0.95, 1.0), key="hl3", emit=1.0), verts=16))
    P.add(box(name + "_mud", (0.5, 0.14, 0.03), (0.72, 0, 0.62), Mp, bevel=0.01))
    P.add(box(name + "_mudr", (0.45, 0.14, 0.03), (-0.68, 0, 0.62), Mp, bevel=0.01))
    P.add(box(name + "_stand", (0.03, 0.03, 0.28), (-0.2, 0.16, 0.15), Mb))
    return P


# ----------------------------------------------------------------------------- city
def road(name, length, width=7.0, loc=(0, 0, 0), rot_z=0.0, lanes=2, dashed=True, kerb=True):
    """Asphalt strip along X with centre dashes + edge lines + kerbs. Origin centre."""
    P = Part(name, loc, (0, 0, math.radians(rot_z)))
    P.add(plane(name + "_asph", (length, width), (0, 0, 0.001), M("asphalt")), "asphalt")
    if dashed:
        n = int(length / 4)
        P.add(multi_box(name + "_dash", [((-length / 2 + 2 + i * 4, 0, 0.004), (2.0, 0.12, 0.004)) for i in range(n)], M("white_line")))
    for yo in (width / 2 - 0.2, -width / 2 + 0.2):
        P.add(box(f"{name}_edge{yo}", (length, 0.1, 0.004), (0, yo, 0.004), M("white_line")))
    if kerb:
        for yo in (width / 2 + 0.15, -width / 2 - 0.15):
            P.add(box(f"{name}_kerb{yo}", (length, 0.3, 0.15), (0, yo, 0.075), M("concrete_smooth"), bevel=0.02))
    return P


def footpath(name, length, width=2.5, loc=(0, 0, 0), rot_z=0.0):
    P = Part(name, loc, (0, 0, math.radians(rot_z)))
    P.add(box(name + "_slab", (length, width, 0.15), (0, 0, 0.075), M("concrete"), bevel=0.01))
    return P


def building(name, w=12.0, d=10.0, floors=5, color=(0.85, 0.8, 0.72), balconies=True, shop=False, lit=0.0):
    """Indian apartment/commercial block: floor slabs, window grid (lib.windows), balconies, parapet, water tank."""
    P = Part(name)
    h = floors * 3.1
    mw = mat(f"{name}_wall", color, rough=0.85)
    L.detail(mw, scale=1.5, color_var=0.08, rough_var=0.05, bump=0.15)
    P.add(box(name + "_core", (w, d, h), (0, 0, h / 2), mw), "core")
    # windows: glass panes (inset) + frames on all 4 faces
    mg = mat(f"{name}_wglass", (0.08, 0.1, 0.13), rough=0.12, metal=0.4)
    if lit:
        L.windows(mg, size=1.0, dark=1.0, lit=1.0 - lit, glow=(1.0, 0.85, 0.6))
        L.bsdf(mg).inputs["Emission Strength"].default_value = 1.2
    panes, frames = [], []          # sheesha frame se 1.5 cm aage (pehle 0.04 mota tha = frame ke dabbe ke ANDAR, kabhi dikha hi nahi)
    for face, length, axis in (("f", w, "x"), ("b", w, "x"), ("l", d, "y"), ("r", d, "y")):
        nwin = max(1, int(length / 2.6))
        pitch = length / nwin
        for i in range(floors):
            z = i * 3.1 + 1.7
            for j in range(nwin):
                u = -length / 2 + pitch * (j + 0.5)
                if face == "f":
                    c, sz = (u, -d / 2 - 0.02, z), (1.3, 0.11, 1.4)
                    fs = (1.46, 0.08, 1.56)
                elif face == "b":
                    c, sz = (u, d / 2 + 0.02, z), (1.3, 0.11, 1.4)
                    fs = (1.46, 0.08, 1.56)
                elif face == "l":
                    c, sz = (-w / 2 - 0.02, u, z), (0.11, 1.3, 1.4)
                    fs = (0.08, 1.46, 1.56)
                else:
                    c, sz = (w / 2 + 0.02, u, z), (0.11, 1.3, 1.4)
                    fs = (0.08, 1.46, 1.56)
                panes.append((c, sz))
                frames.append((c, fs))
    P.add(multi_box(name + "_frames", frames, M("plastic_white", (0.92, 0.92, 0.9))))
    P.add(multi_box(name + "_panes", panes, mg), "panes")
    for i in range(floors + 1):
        P.add(box(f"{name}_slab{i}", (w + 0.4, d + 0.4, 0.22), (0, 0, i * 3.1 + 0.11), M("concrete_smooth")))
    if balconies:
        for i in range(1, floors):
            for xo in (-w * 0.3, w * 0.3):
                P.add(box(f"{name}_bal{i}{xo}", (2.6, 1.2, 0.12), (xo, -d / 2 - 0.6, i * 3.1 + 0.06), M("concrete_smooth"), bevel=0.01))
                zr, yr = i * 3.1 + 0.12, -d / 2 - 1.18
                bars = [((xo, yr, zr + 0.95), (2.6, 0.05, 0.06)), ((xo, yr, zr + 0.08), (2.6, 0.04, 0.04))]
                for bx in range(11):
                    bars.append(((xo - 1.25 + bx * 0.25, yr, zr + 0.5), (0.035, 0.035, 0.9)))
                P.add(multi_box(f"{name}_rail{i}{xo}", bars, M("metal_black", (0.45, 0.45, 0.47))))
    P.add(box(name + "_parapet", (w + 0.4, d + 0.4, 0.8), (0, 0, h + 0.4), M("concrete_smooth")), "parapet")
    P.add(cylinder(name + "_tank", 0.9, 1.2, (w * 0.3, d * 0.2, h + 1.4), material=M("plastic", (0.1, 0.1, 0.12)), verts=16))
    P.add(box(name + "_stair", (3.0, 3.0, 2.6), (-w * 0.25, 0, h + 1.3), mw))
    if shop:
        P.add(box(name + "_awning", (w * 0.9, 1.6, 0.08), (0, -d / 2 - 0.8, 3.2), M("sign", (0.75, 0.15, 0.12)), bevel=0.01))
        P.add(box(name + "_shopfront", (w * 0.9, 0.05, 2.4), (0, -d / 2 - 0.02, 1.5), M("glass")))
    return P


def tree(name, h=5.0, leaf=(0.14, 0.32, 0.12)):
    P = Part(name)
    P.add(cylinder(name + "_trunk", 0.14, h * 0.5, (0, 0, h * 0.25), material=M("trunk"), verts=10), "trunk")
    for k in range(4):
        a = R.uniform(0, 6.28)
        rr = R.uniform(0.3, 0.9)
        s = sphere(f"{name}_leaf{k}", h * 0.26, (rr * math.cos(a), rr * math.sin(a), h * 0.6 + R.uniform(-0.3, 0.6)), M("leaf", leaf), seg=12)
        s.scale = (1.0, 1.0, 0.8)
        P.add(s)
    return P


def lamp(name, h=8.0):
    P = Part(name)
    P.add(cylinder(name + "_pole", 0.08, h, (0, 0, h / 2), material=M("metal_black", (1.3, 1.3, 1.35)), verts=12))
    P.add(cylinder(name + "_arm", 0.05, 1.6, (0.8, 0, h - 0.1), rot=(0, math.pi / 2, 0), material=M("metal_black", (1.3, 1.3, 1.35)), verts=10))
    P.add(box(name + "_head", (0.5, 0.2, 0.12), (1.6, 0, h - 0.1), M("metal_black", (1.3, 1.3, 1.35)), bevel=0.02))
    return P


def signal(name, h=4.5):
    P = Part(name)
    P.add(cylinder(name + "_pole", 0.07, h, (0, 0, h / 2), material=M("metal_black", (1.3, 1.3, 1.35)), verts=12))
    P.add(box(name + "_box", (0.25, 0.3, 0.95), (0, 0, h - 0.45), M("plastic", (0.12, 0.12, 0.12)), bevel=0.02))
    for k, c in enumerate(((0.9, 0.1, 0.05), (0.9, 0.6, 0.05), (0.1, 0.9, 0.2))):
        P.add(cylinder(f"{name}_l{k}", 0.09, 0.04, (0.0, -0.16, h - 0.15 - k * 0.3), rot=(math.pi / 2, 0, 0),
                       material=M("emissive", c, key=f"sig{k}", emit=3.0 if k == 2 else 0.15), verts=16))
    return P


# ----------------------------------------------------------------------------- petrol station + chargers
def dispenser(name, digits=True):
    """Fuel dispenser (display -y side), nozzle holsters, keypad. Returns Part (+ t_amt/t_lit text objects)."""
    P = Part(name)
    P.add(box(name + "_base", (0.9, 0.56, 0.25), (0, 0, 0.125), M("metal_black", (1.6, 1.65, 1.8)), bevel=0.01))
    P.add(box(name + "_body", (0.86, 0.52, 1.25), (0, 0, 0.875), M("plastic_white"), bevel=0.02), "body")
    P.add(box(name + "_top", (0.92, 0.58, 0.20), (0, 0, 1.6), M("metal_black", (1.6, 1.65, 1.8)), bevel=0.02))
    P.add(box(name + "_hood", (0.92, 0.58, 0.05), (0, 0, 1.725), M("plastic_white"), bevel=0.01))
    for yo in (-0.275, 0.275):
        P.add(box(f"{name}_glass{yo}", (0.70, 0.02, 0.36), (0, yo, 1.26), M("glass"), bevel=0.005))
        P.add(box(f"{name}_keys{yo}", (0.30, 0.02, 0.10), (0.2, yo, 0.95), M("metal_black", (1.6, 1.65, 1.8)), bevel=0.004))
    for k, xo in enumerate((-0.30, 0.30)):
        P.add(box(f"{name}_holster{k}", (0.14, 0.10, 0.22), (xo, -0.30, 0.65), M("metal_black", (1.6, 1.65, 1.8)), bevel=0.01))
        P.add(cylinder(f"{name}_boot{k}", 0.035, 0.10, (xo, -0.26, 0.70), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.1, 0.1, 0.1)), verts=16))
    if digits:
        for key, body, size, z, mt in (("t_amt", "1742.85", 0.105, 1.34, M("led", (1.0, 0.45, 0.12))), ("t_lit", "18.41", 0.085, 1.20, M("led", (0.3, 1.0, 0.4)))):
            t = L.text3d(f"{name}_{key}", body, size, (0.33, -0.286, z), (math.pi / 2, 0, 0), mt, align="RIGHT")
            t.data.extrude = 0.0
            noshadow(t)
            P.add(t, key)
    return P


def canopy(name, w=16.0, d=7.0, h=4.9, cols=((-3.5, -1.0), (3.5, -1.0))):
    P = Part(name)
    for k, (xo, yo) in enumerate(cols):
        P.add(cylinder(f"{name}_col{k}", 0.22, h - 0.3, (xo, yo, (h - 0.3) / 2), material=M("concrete_smooth", (1.05, 1.05, 1.07)), verts=24))
        P.add(box(f"{name}_colb{k}", (0.8, 0.8, 0.12), (xo, yo, 0.06), M("concrete_smooth")))
    P.add(box(name + "_roof", (w, d, 0.5), (0, 0, h), M("plastic_white"), bevel=0.03), "roof")
    P.add(box(name + "_fascia", (w + 0.1, d + 0.1, 0.45), (0, 0, h - 0.45), M("plastic_white", (0.95, 0.96, 0.98))), "fascia")
    P.add(box(name + "_band", (w + 0.12, d + 0.12, 0.12), (0, 0, h - 0.6), M("sign", (0.1, 0.3, 0.6))), "band")
    for i in range(int(w // 4)):
        P.add(box(f"{name}_light{i}", (1.2, 0.3, 0.06), (-w / 2 + 2 + i * 4, 0, h - 0.3), M("emissive", (1, 1, 1), key="canopy", emit=1.0)))
    return P


def connector_ccs(name, parent=None):
    """CCS2 gun: grip + head + two DC pins + Type2 face. +X = plug direction. Root at grip end."""
    P = Part(name)
    Mg = M("plastic", (0.15, 0.15, 0.15))
    P.add(box(name + "_grip", (0.16, 0.05, 0.06), (-0.08, 0, 0.0), Mg, bevel=0.02), "grip")
    P.add(box(name + "_head", (0.12, 0.09, 0.12), (0.06, 0, 0.02), Mg, bevel=0.025), "head")
    P.add(cylinder(name + "_t2", 0.034, 0.03, (0.13, 0, 0.045), rot=(0, math.pi / 2, 0), material=M("plastic", (0.3, 0.3, 0.3)), verts=24))
    for xo in (-0.018, 0.018):
        P.add(cylinder(f"{name}_dc{xo}", 0.009, 0.035, (0.14, xo, -0.01), rot=(0, math.pi / 2, 0), material=M("steel"), verts=10))
    P.add(box(name + "_latch", (0.03, 0.02, 0.015), (0.0, 0, 0.04), M("plastic", (0.6, 0.6, 0.6)), bevel=0.004))
    if parent:
        P.root.parent = parent
    return P


def charger_dc(name):
    """DC fast charger cabinet ~1.8 m with screen, holster + CCS gun (parked), cable. Front = -y."""
    P = Part(name)
    P.add(box(name + "_cab", (0.8, 0.5, 1.8), (0, 0, 0.9), M("metal_painted", (1.0, 1.0, 1.0)), bevel=0.02), "cab")
    P.add(box(name + "_top", (0.84, 0.54, 0.06), (0, 0, 1.83), M("metal_black"), bevel=0.01))
    P.add(box(name + "_screen", (0.3, 0.02, 0.22), (0.0, -0.26, 1.45), M("emissive", (0.2, 0.5, 0.9), key="scr", emit=1.5), bevel=0.004))
    P.add(box(name + "_vent", (0.5, 0.02, 0.3), (0, -0.26, 0.5), M("metal_black"), bevel=0.004))
    P.add(multi_box(name + "_slots", [((0, -0.27, 0.4 + i * 0.05), (0.46, 0.01, 0.012)) for i in range(6)], M("plastic", (0.05, 0.05, 0.05))))
    P.add(box(name + "_holster", (0.12, 0.12, 0.18), (0.28, -0.3, 1.1), M("plastic", (0.15, 0.15, 0.15)), bevel=0.01), "holster")
    gun = connector_ccs(name + "_gun", P.root)
    gun.root.location = (0.28, -0.36, 1.2)
    gun.root.rotation_euler = (0, math.radians(90), 0)
    P["gun"] = gun
    P["all"].extend(gun["all"] + [gun.root])
    P.add(box(name + "_led", (0.6, 0.01, 0.02), (0, -0.26, 1.7), M("led", (0.3, 1.0, 0.5)), bevel=0.003), "led")
    return P


def charger_ac(name):
    """Wall box AC charger with Type-2 cable (coiled) + small LED. Front = -y."""
    P = Part(name)
    P.add(box(name + "_box", (0.3, 0.14, 0.42), (0, 0, 0), M("plastic_white"), bevel=0.02), "box")
    P.add(box(name + "_face", (0.2, 0.01, 0.1), (0, -0.075, 0.1), M("plastic", (0.1, 0.1, 0.1)), bevel=0.003))
    P.add(cylinder(name + "_led", 0.01, 0.01, (0.06, -0.08, 0.1), rot=(math.pi / 2, 0, 0), material=M("led", (0.3, 1.0, 0.5)), verts=10), "led")
    P.add(cylinder(name + "_hook", 0.06, 0.03, (0, -0.09, -0.12), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.2, 0.2, 0.2)), verts=16))
    return P


# ----------------------------------------------------------------------------- substation / grid
def insulator(name, h=0.6, r=0.07, discs=6, parent=None):
    P = Part(name)
    P.add(cylinder(name + "_core", r * 0.5, h, (0, 0, h / 2), material=M("plastic", (0.35, 0.33, 0.3)), verts=12))
    for i in range(discs):
        d = cylinder(f"{name}_d{i}", r, h / discs * 0.35, (0, 0, (i + 0.5) * h / discs), material=M("plastic", (0.45, 0.4, 0.35)), verts=20)
        P.add(d)
    if parent:
        P.root.parent = parent
    return P


def transformer(name, scale=1.0):
    """Distribution/power transformer: tank + radiator fin banks + conservator + 3 HV bushings + 3 LV bushings + base."""
    P = Part(name)
    s = scale
    Mt = M("metal_painted", (0.7, 0.75, 0.75), key="tx_grey")
    P.add(box(name + "_tank", (2.2 * s, 1.4 * s, 1.9 * s), (0, 0, 1.15 * s), Mt, bevel=0.04), "tank")
    P.add(box(name + "_base", (2.4 * s, 1.6 * s, 0.2 * s), (0, 0, 0.1 * s), M("metal_black"), bevel=0.01))
    for side in (1, -1):
        P.add(multi_box(f"{name}_fins{side}", [((-0.8 * s + i * 0.16 * s, side * 0.95 * s, 1.1 * s), (0.04 * s, 0.5 * s, 1.5 * s)) for i in range(11)], Mt))
        P.add(box(f"{name}_hdr{side}", (1.8 * s, 0.1 * s, 0.1 * s), (0, side * 0.72 * s, 1.85 * s), Mt))
        P.add(box(f"{name}_hdr2{side}", (1.8 * s, 0.1 * s, 0.1 * s), (0, side * 0.72 * s, 0.4 * s), Mt))
    cons = cylinder(name + "_cons", 0.3 * s, 2.0 * s, (0, 0, 2.5 * s), rot=(0, math.pi / 2, 0), material=Mt, verts=20)
    P.add(cons, "conservator")
    P.add(cylinder(name + "_pipe", 0.05 * s, 0.5 * s, (0.8 * s, 0, 2.25 * s), material=Mt, verts=10))
    for i, xo in enumerate((-0.6, 0.0, 0.6)):
        ins = insulator(f"{name}_hv{i}", h=0.9 * s, r=0.11 * s, discs=7, parent=P.root)
        ins.root.location = (xo * s, 0.3 * s, 2.1 * s)
        P["all"].extend(ins["all"] + [ins.root])
        P.add(cylinder(f"{name}_hvcap{i}", 0.05 * s, 0.1 * s, (xo * s, 0.3 * s, 3.05 * s), material=M("alu"), verts=10))
        ins2 = insulator(f"{name}_lv{i}", h=0.45 * s, r=0.08 * s, discs=4, parent=P.root)
        ins2.root.location = (xo * s, -0.4 * s, 2.1 * s)
        P["all"].extend(ins2["all"] + [ins2.root])
    P.add(box(name + "_plate", (0.4 * s, 0.02 * s, 0.25 * s), (0, -0.71 * s, 1.2 * s), M("sign", (0.9, 0.9, 0.85)), bevel=0.003))
    return P


def busbar_frame(name, w=6.0, h=4.5, bars=3):
    """Lattice gantry + 3 horizontal aluminium tubes + insulator stacks."""
    P = Part(name)
    for xo in (-w / 2, w / 2):
        P.add(cylinder(f"{name}_post{xo}", 0.1, h, (xo, 0, h / 2), material=M("metal_black", (1.5, 1.5, 1.55)), verts=12))
        P.add(cylinder(f"{name}_post2{xo}", 0.1, h, (xo, 0.8, h / 2), material=M("metal_black", (1.5, 1.5, 1.55)), verts=12))
        P.add(multi_box(f"{name}_lat{xo}", [((xo, 0.4, 0.5 + i * 0.8), (0.06, 0.9, 0.05), 0) for i in range(5)], M("metal_black", (1.5, 1.5, 1.55))))
    P.add(box(name + "_beam", (w + 0.6, 0.4, 0.3), (0, 0.4, h), M("metal_black", (1.5, 1.5, 1.55)), bevel=0.02))
    for i in range(bars):
        yo = -0.9 + i * 0.9
        ins = insulator(f"{name}_ins{i}", h=0.7, r=0.1, discs=6, parent=P.root)
        ins.root.location = (0, yo, h + 0.15)
        P["all"].extend(ins["all"] + [ins.root])
        P.add(cylinder(f"{name}_bar{i}", 0.05, w + 2.0, (0, yo, h + 1.0), rot=(0, math.pi / 2, 0), material=M("alu"), verts=12))
    return P


def fence(name, length, h=2.2, loc=(0, 0, 0), rot_z=0.0, posts=None):
    P = Part(name, loc, (0, 0, math.radians(rot_z)))
    n = posts or max(2, int(length / 3))
    for i in range(n + 1):
        P.add(cylinder(f"{name}_p{i}", 0.04, h, (-length / 2 + i * length / n, 0, h / 2), material=M("metal_black", (1.4, 1.4, 1.45)), verts=8))
    nv = int(length / 0.25)
    bars = [((-length / 2 + i * length / nv, 0, h / 2), (0.012, 0.012, h)) for i in range(nv + 1)]
    bars += [((0, 0, 0.3 + j * (h - 0.6) / 4), (length, 0.012, 0.012)) for j in range(5)]
    P.add(multi_box(name + "_mesh", bars, M("metal_black", (1.6, 1.6, 1.65))))
    P.add(box(name + "_rail", (length, 0.04, 0.04), (0, 0, h), M("metal_black", (1.4, 1.4, 1.45))))
    return P


def battery_pack(name, lid=False, scale=1.0):
    """EV battery pack (macro): tray + 2x4 modules (cell rows visible) + busbars + BMS board + cooling plate + lid (optional)."""
    P = Part(name)
    s = scale
    tray = box(name + "_tray", (2.0 * s, 1.3 * s, 0.14 * s), (0, 0, 0.07 * s), M("alu"), bevel=0.01 * s)
    P.add(tray, "tray")
    P.add(box(name + "_cool", (1.9 * s, 1.2 * s, 0.02 * s), (0, 0, 0.15 * s), M("steel_brushed"), bevel=0.003 * s), "coolplate")
    for i in range(4):
        for j in range(2):
            cx, cy = (-0.72 + i * 0.48) * s, (-0.3 + j * 0.6) * s
            P.add(box(f"{name}_mod{i}{j}", (0.44 * s, 0.54 * s, 0.025 * s), (cx, cy, 0.17 * s), M("plastic", (0.2, 0.2, 0.22)), bevel=0.003 * s))
            cells = multi_box(f"{name}_cells{i}{j}", [((cx - 0.19 * s + a * 0.054 * s, cy - 0.22 * s + b * 0.055 * s, 0.26 * s), (0.048 * s, 0.049 * s, 0.17 * s))
                                                    for a in range(8) for b in range(9)], M("cell"))
            P.add(cells)
            P.add(box(f"{name}_modtop{i}{j}", (0.44 * s, 0.54 * s, 0.012 * s), (cx, cy, 0.352 * s), M("plastic", (0.9, 0.9, 0.9)), bevel=0.002 * s))
    P.add(multi_box(name + "_bus", [(((-0.72 + i * 0.48) * s, 0, 0.365 * s), (0.42 * s, 0.05 * s, 0.01 * s)) for i in range(4)]
                    + [((0, (-0.3 + j * 0.6) * s, 0.365 * s), (1.9 * s, 0.04 * s, 0.01 * s)) for j in range(2)], M("copper")), "busbars")
    P.add(box(name + "_bms", (0.34 * s, 0.24 * s, 0.02 * s), (0.85 * s, 0, 0.37 * s), M("pcb"), bevel=0.003 * s), "bms")
    P.add(multi_box(name + "_chips", [((0.85 * s - 0.1 * s + a * 0.07 * s, -0.06 * s + b * 0.08 * s, 0.39 * s), (0.04 * s, 0.04 * s, 0.012 * s)) for a in range(3) for b in range(2)], M("plastic", (0.08, 0.08, 0.08))))
    P.add(tube(name + "_hv", [(0.95 * s, 0.2 * s, 0.37 * s), (0.98 * s, 0.55 * s, 0.3 * s), (1.02 * s, 0.66 * s, 0.2 * s)], 0.012 * s, M("orange_hv")))
    P.add(tube(name + "_loom", [(0.75 * s, -0.1 * s, 0.37 * s), (0.2 * s, -0.62 * s, 0.37 * s), (-0.9 * s, -0.62 * s, 0.37 * s)], 0.006 * s, M("plastic", (0.1, 0.1, 0.1))))
    if lid:
        P.add(box(name + "_lid", (2.0 * s, 1.3 * s, 0.03 * s), (0, 0, 0.42 * s), M("alu"), bevel=0.01 * s), "lid")
    return P


# ----------------------------------------------------------------------------- generation
def thermal_plant(name, scale=1.0):
    P = Part(name)
    s = scale
    Mc = M("concrete_smooth", (0.8, 0.8, 0.8))
    tower = lathe_z(name + "_ct", [(14 * s, 0), (11 * s, 20 * s), (9.5 * s, 32 * s), (10.5 * s, 42 * s), (9.5 * s, 42 * s), (8.8 * s, 32 * s), (10 * s, 20 * s), (13 * s, 0.5 * s)], Mc, steps=48)
    P.add(tower, "tower")
    P.add(cylinder(name + "_chimney", 2.2 * s, 60 * s, (28 * s, 0, 30 * s), material=Mc, verts=24), "chimney")
    P.add(multi_box(name + "_bands", [((28 * s, 0, 10 * s + i * 12 * s), (4.8 * s, 4.8 * s, 1.0 * s)) for i in range(4)], M("sign", (0.8, 0.2, 0.15))))
    P.add(box(name + "_boiler", (22 * s, 16 * s, 30 * s), (28 * s, 22 * s, 15 * s), M("metal_painted", (0.85, 0.85, 0.85)), bevel=0.2 * s), "boiler")
    P.add(box(name + "_turbine", (24 * s, 12 * s, 12 * s), (10 * s, 30 * s, 6 * s), Mc, bevel=0.2 * s))
    P.add(multi_box(name + "_pipes", [((19 * s, 24 * s, 8 * s + i * 3 * s), (14 * s, 0.8 * s, 0.8 * s)) for i in range(3)], M("steel")))
    return P


def solar_array(name, rows=4, cols=6, pitch=2.4):
    P = Part(name)
    Mpv = mat(name + "_pv", (0.06, 0.08, 0.16), rough=0.15, metal=0.3)
    L.windows(Mpv, size=0.3, dark=0.6, lit=2.0)
    items = []
    for i in range(rows):
        for j in range(cols):
            items.append(((j * pitch, i * 3.2, 1.0), (pitch - 0.1, 2.0, 0.05)))
    arr = multi_box(name + "_panels", items, Mpv)
    arr.rotation_euler = (math.radians(20), 0, 0)
    P.add(arr, "panels")
    posts = [((j * pitch, i * 3.2, 0.5), (0.08, 0.08, 1.0)) for i in range(rows) for j in range(cols)]
    P.add(multi_box(name + "_posts", posts, M("metal_black", (1.4, 1.4, 1.45))))
    return P


def wind_turbine(name, h=60.0):
    P = Part(name)
    P.add(cone(name + "_tower", 2.0, 1.1, h, (0, 0, h / 2), material=M("plastic_white"), verts=24), "tower")
    nac = box(name + "_nacelle", (6, 3, 3), (0, -1.5, h + 1.0), M("plastic_white"), bevel=0.4)
    P.add(nac, "nacelle")
    hub = empty(name + "_hub", (0, -3.5, h + 1.0), P.root)
    P["hub"] = hub
    P.add(sphere(name + "_nose", 1.4, (0, 0, 0), M("plastic_white"), seg=16), None, hub)
    for k in range(3):
        bl = box(f"{name}_blade{k}", (1.6, 0.5, 26.0), (0, 0, 13.5), M("plastic_white"), bevel=0.1)
        bl.rotation_euler = (0, math.radians(120 * k), 0)
        bl.parent = hub
        P["all"].append(bl)
        # taper via scale on child box isn't possible; keep straight blade, thin
        bl.scale = (1.0, 1.0, 1.0)
    return P


def spin_hub(hub, f0, f1, rpm=12.0):
    for f in (f0, f1):
        hub.rotation_euler = (0, 2 * math.pi * rpm / 60 * (f - f0) / L.FPS, 0)
        hub.keyframe_insert("rotation_euler", frame=f)
    L.linear(hub)


# ----------------------------------------------------------------------------- tags (3D annotation, camera-frame placed)

# ----------------------------------------------------------------------------- glass + parametric surfaces + loft
def glass_mat(name, alpha=0.10, tint=(0.80, 0.88, 0.94), rough=0.03, edge=0.0):
    """Patla glass: alpha blend + specular (HDRI reflections). edge>0: grazing angle pe zyada opaque (chips/plies ke kinare)."""
    m = mat(name, tint, rough=rough, metal=0.0)
    b = L.bsdf(m)
    for k, v in (("Specular IOR Level", 0.42), ("IOR", 1.5)):
        if k in b.inputs:
            b.inputs[k].default_value = v
    b.inputs["Alpha"].default_value = alpha
    for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND"), ("show_transparent_back", True),
                      ("use_backface_culling", False)):
        try:
            setattr(m, attr, val)
        except (AttributeError, TypeError):
            pass
    if edge > 0:
        nt = m.node_tree
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.inputs["Blend"].default_value = 0.4
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 1.0
        mr.inputs["To Min"].default_value = alpha
        mr.inputs["To Max"].default_value = min(1.0, alpha + edge)
        nt.links.new(lw.outputs["Facing"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], b.inputs["Alpha"])
    return m


def surf(name, fn, nu, nv, material, thick=0.0, smooth=True):
    """Parametric surface fn(u in -1..1, v in 0..1) -> Vector; optional solidify (centred)."""
    bm = bmesh.new()
    grid = [[bm.verts.new(fn(-1 + 2 * i / nu, j / nv)) for j in range(nv + 1)] for i in range(nu + 1)]
    for i in range(nu):
        for j in range(nv):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    o = _mesh_obj(name, bm, material, smooth)
    if thick:
        md = o.modifiers.new("Solid", "SOLIDIFY")
        md.thickness = thick
        md.offset = 0.0
        md.use_even_offset = True
    return o


def polyline_tube(name, pts, r, material, parent=None, res=2):
    o = tube(name, pts, r, material, res=res, smooth=len(pts) > 3, caps=True)
    if parent:
        o.parent = parent
    noshadow(o)
    return o


def _rrect(hw, zb, zt, r, n=6):
    r = min(r, hw * 0.9, (zt - zb) * 0.45)
    pts = []
    for cy, cz, a0 in ((hw - r, zt - r, 0.0), (-hw + r, zt - r, math.pi / 2), (-hw + r, zb + r, math.pi), (hw - r, zb + r, 1.5 * math.pi)):
        for k in range(n + 1):
            a = a0 + (math.pi / 2) * k / n
            pts.append((cy + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def loft(name, stations, material, n=6, shell=0.0):
    """stations = [(x, half_width, z_bottom, z_top, corner_r), ...] front->back; closed manifold body (caps).
    shell>0: hollow body (outer + inner surface + annulus caps) = cutaway ke liye bina boolean cavity."""
    bm = bmesh.new()
    rings = [[bm.verts.new((x, y, z)) for y, z in _rrect(hw, zb, zt, r, n)] for x, hw, zb, zt, r in stations]
    m = len(rings[0])
    for i in range(len(rings) - 1):
        for j in range(m):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % m], rings[i + 1][(j + 1) % m], rings[i + 1][j]))
    if shell > 0:
        inner = []
        for (x, hw, zb, zt, r), k in zip(stations, range(len(stations))):
            xi = x - shell if k == 0 else (x + shell if k == len(stations) - 1 else x)
            inner.append([bm.verts.new((xi, y, z)) for y, z in _rrect(max(hw - shell, 0.05), zb + shell, max(zt - shell, zb + shell + 0.05), max(r - shell, 0.01), n)])
        for i in range(len(inner) - 1):
            for j in range(m):
                bm.faces.new((inner[i][j], inner[i + 1][j], inner[i + 1][(j + 1) % m], inner[i][(j + 1) % m]))
        for ro, ri, flip in ((rings[0], inner[0], False), (rings[-1], inner[-1], True)):
            for j in range(m):
                q = (ro[j], ri[j], ri[(j + 1) % m], ro[(j + 1) % m])
                bm.faces.new(q if flip else tuple(reversed(q)))
    else:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return _mesh_obj(name, bm, material, smooth=True)


# windshield (car local, +x aage): base hood pe, top roof pe; centre thoda aage (curved), width upar kam
WS = dict(x0=0.62, z0=0.97, x1=-0.25, z1=1.46, w0=1.50, w1=1.30, bulge=0.07, side=0.05)
ROOF_BACK, REAR_X, BELT_Y, BELT_Z = -1.55, -2.02, 0.885, 0.97


def ws_pt(u, v, off=0.0):
    x = WS["x0"] + (WS["x1"] - WS["x0"]) * v + WS["bulge"] * ((1 - u * u) - 0.5)
    z = WS["z0"] + (WS["z1"] - WS["z0"]) * v - WS["side"] * (1 - (1 - u * u)) * 0.4
    w = WS["w0"] + (WS["w1"] - WS["w0"]) * v
    p = Vector((x, u * w / 2, z))
    if off:
        p += ws_n(u, v) * off
    return p


def ws_n(u, v):
    e = 1e-3
    du = ws_pt(min(u + e, 1), v) - ws_pt(max(u - e, -1), v)
    dv = ws_pt(u, min(v + e, 1)) - ws_pt(u, max(v - e, 0))
    n = du.cross(dv).normalized()
    if n.x < 0:
        n = -n
    return n


def roof_pt(u, v):
    p0 = ws_pt(u, 1.0)
    x = p0.x + (ROOF_BACK - p0.x) * v
    w = (WS["w1"] - 0.06 * v)
    z = p0.z + 0.025 * math.sin(math.pi * v) * (1 - 0.5 * u * u) - 0.02 * v
    return Vector((x, u * w / 2, z))


def rear_pt(u, v):
    p0 = roof_pt(u, 1.0)
    x = p0.x + (REAR_X - p0.x) * v
    w = (WS["w1"] - 0.06) + 0.18 * v
    z = p0.z + (BELT_Z - p0.z) * (v * v * 0.35 + v * 0.65)
    return Vector((x + 0.03 * (1 - u * u) * v, u * w / 2, z))


def gh_edge(x, side=1):
    """Greenhouse ka side edge point given x: ws edge -> roof rail -> rear glass edge."""
    if x >= WS["x1"]:
        v = (WS["x0"] - x) / (WS["x0"] - WS["x1"])
        return ws_pt(side * 1.0, max(0.0, min(1.0, v)))
    if x >= ROOF_BACK:
        v = (WS["x1"] - x) / (WS["x1"] - ROOF_BACK)
        return roof_pt(side * 1.0, max(0.0, min(1.0, v)))
    v = (ROOF_BACK - x) / (ROOF_BACK - REAR_X)
    return rear_pt(side * 1.0, max(0.0, min(1.0, v)))


def side_pt(u, v, side=1):
    x = WS["x0"] + (REAR_X - WS["x0"]) * u
    b = Vector((x, side * BELT_Y, BELT_Z))
    t = gh_edge(x, side)
    p = b.lerp(t, v)
    p.y += side * 0.02 * math.sin(math.pi * v)
    return p


def ws_cam(Mw, u, v, d, yaw=0.0, pitch=0.0):
    """Windshield point (u,v) ke normal pe camera: d door, yaw deg (right +), pitch deg (up +). Return (loc, target)."""
    p = Mw @ ws_pt(u, v)
    n = (Mw.to_3x3() @ ws_n(u, v)).normalized()
    right = n.cross(Vector((0, 0, 1))).normalized()
    up = right.cross(n).normalized()
    dirn = (n * math.cos(math.radians(yaw)) + right * math.sin(math.radians(yaw)))
    dirn = (dirn * math.cos(math.radians(pitch)) + up * math.sin(math.radians(pitch))).normalized()
    return p + dirn * d, p


def sedan(name, color=(0.52, 0.53, 0.56), driver=False, cutaway=False, charge_port=False, glass=None, glass_side=None,
          driver_kw=None):
    """~4.6 m generic sedan (koi brand), +x aage, origin zameen pe gaadi ke beech. Loft body (wheel arches boolean) +
    greenhouse surfaces (windshield ws_pt, roof, rear glass, side glass) + pillars/seals/mirrors/wipers + interior.
    driver=True: figure pose 'drive' seat pe. charge_port=True: CCS socket rear quarter (-y) + flap_e (A.car jaisa).
    cutaway=True: EV internals (battery tray/modules/busbars/BMS, motor, gearbox, inverter, HV cables, coolant, radiator,
    struts) + body hollow + 'cutter' (+y aadha hat-ta hai; car_cut(P, f0, f1) se slide). color tuple ya material."""
    P = Part(name)
    P.set_kind("vehicle")
    Mp = color if isinstance(color, bpy.types.Material) else M("paint", tuple(color))
    Mg = glass or M("glass_ws")
    Mgs = glass_side or M("glass_side")
    Mblk = M("plastic", (0.06, 0.06, 0.065))
    Mrub = M("rubber")
    Mchr = M("chrome")
    body = loft(name + "_body", [(2.30, 0.80, 0.44, 0.72, 0.10), (2.12, 0.86, 0.36, 0.80, 0.13), (1.70, 0.88, 0.32, 0.86, 0.14),
                                 (1.05, 0.89, 0.32, 0.93, 0.14), (0.62, 0.89, 0.32, 0.97, 0.12), (-1.60, 0.89, 0.32, 0.97, 0.12),
                                 (-1.98, 0.88, 0.33, 0.95, 0.12), (-2.22, 0.84, 0.37, 0.86, 0.12), (-2.34, 0.78, 0.44, 0.74, 0.10)], Mp,
                shell=0.06 if cutaway else 0.0)
    P.add(body, "body")
    for xo in (1.38, -1.38):
        cut = cylinder(f"{name}_archcut{xo}", 0.40, 2.2, (xo, 0, 0.36), rot=(math.radians(90), 0, 0), material=None, verts=28)
        hidden_cutter(cut)
        bool_cut(body, cut, name=f"arch{xo}", solver="MANIFOLD")
        P.add(cut)
        for yo in (0.72, -0.72):
            P.add(box(f"{name}_archin{xo}{yo}", (0.92, 0.30, 0.52), (xo, yo, 0.58), Mblk), f"archin{xo}{yo}")
    P.add(box(name + "_grille", (0.05, 0.96, 0.16), (2.31, 0, 0.60), Mblk, bevel=0.01))
    P.add(box(name + "_bumperf", (0.10, 1.66, 0.14), (2.33, 0, 0.46), Mblk, bevel=0.03))
    P.add(box(name + "_bumperr", (0.10, 1.60, 0.14), (-2.36, 0, 0.46), Mblk, bevel=0.03))
    M_head = M("glass_head")
    M_tail = M("tail_lamp")
    for yo in (-0.60, 0.60):
        P.add(box(f"{name}_hl{yo}", (0.08, 0.40, 0.13), (2.30, yo, 0.77), M_head, bevel=0.03))
        P.add(box(f"{name}_tl{yo}", (0.06, 0.38, 0.11), (-2.34, yo, 0.80), M_tail, bevel=0.02))
    P.add(box(name + "_platef", (0.02, 0.5, 0.11), (2.36, 0, 0.60), M("plastic_white")))
    P.add(box(name + "_plater", (0.02, 0.5, 0.11), (-2.38, 0, 0.62), M("plastic_white")))
    ws = surf(name + "_ws", lambda u, v: ws_pt(u, v), 36, 14, Mg, thick=0.005)
    P.add(ws, "ws")
    P.add(surf(name + "_roof", roof_pt, 16, 10, Mp, thick=0.03), "roof")
    P.add(surf(name + "_rglass", rear_pt, 16, 8, Mg, thick=0.005), "rglass")
    P["trim"] = []
    for side in (1, -1):
        sg = surf(f"{name}_sglass{side}", lambda u, v, s=side: side_pt(u, v, s), 30, 6, Mgs, thick=0.004)
        P.add(sg, f"sglass{'L' if side > 0 else 'R'}")
        if cutaway and side > 0:
            continue          # +y aadha cut hota hai: tubes (curves) boolean nahi hote, isliye banao hi mat
        apts = [ws_pt(side * 1.0, v) + Vector((0, side * 0.015, 0)) for v in (0.0, 0.25, 0.5, 0.75, 1.0)]
        P.add(polyline_tube(f"{name}_apil{side}", apts, 0.040, Mp), None)
        rpts = [roof_pt(side * 1.0, v) + Vector((0, side * 0.01, 0)) for v in (0.0, 0.5, 1.0)]
        P.add(polyline_tube(f"{name}_rail{side}", rpts, 0.030, Mp), None)
        cpts = [rear_pt(side * 1.0, v) + Vector((0, side * 0.015, 0)) for v in (0.0, 0.5, 1.0)]
        P.add(polyline_tube(f"{name}_cpil{side}", cpts, 0.050, Mp), None)
        bx = -0.72
        bt = gh_edge(bx, side)
        P.add(polyline_tube(f"{name}_bpil{side}", [Vector((bx, side * (BELT_Y + 0.01), BELT_Z - 0.02)), bt + Vector((0, side * 0.012, 0))], 0.028, Mblk), None)
        P.add(polyline_tube(f"{name}_belt{side}", [Vector((x, side * (BELT_Y + 0.012), BELT_Z)) for x in (0.60, -0.5, -1.4, -2.0)], 0.012, Mrub), None)
        for x0, x1 in ((0.55, bx + 0.03), (bx - 0.03, -1.95)):
            top = [gh_edge(x, side) + Vector((0, side * 0.012, -0.012)) for x in (x0, (x0 + x1) / 2, x1)]
            P.add(polyline_tube(f"{name}_dseal{side}{x0}", top, 0.010, Mrub), None)
        n0 = len(P["all"])
        for xo in (-0.02, -1.08, -2.0):
            P.add(box(f"{name}_seam{side}{xo}", (0.010, 0.02, 0.50), (xo, side * 0.895, 0.66), Mblk))
        for xo in (-0.35, -1.42):
            P.add(box(f"{name}_hdl{side}{xo}", (0.15, 0.025, 0.03), (xo, side * 0.905, 0.84), Mchr, bevel=0.01))
        P.add(box(f"{name}_mir{side}", (0.11, 0.20, 0.09), (0.40, side * 1.00, 1.04), Mp, bevel=0.03))
        P.add(box(f"{name}_mirs{side}", (0.05, 0.09, 0.03), (0.42, side * 0.91, 1.00), Mblk))
        P["trim"] += P["all"][n0:]
        P.add(polyline_tube(f"{name}_wiper{side}", [ws_pt(side * 0.70, 0.05, 0.012), ws_pt(side * 0.30, 0.40, 0.012)], 0.008, Mblk))
    seal = [ws_pt(-1, 0, 0.003)] + [ws_pt(-1, v, 0.003) for v in (0.5, 1.0)] + [ws_pt(u, 1.0, 0.003) for u in (-0.5, 0, 0.5, 1.0)] + \
           [ws_pt(1, v, 0.003) for v in (0.5, 0.0)] + [ws_pt(u, 0.0, 0.003) for u in (0.5, 0, -0.5, -1.0)]
    P.add(polyline_tube(name + "_seal", seal, 0.011, Mrub), "seal")
    P.add(box(name + "_cowl", (0.16, 1.44, 0.04), (0.70, 0, 0.955), Mblk, bevel=0.01))
    Mdash = M("plastic", (0.12, 0.12, 0.13))
    Mseat = M("cloth", (0.16, 0.17, 0.2))
    P.add(box(name + "_floor", (2.7, 1.62, 0.04), (-0.55, 0, 0.26), Mdash), "floor")
    P.add(box(name + "_dash", (0.55, 1.56, 0.26), (0.40, 0, 0.86), Mdash, bevel=0.05), "dash")
    P.add(L.torus(name + "_steer", 0.17, 0.018, (0.12, 0.42, 0.98), rot=(0, math.radians(-65), 0), material=Mblk), "steer")
    for xo, yo, key in ((-0.35, 0.42, "seat_fl"), (-0.35, -0.42, "seat_fr"), (-1.20, 0.42, "seat_rl"), (-1.20, -0.42, "seat_rr")):
        P.add(box(f"{name}_{key}", (0.50, 0.50, 0.12), (xo, yo, 0.44), Mseat, bevel=0.04), key)
        P.add(box(f"{name}_{key}_b", (0.14, 0.50, 0.60), (xo - 0.26, yo, 0.78), Mseat, bevel=0.04), key + "_b")
        P.add(box(f"{name}_{key}_h", (0.12, 0.26, 0.17), (xo - 0.25, yo, 1.15), Mseat, bevel=0.04), key + "_h")
    P.add(box(name + "_rshelf", (0.45, 1.3, 0.03), (-1.80, 0, 0.98), Mdash), "rshelf")
    P["wheels"] = []
    for xo in (1.38, -1.38):
        for yo in (0.80, -0.80):
            e_, objs = wheel(f"{name}_w{xo}{yo}", r=0.32, w=0.20, rim_r=0.20)
            e_.location = (xo, yo, 0.32)
            e_.parent = P.root
            P["wheels"].append(e_)
            for o in objs:
                P["all"].append(o)
            P["all"].append(e_)
    if charge_port:
        fl = cylinder(name + "_portcut", 0.075, 0.3, (-1.60, -0.86, 0.78), rot=(math.pi / 2, 0, 0), material=None, verts=24)
        hidden_cutter(fl)
        bool_cut(body, fl, "Port", solver="MANIFOLD")
        P.add(fl)
        P.add(cylinder(name + "_portcup", 0.074, 0.08, (-1.60, -0.84, 0.78), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.1, 0.1, 0.1)), verts=24), "portcup")
        sock = cylinder(name + "_sock", 0.034, 0.02, (-1.60, -0.865, 0.80), rot=(math.pi / 2, 0, 0), material=M("plastic", (0.25, 0.25, 0.25)), verts=24)
        P.add(sock, "socket")
        for k in range(7):
            a_ = 2 * math.pi * k / 7
            P.add(cylinder(f"{name}_pin{k}", 0.004, 0.012, (-1.60 + 0.02 * math.cos(a_), -0.875, 0.80 + 0.02 * math.sin(a_)), rot=(math.pi / 2, 0, 0), material=M("brass"), verts=8))
        for xo in (-0.018, 0.018):
            P.add(cylinder(f"{name}_dcpin{xo}", 0.008, 0.012, (-1.60 + xo, -0.875, 0.752), rot=(math.pi / 2, 0, 0), material=M("brass"), verts=10))
        fe = empty(name + "_flap_e", (-1.60 + 0.08, -0.88, 0.78), P.root, rot=(0, 0, math.radians(-110)))
        P["flap_e"] = fe
        P.add(cylinder(name + "_flap", 0.078, 0.008, (-0.08, 0, 0), rot=(math.pi / 2, 0, 0), material=Mp, verts=24), "flap", fe)
    if driver:
        kw = dict(shirt=(0.35, 0.45, 0.70), pants=(0.15, 0.15, 0.2), skin=(0.55, 0.36, 0.25), hair=True, scale=0.88)
        kw.update(driver_kw or {})
        drv = figure(name + "_driver", "drive", **kw)
        sit_on(drv, P["seat_fl"], dx=0.05, rot_z=90, parent=P.root)
        P["driver"] = drv
        bpy.context.view_layer.update()
        inv = P.root.matrix_world.inverted()
        feet = min((inv @ (o.matrix_world @ Vector(c))).z for o in drv.meshes() for c in o.bound_box)
        P["floor"].location.z = max(0.22, min(0.30, feet - 0.022))
    if cutaway:
        tray = box(name + "_tray", (2.3, 1.45, 0.10), (-0.25, 0, 0.21), M("alu"), bevel=0.01)
        P.add(tray, "tray")
        items = []
        for i in range(4):
            for j in range(2):
                items.append(((-1.1 + i * 0.57, -0.36 + j * 0.72, 0.27), (0.52, 0.66, 0.09)))
        P.add(multi_box(name + "_modules", items, M("cell")), "modules")
        P.add(multi_box(name + "_busbars", [((-1.1 + i * 0.57, 0.0, 0.322), (0.5, 0.05, 0.012)) for i in range(4)]
                        + [((-0.25, -0.36 + j * 0.72, 0.322), (2.25, 0.04, 0.012)) for j in range(2)], M("copper")), "busbars")
        P.add(box(name + "_bms", (0.3, 0.2, 0.03), (-1.3, 0.0, 0.33), M("pcb"), bevel=0.004), "bms")
        P.add(cylinder(name + "_motor", 0.17, 0.42, (1.38, 0.05, 0.46), rot=(math.pi / 2, 0, 0), material=M("alu"), verts=32), "motor")
        P.add(cylinder(name + "_motor_fins", 0.185, 0.3, (1.38, 0.05, 0.46), rot=(math.pi / 2, 0, 0), material=M("metal_black"), verts=48), None)
        P.add(box(name + "_gearbox", (0.3, 0.22, 0.34), (1.38, -0.28, 0.46), M("alu"), bevel=0.03), "gearbox")
        for yo in (0.78, -0.78):
            P.add(cylinder(f"{name}_shaft{yo}", 0.025, 0.55, (1.38, yo * 0.6, 0.34), rot=(math.pi / 2, 0, 0), material=M("steel"), verts=12))
        P.add(box(name + "_inverter", (0.42, 0.44, 0.16), (1.40, 0.0, 0.74), M("metal_black", (1.3, 1.3, 1.4)), bevel=0.015), "inverter")
        P.add(box(name + "_inv_lid", (0.40, 0.42, 0.01), (1.40, 0.0, 0.825), M("alu"), bevel=0.004))
        for nm, pts in (("hv1", [(1.0, 0.2, 0.30), (1.25, 0.3, 0.58), (1.4, 0.22, 0.66)]), ("hv2", [(1.4, -0.18, 0.66), (1.5, -0.2, 0.55), (1.4, -0.1, 0.48)]),
                        ("hv3", [(-1.6, -0.8, 0.76), (-1.5, -0.6, 0.45), (-1.35, -0.4, 0.32)])):
            P.add(tube(f"{name}_{nm}", pts, 0.014, M("orange_hv")))
        P.add(tube(name + "_cool1", [(2.1, 0.3, 0.5), (1.7, 0.35, 0.55), (1.4, 0.3, 0.64)], 0.012, M("plastic", (0.1, 0.1, 0.12))))
        P.add(tube(name + "_cool2", [(2.1, -0.3, 0.5), (1.7, -0.3, 0.5), (1.3, -0.5, 0.36), (0.0, -0.7, 0.30)], 0.012, M("plastic", (0.1, 0.1, 0.12))))
        P.add(box(name + "_rad", (0.06, 0.9, 0.36), (2.15, 0, 0.56), M("metal_black"), bevel=0.01), "rad")
        for xo, yo in ((1.38, 0.6), (1.38, -0.6), (-1.38, 0.6), (-1.38, -0.6)):
            P.add(cylinder(f"{name}_strut{xo}{yo}", 0.03, 0.45, (xo, yo, 0.58), material=M("metal_black"), verts=10))
            hx = helix(f"{name}_spring{xo}{yo}", 0.07, 0.3, 5, 0.012, M("steel"))
            hx.location = (xo, yo, 0.41)
            P.add(hx)
        cut = box(name + "_cut", (6.0, 2.0, 3.0), (0, -1.0 - 3.0, 0.8), None)
        hidden_cutter(cut)
        cut.parent = P.root
        P["cutter"] = cut
        print(f"[ex] {name} body nm={nonmanifold(P['body'])}", flush=True)
        for key in ("body", "roof", "rglass", "sglassL", "ws", "tray", "modules", "floor", "dash", "rshelf", "seat_fl", "seat_fl_b", "seat_fl_h",
                    "seat_rl", "seat_rl_b", "seat_rl_h", "rad", "inverter"):
            o = P.get(key)
            if o is not None and o.type == "MESH":
                bool_cut(o, cut, "CutHalf", solver="MANIFOLD" if key == "body" else "EXACT")
        for o in P["trim"] + [P[k] for k in P if str(k).startswith("archin")]:
            if o.type == "MESH":
                bool_cut(o, cut, "CutHalf")          # cutter sirf apne andar wala hissa hataata hai (near side)
    return P


def settle(P, max_gap=1.0):
    """Part ko ray se neeche wali surface pe rakho (zameen/slab/floor jo bhi ho): root z -= gap. Sirf un-parented roots.
    Build ke end me `for P in A.PARTS: A.settle(P)` -> koi figure/vehicle hawa me nahi."""
    if P.root.parent is not None:
        return P
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    ms = [o for o in P.meshes() if not o.hide_render and not o.get("_hidden")]
    if not ms:
        return P
    gap, under = _rest_gap(ms, dg, own=P["all"], skip_parts=True)   # doosre figures/vehicles ke upar nahi, unke neeche ki surface
    if gap is None or abs(gap) > max_gap:
        return P
    P.root.location.z -= gap
    bpy.context.view_layer.update()
    return P

TAG_MODE = "3d"     # "overlay" = tag()/tag_view() Blender me kuch nahi banate: L.label() se 2D callout studio build me (naye episodes)


def tag(name, body, size=None, accent=(0.30, 0.85, 1.0), dist=6.0, lens=30):
    if TAG_MODE == "overlay":
        return dict(root=None, kids=[], w=0.0, h=0.0, body=body, name=name, overlay=True)
    if size is None:
        size = tsize(body, dist, lens)
    M_bg = M("tag_bg", key="tag_bg")
    L.bsdf(M_bg).inputs["Base Color"].default_value = (0.04, 0.045, 0.06, 1.0)
    L.bsdf(M_bg).inputs["Alpha"].default_value = 0.88
    for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
        try:
            setattr(M_bg, attr, val)
        except (AttributeError, TypeError):
            pass
    M_t = M("emissive", (1.0, 1.0, 1.0), key="tag_txt", emit=0.35)
    M_a = M("emissive", accent, key=f"tag_acc{accent}", emit=0.9)
    root = empty(name)
    txt = L.text3d(name + "_t", body, size, (0, 0, 0), (0, 0, 0), M_t)
    txt.data.extrude = 0.0
    bpy.context.view_layer.update()
    w, h = txt.dimensions.x, txt.dimensions.y
    bk = box(name + "_b", (w + size * 0.9, h + size * 0.55, size * 0.04), (size * 0.12, 0, -size * 0.06), M_bg, bevel=size * 0.04)
    bar = box(name + "_a", (size * 0.14, h + size * 0.55, size * 0.05), (-(w / 2 + size * 0.33) + size * 0.12, 0, -size * 0.05), M_a)
    kids = [txt, bk, bar]
    root["_tag"] = body
    for o in kids:
        noshadow(o)
        o["_tag"] = body
        o.parent = root
    L.set_vis(kids, True)
    return dict(root=root, kids=kids, w=w + size * 1.2, h=h + size * 0.6)


def tsize(body, d, lens=35, frac=0.085):
    hh = d * 18.0 / lens
    hw = hh * 9 / 16
    return min(frac * hh, 1.7 * hw / (0.92 * max(len(body), 4)))


def tag_view(t, cam_loc, tgt, lens, dist, fx, fy, f_in, f_out=None, pop=8, at=None, kind=None):
    """Tag ko camera frame me rakho (camera ka child): fx/fy -1..1. Overlay mode: 2D label (at = jis cheez tak line jaaye)."""
    if t.get("overlay"):
        return L.label(t["body"], fx, fy, f_in, f_out, kind=kind, at=at, id=t["name"])
    c = Vector(cam_loc)
    v = (Vector(tgt) - c).normalized()
    right = v.cross(Vector((0, 0, 1))).normalized()
    hh = dist * 18.0 / lens
    hw = hh * 9 / 16
    lim = max(0.0, 1.0 - 0.5 * t["w"] / hw - 0.04)
    fx = max(-lim, min(lim, fx))
    t["root"].parent = L.cam
    t["root"].matrix_parent_inverse = Matrix.Identity(4)
    t["root"].location = (fx * hw, fy * hh, -dist)
    t["root"].rotation_euler = (0, 0, 0)
    for k in t["kids"]:
        L.key_hide(k, 1, True)
        L.key_hide(k, f_in, False)
        if f_out:
            L.key_hide(k, f_out, True)
    t["root"].scale = (0.01, 0.01, 0.01)
    t["root"].keyframe_insert("scale", frame=f_in)
    t["root"].scale = (1, 1, 1)
    t["root"].keyframe_insert("scale", frame=f_in + pop)


# ----------------------------------------------------------------------------- rigged humans (humans.py: MPFB CC0 + Mixamo retarget)
HUMANS_DIR = L.ROOT / ".cache" / "blender" / "humans"
HAND_BONES = {"L": "mixamorig:LeftHand", "R": "mixamorig:RightHand"}


HUMAN_TEX = 768         # rigged insaan ki textures is size tak chhoti (RAM: 1 insaan 4K/2K pe ~180 MB tha; 26 log = 8 GB laptop hang)
TEX_SMALL = L.ROOT / ".cache" / "blender" / "tex_small"
_HUMAN_MATS = {}        # (preset, material base name) -> Material: ek preset ke saare log wahi materials (Eevee compile + RAM ek baar)


def shrink_images(max_px, images=None):
    """Images > max_px ko chhota karke disk pe save (TEX_SMALL/<max_px>/<dir>__<stem>.png) aur filepath wahi lagao,
    taaki scene cache (.blend) reload pe bhi chhoti file aaye (sirf im.scale() memory me hota tha, cache load pe 4K wapas)."""
    out_dir = TEX_SMALL / str(max_px)
    out_dir.mkdir(parents=True, exist_ok=True)
    n = 0
    for im in list(images if images is not None else bpy.data.images):
        if im.source != "FILE":
            continue
        w, h = im.size
        if w <= max_px and h <= max_px:
            continue
        if im.packed_file is not None:
            # MPFB presets: textures .blend me packed (4K normal 64 MB x 7 + 2K x 90 = 1.2 GB RAM tha): scale + dobara pack
            f = max_px / max(w, h)
            try:
                im.scale(max(1, int(w * f)), max(1, int(h * f)))
                im.pack()
                n += 1
            except RuntimeError as e:
                print(f"[ex] shrink_images: packed {im.name} fail: {e}")
            continue
        if not im.filepath:
            continue
        src = Path(bpy.path.abspath(im.filepath))
        if src.parent == out_dir:
            continue
        dst = out_dir / f"{src.parent.name}__{src.stem}.png"
        if not dst.exists():
            f = max_px / max(w, h)
            try:
                im.scale(max(1, int(w * f)), max(1, int(h * f)))
                im.filepath_raw = str(dst)
                im.file_format = "PNG"
                im.save()
            except RuntimeError as e:
                print(f"[ex] shrink_images: {im.name} fail: {e}")
                continue
        im.filepath = str(dst)
        im.filepath_raw = str(dst)
        im.reload()
        n += 1
    if n:
        print(f"[ex] shrink_images: {n} images -> {max_px} px")
    return n


def _human_images(before):
    """Naye append hue images: same filepath wala pehle se ho to usi pe remap (copy hatao), warna HUMAN_TEX tak chhoti (disk cache)."""
    by_path = {}
    for im in bpy.data.images:
        if im.name in before and im.filepath:
            by_path.setdefault(bpy.path.abspath(im.filepath), im)
    fresh = []
    for im in list(bpy.data.images):
        if im.name in before or not im.filepath:
            continue
        key = bpy.path.abspath(im.filepath)
        old = by_path.get(key)
        if old is not None and old is not im:
            im.user_remap(old)
            bpy.data.images.remove(im)
            continue
        by_path[key] = im
        fresh.append(im)
    shrink_images(HUMAN_TEX, fresh)


def _human_mats(objs, preset):
    """Ek preset ke materials share karo: pehle insaan ke materials baad walon ke slots me (copies hatao)."""
    for o in objs:
        if o.type != "MESH":
            continue
        for sl in o.material_slots:
            m = sl.material
            if m is None:
                continue
            key = (preset, re.sub(r"\.\d{3}$", "", m.name))      # sirf .001 suffix hatao (naam me dot hota hai: male_casual.body)
            keep = _HUMAN_MATS.get(key)
            if keep is None or keep.name not in bpy.data.materials:
                _HUMAN_MATS[key] = m
            elif keep is not m:
                sl.material = keep
                if m.users == 0:
                    bpy.data.materials.remove(m)


HUMAN_DROP = ("teeth_base", "tongue01")      # muh ke andar: render me kabhi nahi dikhte (teeth 3.9k verts + shader)


def human(name, preset="male_worker", loc=(0, 0, 0), rot_z=0.0, subdiv=0, teeth=False):
    """Rigged insaan HUMANS_DIR/<preset>.blend se (pehle: blender -b --python sims/explain/humans.py -- --presets).
    Part kind figure: P["arm"] armature, P["body"], P["gripL"/"gripR"] (hatheli pe empties: hold() ke liye).
    Insaan -y dekhta hai (figure() jaisa); origin paon ke beech. Animations: anim()/walk()/sit()."""
    path = HUMANS_DIR / f"{preset}.blend"
    if not path.exists():
        raise FileNotFoundError(f"{path} nahi: blender -b --python sims/explain/humans.py -- --presets {preset}")
    before = {im.name for im in bpy.data.images}
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    objs = [o for o in dst.objects if o]
    # RAM: MPFB har part pe Subsurf render_levels 1 (body 19k -> 76k verts; 26 log = 3M+ verts, 8 GB laptop hang).
    # Station/bheed ke liye subdiv 0; hero close-up me subdiv=1 do. Daant/jeebh hatao.
    keep = []
    for o in objs:
        if o.type == "MESH" and any(o.name.split(".", 1)[-1].startswith(d) for d in (HUMAN_DROP[1:] if teeth else HUMAN_DROP)):      # teeth=True: hansi/chillane ke liye daant rakho (faces.py)
            bpy.data.objects.remove(o)
            continue
        for m in list(o.modifiers):
            if m.type == "SUBSURF":
                m.render_levels = int(subdiv)
                m.levels = 0
                if not subdiv:
                    o.modifiers.remove(m)
        keep.append(o)
    objs = keep
    _human_mats(objs, preset)
    _human_images(before)
    P = Part(name, loc, kind="figure")
    P.set_kind("figure", "human", 1.0)
    arm = next(o for o in objs if o.type == "ARMATURE")
    coll = bpy.context.scene.collection
    for o in objs:
        o.name = f"{name}_{o.name.split('.', 1)[-1]}"
        if o.name not in coll.objects:
            coll.objects.link(o)
    P.add(arm, "arm")
    for o in objs:
        if o is arm:
            continue
        key = "body" if o.name.endswith("_body") else None
        P.add(o, key, parent=arm)
    for side, bone in HAND_BONES.items():
        b = arm.data.bones[bone]
        e = empty(f"{name}_grip{side}")
        e.parent = arm
        e.parent_type = "BONE"
        e.parent_bone = bone
        e.location = (0, -b.length * 0.45, 0)      # bone parent = tail pe; hatheli ke beech laao
        e["_part"] = name
        P[f"grip{side}"] = e
        P["all"].append(e)
    P.root["_human"] = preset
    P.place(loc, rot_z)
    P.root["_init"] = [*P.root.location, P.root.rotation_euler.z]
    return P


_ACTS = {}
LOOP_CLIPS = {"idle", "breathing_idle", "walking", "running", "sitting_idle", "typing", "talking", "happy_idle",
              "looking_around", "thinking", "ascending_stairs", "descending_stairs", "holding_walk", "carrying", "running_b",
              "sitting_idle_b", "looking_around_b", "texting_while_standing", "talking_on_a_cell_phone", "standing_arguing",
              "standing_arguing2", "climbing_ladder", "working_on_device"}


def action(name):
    """Mixamo clip (retargeted) actions.blend se, ek baar append."""
    act = bpy.data.actions.get(name)
    if act is None:
        with bpy.data.libraries.load(str(HUMANS_DIR / "actions.blend"), link=False) as (src, dst):
            if name not in src.actions:
                raise KeyError(f"action {name} nahi: {src.actions}")
            dst.actions = [name]
        act = dst.actions[0]
        act.use_fake_user = True
    return act


def anim(P, name, f0, f1=None, speed=1.0, blend=6):
    """Clip ko NLA strip pe f0..f1 lagao (loop clips repeat hote hain; f1 None = clip ek baar). Ek ke baad ek anim() =
    sequence: naya strip apni track pe, `blend` frames crossfade pichhle se. Return strip."""
    arm = P["arm"]
    act = action(name)
    ad = arm.animation_data or arm.animation_data_create()
    ad.action = None
    n = max(1, int(act.get("_frames", int(act.frame_range[1] - act.frame_range[0] + 1))))
    speed = max(0.05, float(speed))
    clip_len = n / speed
    loop = bool(act.get("_loop", name in LOOP_CLIPS))
    if f1 is not None and f1 <= f0:
        raise ValueError(f"anim {name}: f1 ({f1}) <= f0 ({f0})")
    length = (f1 - f0) if (f1 and loop) else clip_len   # non-loop clip ek baar, aakhri pose hold
    first = len(ad.nla_tracks) == 0
    tr = ad.nla_tracks.new()
    tr.name = f"{name}_{int(f0)}"
    st = tr.strips.new(tr.name, int(f0), act)
    try:
        st.action_slot = act.slots[0]
    except Exception:  # noqa: BLE001
        pass
    st.action_frame_start, st.action_frame_end = 1, n
    st.scale = 1.0 / speed
    st.repeat = max(0.001, length / clip_len)
    st.frame_end = f0 + length
    st.extrapolation = "HOLD" if first else "HOLD_FORWARD"
    st.blend_type = "REPLACE"
    if not first:
        st.blend_in = blend
    return st


def walk(P, f0, p0, p1, f1=None, clip="walking"):
    """Root p0 -> p1 (xy) chalao, clip ki asli stride speed se (foot slide nahi). f1 do to utne frames me (clip scale)."""
    act = action(clip)
    n = int(act.get("_frames", 32))
    drift = Vector((*act.get("_drift", (0.0, -0.9)), 0.0))
    per_frame = max(1e-4, drift.length / n)
    p0, p1 = Vector((*p0[:2], 0.0)), Vector((*p1[:2], 0.0))
    d = p1 - p0
    if d.length < 1e-3:
        anim(P, "idle", f0, f1 or (f0 + 48))
        return f1 or (f0 + 48)
    if f1 is None:
        f1 = f0 + max(2, int(round(d.length / per_frame)))
    speed = min(3.0, max(0.2, (d.length / max(1, f1 - f0)) / per_frame))
    anim(P, clip, f0, f1, speed=speed)
    rz = math.atan2(d.y, d.x) - math.atan2(drift.y, drift.x)
    root = P.root
    z = root.location.z
    root.rotation_euler = (0, 0, rz)
    root.keyframe_insert("rotation_euler", frame=f0)
    root.location = (p0.x, p0.y, z)
    root.keyframe_insert("location", frame=f0)
    root.location = (p1.x, p1.y, z)
    root.keyframe_insert("location", frame=f1)
    L.linear(root)
    return f1


def sit(P, seat, f0, f1=None, clip="sitting_idle", rot_z=90.0, dx=0.0, dy=0.0, parent=None):
    """Seat (object) pe baitha do: clip lagao, uske frame pe hips se oonchai nikaal ke sit_on()."""
    anim(P, clip, f0, f1, blend=0)
    bpy.context.scene.frame_set(int(f0) + 3)
    return sit_on(P, seat, dx=dx, dy=dy, rot_z=rot_z, parent=parent)


FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")


def hand_pose(P, side="R", curl=(55, 65, 35), thumb=(10, 20, 10), axis="X", frame=1):
    """Ungliyon ka pose NLA clip ke UPAR (active action = REPLACE): har finger bone local `axis` pe curl degrees
    (joint 1..3). Phone/glass pakadne ke liye. anim_clear() wapas quaternion/zero karta hai."""
    arm = P["arm"]
    ad = arm.animation_data or arm.animation_data_create()
    act = ad.action
    if act is None:
        act = bpy.data.actions.new(f"{arm.name}_handpose")
        ad.action = act
    sn = "Right" if side == "R" else "Left"
    ax = "XYZ".index(axis.strip("-").upper())
    sg = -1.0 if axis.startswith("-") else 1.0
    n = 0
    for f in FINGERS:
        angs = thumb if f == "Thumb" else curl
        for j, a in enumerate(angs, 1):
            pb = arm.pose.bones.get(f"mixamorig:{sn}Hand{f}{j}")
            if pb is None:
                continue
            pb.rotation_mode = "XYZ"
            rot = [0.0, 0.0, 0.0]
            rot[ax] = math.radians(sg * a)
            pb.rotation_euler = rot
            pb.keyframe_insert("rotation_euler", frame=frame)
            n += 1
    return n


def anim_clear(P):
    """Human ke saare NLA strips + root keys hatao (reset_all me)."""
    arm = P.get("arm")
    if arm is not None and arm.animation_data:
        for tr in list(arm.animation_data.nla_tracks):
            arm.animation_data.nla_tracks.remove(tr)
        arm.animation_data.action = None
        for pb in arm.pose.bones:
            if pb.rotation_mode != "QUATERNION":
                pb.rotation_euler = (0.0, 0.0, 0.0)
                pb.rotation_mode = "QUATERNION"
        for pb in arm.pose.bones:
            pb.rotation_quaternion = (1, 0, 0, 0)
            pb.location = (0, 0, 0)
    L.clear_anim([P.root])
    init = P.root.get("_init")
    if init is not None:
        P.root.parent = None
        P.root.matrix_parent_inverse = Matrix.Identity(4)
        P.root.location = (init[0], init[1], init[2])
        P.root.rotation_euler = (0, 0, init[3])
    return P


# ----------------------------------------------------------------------------- channel ka naam scene ke andar (watermark overlay ki jagah)
BRAND = os.environ.get("CLIPSMITH_BRAND", "ClipSmith")   # apne channel ka naam: .env me CLIPSMITH_BRAND


def brand(name="brand", text=None, size=0.12, style="plate", parent=None, loc=(0, 0, 0), rot=(0, 0, 0), color=None, emit=None):
    """Naam scene ki kisi cheez pe (Nov 2026 se watermark overlay nahi): machine ki nameplate, deewar pe paint, dukaan ka board,
    number plate, dibbe ka label... Har video me alag jagah, hook ya aakhri shot me padhne layak.
    style: "plate" (dhaatu ki patti + gehra ubhra text) | "paint" (seedha satah pe rang, stencil jaisa) | "sign" (chamakta
    board, raat ke scene). Text local +Z ki taraf dekhta hai, +X ki taraf likha jaata hai (L.text3d jaisa): -y ki taraf dekhti
    deewar pe rot=(pi/2, 0, 0). `_brand` prop se lint batata hai kis shot me naam kitne px chauda dikha."""
    text = text or BRAND
    root = empty(name, loc=loc, parent=parent, rot=rot)
    if style == "sign":
        c = color or (0.6, 0.92, 1.0)
        mt = L.mat(f"brand_sign_{name}", c, rough=0.4, emit=3.0 if emit is None else emit, emit_color=c)
        mp = L.mat(f"brand_signbg_{name}", (0.02, 0.025, 0.035), rough=0.5)
    elif style == "paint":
        mt = L.mat(f"brand_paint_{name}", color or (0.92, 0.92, 0.9), rough=0.75, emit=emit or 0.0)
        mp = None
    else:
        mt = L.mat(f"brand_txt_{name}", color or (0.06, 0.07, 0.09), rough=0.45, emit=emit or 0.0)
        mp = L.mat(f"brand_plate_{name}", (0.78, 0.79, 0.8), rough=0.32, metal=0.9)
    tx = L.text3d(name + "_t", text, size, (0, 0, size * 0.05 if mp else 0.002), (0, 0, 0), mt)
    tx.data.extrude = size * (0.012 if style == "paint" else 0.04)
    tx.parent = root
    bpy.context.view_layer.update()
    w, h = tx.dimensions.x, tx.dimensions.y
    plate = None
    if mp is not None:
        plate = box(name + "_p", (w + size * 0.9, h + size * 0.7, size * 0.06), (0, 0, 0), mp, bevel=size * 0.03)
        plate.parent = root
    for o in (tx, plate):
        if o is not None:
            o["_brand"] = text
    return dict(root=root, text=tx, plate=plate, w=w + size * 0.9, h=h + size * 0.7)


def mark_brand(objs, text=None):
    """Pehle se bane text objects (board, number plate) ko brand maan lo (lint ke liye)."""
    for o in objs:
        o["_brand"] = text or BRAND
