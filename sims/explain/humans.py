"""Rigged insaan: MPFB (MakeHuman, CC0) basemesh + built-in "mixamo" rig + Mixamo FBX animations (retarget).

Library build (ek baar, .cache/blender/humans/):
    blender -b --python sims/explain/humans.py -- --build            # actions.blend (saare Mixamo FBX retarget) + presets
    blender -b --python sims/explain/humans.py -- --test             # test stills .cache/blender/out/humans_test/

Episodes me assets.py ke through: `A.human("tech", preset="male_worker")`, `A.anim(H, "walking", f0, f1, loop=True)`.
Mixamo FBX (.cache/blender/mixamo/*.fbx, user ke apne Mixamo account se download, redistribute nahi) sirf yahan padhte hain; retarget
ka natija apna action hai (actions.blend). Retarget = har bone ka world-space delta rotation (FBX pose vs FBX rest)
MPFB bone ke rest pe lagao: bone roll alag hone par bhi limb sahi jagah (direct action assign se arms spike bante the).
"""
from __future__ import annotations

import importlib
import json
import math
import os
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
MIXAMO = ROOT / ".cache" / "blender" / "mixamo"
HUMANS = ROOT / ".cache" / "blender" / "humans"
ACTIONS_BLEND = HUMANS / "actions.blend"
HIPS = "mixamorig:Hips"

_MP = None


def mpfb(mod):
    """MPFB extension ka service module (Blender 5.2: bl_ext.blender_org.mpfb)."""
    global _MP
    if _MP is None:
        for name in ("bl_ext.blender_org.mpfb", "mpfb"):
            try:
                importlib.import_module(name)
                _MP = name
                break
            except ModuleNotFoundError:
                continue
        if _MP is None:
            raise RuntimeError("MPFB extension install nahi hai (Blender > Extensions > MPFB).")
    return importlib.import_module(f"{_MP}.services.{mod}")


# ----------------------------------------------------------------------------- fcurves (Blender 5 layered actions)
def fcurves(obj):
    ad = obj.animation_data
    if not ad or not ad.action:
        return []
    act = ad.action
    try:
        return list(act.layers[0].strips[0].channelbag(ad.action_slot).fcurves)
    except Exception:  # noqa: BLE001
        return list(getattr(act, "fcurves", []))


def _depth_sorted(arm, names):
    def depth(b):
        d = 0
        while b.parent:
            b, d = b.parent, d + 1
        return d
    return sorted(names, key=lambda n: depth(arm.data.bones[n]))


# ----------------------------------------------------------------------------- retarget
def retarget(src, dst, f0, f1, name, root_motion=False, loop=False):
    """src = Mixamo FBX armature (apni action ke saath), dst = MPFB mixamo-rig armature (identity transform pe).
    Frames f0..f1 ka naya action `name` dst pe bake. root_motion False = hips ka xy drift hata do (in-place loop)."""
    scene = bpy.context.scene
    for pb in dst.pose.bones:
        pb.rotation_mode = "QUATERNION"
    names = [b.name for b in dst.data.bones if b.name in src.data.bones]
    names = _depth_sorted(dst, names)
    src_rest = {n: (src.matrix_world @ src.data.bones[n].matrix_local).to_3x3() for n in names}
    dst_rest = {n: dst.data.bones[n].matrix_local for n in names}            # armature space (dst at identity)
    src_hz = (src.matrix_world @ src.data.bones[HIPS].matrix_local).translation.z
    k = dst_rest[HIPS].translation.z / src_hz if abs(src_hz) > 1e-4 else 1.0
    # naya action
    old = dst.animation_data.action if dst.animation_data else None
    dst.animation_data_create()
    act = bpy.data.actions.new(name)
    dst.animation_data.action = act
    try:
        dst.animation_data.action_slot = act.slots.new(id_type="OBJECT", name="Slot") if not act.slots else act.slots[0]
    except Exception:  # noqa: BLE001
        pass
    hips_xy = []
    frames = list(range(int(f0), int(f1) + 1))
    hips_world = []
    for f in frames:
        scene.frame_set(f)
        src_pose = {n: (src.matrix_world @ src.pose.bones[n].matrix) for n in names}
        hips_world.append(src_pose[HIPS].translation * k)
        pose_rot = {}
        for n in names:
            D = src_pose[n].to_3x3() @ src_rest[n].inverted()
            pose_rot[n] = D @ dst_rest[n].to_3x3()
            par = dst.data.bones[n].parent
            if par is None or n == HIPS:
                pos = src_pose[n].translation * k
                full = pose_rot[n].to_4x4()
                full.translation = pos
                basis = dst_rest[n].inverted() @ full
                pb = dst.pose.bones[n]
                pb.location = basis.to_translation()
                pb.rotation_quaternion = basis.to_quaternion()
                pb.keyframe_insert("location", frame=f)
                pb.keyframe_insert("rotation_quaternion", frame=f)
                if n == HIPS:
                    hips_xy.append((f, pb.location.copy()))
            else:
                pn = par.name
                basis = dst_rest[n].to_3x3().inverted() @ dst_rest[pn].to_3x3() @ pose_rot[pn].inverted() @ pose_rot[n]
                pb = dst.pose.bones[n]
                pb.rotation_quaternion = basis.to_quaternion()
                pb.keyframe_insert("rotation_quaternion", frame=f)
    if not root_motion and len(hips_xy) > 1:
        # hips location basis ka linear drift (pehle -> aakhri frame) hata do: loop in place
        (fa, la), (fb, lb) = hips_xy[0], hips_xy[-1]
        drift = lb - la
        for fc in fcurves(dst):
            if fc.data_path == f'pose.bones["{HIPS}"].location':
                i = fc.array_index
                # dst hips bone local axes: location basis dst rest ke bone space me hai; drift usi space me hai
                # z-up world ka vertical component bone-space me kaunsa axis hai: rest matrix se nikaalo
                up = (dst_rest[HIPS].to_3x3().inverted() @ Vector((0, 0, 1)))
                if abs(up[i]) > 0.7:
                    continue  # vertical bounce rakho
                for kp in fc.keyframe_points:
                    u = (kp.co.x - fa) / max(fb - fa, 1)
                    kp.co.y -= drift[i] * u
                    kp.handle_left.y -= drift[i] * u
                    kp.handle_right.y -= drift[i] * u
    if loop:
        for fc in fcurves(dst):
            try:
                fc.modifiers.new("CYCLES")
            except Exception:  # noqa: BLE001
                pass
    act.use_fake_user = True
    act["_frames"] = len(frames)
    act["_fps"] = scene.render.fps
    # clip ka root motion (m per clip, world xy): walking speed = |drift| / frames * fps (foot slide se bachne ke liye)
    dw = hips_world[-1] - hips_world[0]
    act["_drift"] = [float(dw.x), float(dw.y)]
    act["_loop"] = bool(loop)
    return act


def import_fbx(path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=str(path), automatic_bone_orientation=False, ignore_leaf_bones=True)
    new = [o for o in bpy.data.objects if o not in before]
    arm = next(o for o in new if o.type == "ARMATURE")
    return arm, new


def normalize_weights(bm, arm):
    """MPFB mixamo weights per vertex 1.0 pe nahi hote (0.2 .. 2.0): <1 = vertex rest pe atka rehta hai, >1 = spike.
    Deform groups (bone naam) ka sum har vertex pe 1 karo."""
    bones = {b.name for b in arm.data.bones}
    gidx = {g.index: g.name for g in bm.vertex_groups}
    groups = {g.name: g for g in bm.vertex_groups}
    n = 0
    for v in bm.data.vertices:
        ws = [(gidx[ge.group], ge.weight) for ge in v.groups if gidx[ge.group] in bones]
        s = sum(w for _, w in ws)
        if s > 1e-6 and abs(s - 1.0) > 0.01:
            for gname, w in ws:
                groups[gname].add([v.index], w / s, "REPLACE")
            n += 1
    return n


def new_basemesh(macro=None, name="Human"):
    """MPFB basemesh (helpers bina mask: rig fit helper/joint vertices se hota hai, mask ke saath indices galat ho jaate the)."""
    HS = mpfb("humanservice").HumanService
    bm = HS.create_human(mask_helpers=False, detailed_helpers=True, extra_vertex_groups=True, feet_on_ground=True,
                         scale=0.1, macro_detail_dict=macro)
    bm.name = name
    return bm


def add_rig(bm, name="Human"):
    HS = mpfb("humanservice").HumanService
    arm = HS.add_builtin_rig(bm, "mixamo", import_weights=True)
    arm.name = name + ".rig"
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    normalize_weights(bm, arm)
    return arm


def mask_helpers(bm):
    """Helper geometry (clothes/hair helpers, joint cubes) render se hatao: MASK modifier group 'body' (MPFB jaisa)."""
    if "body" in bm.vertex_groups and "Hide helpers" not in bm.modifiers:
        md = bm.modifiers.new("Hide helpers", "MASK")
        md.vertex_group = "body"
    return bm


LIMBS = ("Hips", "Spine", "Spine1", "Spine2", "Neck", "Head", "LeftShoulder", "LeftArm", "LeftForeArm", "LeftHand",
         "RightShoulder", "RightArm", "RightForeArm", "RightHand", "LeftUpLeg", "LeftLeg", "LeftFoot", "LeftToeBase",
         "RightUpLeg", "RightLeg", "RightFoot", "RightToeBase")


def calibrate_to(arm, src, bones=LIMBS):
    """dst armature ko pose karo taaki har limb bone ki world direction src (Mixamo FBX) ke rest jaisi ho (A-pose -> T-pose).
    Parents pehle; sirf direction (twist nahi). Baad me apply_rest() se ye rest ban jaata hai."""
    names = _depth_sorted(arm, [f"mixamorig:{b}" for b in bones if f"mixamorig:{b}" in arm.data.bones and f"mixamorig:{b}" in src.data.bones])
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
    for n in names:
        bpy.context.view_layer.update()
        pb = arm.pose.bones[n]
        sb = src.data.bones[n]
        d_src = ((src.matrix_world @ sb.tail_local) - (src.matrix_world @ sb.head_local)).normalized()
        d_dst = ((arm.matrix_world @ pb.tail) - (arm.matrix_world @ pb.head)).normalized()
        q = d_dst.rotation_difference(d_src)      # world rotation
        Mw = (arm.matrix_world @ pb.matrix)
        R = q.to_matrix().to_4x4() @ Mw
        R.translation = Mw.translation
        pb.matrix = arm.matrix_world.inverted() @ R
    bpy.context.view_layer.update()


def apply_rest(arm, meshes):
    """Current pose = naya rest: meshes pe shape keys bake + armature modifier apply, armature_apply, modifier wapas."""
    TS = mpfb("targetservice").TargetService
    for bm in meshes:
        if bm.data.shape_keys:
            TS.bake_targets(bm)
        with bpy.context.temp_override(object=bm, active_object=bm, selected_objects=[bm], selected_editable_objects=[bm]):
            for m in list(bm.modifiers):
                if m.type == "ARMATURE" and m.object == arm:
                    bpy.ops.object.modifier_apply(modifier=m.name)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="POSE")
    bpy.ops.pose.armature_apply(selected=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    arm.select_set(False)
    for bm in meshes:
        md = bm.modifiers.new("Armature", "ARMATURE")
        md.object = arm
        try:
            with bpy.context.temp_override(object=bm, active_object=bm):
                bpy.ops.object.modifier_move_to_index(modifier=md.name, index=0)
        except Exception:  # noqa: BLE001
            while bm.modifiers.find(md.name) > 0:
                with bpy.context.temp_override(object=bm, active_object=bm):
                    bpy.ops.object.modifier_move_up(modifier=md.name)


def build_actions(fps=30):
    """Saare .cache/blender/mixamo/*.fbx -> retarget -> actions.blend (action naam = file stem)."""
    if not sorted(MIXAMO.glob("*.fbx")):
        raise SystemExit(f"[humans] no Mixamo FBX in {MIXAMO}: see docs/assets.md, step 4.")
    HUMANS.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = fps
    bm = new_basemesh()
    arm = add_rig(bm)
    src0, new0 = import_fbx(sorted(MIXAMO.glob("*.fbx"))[0])
    calibrate_to(arm, src0)
    apply_rest(arm, [bm])
    for o in new0:
        bpy.data.objects.remove(o)
    done = {}
    for fbx in sorted(MIXAMO.glob("*.fbx")):
        t0 = time.time()
        src, new = import_fbx(fbx)
        f0, f1 = (int(v) for v in src.animation_data.action.frame_range)
        stem = fbx.stem
        loop = stem in LOOPS
        act = retarget(src, arm, f0, f1, stem, root_motion=False, loop=loop)
        done[stem] = {"frames": f1 - f0 + 1, "loop": loop}
        for o in new:
            bpy.data.objects.remove(o)
        print(f"[humans] {stem}: {f1 - f0 + 1} f loop={loop} ({time.time() - t0:.1f}s)", flush=True)
    arm.animation_data.action = None
    bpy.data.objects.remove(bm)
    bpy.data.objects.remove(arm)
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    bpy.data.libraries.write(str(ACTIONS_BLEND), {a for a in bpy.data.actions if a.name in done}, fake_user=True)
    (HUMANS / "actions.json").write_text(json.dumps(done, indent=1), encoding="utf-8")
    print("[humans] wrote", ACTIONS_BLEND, list(done), flush=True)


LOOPS = {"idle", "breathing_idle", "walking", "running", "sitting_idle", "typing", "talking", "happy_idle", "looking_around",
         "thinking", "ascending_stairs", "descending_stairs", "holding_walk", "carrying", "running_b", "sitting_idle_b",
         "looking_around_b", "texting_while_standing", "talking_on_a_cell_phone", "standing_arguing", "standing_arguing2",
         "climbing_ladder", "working_on_device", "sitting_ground", "sitting_ground_lean", "laying_idle", "sad_idle", "standing_arguing3",
         "snake_dance", "hiphop_a", "hiphop_b", "hiphop_c", "hiphop_d", "belly_dance", "dancing", "shuffling", "twist_dance", "clapping",
         "pistol_idle", "pistol_idle_b", "crouching_idle", "goalkeeper_idle", "standing_idle", "standing_clap", "sitting_clap", "sitting_yell",
         "sitting_disapproval", "excited", "shaking_head_no", "head_nod_yes"}


# ----------------------------------------------------------------------------- presets (poore characters)
# Sab CC0 (MakeHuman asset packs): skins/eyes/eyebrows/eyelashes/teeth/tongue/hair/clothes. Indian look: race mix + skin tint.
PRESETS = {
    "male_worker": {"macro": {"gender": 0.92, "age": 0.42, "muscle": 0.56, "weight": 0.5, "height": 0.55, "proportions": 0.55,
                              "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                    "skin": "middleage_asian_male", "tint": (0.80, 0.62, 0.50), "eyebrows": "eyebrow006", "eyelashes": "eyelashes02",
                    "hair": "short02", "clothes": ["male_worksuit01", "shoes01"]},
    "male_casual": {"macro": {"gender": 0.92, "age": 0.38, "muscle": 0.5, "weight": 0.48, "height": 0.55, "proportions": 0.55,
                              "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                    "skin": "young_asian_male", "tint": (0.82, 0.64, 0.52), "eyebrows": "eyebrow001", "eyelashes": "eyelashes01",
                    "hair": "short01", "clothes": ["male_casualsuit04", "shoes02"]},
    "male_host": {"macro": {"gender": 0.92, "age": 0.40, "muscle": 0.52, "weight": 0.47, "height": 0.58, "proportions": 0.6,
                            "race": {"asian": 0.30, "caucasian": 0.45, "african": 0.25}},
                  "skin": "young_asian_male", "tint": (0.84, 0.66, 0.54), "eyebrows": "eyebrow004", "eyelashes": "eyelashes01",
                  "hair": "short04", "clothes": ["male_casualsuit05", "shoes03", "kwnet_at_optical_glasses"]},
    "male_engineer": {"macro": {"gender": 0.92, "age": 0.46, "muscle": 0.52, "weight": 0.5, "height": 0.56, "proportions": 0.55,
                                "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                      "skin": "middleage_asian_male", "tint": (0.80, 0.62, 0.50), "eyebrows": "eyebrow003", "eyelashes": "eyelashes02",
                      "hair": "short03", "clothes": ["male_elegantsuit01", "shoes05"]},
    "female_casual": {"macro": {"gender": 0.08, "age": 0.38, "muscle": 0.45, "weight": 0.45, "height": 0.48, "proportions": 0.6,
                                "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                      "skin": "cutoff3d_indian_female_skin", "tint": None, "eyebrows": "eyebrow002", "eyelashes": "eyelashes03",
                      "hair": "ponytail01", "clothes": ["female_casualsuit01", "shoes04"]},
    # aur chehre/kapde (bheed ke liye)
    "male_coolie": {"macro": {"gender": 0.92, "age": 0.45, "muscle": 0.62, "weight": 0.5, "height": 0.52, "proportions": 0.5,
                              "race": {"asian": 0.35, "caucasian": 0.35, "african": 0.30}},
                    "skin": "middleage_asian_male", "tint": (0.70, 0.50, 0.38), "eyebrows": "eyebrow003", "eyelashes": "eyelashes02",
                    "hair": "short02", "clothes": ["namuhekam_male_polo_shirt", "cortu_cargo_pants", "shoes01", "jujube_newsboy_cap"]},
    "male_young": {"macro": {"gender": 0.92, "age": 0.30, "muscle": 0.48, "weight": 0.42, "height": 0.58, "proportions": 0.6,
                             "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                   "skin": "young_asian_male", "tint": (0.84, 0.66, 0.54), "eyebrows": "eyebrow002", "eyelashes": "eyelashes01",
                   "hair": "cortu_short_messy_hair", "clothes": ["male_casualsuit02", "shoes06"]},
    # 9-10 saal ka bachcha (MakeHuman age 0.19 = bachche ka dhaancha: bada sir, chhote haath-paon), ghar ke kapde, nange paon
    "boy_child": {"macro": {"gender": 1.0, "age": 0.19, "muscle": 0.40, "weight": 0.50, "height": 0.42, "proportions": 0.5,
                            "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                  "skin": "young_asian_male", "tint": (0.94, 0.78, 0.66), "eyebrows": "eyebrow001", "eyelashes": "eyelashes01",
                  "hair": "short02", "clothes": ["male_casualsuit04"]},
    "male_old": {"macro": {"gender": 0.92, "age": 0.78, "muscle": 0.40, "weight": 0.52, "height": 0.50, "proportions": 0.5,
                           "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                 "skin": "old_asian_male", "tint": (0.78, 0.60, 0.48), "eyebrows": "eyebrow004", "eyelashes": "eyelashes02",
                 "hair": "short03", "clothes": ["male_casualsuit06", "shoes03"]},
    "female_office": {"macro": {"gender": 0.08, "age": 0.42, "muscle": 0.45, "weight": 0.46, "height": 0.5, "proportions": 0.6,
                                "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                      "skin": "cutoff3d_indian_female_enhanced", "tint": None, "eyebrows": "eyebrow002", "eyelashes": "eyelashes03",
                      "hair": "bob01", "clothes": ["female_elegantsuit01", "shoes04"]},
    "female_young": {"macro": {"gender": 0.08, "age": 0.30, "muscle": 0.45, "weight": 0.42, "height": 0.47, "proportions": 0.62,
                               "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                     "skin": "cutoff3d_indian_female_skin", "tint": None, "eyebrows": "eyebrow006", "eyelashes": "eyelashes03",
                     "hair": "braid01", "clothes": ["female_casualsuit02", "shoes02"]},
    # 15-16 saal ka beta (ghar ke kapde, nange paon) + mummy (ponytail, ghar ke kapde; toigo ke kapdon me badan aar-paar dikhta tha)
    "boy_teen": {"macro": {"gender": 0.95, "age": 0.25, "muscle": 0.44, "weight": 0.42, "height": 0.52, "proportions": 0.55,
                           "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                 "skin": "young_asian_male", "tint": (0.86, 0.68, 0.56), "eyebrows": "eyebrow002", "eyelashes": "eyelashes01",
                 "hair": "cortu_short_messy_hair", "clothes": ["male_casualsuit02"]},
    "female_mom": {"macro": {"gender": 0.06, "age": 0.52, "muscle": 0.42, "weight": 0.56, "height": 0.46, "proportions": 0.5,
                             "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                   "skin": "cutoff3d_indian_female_enhanced", "tint": None, "eyebrows": "eyebrow002", "eyelashes": "eyelashes03",
                   "hair": "ponytail01", "clothes": ["female_casualsuit01", "shoes04"]},
    # adhed, tond wala (kurta + safa episode me banta hai), pajama ke liye safed kiya suit
    "male_uncle": {"macro": {"gender": 0.95, "age": 0.60, "muscle": 0.42, "weight": 0.78, "height": 0.47, "proportions": 0.45,
                             "race": {"asian": 0.35, "caucasian": 0.40, "african": 0.25}},
                   "skin": "middleage_asian_male", "tint": (0.76, 0.57, 0.44), "eyebrows": "eyebrow004", "eyelashes": "eyelashes02",
                   "hair": "short03", "clothes": ["male_casualsuit06", "shoes03"]},
}


def _human_info(name, pr):
    TS = mpfb("targetservice").TargetService
    macro = TS.get_default_macro_info_dict()
    for k, v in pr.get("macro", {}).items():
        macro[k] = v
    return {
        "name": name, "phenotype": macro, "rig": "mixamo", "targets": [],
        "eyes": "high-poly.mhclo", "eyebrows": pr["eyebrows"] + ".mhclo", "eyelashes": pr["eyelashes"] + ".mhclo",
        "teeth": "teeth_base.mhclo", "tongue": "tongue01.mhclo", "hair": (pr["hair"] + ".mhclo") if pr.get("hair") else "",
        "proxy": "", "clothes": [c + ".mhclo" for c in pr.get("clothes", [])],
        "skin_mhmat": pr["skin"] + ".mhmat", "skin_material_type": pr.get("skin_type", "ENHANCED_SSS"),
        "eyes_material_type": "MAKESKIN", "skin_material_settings": {}, "eyes_material_settings": {},
        "expressions": [], "alternative_materials": {},
    }


def tint_skin(bm, rgb):
    """Skin texture ke diffuse image ke baad Multiply mix (Indian/darker tone). Group nodes ke andar bhi dhoondta hai."""
    done = 0
    for slot in bm.material_slots:
        m = slot.material
        if not m or not m.node_tree:
            continue
        trees = [m.node_tree] + [n.node_tree for n in m.node_tree.nodes if n.type == "GROUP" and n.node_tree]
        for nt in trees:
            for n in list(nt.nodes):
                if n.type != "TEX_IMAGE" or not n.image:
                    continue
                nm = (n.image.name + " " + n.name + " " + n.label).lower()
                if "diffuse" not in nm and "albedo" not in nm and "color" not in nm and "skin" not in nm:
                    continue
                links = [lk for lk in nt.links if lk.from_node == n and lk.from_socket.name == "Color"]
                if not links:
                    continue
                mx = nt.nodes.new("ShaderNodeMix")
                mx.data_type = "RGBA"
                mx.blend_type = "MULTIPLY"
                mx.inputs[0].default_value = 1.0
                mx.inputs[7].default_value = (*rgb, 1.0)
                mx.location = (n.location.x + 300, n.location.y)
                nt.links.new(n.outputs["Color"], mx.inputs[6])
                for lk in links:
                    to_node, to_sock = lk.to_node, lk.to_socket
                    nt.links.remove(lk)
                    nt.links.new(mx.outputs[2], to_sock)
                done += 1
    return done


def human_meshes(arm):
    return [o for o in bpy.data.objects if o.type == "MESH" and any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)]


def build_preset(name, pr=None, out=None):
    """Ek preset: MPFB deserialize (basemesh + rig + bodyparts + clothes + skin) -> weights normalize -> T-pose rest ->
    helpers mask -> images pack -> HUMANS/<name>.blend (armature + meshes)."""
    pr = pr or PRESETS[name]
    HS = mpfb("humanservice").HumanService
    t0 = time.time()
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o)
    settings = HS.get_default_deserialization_settings()
    settings.update({"mask_helpers": False, "detailed_helpers": True, "extra_vertex_groups": True, "subdiv_levels": 1,
                     "material_instances": "NEVER"})
    bm = HS.deserialize_from_dict(_human_info(name, pr), settings)
    arm = bm.parent if bm.parent and bm.parent.type == "ARMATURE" else next(o for o in bpy.data.objects if o.type == "ARMATURE")
    arm.name = name + ".rig"
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    meshes = human_meshes(arm)
    for o in meshes:
        normalize_weights(o, arm)
    print(f"[humans] {name}: meshes {[o.name for o in meshes]} ({time.time() - t0:.0f}s)", flush=True)
    src, new = import_fbx(sorted(MIXAMO.glob("*.fbx"))[0])
    calibrate_to(arm, src)
    apply_rest(arm, meshes)
    for o in new:
        bpy.data.objects.remove(o)
    mask_helpers(bm)
    if pr.get("tint"):
        print("[humans] tint nodes:", tint_skin(bm, pr["tint"]), flush=True)
    for img in bpy.data.images:
        try:
            if img.source == "FILE" and not img.packed_file:
                img.pack()
        except Exception as e:  # noqa: BLE001
            print("[humans] pack fail", img.name, e, flush=True)
    arm["_human"] = name
    arm["_height"] = float(max((arm.matrix_world @ v.co).z for v in bm.data.vertices))
    for o in meshes:
        o["_human"] = name
    HUMANS.mkdir(parents=True, exist_ok=True)
    out = out or (HUMANS / f"{name}.blend")
    bpy.data.libraries.write(str(out), {arm, *meshes}, fake_user=True)
    print(f"[humans] wrote {out} ({time.time() - t0:.0f}s)", flush=True)
    return out


def build_presets(names=None):
    if not sorted(MIXAMO.glob("*.fbx")):
        raise SystemExit(f"[humans] no Mixamo FBX in {MIXAMO}: download at least one clip first (docs/assets.md, step 4); "
                         "the rig is calibrated against it.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    for n in names or list(PRESETS):
        build_preset(n)


# ----------------------------------------------------------------------------- test render
def test_render(preset="male_worker", action="walking", frame=12):
    """HUMANS/<preset>.blend append + action -> 2 stills (.cache/blender/out/humans_test/)."""
    import math
    out = ROOT / ".cache" / "blender" / "out" / "humans_test"
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    path = HUMANS / f"{preset}.blend"
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    objs = [o for o in dst.objects if o]
    for o in objs:
        scene.collection.objects.link(o)
    arm = next(o for o in objs if o.type == "ARMATURE")
    with bpy.data.libraries.load(str(ACTIONS_BLEND), link=False) as (src, dst):
        dst.actions = [action]
    act = dst.actions[0]
    arm.animation_data_create()
    arm.animation_data.action = act
    try:
        arm.animation_data.action_slot = act.slots[0]
    except Exception:  # noqa: BLE001
        pass
    # world HDRI
    w = bpy.data.worlds.new("w")
    scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    env = nt.nodes.new("ShaderNodeTexEnvironment")
    hd = sorted((ROOT / ".cache" / "blender" / "hdri").glob("*studio_small*.hdr")) or sorted((ROOT / ".cache" / "blender" / "hdri").glob("*.hdr"))
    if hd:
        env.image = bpy.data.images.load(str(hd[0]))
        nt.links.new(env.outputs["Color"], nt.nodes["Background"].inputs[0])
    nt.nodes["Background"].inputs[1].default_value = 0.9
    sun = bpy.data.lights.new("s", "SUN")
    sun.energy = 2.5
    so = bpy.data.objects.new("sun", sun)
    scene.collection.objects.link(so)
    so.rotation_euler = (math.radians(50), math.radians(15), math.radians(35))
    cam_d = bpy.data.cameras.new("c")
    cam = bpy.data.objects.new("cam", cam_d)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
    scene.render.resolution_percentage = 50
    scene.render.engine = "BLENDER_EEVEE"
    scene.eevee.taa_render_samples = 16
    scene.view_settings.view_transform = "AgX"
    scene.frame_set(frame)
    h = float(arm.get("_height", 1.7))
    cam.location = (0.9, -2.6, h * 0.55)
    cam.rotation_euler = (math.radians(90), 0, math.radians(19))
    cam_d.lens = 45
    scene.render.filepath = str(out / f"{preset}_{action}_body.png")
    bpy.ops.render.render(write_still=True)
    head = arm.matrix_world @ arm.pose.bones["mixamorig:Head"].head
    cam.location = (head.x + 0.22, head.y - 0.75, head.z + 0.08)
    cam.rotation_euler = (math.radians(86), 0, math.radians(16))
    cam_d.lens = 85
    cam_d.dof.use_dof = True
    cam_d.dof.focus_distance = 0.78
    cam_d.dof.aperture_fstop = 4.0
    scene.render.filepath = str(out / f"{preset}_{action}_face.png")
    bpy.ops.render.render(write_still=True)
    print("[humans] test stills:", out, flush=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--build" in argv:
        build_actions()
    if "--presets" in argv:
        i = argv.index("--presets")
        names = argv[i + 1].split(",") if i + 1 < len(argv) and not argv[i + 1].startswith("--") else None
        build_presets(names)
    if "--test" in argv:
        i = argv.index("--test")
        preset = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith("--") else "male_worker"
        test_render(preset)
