"""Example episode: "Why a rubber ball bounces and a clay ball stays flat" (script: examples/bounce/part01.txt).

A complete, small episode in the same shape a real one has, meant as a reference for agents:
  - build() makes the static scene once; L.scene_cache() saves it to .cache/blender/scenes/ and reloads it next time
  - T = L.timing(slug, part): frames per shot from the voice (falls back to 150 frames without a timing file)
  - every shot animates frames 1..n from a tiny physics model (no keyframe guessing)
  - 2D labels (L.label) and frame-synced sounds (L.sfx) go to <clip>.meta.json and are drawn at build time
  - L.hard_cut() for in-shot cuts, a loop cut at the very end back to the first frame of the video
  - reset_all() undoes everything a shot changed

Run it:
  clipsmith new bounce --title "Bounce"
  copy examples/bounce/part01.txt to stories/bounce/scripts/part01.txt
  clipsmith import bounce 1
  clipsmith sim bounce 1 --script ep01_bounce.py --stills        # reports/stills_p01.png
  python -m studio.render_chunks bounce 1 --chunk 20 "--extra=--samples 32"
or directly in Blender:
  blender -b --python sims/explain/ep01_bounce.py -- --out .cache/blender/out/bounce --stills
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bpy  # noqa: E402
import lib as L  # noqa: E402
import assets as A  # noqa: E402
from lib import Vector  # noqa: E402

L.setup(seed=7)
T = L.timing("bounce", 1)
A.TAG_MODE = "overlay"

G = 9.81
R = 0.11                     # ball radius (m)
H0 = 1.0                     # drop height of the ball's bottom (m)
E_RUBBER = 0.8               # coefficient of restitution: bounce height = H0 * e^2 = 64 %
X_RUB, X_CLAY = -0.26, 0.26  # ball positions
TC = 0.03                    # contact phase (s): squash and recover while touching the floor


# ------------------------------------------------------------------------------------------------ physics model

def rubber_state(t, h0=H0, e=E_RUBBER):
    """Ball bottom height (m) and squash (0..1) at sim time t for a ball dropped from rest at h0 at t = 0.
    Each contact is a short phase of length TC where the ball sits on the floor, squashes and recovers."""
    v = math.sqrt(2 * G * h0)
    tf = v / G
    if t < tf:
        return h0 - 0.5 * G * t * t, 0.0
    t -= tf
    amp = 1.0
    while v > 0.3:
        if t < TC:
            return 0.0, amp * math.sin(math.pi * t / TC)
        t -= TC
        v *= e
        amp *= e
        dur = 2 * v / G
        if t < dur:
            return v * t - 0.5 * G * t * t, 0.0
        t -= dur
    return 0.0, 0.0


def clay_state(t, h0=H0):
    """Clay: falls, then flattens over ~0.04 s and stays flat. Returns bottom height and flatten (0..1)."""
    tc = math.sqrt(2 * h0 / G)
    if t < tc:
        return h0 - 0.5 * G * t * t, 0.0
    return 0.0, min(1.0, (t - tc) / 0.04) ** 0.6


def contact_times(h0=H0, e=E_RUBBER, n=4):
    """Sim times when the rubber ball touches the floor (start of each contact phase)."""
    v = math.sqrt(2 * G * h0)
    t = v / G
    out = [t]
    v *= e
    for _ in range(n - 1):
        t += TC + 2 * v / G
        out.append(t)
        v *= e
    return out


# ------------------------------------------------------------------------------------------------ scene

def build():
    L.set_hdri("studio_small_09", strength=0.55)
    floor_m = (L.pbr("concrete_floor_worn", scale=1.2, rough=0.85, tint=(0.82, 0.84, 0.88))
               if "concrete_floor_worn" in L.pbr_list() else L.mat("floor", (0.33, 0.34, 0.36), rough=0.8))
    floor = L.plane("floor", (14, 14), (0, 0, 0), floor_m)
    wall = L.box("wall", (14, 0.2, 6), (0, 1.6, 3.0), L.mat("wall", (0.20, 0.23, 0.29), rough=0.9))
    # in-scene brand name painted on the wall (no watermark overlay); text comes from CLIPSMITH_BRAND
    brand = A.brand("brand", size=0.16, style="paint", loc=(0.0, 1.49, 1.80), rot=(math.pi / 2, 0, 0),
                    color=(0.80, 0.84, 0.90))

    rub_m = L.mat("rubber", (0.78, 0.05, 0.03), rough=0.42)
    L.detail(rub_m, scale=40, color_var=0.05, rough_var=0.15, bump=0.08)
    clay_m = L.mat("clay", (0.62, 0.34, 0.20), rough=0.95)
    L.detail(clay_m, scale=60, bump=0.35)                 # fine lumpy surface
    rubber = L.sphere("rubber", R, (X_RUB, 0, R + H0), rub_m, seg=48)
    clay = L.sphere("clay", R, (X_CLAY, 0, R + H0), clay_m, seg=48)

    # height ruler (shot 4): a post with ticks every 10 cm, taller ticks at 50 and 100 cm
    ruler_m = L.mat("ruler", (0.92, 0.92, 0.88), rough=0.6)
    ruler = [L.box("ruler_post", (0.012, 0.012, H0 + R + 0.05), (X_RUB - 0.24, 0, (H0 + R + 0.05) / 2), ruler_m)]
    for i in range(11):
        w = 0.07 if i in (5, 10) else 0.04
        ruler.append(L.box(f"ruler_tick{i}", (w, 0.008, 0.004), (X_RUB - 0.24 + w / 2, 0, R + H0 * i / 10), ruler_m))
    target_m = L.mat("target", (0.25, 0.85, 1.0), rough=0.5, emit=1.5, emit_color=(0.25, 0.85, 1.0))
    ruler.append(L.box("ruler_64", (0.32, 0.006, 0.006), (X_RUB - 0.10, 0, R + H0 * E_RUBBER ** 2), target_m))

    L.studio_lights((0, 0, 0.5), dist=2.6, key=60, fill=22, rim=70)
    return {"floor": floor, "wall": wall, "brand": brand, "rubber": rubber, "clay": clay, "clay_m": clay_m, "ruler": ruler}


S = L.scene_cache(build, "ep01_bounce")
RUB, CLAY, CLAY_M, RULER = S["rubber"], S["clay"], S["clay_m"], S["ruler"]
DYN = [RUB, CLAY] + RULER


def reset_all():
    L.clear_anim(DYN + [L.cam, L.cam.data])
    if CLAY_M.node_tree and CLAY_M.node_tree.animation_data:
        CLAY_M.node_tree.animation_data_clear()
    L.bsdf(CLAY_M).inputs["Emission Strength"].default_value = 0.0
    RUB.location, RUB.scale = (X_RUB, 0, R + H0), (1, 1, 1)
    CLAY.location, CLAY.scale = (X_CLAY, 0, R + H0), (1, 1, 1)
    for o in RULER:
        o.hide_render = True


# ------------------------------------------------------------------------------------------------ animation helpers

def pose_rubber(f, t):
    z, sq = rubber_state(t)
    sz, sxy = 1.0 - 0.38 * sq, 1.0 + 0.20 * sq
    L.key_loc(RUB, f, (X_RUB, 0, z + R * sz))
    L.key_scale(RUB, f, (sxy, sxy, sz))


def pose_clay(f, t):
    z, fl = clay_state(t)
    sz, sxy = 1.0 - 0.58 * fl, 1.0 + 0.42 * fl
    L.key_loc(CLAY, f, (X_CLAY, 0, z + R * sz))
    L.key_scale(CLAY, f, (sxy, sxy, sz))


def animate(n, t0, rate, rubber=True, clay=True):
    """Key both balls for frames 1..n; sim time t = t0 + (f-1) * rate / FPS (rate < 1 = slow motion)."""
    for f in range(1, n + 1):
        t = t0 + (f - 1) * rate / L.FPS
        if rubber:
            pose_rubber(f, t)
        if clay:
            pose_clay(f, t)


def frame_of(t, t0, rate):
    return 1 + int(round((t - t0) * L.FPS / rate))


HOOK_T0, HOOK_RATE = 0.20, 0.42       # frame 1 = both balls already falling


def hook_camera(n, start=1):
    return L.cam_push(n, (0, 0, 0.55), 2.0, 1.75, az=-8, el=6, lens=40, start=start)


# ------------------------------------------------------------------------------------------------ shots

def shot_hook(n):
    """Both balls already falling on frame 1; hard cut to a low angle at the first impact."""
    animate(n, HOOK_T0, HOOK_RATE)
    tcs = contact_times()
    fc = max(8, min(n - 10, frame_of(tcs[0], HOOK_T0, HOOK_RATE)))
    hook_camera(fc - 1)
    L.cam_hold(n - fc + 1, (0.05, -1.25, 0.06), (0, 0, 0.32), lens=28, start=fc, drift=0.03)
    L.hard_cut(fc)
    L.label("RUBBER", -0.62, 0.30, 1, fc - 1, at=RUB)
    L.label("CLAY", 0.62, 0.30, 1, fc - 1, at=CLAY)
    for i, tc in enumerate(tcs):
        f = frame_of(tc, HOOK_T0, HOOK_RATE)
        if 1 <= f <= n:
            L.sfx(f, "thud", 0.55 * (0.75 ** i))
    L.sfx(fc, "thud", 0.5)                   # the clay lands at the same moment as the first rubber contact


def shot_squash(n):
    """Macro: rubber squashes flat in slow motion, then springs back. Cut closer at maximum squash."""
    tc = contact_times()[0]
    rate = 0.022
    t0 = tc + TC / 2 - 0.45 * n * rate / L.FPS   # max squash ~45 % into the shot
    animate(n, t0, rate, clay=False)
    for f in range(1, n + 1):                # clay already flat in the background
        pose_clay(f, 10.0)
    fmax = frame_of(tc + TC / 2, t0, rate)
    L.cam_hold(fmax - 1, (X_RUB + 0.06, -1.0, 0.20), (X_RUB, 0, 0.24), lens=50, dof=(1.0, 6.3), drift=0.01)
    L.cam_hold(n - fmax + 1, (X_RUB - 0.12, -0.62, 0.06), (X_RUB, 0, 0.16), lens=60, dof=(0.63, 6.3), start=fmax)
    L.hard_cut(fmax)
    L.label("SQUASHES", -0.45, 0.42, fmax, fmax + int(0.35 * n), at=RUB)
    L.label("SPRINGS BACK", 0.40, 0.42, fmax + int(0.35 * n), None, at=RUB)
    L.sfx(fmax, "thud", 0.6)


def shot_clay(n):
    """Macro orbit: clay flattens and stays; a faint warm glow where the energy went."""
    tc = math.sqrt(2 * H0 / G)
    rate = 0.06
    t0 = tc - 0.18 * n * rate / L.FPS        # ball ~0.25 m up on frame 1, lands early
    animate(n, t0, rate, rubber=False)
    for f in range(1, n + 1):
        pose_rubber(f, 30.0)                 # rubber resting in the background
    fh = frame_of(tc, t0, rate)
    warm = (1.0, 0.40, 0.10)                 # the impact energy shown as a faint warm glow in the clay
    L.emit_key(CLAY_M, 0.0, 1, color=warm)
    L.emit_key(CLAY_M, 0.0, fh, color=warm)
    L.emit_key(CLAY_M, 0.35, fh + 8, color=warm)
    L.emit_key(CLAY_M, 0.12, n, color=warm)
    fb = max(fh + 10, int(0.5 * n))          # hard cut to a low close-up so no shot runs longer than ~2.5 s
    L.cam_fn(fb - 1, lambda u: L._sph(Vector((X_CLAY, 0, 0.22)).lerp(Vector((X_CLAY, 0, 0.08)), u), 1.0 - 0.25 * u, -30 + 25 * u, 12),
             lambda u: Vector((X_CLAY, 0, 0.22)).lerp(Vector((X_CLAY, 0, 0.08)), u), lens=50, lens1=55,
             dof=(1.0, 6.3), dof1=(0.75, 6.3))
    L.cam_hold(n - fb + 1, (X_CLAY + 0.30, -0.42, 0.05), (X_CLAY, 0, 0.05), lens=45, dof=(0.52, 6.3), start=fb, drift=0.02)
    L.hard_cut(fb)
    L.label("KEEPS THE DENT", -0.40, 0.40, fh + 4, fh + int(0.3 * n), at=CLAY)
    L.label("ENERGY BECOMES HEAT", 0.0, 0.55, fh + int(0.3 * n), None, at=CLAY)
    L.sfx(fh, "thud", 0.6)


def shot_end(n):
    """Side view with a ruler: the rubber ball climbs back to 64 %. Last frames cut back to the hook's first frame (loop)."""
    rate = 0.55
    t_apex = contact_times()[0] + TC + E_RUBBER * math.sqrt(2 * G * H0) / G
    fl = n - 12                              # loop tail starts here
    fa = min(fl - 8, frame_of(t_apex, 0.0, rate))
    for f in range(1, fl):
        t = min((f - 1) * rate / L.FPS, t_apex) if f >= fa else (f - 1) * rate / L.FPS
        pose_rubber(f, t)                    # hold the apex (freeze) after it is reached
        pose_clay(f, 10.0)
    for o in RULER:
        L.key_hide(o, 1, False)
        L.key_hide(o, fl, True)
    fc = max(8, fa - 4)                      # cut closer just before the apex: no shot longer than ~3 s
    L.cam_hold(fc - 1, (X_RUB - 0.05, -2.3, 0.62), (X_RUB - 0.08, 0, 0.60), lens=40, drift=0.02)
    L.cam_hold(fl - fc, (X_RUB + 0.25, -1.35, 0.78), (X_RUB - 0.10, 0, 0.70), lens=45, start=fc, drift=0.015)
    L.hard_cut(fc)
    L.label("100%", -0.70, 0.62, 1, fc - 1, at=Vector((X_RUB - 0.24, 0, R + H0)), kind="num")
    L.label("64%", 0.55, 0.30, fa, fl - 1, at=Vector((X_RUB + 0.06, 0, R + H0 * E_RUBBER ** 2)), kind="num")
    tc = contact_times()[0]
    L.sfx(frame_of(tc, 0.0, rate), "thud", 0.5)
    # loop tail: the moments just BEFORE the hook's first frame (same camera), so the last frame flows into frame 1
    for f in range(fl, n + 1):
        t = HOOK_T0 - (n + 1 - f) * HOOK_RATE / L.FPS
        pose_rubber(f, t)
        pose_clay(f, t)
    L.cam_hold(n - fl + 1, L._sph((0, 0, 0.55), 2.0, -8, 6), (0, 0, 0.55), lens=40, start=fl)
    L.hard_cut(fl)


SHOTS = {
    "hook": (T[1], shot_hook, {"zone": "bottom"}),
    "squash": (T[2], shot_squash, {"zone": "bottom"}),
    "clay": (T[3], shot_clay, {"zone": "bottom"}),
    "end": (T[4], shot_end, {"zone": "bottom"}),
}
L.run(SHOTS, reset_all)
