"""Asli physics (Blender bake, Eevee render): shatter (Voronoi + rigid body), cloth, chhota fluid (Mantaflow).

    import physics as PH
    pieces = PH.shatter(pane, f_hit=40, impact=(0.1, -0.01, 0.6), v=(0, 6, 0), n=220, floor=tray)   # shot fn me
    PH.slowmo(f_hit + 4, f_hit + 40, 0.15)      # rigid body time_scale keys (speed ramp)
    PH.bake(n)                                  # frames 1..n (stills ke liye zaroori; render me bhi tez)
    reset_all() me: PH.clear()

Shatter: Voronoi cells = bmesh bisect planes (seed ke K nearest neighbours), impact ke paas ghane seeds, kinematic -> dynamic
handoff (ek frame ki animation se velocity milti hai, force field nahi), andar ki faces ko alag material.
Cloth: `cloth_sheet()` grid + pin group + Cloth modifier; colliders pe `collider()`. Fluid: `fluid_small()` (res 32-64, dheema).
Sab shot fn me banao (scene cache ke baad), clear() se saaf.
"""
from __future__ import annotations

import math
import random

import bmesh
import bpy
from mathutils import Vector

import lib as L

MADE = []            # shatter/cloth/fluid ne jo objects banaye (clear ke liye)
_RB_ORIG = []        # (obj, (hide_render, hide_viewport)) originals jinke hide keys shatter ne lagaye
_FLUID_MODS = []     # (obj, modifier) fluid flow/effector jo caller ke objects pe lage


def _link(o):
    bpy.context.scene.collection.objects.link(o)
    MADE.append(o)
    return o


def _rbw():
    scene = bpy.context.scene
    if scene.rigidbody_world is None:
        with bpy.context.temp_override(scene=scene):
            bpy.ops.rigidbody.world_add()
    rbw = scene.rigidbody_world
    if rbw.collection is None:
        rbw.collection = bpy.data.collections.new("RigidBodyWorld")
    rbw.substeps_per_frame = 10
    rbw.solver_iterations = 12
    return rbw


def _rb_add(o, kind="ACTIVE", shape="CONVEX_HULL"):
    rbw = _rbw()
    if o.name not in rbw.collection.objects:
        rbw.collection.objects.link(o)
    with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
        if o.rigid_body is None:
            bpy.ops.rigidbody.object_add(type=kind)
    rb = o.rigid_body
    rb.type = kind
    rb.collision_shape = shape
    rb.collision_margin = 0.001
    rb.use_margin = True
    return rb


def collider(o, shape="MESH", friction=0.6):
    """Passive rigid body (floor, tray, deewar). shape: MESH | BOX | CONVEX_HULL."""
    rb = _rb_add(o, "PASSIVE", shape)
    rb.friction = friction
    rb.restitution = 0.05
    return o


# ----------------------------------------------------------------------------- Voronoi shatter
def _seeds(bb_min, bb_max, n, impact, radius, seed, cluster=0.65):
    rng = random.Random(seed)
    out = []
    size = bb_max - bb_min
    for i in range(n):
        if impact is not None and rng.random() < cluster:
            # impact ke paas (gaussian), bbox ke andar clamp
            p = Vector((rng.gauss(impact.x, radius), rng.gauss(impact.y, radius), rng.gauss(impact.z, radius)))
            p = Vector((min(max(p.x, bb_min.x), bb_max.x), min(max(p.y, bb_min.y), bb_max.y), min(max(p.z, bb_min.z), bb_max.z)))
        else:
            p = Vector((bb_min.x + rng.random() * size.x, bb_min.y + rng.random() * size.y, bb_min.z + rng.random() * size.z))
        out.append(p)
    return out


def voronoi_pieces(obj, n=150, impact=None, radius=0.15, seed=1, inner_mat=None, k=26, min_vol=1e-9):
    """obj (mesh, local coords) ko n Voronoi tukdon me kaato: list of new objects (world transform same, origin centroid).
    impact (local coords) ke paas tukde chhote/ghane. inner_mat = kati hui faces ka material (glass edge)."""
    me = obj.data
    src = bmesh.new()
    # evaluated mesh (solidify/bevel modifiers ke saath = band shell; warna patli open surface ke tukde nahi bante)
    bpy.context.view_layer.update()
    try:
        ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        if ev.data and len(ev.data.polygons) >= len(me.polygons):
            src.from_mesh(ev.data)
        else:
            src.from_mesh(me)
    except Exception:  # noqa: BLE001
        src.from_mesh(me)
    bmesh.ops.triangulate(src, faces=src.faces[:]) if any(len(f.verts) > 4 for f in src.faces) else None
    bb_min = Vector((min(v.co.x for v in src.verts), min(v.co.y for v in src.verts), min(v.co.z for v in src.verts)))
    bb_max = Vector((max(v.co.x for v in src.verts), max(v.co.y for v in src.verts), max(v.co.z for v in src.verts)))
    imp = Vector(impact) if impact is not None else None
    seeds = _seeds(bb_min, bb_max, n, imp, radius, seed)
    pieces = []
    mats = list(me.materials)
    inner_idx = None
    if inner_mat is not None:
        if inner_mat.name not in [m.name for m in mats if m]:
            mats.append(inner_mat)
        inner_idx = [m.name if m else None for m in mats].index(inner_mat.name)
    # cell ko har disha me band karne ke liye: K nearest + har angular sector (16, pane ke 2 bade axes pe) ka sabse paas
    # wala seed. Sirf K-nearest se cluster ke kinare wale seeds ke cells khule reh jaate the = poore pane jitne tukde.
    axes = sorted(range(3), key=lambda a: -(bb_max[a] - bb_min[a]))[:2]
    for i, si in enumerate(seeds):
        near = sorted((j for j in range(len(seeds)) if j != i), key=lambda j: (seeds[j] - si).length_squared)[:k]
        best = {}
        for j in range(len(seeds)):
            if j == i:
                continue
            d = seeds[j] - si
            ang = int(((math.atan2(d[axes[1]], d[axes[0]]) + math.pi) / (2 * math.pi)) * 16) % 16
            dq = d.length_squared
            if ang not in best or dq < best[ang][0]:
                best[ang] = (dq, j)
        others = list(dict.fromkeys(near + [j for _, j in best.values()]))
        bm = src.copy()
        ok = True
        for j in others:
            sj = seeds[j]
            no = (sj - si)
            if no.length < 1e-6:
                continue
            no.normalize()
            co = (si + sj) * 0.5
            geom = bm.verts[:] + bm.edges[:] + bm.faces[:]
            res = bmesh.ops.bisect_plane(bm, geom=geom, dist=1e-6, plane_co=co, plane_no=no, clear_outer=True, clear_inner=False)
            if not bm.faces:
                ok = False
                break
            cut_edges = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
            if cut_edges:
                try:
                    fill = bmesh.ops.holes_fill(bm, edges=cut_edges, sides=0)
                    for f in fill.get("faces", []):
                        if inner_idx is not None:
                            f.material_index = inner_idx
                except Exception:  # noqa: BLE001
                    pass
        if not ok or len(bm.faces) < 4:
            bm.free()
            continue
        vol = bm.calc_volume(signed=False)
        if vol < min_vol:
            bm.free()
            continue
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        # origin centroid
        c = Vector((0, 0, 0))
        for v in bm.verts:
            c += v.co
        c /= len(bm.verts)
        for v in bm.verts:
            v.co -= c
        m2 = bpy.data.meshes.new(f"{obj.name}_pc{i}")
        bm.to_mesh(m2)
        bm.free()
        for m in mats:
            m2.materials.append(m)
        o = bpy.data.objects.new(f"{obj.name}_pc{i}", m2)
        o.matrix_world = obj.matrix_world @ L.Matrix.Translation(c)
        o["_frag"] = 1
        o["_vol"] = vol
        _link(o)
        for p in m2.polygons:
            p.use_smooth = False
        pieces.append(o)
    src.free()
    return pieces


def shatter(obj, f_hit, impact=None, v=(0, 4, 0), n=150, radius=0.15, seed=1, inner_mat=None, floor=None, density=2500.0,
            spread=0.35, spin=2.0, keep_orig=True, friction=0.5, restitution=0.15, k=26, radial=0.0):
    """obj f_hit pe toot-ta hai. impact WORLD coords (None = bbox centre), v = impact velocity m/s (world; kinematic handoff se
    radial>0: blast, tukde centre se bahar `radial` m/s (v = extra bias).
    tukdon ko milti hai, paas wale zyada: exp(-(d/radius)^2)*spread + core). floor = passive collider object (ya list).
    Return pieces. Original f_hit se hide; pieces f_hit se dikhte hain."""
    scene = bpy.context.scene
    fps = scene.render.fps
    Mw = obj.matrix_world
    imp_l = Mw.inverted() @ Vector(impact) if impact is not None else None
    pieces = voronoi_pieces(obj, n=n, impact=imp_l, radius=radius, seed=seed, inner_mat=inner_mat, k=k)
    if not pieces:
        raise RuntimeError(f"shatter: {obj.name} ke tukde nahi bane")
    rng = random.Random(seed + 7)
    imp_w = Vector(impact) if impact is not None else Mw @ ((Vector(obj.bound_box[0]) + Vector(obj.bound_box[6])) * 0.5)
    V = Vector(v)
    for o in pieces:
        rb = _rb_add(o, "ACTIVE", "CONVEX_HULL")
        rb.mass = max(0.002, float(o["_vol"]) * density)
        rb.friction = friction
        rb.restitution = restitution
        rb.linear_damping = 0.04
        rb.angular_damping = 0.1
        rb.collision_margin = 0.0005
        # kinematic until hit: ek frame ki animation (f_hit-1 -> f_hit) se velocity, phir dynamic
        d = (o.matrix_world.translation - imp_w).length
        w = math.exp(-(d / max(radius, 1e-3)) ** 2)
        if radial:
            # blast: har tukda centre se bahar (radial m/s), paas wale tez; V upar ka bias
            dr = o.matrix_world.translation - imp_w
            dr = dr.normalized() if dr.length > 1e-6 else Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), 1.0)).normalized()
            vel = dr * radial * (0.55 + 0.45 * w) * rng.uniform(0.75, 1.25) + V + Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.3, 1))) * spread * radial
        else:
            vel = V * (0.15 + 0.85 * w) + Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-0.3, 1))) * spread * V.length * w
        loc0 = o.matrix_world.translation.copy()
        o.location = loc0
        o.keyframe_insert("location", frame=f_hit - 1)
        o.location = loc0 + vel / fps
        o.keyframe_insert("location", frame=f_hit)
        rot0 = o.rotation_euler.copy()
        o.keyframe_insert("rotation_euler", frame=f_hit - 1)
        o.rotation_euler = tuple(r + rng.uniform(-1, 1) * spin * w / fps for r in rot0)
        o.keyframe_insert("rotation_euler", frame=f_hit)
        rb.kinematic = True
        rb.keyframe_insert("kinematic", frame=f_hit)
        rb.kinematic = False
        rb.keyframe_insert("kinematic", frame=f_hit + 1)
        L.key_hide(o, 1, True)
        L.key_hide(o, f_hit, False)
    if keep_orig:
        was = (obj.hide_render, obj.hide_viewport)
        L.key_hide(obj, 1, False)
        L.key_hide(obj, f_hit, True)
        _RB_ORIG.append((obj, was))
    for fl in ([floor] if floor is not None and not isinstance(floor, (list, tuple)) else (floor or [])):
        collider(fl)
    rbw = _rbw()
    rbw.point_cache.frame_start = 1
    rbw.point_cache.frame_end = max(rbw.point_cache.frame_end, scene.frame_end, f_hit + 1)
    return pieces


def hide_near(pieces, f0, f1, cam, dist=0.22):
    """Bake ke baad: jo tukda camera ke `dist` m andar aaye, us frame se chhupa do (lens pe safed dhabba nahi).
    Return kitne chhupe."""
    scene = bpy.context.scene
    hidden = set()
    for f in range(int(f0), int(f1) + 1):
        scene.frame_set(f)
        cl = cam.matrix_world.translation
        for o in pieces:
            if o in hidden:
                continue
            if (o.matrix_world.translation - cl).length < dist:
                L.key_hide(o, f, True)
                hidden.add(o)
    scene.frame_set(1)
    return len(hidden)


def _scene_rb_keys_clear():
    """rigidbody_world.time_scale ke keys Scene ki action pe hote hain (world hatane se nahi jaate): hatao."""
    scene = bpy.context.scene
    ad = scene.animation_data
    if not ad or not ad.action:
        return
    try:
        fcs = ad.action.layers[0].strips[0].channelbag(ad.action_slot).fcurves
        for fc in [f for f in fcs if f.data_path.startswith("rigidbody_world.")]:
            fcs.remove(fc)
    except Exception:  # noqa: BLE001
        pass


def slowmo(f0, f1, scale=0.2, ramp=4):
    """Rigid body world time_scale: f0..f1 me `scale` (slow-mo), ramp frames me andar/bahar. Speed ramp ke liye."""
    _scene_rb_keys_clear()
    rbw = _rbw()
    rbw.time_scale = 1.0
    rbw.keyframe_insert("time_scale", frame=max(1, f0 - ramp))
    rbw.time_scale = scale
    rbw.keyframe_insert("time_scale", frame=f0)
    rbw.keyframe_insert("time_scale", frame=f1)
    rbw.time_scale = 1.0
    rbw.keyframe_insert("time_scale", frame=f1 + ramp)


def bake(n=None):
    """Rigid body + cloth caches bake (1..n). Stills/pick ke liye zaroori; render me bhi sequential eval se tez."""
    scene = bpy.context.scene
    n = n or scene.frame_end
    scene.frame_end = max(scene.frame_end, int(n))     # particle caches scene end tak bake hote hain
    rbw = scene.rigidbody_world
    if rbw is not None:
        rbw.point_cache.frame_start = 1
        rbw.point_cache.frame_end = max(n, rbw.point_cache.frame_end)
    for o in MADE:
        for m in o.modifiers:
            if m.type == "CLOTH":
                m.point_cache.frame_start = 1
                m.point_cache.frame_end = n
    with bpy.context.temp_override(scene=scene):
        try:
            bpy.ops.ptcache.free_bake_all()
        except Exception:  # noqa: BLE001
            pass
        bpy.ops.ptcache.bake_all(bake=True)
    scene.frame_set(1)
    print(f"[ph] baked 1..{n} (rb {len([o for o in MADE if o.rigid_body])} cloth {len([o for o in MADE if any(m.type == 'CLOTH' for m in o.modifiers)])})", flush=True)


def clear():
    """Shot ke baad: bane objects hatao, rigid body world free, originals wapas visible."""
    scene = bpy.context.scene
    for o in list(MADE):
        try:
            bpy.data.objects.remove(o, do_unlink=True)
        except Exception:  # noqa: BLE001
            pass
    MADE.clear()
    for o, was in _RB_ORIG:
        try:
            if o.animation_data:
                o.animation_data_clear()
            o.hide_render, o.hide_viewport = was
        except ReferenceError:
            pass
    _RB_ORIG.clear()
    _scene_rb_keys_clear()
    for ob, md in _FLUID_MODS:
        try:
            if md.name in ob.modifiers:
                ob.modifiers.remove(ob.modifiers[md.name])
            if ob.animation_data:
                ob.animation_data_clear()
        except ReferenceError:
            pass
    _FLUID_MODS.clear()
    rbw = scene.rigidbody_world
    if rbw is not None:
        for o in list(rbw.collection.objects):
            if o.rigid_body and o.rigid_body.type == "PASSIVE":
                with bpy.context.temp_override(object=o, active_object=o, selected_objects=[o]):
                    try:
                        bpy.ops.rigidbody.object_remove()
                    except Exception:  # noqa: BLE001
                        pass
        with bpy.context.temp_override(scene=scene):
            try:
                bpy.ops.rigidbody.world_remove()
            except Exception:  # noqa: BLE001
                pass


# ----------------------------------------------------------------------------- cloth
def cloth_sheet(name, w, h, loc, material, segs=40, rot=(0, 0, 0), pin="top", mass=0.3, stiff=15.0, bending=0.5,
                damping=1.0, colliders=(), quality=6, parent=None):
    """Kapda/tarpaulin/jhanda: grid plane (w x h, local xz plane: upar-neeche latakta), pin = top|left|right|corners|none."""
    bm = bmesh.new()
    nx, ny = segs, max(2, int(segs * h / w))
    verts = [[bm.verts.new((-w / 2 + w * i / nx, 0, h - h * j / ny)) for i in range(nx + 1)] for j in range(ny + 1)]
    for j in range(ny):
        for i in range(nx):
            bm.faces.new((verts[j][i], verts[j][i + 1], verts[j + 1][i + 1], verts[j + 1][i]))
    bm.verts.ensure_lookup_table()
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(material)
    for p in me.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    o.location = loc
    o.rotation_euler = tuple(math.radians(a) for a in rot)
    if parent is not None:
        o.parent = parent
    _link(o)
    vg = o.vertex_groups.new(name="pin")
    idx = []
    for j in range(ny + 1):
        for i in range(nx + 1):
            vi = j * (nx + 1) + i
            top, left, right = j == 0, i == 0, i == nx
            if (pin == "top" and top) or (pin == "left" and left) or (pin == "right" and right) \
               or (pin == "corners" and top and (left or right)) or (pin == "topleft" and top and i <= 1):
                idx.append(vi)
    if idx:
        vg.add(idx, 1.0, "REPLACE")
    md = o.modifiers.new("Cloth", "CLOTH")
    st = md.settings
    st.quality = quality
    st.mass = mass
    st.tension_stiffness = stiff
    st.compression_stiffness = stiff
    st.shear_stiffness = stiff * 0.5
    st.bending_stiffness = bending
    st.air_damping = damping
    st.vertex_group_mass = "pin" if idx else ""
    md.collision_settings.use_collision = True
    md.collision_settings.distance_min = 0.008
    md.collision_settings.use_self_collision = False
    md.point_cache.frame_start = 1
    md.point_cache.frame_end = bpy.context.scene.frame_end
    for c in colliders:
        cloth_collider(c)
    sub = o.modifiers.new("Subd", "SUBSURF")
    sub.levels, sub.render_levels = 1, 2
    o["_nolint"] = 1
    return o


def cloth_collider(o, thickness=0.01):
    if not any(m.type == "COLLISION" for m in o.modifiers):
        o.modifiers.new("Collision", "COLLISION")
    o.collision.thickness_outer = thickness
    o.collision.damping = 0.1
    return o


def wind(name, loc, direction=(0, 1, 0), strength=3.0, noise=0.5, f0=None, f1=None):
    """Wind force field (cloth/particles). direction = kis taraf bahe. f0..f1 me on (keys), warna poora."""
    e = bpy.data.objects.new(name, None)
    _link(e)
    e.location = loc
    d = Vector(direction).normalized()
    e.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    with bpy.context.temp_override(object=e, active_object=e, selected_objects=[e]):
        bpy.ops.object.forcefield_toggle()
    f = e.field
    f.type = "WIND"
    f.strength = strength
    f.noise = noise
    f.flow = 0.2
    if f0 is not None:
        f.strength = 0.0
        f.keyframe_insert("strength", frame=max(1, f0 - 1))
        f.strength = strength
        f.keyframe_insert("strength", frame=f0)
        if f1 is not None:
            f.keyframe_insert("strength", frame=f1)
            f.strength = 0.0
            f.keyframe_insert("strength", frame=f1 + 1)
    return e


# ----------------------------------------------------------------------------- chhota fluid (Mantaflow)
def fluid_small(name, domain_size, domain_loc, inflow, material, res=48, frames=None, inflow_vel=(0, 0, -1.0), viscosity=0.0,
                surface_tension=0.0, obstacles=(), use_inflow_until=None):
    """Chhota liquid: domain box + inflow object (mesh, e.g. sphere/cylinder tip). Bake: fluid_bake(). Res 32-64 hi (laptop)."""
    scene = bpy.context.scene
    dom = L.box(name + "_dom", domain_size, domain_loc, None)
    MADE.append(dom)
    md = dom.modifiers.new("Fluid", "FLUID")
    md.fluid_type = "DOMAIN"
    ds = md.domain_settings
    ds.domain_type = "LIQUID"
    ds.resolution_max = res
    ds.use_mesh = True
    ds.mesh_scale = 2
    ds.use_adaptive_timesteps = True
    ds.timesteps_max = 4
    ds.cache_type = "ALL"
    ds.cache_frame_start = 1
    ds.cache_frame_end = frames or scene.frame_end
    ds.cache_directory = str(L.OUT / f"fluid_{name}")
    ds.viscosity_value = viscosity
    ds.use_viscosity = viscosity > 0
    if surface_tension:
        ds.surface_tension = surface_tension
    ds.particle_radius = 1.0
    ds.use_flip_particles = True
    dom.data.materials.append(material)
    dom.hide_render = False
    dom.display_type = "WIRE"
    dom["_nolint"] = 1
    for p in dom.data.polygons:
        p.use_smooth = True
    mf = inflow.modifiers.new("Fluid", "FLUID")
    if mf is None:
        raise RuntimeError(f"fluid_small: {inflow.name} pe pehle se Fluid modifier hai (clear() chala?)")
    _FLUID_MODS.append((inflow, mf))
    mf.fluid_type = "FLOW"
    fs = mf.flow_settings
    fs.flow_type = "LIQUID"
    fs.flow_behavior = "INFLOW"
    fs.use_initial_velocity = True
    fs.velocity_coord = inflow_vel
    fs.use_plane_init = False
    inflow.hide_render = True
    if use_inflow_until is not None:
        fs.use_inflow = True
        fs.keyframe_insert("use_inflow", frame=1)
        fs.use_inflow = False
        fs.keyframe_insert("use_inflow", frame=use_inflow_until)
    for ob in obstacles:
        mo = ob.modifiers.new("Fluid", "FLUID")
        if mo is None:
            continue
        _FLUID_MODS.append((ob, mo))
        mo.fluid_type = "EFFECTOR"
        mo.effector_settings.effector_type = "COLLISION"
        mo.effector_settings.surface_distance = 0.5
    return dom


def fluid_bake(dom):
    scene = bpy.context.scene
    with bpy.context.temp_override(scene=scene, object=dom, active_object=dom, selected_objects=[dom]):
        bpy.ops.fluid.free_all()
        bpy.ops.fluid.bake_all()
    print("[ph] fluid baked", dom.name, flush=True)
