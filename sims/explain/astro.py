"""Astronaut (space suit) rigged kirdaar: Sketchfab CC-BY model + Mixamo clips uski apni rig pe retarget.

Model: "Animated Astronaut Character in Space Suit Loop" by LasquetiSpice (CC-BY 4.0), `.cache/blender/models/p23_astro_loop_char/`
(license.txt saath; description me credit `models.credit_line("p23_astro_loop_char")`).

Library (ek baar, .cache/blender/humans/astro.blend = saaf kiya hua kirdaar + actions):
    blender -b --python sims/explain/astro.py -- --build [--clips a,b,c]
    blender -b --python sims/explain/astro.py -- --test [--clips a,b] [--out dir]     # har clip ke 4 frame
Episode me (L.setup ke baad): `import astro as AS`
    P = AS.astronaut("bat", loc=(0, 0, 0), rot_z=0)        # Part kind figure: P["arm"], P["gripL"/"gripR"], P["head"], P["visor"]
    AS.anim(P, "cricket_shot", f0, f1, speed=1.0)          # = A.anim (NLA), action naam "astro_<clip>"
    AS.fingers(P, "R", curl=(50, 60, 40))                  # dastane ki ungliyan (clip unhe nahi chhedta)
    AS.clear(P)                                            # reset_all me (A.anim_clear + ungliyan wapas)

Saaf karna: glTF ke 5 parent empties hatao, armature + mesh data ko duniya ke naap me bake (object scale 1), qad HEIGHT m, origin paon ke
beech, munh -y (MPFB/Mixamo jaisa). Model ke apne clips (idle, moon_walk, wave, floating) bhi rehte hain (location keys scale ke saath).
Retarget = humans.retarget ka aam roop: Mixamo haddi ka duniya me delta rotation (pose vs rest) astronaut ki haddi ke rest pe; beech ki
bina-map haddiyan (twist segments, taar, bag) apne parent ke saath chalti hain. Dono rig T-pose me hain isliye calibrate ki zaroorat nahi.
"""
from __future__ import annotations

import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Quaternion, Vector

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / ".cache" / "blender" / "models"
MIXAMO = ROOT / ".cache" / "blender" / "mixamo"
HUMANS = ROOT / ".cache" / "blender" / "humans"
SRC_MODEL = "p23_astro_loop_char"
LIB = HUMANS / "astro.blend"
HEIGHT = 1.93            # helmet ke saath (Apollo suit me aadmi ~1.9-2.0 m)
PREFIX = "astro_"
HIPS = "mixamorig:Hips"

# Mixamo haddi -> astronaut haddi (naam ka pehla hissa, '.' se pehle)
MAP = {
    "Hips": "Center", "Spine": "Spine_1", "Spine1": "Spine_2", "Spine2": "Spine_3", "Neck": "neck", "Head": "head",
    "LeftShoulder": "L_Clevicle", "LeftArm": "L_Arm", "LeftForeArm": "L_Elbow", "LeftHand": "L_Wrist",
    "RightShoulder": "R_Clevicle", "RightArm": "R_Arm", "RightForeArm": "R_Elbow", "RightHand": "R_Wrist",
    "LeftUpLeg": "L_Thigh", "LeftLeg": "L_Knee", "LeftFoot": "L_Ankle", "LeftToeBase": "L_Toe",
    "RightUpLeg": "R_Thigh", "RightLeg": "R_Knee", "RightFoot": "R_Ankle", "RightToeBase": "R_Toe",
}
FINGERS = ("thumb", "index", "middle", "ring", "pinky")
# clips jo astronaut pe chahiye (file stem .cache/blender/mixamo/<stem>.fbx)
CLIPS = ["cricket_shot", "baseball_hit", "baseball_hit_b", "baseball_idle", "baseball_step_up", "baseball_walk_in",
         "baseball_pitching", "baseball_pitching_b", "goalkeeper_catch", "goalkeeper_catch_b", "receiver_catch",
         "intercepting", "running_backward", "golf_drive", "golf_drive_setup", "victory", "victory_idle", "cheering",
         "idle", "breathing_idle", "walking", "running", "looking_around", "jump", "standing_jump", "hard_landing",
         "pointing", "waving", "happy_idle", "stumble_backwards", "relieved_sigh", "look_over_shoulder", "picking_up"]
LOOPS = {"baseball_idle", "idle", "breathing_idle", "walking", "running", "looking_around", "happy_idle", "victory_idle",
         "cheering", "running_backward", "moon_walk", "idle0", "floating"}


def base(name):
    return name.split(".")[0]


def bone_map(arm):
    """astronaut ki haddiyon ka {pehla hissa: poora naam}."""
    return {base(b.name): b.name for b in arm.data.bones}


def fcurves(idb):
    ad = idb.animation_data
    if not ad or not ad.action:
        return []
    act = ad.action
    try:
        return list(act.layers[0].strips[0].channelbag(ad.action_slot).fcurves)
    except Exception:  # noqa: BLE001
        return list(getattr(act, "fcurves", []))


def action_fcurves(act):
    out = []
    try:
        for layer in act.layers:
            for strip in layer.strips:
                for slot in act.slots:
                    cb = strip.channelbag(slot)
                    if cb is not None:
                        out += list(cb.fcurves)
    except Exception:  # noqa: BLE001
        out = list(getattr(act, "fcurves", []))
    return out


def _depth(b):
    d = 0
    while b.parent:
        b, d = b.parent, d + 1
    return d


def _rot3(m):
    return m.to_quaternion().to_matrix()


# ----------------------------------------------------------------------------- retarget (aam roop)
def retarget(src, dst, pairs, f0, f1, name, root_motion=False, loop=False, hips_src=HIPS):
    """src = Mixamo armature (apni action ke saath), dst = koi bhi T-pose rig. pairs = {src haddi: dst haddi}.
    Frames f0..f1 ka naya action `name` dst pe. root_motion False = hips ka seedha xy safar hata do (jagah pe)."""
    scene = bpy.context.scene
    for pb in dst.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)
    pairs = {s: d for s, d in pairs.items() if s in src.data.bones and d in dst.data.bones}
    d2s = {d: s for s, d in pairs.items()}
    hips_dst = pairs[hips_src]
    order = sorted((b.name for b in dst.data.bones), key=lambda n: _depth(dst.data.bones[n]))
    Wd = dst.matrix_world.copy()
    Wd_inv = Wd.inverted()
    Wrot = _rot3(Wd)
    Wrot_inv = Wrot.inverted()
    R = {b.name: b.matrix_local.copy() for b in dst.data.bones}
    Rinv = {n: m.inverted() for n, m in R.items()}
    src_rest = {s: _rot3(src.matrix_world @ src.data.bones[s].matrix_local) for s in pairs}
    src_hz = (src.matrix_world @ src.data.bones[hips_src].matrix_local).translation.z - src.matrix_world.translation.z
    dst_hz = (Wd @ R[hips_dst]).translation.z - Wd.translation.z
    k = dst_hz / src_hz if abs(src_hz) > 1e-5 else 1.0
    dst.animation_data_create()
    act = bpy.data.actions.new(name)
    dst.animation_data.action = act
    try:
        dst.animation_data.action_slot = act.slots.new(id_type="OBJECT", name="Slot") if not act.slots else act.slots[0]
    except Exception:  # noqa: BLE001
        pass
    frames = list(range(int(f0), int(f1) + 1))

    def hips_world(f):
        scene.frame_set(f)
        return (src.matrix_world @ src.pose.bones[hips_src].matrix).translation - src.matrix_world.translation

    ha, hb = hips_world(frames[0]).copy(), hips_world(frames[-1]).copy()
    drift = Vector((hb.x - ha.x, hb.y - ha.y, 0.0))
    for i, f in enumerate(frames):
        scene.frame_set(f)
        u = i / max(len(frames) - 1, 1)
        P = {}
        for n in order:
            b = dst.data.bones[n]
            par = b.parent
            T0 = (P[par.name] @ Rinv[par.name] @ R[n]) if par else R[n].copy()
            s = d2s.get(n)
            if s is None:
                P[n] = T0
                continue
            Ms = src.matrix_world @ src.pose.bones[s].matrix
            D = _rot3(Ms) @ src_rest[s].inverted()
            A = Wrot_inv @ D @ Wrot @ R[n].to_3x3()
            pb = dst.pose.bones[n]
            if s == hips_src:
                pw = Ms.translation - src.matrix_world.translation
                if not root_motion:
                    pw = pw - drift * u
                target = Wd.translation + pw * k
                M = A.to_4x4()
                M.translation = Wd_inv @ target
                basis = T0.inverted() @ M
                pb.location = basis.to_translation()
                pb.rotation_quaternion = basis.to_quaternion()
                pb.keyframe_insert("location", frame=f)
                pb.keyframe_insert("rotation_quaternion", frame=f)
                P[n] = M
            else:
                B = T0.to_3x3().inverted() @ A
                q = B.to_quaternion()
                pb.rotation_quaternion = q
                pb.keyframe_insert("rotation_quaternion", frame=f)
                P[n] = T0 @ q.to_matrix().to_4x4()
    # quaternion ka chinh ek jaisa (warna interpolation me ulta ghoomta hai)
    by_bone = {}
    for fc in fcurves(dst):
        if fc.data_path.endswith("rotation_quaternion"):
            by_bone.setdefault(fc.data_path, [None] * 4)[fc.array_index] = fc
    for fcs in by_bone.values():
        if any(fc is None for fc in fcs):
            continue
        prev = None
        for i in range(len(fcs[0].keyframe_points)):
            q = Quaternion([fc.keyframe_points[i].co.y for fc in fcs])
            if prev is not None and q.dot(prev) < 0.0:
                q = -q
                for j, fc in enumerate(fcs):
                    kp = fc.keyframe_points[i]
                    kp.co.y = q[j]
                    kp.handle_left.y = q[j]
                    kp.handle_right.y = q[j]
            prev = q
    for fc in fcurves(dst):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
        if loop:
            try:
                fc.modifiers.new("CYCLES")
            except Exception:  # noqa: BLE001
                pass
    act.use_fake_user = True
    act["_frames"] = len(frames)
    act["_fps"] = scene.render.fps
    act["_drift"] = [float(drift.x * k), float(drift.y * k)]
    act["_loop"] = bool(loop)
    for pb in dst.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    return act


def import_fbx(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(path), automatic_bone_orientation=False, ignore_leaf_bones=True)
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == "ARMATURE")
    return arm, new


# ----------------------------------------------------------------------------- model saaf karna
def _world_bbox(meshes):
    dg = bpy.context.evaluated_depsgraph_get()
    lo = Vector((1e18,) * 3)
    hi = Vector((-1e18,) * 3)
    for o in meshes:
        oe = o.evaluated_get(dg)
        for c in oe.bound_box:
            p = oe.matrix_world @ Vector(c)
            for i in range(3):
                lo[i] = min(lo[i], p[i])
                hi[i] = max(hi[i], p[i])
    return lo, hi


def clean_import():
    """glTF import -> armature + meshes duniya ke naap me (scale 1), qad HEIGHT, paon z=0 pe, parent empties hataye.
    Model ke apne actions ke location keys usi scale se. Return arm, meshes."""
    path = MODELS / SRC_MODEL / "scene.gltf"
    before = set(bpy.data.objects)
    acts_before = set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == "ARMATURE")
    meshes = [o for o in new if o.type == "MESH" and any(m.type == "ARMATURE" for m in o.modifiers)]
    own_actions = [a for a in bpy.data.actions if a not in acts_before]
    ad = arm.animation_data
    if ad:
        for tr in list(ad.nla_tracks):
            ad.nla_tracks.remove(tr)
        ad.action = None
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)
    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    lo, hi = _world_bbox(meshes)
    s_fit = HEIGHT / (hi.z - lo.z)
    cx, cy = (lo.x + hi.x) / 2, 0.0
    fit = Matrix.Translation((-cx * s_fit, -cy * s_fit, -lo.z * s_fit)) @ Matrix.Scale(s_fit, 4)
    Ma = fit @ arm.matrix_world
    s_total = Ma.to_scale().x
    mesh_M = {m: fit @ m.matrix_world for m in meshes}
    for m in meshes:
        m.data.transform(mesh_M[m])
        m.data.update()
    arm.data.transform(Ma)
    keep = set(meshes) | {arm}
    for o in keep:
        o.parent = None
        o.matrix_parent_inverse = Matrix.Identity(4)
        o.matrix_world = Matrix.Identity(4)
    for m in meshes:
        m.parent = arm
        m.matrix_parent_inverse = Matrix.Identity(4)
        for md in m.modifiers:
            if md.type == "ARMATURE":
                md.object = arm
    for o in new:
        if o not in keep:
            bpy.data.objects.remove(o)
    for a in own_actions:
        for fc in action_fcurves(a):
            if fc.data_path.endswith(".location"):
                for kp in fc.keyframe_points:
                    kp.co.y *= s_total
                    kp.handle_left.y *= s_total
                    kp.handle_right.y *= s_total
        nm = "idle0" if a.name == "idle" else a.name
        a.name = PREFIX + nm
        a.use_fake_user = True
        a["_frames"] = int(round(a.frame_range[1] - a.frame_range[0]))
        a["_fps"] = 24
        a["_loop"] = True
        a["_drift"] = [0.0, 0.0]
    arm.data.pose_position = "POSE"
    arm.name = "astro_rig"
    for m in list(meshes):
        if len(m.data.vertices) < 50:          # 8 vertex ka faaltu dabba
            meshes.remove(m)
            bpy.data.objects.remove(m)
    names = {0: "astro_suit_a", 1: "astro_suit_b", 2: "astro_part_c", 3: "astro_part_d"}
    for i, m in enumerate(sorted(meshes, key=lambda o: -len(o.data.vertices))):
        m.name = names.get(i, f"astro_part_{i}")
    _fix_materials(meshes)
    bpy.context.view_layer.update()
    lo, hi = _world_bbox(meshes)
    print("[astro] saaf: qad %.3f m, bbox %s .. %s, scale %.5f, meshes %s, actions %s"
          % (hi.z - lo.z, tuple(round(v, 3) for v in lo), tuple(round(v, 3) for v in hi), s_total,
             [(m.name, len(m.data.vertices)) for m in meshes], [a.name for a in own_actions]), flush=True)
    return arm, meshes


def _fix_materials(meshes):
    """Model spec-gloss workflow ka hai (diffuse kaala + specular rangeen = dhaatu/rangeen hissa). Blender ka importer use sapaat
    bhoora bana deta hai. Yahan Principled se dobara: kapda (diffuse x AO, khurdura), visor = sona (metallic, chikna), laal/neeli
    pattiyan specular ke rang se, normal map, aur paon/ghutnon pe Chaand ki dhool (vertex attribute 'dust', rest-pose ki oonchai se)."""
    tex = MODELS / SRC_MODEL / "textures"

    def img(fn, non_color=False):
        im = bpy.data.images.load(str(tex / fn), check_existing=True)
        if non_color:
            try:
                im.colorspace_settings.name = "Non-Color"
            except TypeError:
                pass
        return im

    made = {}
    for key, new_name in (("material_0", "astro_equip"), ("material_2", "astro_fabric")):
        m = bpy.data.materials.new(new_name)
        m.use_nodes = True
        nt = m.node_tree
        b = nt.nodes["Principled BSDF"]

        def N(typ, **kw):
            n = nt.nodes.new(typ)
            for k_, v_ in kw.items():
                setattr(n, k_, v_)
            return n

        def math_(op, a, b_=None, clamp=False):
            n = N("ShaderNodeMath", operation=op, use_clamp=clamp)
            for i, v in enumerate((a, b_)):
                if v is None:
                    continue
                if isinstance(v, (int, float)):
                    n.inputs[i].default_value = v
                else:
                    nt.links.new(v, n.inputs[i])
            return n.outputs[0]

        def mrange(sock, a0, a1, b0=0.0, b1=1.0):
            n = N("ShaderNodeMapRange")
            n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = a0, a1
            n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = b0, b1
            n.clamp = True
            nt.links.new(sock, n.inputs["Value"])
            return n.outputs["Result"]

        def mix(fac, a, b_, blend="MIX"):
            n = N("ShaderNodeMix", data_type="RGBA", blend_type=blend)
            for sock, v in ((n.inputs["Factor"], fac), (n.inputs[6], a), (n.inputs[7], b_)):
                if isinstance(v, (int, float)):
                    sock.default_value = v
                elif isinstance(v, tuple):
                    sock.default_value = (*v, 1.0)
                else:
                    nt.links.new(v, sock)
            return n.outputs[2]

        d = N("ShaderNodeTexImage")
        d.image = img(f"{key}_diffuse.png")
        s = N("ShaderNodeTexImage")
        s.image = img(f"{key}_specularGlossiness.png")
        ao = N("ShaderNodeTexImage")
        ao.image = img(f"{key}_occlusion.png", True)
        nm = N("ShaderNodeTexImage")
        nm.image = img(f"{key}_normal.png", True)
        bw = N("ShaderNodeRGBToBW")
        nt.links.new(d.outputs["Color"], bw.inputs["Color"])
        black = mrange(bw.outputs["Val"], 0.015, 0.05, 1.0, 0.0)          # diffuse kaala = 1
        sep = N("ShaderNodeSeparateColor", mode="HSV")
        nt.links.new(s.outputs["Color"], sep.inputs["Color"])
        sat = mrange(sep.outputs[1], 0.15, 0.32)
        colored = math_("MULTIPLY", black, sat)                            # rangeen specular wala hissa
        hue_lo = math_("GREATER_THAN", sep.outputs[0], 0.045)
        hue_hi = math_("LESS_THAN", sep.outputs[0], 0.17)
        gold = math_("MULTIPLY", colored, math_("MULTIPLY", hue_lo, hue_hi))
        aor = N("ShaderNodeSeparateColor")
        nt.links.new(ao.outputs["Color"], aor.inputs["Color"])
        aog = N("ShaderNodeCombineColor")
        for i_ in range(3):
            nt.links.new(aor.outputs[0], aog.inputs[i_])
        base = mix(0.75, d.outputs["Color"], aog.outputs["Color"], "MULTIPLY")
        base = mix(colored, base, s.outputs["Color"])
        base = mix(gold, base, (1.0, 0.70, 0.27))
        # dhool: vertex attribute x halka noise
        at = N("ShaderNodeAttribute")
        at.attribute_name = "dust"
        nz = N("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 26.0
        nz.inputs["Detail"].default_value = 4.0
        dn = math_("MULTIPLY", at.outputs["Fac"], mrange(nz.outputs["Fac"], 0.30, 0.75, 0.35, 1.0), clamp=True)
        dn = math_("MULTIPLY", dn, math_("SUBTRACT", 1.0, gold))
        base = mix(dn, base, (0.30, 0.295, 0.285))
        base.node.name = "dust_mix"
        nt.links.new(base, b.inputs["Base Color"])
        nt.links.new(gold, b.inputs["Metallic"])
        rough = math_("SUBTRACT", 1.0, math_("MULTIPLY", s.outputs["Alpha"], 0.85), clamp=True)
        rough = mrange(rough, 0.0, 1.0, 0.32, 0.95)
        rmix = N("ShaderNodeMix", data_type="FLOAT")
        nt.links.new(gold, rmix.inputs["Factor"])
        nt.links.new(rough, rmix.inputs[2])
        rmix.inputs[3].default_value = 0.07
        rmix.name = "visor_rough"
        nt.links.new(rmix.outputs[0], b.inputs["Roughness"])
        nmap = N("ShaderNodeNormalMap")
        nmap.inputs["Strength"].default_value = 1.0
        nt.links.new(nm.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], b.inputs["Normal"])
        b.inputs["Specular IOR Level"].default_value = 0.35
        m.use_fake_user = True
        made[key] = m
    for o in meshes:
        for sl in o.material_slots:
            if sl.material and sl.material.name.split(".")[0] in made:
                sl.material = made[sl.material.name.split(".")[0]]
        # dhool ka attribute (rest pose, armature space z): joote poore, ghutnon tak kam
        me = o.data
        if "dust" in me.attributes:
            me.attributes.remove(me.attributes["dust"])
        at = me.attributes.new("dust", "FLOAT", "POINT")
        vals = []
        for v in me.vertices:
            z = v.co.z
            w = max(0.0, min(1.0, (0.66 - z) / 0.52)) ** 1.3
            vals.append(w)
        at.data.foreach_set("value", vals)
    return made


def mount_from_grip(arm, bone_name, hips_z, name="bat_mount", side="R"):
    """Batting clip ke source me bat daayein haath se jaise bandha tha (cricket_shot_grip.json: T-pose me bat ka duniya-kon +
    kalai se offset), waisa empty `bone_name` ka bachcha. Bat ka local: +Z blade ki nok ki taraf, +Y sapaat chehra, origin
    handle pe (upar ke sire se ~0.15 m). arm identity pe ho (ya root ke neeche bina ghumaye)."""
    g = json.loads((MIXAMO / "cricket_shot_grip.json").read_text(encoding="utf-8"))
    k = hips_z / g["src"]["hips_z"]
    b = arm.data.bones[bone_name]
    Brest = Matrix(g[side]["mat"]).to_4x4()
    Brest.translation = b.head_local + Vector(g[side]["off"]) * k
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.empty_display_size = 0.05
    e.parent = arm
    e.parent_type = "BONE"
    e.parent_bone = bone_name
    e.matrix_parent_inverse = Matrix.Identity(4)
    tail_M = b.matrix_local @ Matrix.Translation((0, b.length, 0))
    e.matrix_basis = tail_M.inverted() @ Brest
    e["_k"] = k
    return e


def build(clips=None, fps=30):
    """astro.blend: saaf kirdaar + model ke apne clips + Mixamo clips (retarget)."""
    HUMANS.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = fps
    arm, meshes = clean_import()
    for m in meshes:
        for md in m.modifiers:
            if md.type == "ARMATURE":
                md.show_viewport = False        # retarget ke dauraan 122k verts har frame deform na hon
    bm = bone_map(arm)
    pairs = {f"mixamorig:{s}": bm[d] for s, d in MAP.items() if d in bm}
    missing = [d for d in MAP.values() if d not in bm]
    if missing:
        print("[astro] !! ye haddiyan model me nahi:", missing, flush=True)
    done = {}
    for stem in (clips or CLIPS):
        fbx = MIXAMO / f"{stem}.fbx"
        if not fbx.exists():
            print(f"[astro] {stem}: FBX nahi ({fbx})", flush=True)
            continue
        t0 = time.time()
        src, new = import_fbx(fbx)
        f0, f1 = (int(round(v)) for v in src.animation_data.action.frame_range)
        loop = stem in LOOPS
        retarget(src, arm, pairs, f0, f1, PREFIX + stem, root_motion=False, loop=loop)
        done[stem] = {"frames": f1 - f0 + 1, "loop": loop}
        src_act = src.animation_data.action
        for o in new:
            bpy.data.objects.remove(o)
        if src_act and src_act.users == 0:
            bpy.data.actions.remove(src_act)
        print(f"[astro] {stem}: {f1 - f0 + 1} f loop={loop} ({time.time() - t0:.1f}s)", flush=True)
    arm.animation_data.action = None
    for m in meshes:
        for md in m.modifiers:
            if md.type == "ARMATURE":
                md.show_viewport = True
    for a in bpy.data.actions:
        if a.name.startswith(PREFIX):
            a.use_fake_user = True
    ids = set(meshes) | {arm} | {a for a in bpy.data.actions if a.name.startswith(PREFIX)}
    bpy.data.libraries.write(str(LIB), ids, fake_user=True, path_remap="ABSOLUTE")
    (HUMANS / "astro.json").write_text(json.dumps(done, indent=1), encoding="utf-8")
    print("[astro] wrote", LIB, "clips", len(done), "actions", sorted(a.name for a in bpy.data.actions if a.name.startswith(PREFIX)), flush=True)


# ----------------------------------------------------------------------------- episode ki taraf
_PROTO = None


def _load():
    """astro.blend se kirdaar (ek baar). Return arm, meshes."""
    if not LIB.exists():
        raise FileNotFoundError(f"{LIB} nahi: blender -b --python sims/explain/astro.py -- --build")
    with bpy.data.libraries.load(str(LIB), link=False) as (src, dst):
        dst.objects = list(src.objects)
        dst.actions = [a for a in src.actions if a.startswith(PREFIX) and bpy.data.actions.get(a) is None]
    objs = [o for o in dst.objects if o]
    for a in dst.actions:
        if a:
            a.use_fake_user = True
    arm = next(o for o in objs if o.type == "ARMATURE")
    meshes = [o for o in objs if o.type == "MESH"]
    return arm, meshes


def astronaut(name, loc=(0, 0, 0), rot_z=0.0, share=True):
    """Astronaut Part (kind figure). Pehla: library se; baad wale: usi mesh data ke copies (RAM). Munh -y, origin paon ke beech."""
    import assets as A
    global _PROTO
    coll = bpy.context.scene.collection
    if _PROTO is None or not share or _PROTO[0].name not in bpy.data.objects:
        arm, meshes = _load()
        _PROTO = (arm, meshes)
        for o in [arm] + meshes:
            if o.name not in coll.objects:
                coll.objects.link(o)
        first = True
    else:
        a0, m0 = _PROTO
        arm = a0.copy()
        arm.animation_data_clear()
        coll.objects.link(arm)
        meshes = []
        for m in m0:
            c = m.copy()
            coll.objects.link(c)
            c.parent = arm
            c.matrix_parent_inverse = Matrix.Identity(4)
            for md in c.modifiers:
                if md.type == "ARMATURE":
                    md.object = arm
            meshes.append(c)
        first = False
    P = A.Part(name, loc, kind="figure")
    P.set_kind("figure", "human", 1.0)
    arm.name = f"{name}_rig"
    arm.parent = None
    P.add(arm, "arm")
    for i, m in enumerate(meshes):
        m.name = f"{name}_{'suit' if i < 2 else 'part'}{i}"
        P.add(m, "body" if i == 0 else None, parent=arm)
    bm = bone_map(arm)
    P["bones"] = dict(bm)
    for side in ("L", "R"):
        bn = bm[f"{side}_Wrist"]
        b = arm.data.bones[bn]
        # hatheli ka beech: kalai se beech ki ungli ki jad tak ka 55%
        mid = arm.data.bones[bm[f"{side}_middle_1"]]
        palm = b.head_local.lerp(mid.head_local, 0.62) + Vector((0, 0, -0.022))
        e = A.empty(f"{name}_grip{side}")
        e.parent = arm
        e.parent_type = "BONE"
        e.parent_bone = bn
        # bone parent = haddi ki tail pe: armature space ka point haddi ke local me
        Mb = b.matrix_local.copy()
        tail_M = Mb @ Matrix.Translation((0, b.length, 0))
        e.matrix_parent_inverse = Matrix.Identity(4)
        loc_l = tail_M.inverted() @ palm
        e.location = loc_l
        e.rotation_euler = tail_M.inverted().to_euler()      # empty ki axes = armature/duniya ki axes (T-pose me)
        e["_part"] = name
        P[f"grip{side}"] = e
        P["all"].append(e)
    P.root["_human"] = "astro"
    P.root["_astro"] = 1
    P.place(loc, rot_z)
    P.root["_init"] = [*P.root.location, P.root.rotation_euler.z]
    return P


def anim(P, clip, f0, f1=None, speed=1.0, blend=6):
    """A.anim jaisa (NLA strip), action naam astro_<clip>."""
    import assets as A
    nm = PREFIX + clip
    if bpy.data.actions.get(nm) is None:
        with bpy.data.libraries.load(str(LIB), link=False) as (src, dst):
            if nm not in src.actions:
                raise KeyError(f"astronaut ka clip {clip} nahi: {[a for a in src.actions]}")
            dst.actions = [nm]
        dst.actions[0].use_fake_user = True
    return A.anim(P, nm, f0, f1, speed=speed, blend=blend)


def clip_frames(clip):
    a = bpy.data.actions.get(PREFIX + clip)
    return int(a.get("_frames", a.frame_range[1] - a.frame_range[0] + 1)) if a else 0


def fingers(P, side="R", curl=(28, 34, 22), thumb=(12, 18, 10), spread=0.0, frame=None):
    """Dastane ki ungliyan modo (degrees, jod 1..3). Clip ungliyan nahi chhedta, to ye pose bana rehta hai (frame do to key)."""
    arm = P["arm"]
    bm = P["bones"] if "bones" in P else bone_map(arm)
    down = Vector((0, 0, -1))
    for fi, f in enumerate(FINGERS):
        angs = thumb if f == "thumb" else curl
        for j, a in enumerate(angs, 1):
            bn = bm.get(f"{side}_{f}_{j}")
            if bn is None:
                continue
            b = arm.data.bones[bn]
            Rb = b.matrix_local.to_3x3()
            d = (Rb @ Vector((0, 1, 0))).normalized()
            if f == "thumb":
                # angootha hatheli ki taraf (ungliyon ke saamne): neeche + andar
                inward = Vector((0, 1, 0))
                ax = d.cross((down * 0.6 + inward * 0.8).normalized())
            else:
                ax = d.cross(down)
            if ax.length < 1e-5:
                continue
            ax.normalize()
            q = Quaternion(Rb.inverted() @ ax, math.radians(a))
            if j == 1 and f != "thumb" and spread:
                q = Quaternion(Rb.inverted() @ Vector((0, 0, 1)), math.radians(spread * (fi - 2.5) * (1 if side == "L" else -1))) @ q
            pb = arm.pose.bones[bn]
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = q
            if frame is not None:
                pb.keyframe_insert("rotation_quaternion", frame=frame)


def clear(P):
    """reset_all me: NLA/keys hatao, ungliyan halki mudi (dastane ka aaram wala pose)."""
    import assets as A
    A.anim_clear(P)
    for side in ("L", "R"):
        fingers(P, side)
    return P


def bone_world(P, key):
    """Haddi (pehla naam, jaise 'head', 'R_Wrist') ka duniya ka matrix abhi ke frame pe."""
    arm = P["arm"]
    bpy.context.view_layer.update()
    return arm.matrix_world @ arm.pose.bones[P["bones"][key]].matrix


# ----------------------------------------------------------------------------- test
def _test(clips, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = 30
    arm, meshes = _load()
    for o in [arm] + meshes:
        scene.collection.objects.link(o)
    for eng in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            scene.render.engine = eng
            break
        except TypeError:
            pass
    scene.eevee.taa_render_samples = 16
    scene.render.resolution_x, scene.render.resolution_y = 480, 640
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (0.36, 0.39, 0.44, 1)
    scene.world = w
    sd = bpy.data.lights.new("sun", "SUN")
    sd.energy = 3.0
    so = bpy.data.objects.new("sun", sd)
    scene.collection.objects.link(so)
    so.rotation_euler = (math.radians(55), 0, math.radians(-35))
    gm = bpy.data.meshes.new("ground")
    gm.from_pydata([(-6, -6, 0), (6, -6, 0), (6, 6, 0), (-6, 6, 0)], [], [(0, 1, 2, 3)])
    scene.collection.objects.link(bpy.data.objects.new("ground", gm))
    cd = bpy.data.cameras.new("cam")
    cd.lens = 40
    cam = bpy.data.objects.new("cam", cd)
    scene.collection.objects.link(cam)
    scene.camera = cam
    bm = bone_map(arm)

    class _P(dict):
        pass
    P = _P(arm=arm, bones=bm)
    for side in ("L", "R"):
        fingers(P, side)
    for clip in clips:
        act = bpy.data.actions.get(PREFIX + clip)
        if act is None:
            print("[astro] test: clip nahi", clip)
            continue
        arm.animation_data_create()
        arm.animation_data.action = act
        try:
            arm.animation_data.action_slot = act.slots[0]
        except Exception:  # noqa: BLE001
            pass
        a0, a1 = act.frame_range
        for i, u in enumerate((0.05, 0.35, 0.6, 0.9)):
            f = int(a0 + (a1 - a0) * u)
            scene.frame_set(f)
            c = (arm.matrix_world @ arm.pose.bones[bm["Center"]].matrix).translation
            for tag, az in (("f", -32), ("s", 78)):
                a = math.radians(az)
                pos = Vector((c.x + math.sin(a) * 4.6, c.y - math.cos(a) * 4.6, 1.25))
                cam.location = pos
                cam.rotation_euler = (Vector((c.x, c.y, 1.0)) - pos).to_track_quat("-Z", "Y").to_euler()
                scene.render.filepath = str(out / f"{clip}_{i}{tag}.png")
                bpy.ops.render.render(write_still=True)
        print("[astro] test", clip, "frames", a0, a1, flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    def _arg(nm, default=None):
        return argv[argv.index(nm) + 1] if nm in argv and argv.index(nm) + 1 < len(argv) else default
    clips_ = _arg("--clips")
    clips_ = clips_.split(",") if clips_ else None
    if "--build" in argv:
        build(clips_)
    if "--test" in argv:
        _test(clips_ or ["cricket_shot", "baseball_hit", "goalkeeper_catch", "golf_drive", "moon_walk"],
              _arg("--out", str(ROOT / ".cache" / "blender" / "out" / "astro_test")))
