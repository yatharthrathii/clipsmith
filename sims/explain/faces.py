"""Chehre ke expression (MakeHuman / MPFB ka faceunits01 pack: ARKit ke 52 shape key).

    import faces as FC                      # L.setup() ke baad
    P = A.human("chacha", "male_uncle", teeth=True)
    FC.setup(P)                             # build me (scene cache me bach jaata hai)
    FC.face(P, "grin", 30, 90)              # shot me: f 30 se 90 tak hansi, phir wapas
    FC.blinks(P, 1, n)                      # palak
    FC.reset(P)                             # reset_all me

Pack `.../extensions/.user/blender_org/mpfb/data/targets/faceunits` me hona chahiye (Nov 17 2026 ko install kiya).
Sirf wahi key load hoti hain jo UNITS me hain (RAM: har key = body ke saare vertex)."""
import random

import bpy

UNITS = ["jawOpen", "mouthSmileLeft", "mouthSmileRight", "cheekSquintLeft", "cheekSquintRight", "eyeSquintLeft", "eyeSquintRight",
         "browInnerUp", "browOuterUpLeft", "browOuterUpRight", "eyeWideLeft", "eyeWideRight", "eyeBlinkLeft", "eyeBlinkRight",
         "mouthFrownLeft", "mouthFrownRight", "browDownLeft", "browDownRight", "mouthFunnel", "mouthPucker", "noseSneerLeft", "noseSneerRight",
         "mouthUpperUpLeft", "mouthUpperUpRight", "mouthLowerDownLeft", "mouthLowerDownRight", "mouthStretchLeft", "mouthStretchRight",
         "mouthPressLeft", "mouthPressRight", "cheekPuff", "jawForward"]

EXPR = {
    "neutral": {},
    "soft": {"mouthSmileLeft": 0.45, "mouthSmileRight": 0.45, "cheekSquintLeft": 0.25, "cheekSquintRight": 0.25},
    "smile": {"mouthSmileLeft": 0.85, "mouthSmileRight": 0.85, "cheekSquintLeft": 0.55, "cheekSquintRight": 0.55, "eyeSquintLeft": 0.30,
              "eyeSquintRight": 0.30, "jawOpen": 0.10, "mouthUpperUpLeft": 0.25, "mouthUpperUpRight": 0.25},
    "grin": {"mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "cheekSquintLeft": 0.8, "cheekSquintRight": 0.8, "eyeSquintLeft": 0.5,
             "eyeSquintRight": 0.5, "jawOpen": 0.28, "mouthUpperUpLeft": 0.45, "mouthUpperUpRight": 0.45, "mouthLowerDownLeft": 0.25,
             "mouthLowerDownRight": 0.25, "browOuterUpLeft": 0.25, "browOuterUpRight": 0.25},
    "laugh": {"mouthSmileLeft": 1.0, "mouthSmileRight": 1.0, "cheekSquintLeft": 1.0, "cheekSquintRight": 1.0, "eyeSquintLeft": 0.8,
              "eyeSquintRight": 0.8, "jawOpen": 0.55, "mouthUpperUpLeft": 0.5, "mouthUpperUpRight": 0.5, "browInnerUp": 0.3},
    "shock": {"jawOpen": 0.62, "eyeWideLeft": 1.0, "eyeWideRight": 1.0, "browInnerUp": 0.9, "browOuterUpLeft": 0.8, "browOuterUpRight": 0.8,
              "mouthFunnel": 0.30},
    "scared": {"jawOpen": 0.35, "eyeWideLeft": 1.0, "eyeWideRight": 1.0, "browInnerUp": 1.0, "mouthStretchLeft": 0.7, "mouthStretchRight": 0.7,
               "mouthFrownLeft": 0.3, "mouthFrownRight": 0.3},
    "angry": {"browDownLeft": 1.0, "browDownRight": 1.0, "noseSneerLeft": 0.7, "noseSneerRight": 0.7, "mouthFrownLeft": 0.7, "mouthFrownRight": 0.7,
              "eyeSquintLeft": 0.4, "eyeSquintRight": 0.4, "mouthPressLeft": 0.4, "mouthPressRight": 0.4},
    "shout": {"jawOpen": 0.80, "browDownLeft": 0.9, "browDownRight": 0.9, "noseSneerLeft": 0.8, "noseSneerRight": 0.8, "mouthUpperUpLeft": 0.7,
              "mouthUpperUpRight": 0.7, "mouthLowerDownLeft": 0.6, "mouthLowerDownRight": 0.6, "mouthStretchLeft": 0.4, "mouthStretchRight": 0.4,
              "eyeSquintLeft": 0.5, "eyeSquintRight": 0.5},
    "cheer": {"jawOpen": 0.70, "mouthSmileLeft": 0.8, "mouthSmileRight": 0.8, "cheekSquintLeft": 0.7, "cheekSquintRight": 0.7, "browOuterUpLeft": 0.7,
              "browOuterUpRight": 0.7, "browInnerUp": 0.5, "eyeWideLeft": 0.3, "eyeWideRight": 0.3, "mouthUpperUpLeft": 0.5, "mouthUpperUpRight": 0.5},
    "sad": {"mouthFrownLeft": 0.9, "mouthFrownRight": 0.9, "browInnerUp": 0.9, "eyeSquintLeft": 0.2, "eyeSquintRight": 0.2, "mouthPressLeft": 0.3,
            "mouthPressRight": 0.3},
    "think": {"browDownLeft": 0.5, "browOuterUpRight": 0.7, "mouthPressLeft": 0.5, "mouthPressRight": 0.5, "eyeSquintLeft": 0.35, "mouthPucker": 0.25},
    "blow": {"mouthPucker": 0.9, "mouthFunnel": 0.5, "cheekPuff": 0.5, "eyeSquintLeft": 0.25, "eyeSquintRight": 0.25, "jawOpen": 0.08},
    "smug": {"mouthSmileLeft": 0.75, "mouthSmileRight": 0.25, "cheekSquintLeft": 0.5, "browOuterUpLeft": 0.6, "browOuterUpRight": 0.6,
             "eyeSquintLeft": 0.3, "eyeSquintRight": 0.3, "jawForward": 0.2},
    "oh": {"jawOpen": 0.30, "mouthFunnel": 0.7, "browInnerUp": 0.6, "browOuterUpLeft": 0.5, "browOuterUpRight": 0.5, "eyeWideLeft": 0.5, "eyeWideRight": 0.5},
}


def _blocks(o):
    sk = o.data.shape_keys if o.type == "MESH" else None
    return sk.key_blocks if sk else []


def _unit(kb_name):
    """Shape key ke naam se ARKit unit ka naam (MPFB naam ke aage kuch jodta hai)."""
    low = kb_name.lower()
    for u in UNITS:
        if low.endswith(u.lower()):
            return u
    return None


def face_objs(P):
    return [o for o in P["all"] if isinstance(o, bpy.types.Object) and o.type == "MESH" and any(_unit(k.name) for k in _blocks(o))]


def setup(P, units=None):
    """Body pe face-unit ki shape key + bhaunh / palak / daant pe bhi (MPFB ka interpolate). Build me ek baar."""
    from bl_ext.blender_org.mpfb.services.faceservice import FaceService
    body = P["body"]
    units = units or UNITS
    vl = bpy.context.view_layer
    try:
        vl.objects.active = body
    except Exception:  # noqa: BLE001
        pass
    n0 = len(_blocks(body))
    from bl_ext.blender_org.mpfb.services.targetservice import TargetService
    for u in units:                                         # seedha ARKit naam se (set_expression "!ex-" jaisa naam deta hai: interpolate use nahi pehchanta)
        if body.data.shape_keys and u in body.data.shape_keys.key_blocks:
            continue
        fp = TargetService.target_full_path(u)
        if fp is None:
            print(f"[face] target nahi mila: {u}", flush=True)
            continue
        TargetService.load_target(body, fp, weight=1.0, name=u)
    try:
        FaceService.interpolate_targets(body)
    except Exception as e:  # noqa: BLE001
        print(f"[face] {P.name}: interpolate fail: {e}", flush=True)
    objs = face_objs(P)
    for o in objs:
        for k in _blocks(o)[1:]:
            if _unit(k.name):
                k.value = 0.0
    P["face"] = 1
    print(f"[face] {P.name}: body keys {n0} -> {len(_blocks(body))}, {len(objs)} mesh pe ({', '.join(o.name.split('_', 1)[-1] for o in objs)})", flush=True)
    return objs


def _vals(expr, k=1.0):
    d = dict(EXPR[expr]) if isinstance(expr, str) else dict(expr)
    return {u: max(0.0, min(1.0, v * k)) for u, v in d.items()}


def pose(P, expr, frame=None, k=1.0, interp="BEZIER"):
    """Chehra `expr` pe (naam ya {unit: value}); frame diya to key."""
    vals = _vals(expr, k)
    for o in face_objs(P):
        for kb in _blocks(o)[1:]:
            u = _unit(kb.name)
            if u is None:
                continue
            kb.value = vals.get(u, 0.0)
            if frame is not None:
                kb.keyframe_insert("value", frame=frame)


def face(P, expr, f0, f1=None, k=1.0, ease=5, back="neutral"):
    """f0 pe `expr` (ease frame pehle se badalna shuru), f1 tak rahe, phir `back` pe. Pehle se lagi key ke upar chalta hai."""
    cur = current(P)
    pose(P, cur, max(1, f0 - ease))
    pose(P, expr, f0, k)
    if f1 is not None:
        pose(P, expr, f1, k)
        pose(P, back, f1 + ease)


def current(P):
    d = {}
    for o in face_objs(P):
        for kb in _blocks(o)[1:]:
            u = _unit(kb.name)
            if u:
                d[u] = max(d.get(u, 0.0), kb.value)
        break
    return d


def blinks(P, f0, f1, every=75, seed=1, dur=4):
    """Palak jhapakna (sirf eyeBlink key; baaki expression ke upar)."""
    rng = random.Random(seed + sum(ord(c) for c in P.name))
    f = f0 + rng.randint(8, every)
    while f < f1 - dur:
        for o in face_objs(P):
            for kb in _blocks(o)[1:]:
                if _unit(kb.name) in ("eyeBlinkLeft", "eyeBlinkRight"):
                    base = kb.value
                    for ff, v in ((f - 2, base), (f, 1.0), (f + 1, 1.0), (f + dur, base)):
                        kb.value = v
                        kb.keyframe_insert("value", frame=ff)
                    kb.value = base
        f += rng.randint(int(every * 0.5), int(every * 1.5))


def reset(P):
    for o in face_objs(P):
        sk = o.data.shape_keys
        if sk.animation_data:
            sk.animation_data_clear()
        for kb in sk.key_blocks[1:]:
            if _unit(kb.name):
                kb.value = 0.0
