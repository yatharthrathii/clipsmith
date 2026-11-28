"""Pipeline test: cut rhythm (cam_cut/punch/shake/speed_ramp/match_cam), grade, decals.
    blender -b --python sims/explain/demo_cut.py -- --out .cache/blender/out/demo_cut --stills --pick 1,30,31,60,61,90
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import lib as L  # noqa: E402
import assets as A  # noqa: E402

L.setup(seed=3)
L.set_hdri("studio_small_09", strength=0.8)
L.grade("doc_warm")
scene = L.scene
floor = L.plane("floor", (12, 12), (0, 0, 0), L.pbr("concrete_floor_worn", scale=0.5, rough=0.9))
back = L.box("back", (12, 0.2, 5), (0, 3.0, 2.5), L.mat("back", (0.22, 0.23, 0.26)))
L.studio_lights((0, 0, 1.0), dist=3.0)
M_steel = L.pbr("metal_painted_blue", scale=0.4)
cab = L.box("cabinet", (0.8, 0.6, 1.6), (0, 0, 0.8), M_steel, bevel=0.01)
L.decal("d_scr", cab, (0.1, -0.301, 0.1), rot=(90, 0, 0), size=(0.35, 0.25), kind="scratches", strength=0.7)
L.decal("d_dirt", cab, (-0.2, -0.301, -0.55), rot=(90, 0, 0), size=(0.45, 0.35), kind="dirt", strength=0.6)
L.decal("d_rust", cab, (0.25, -0.301, -0.65), rot=(90, 0, 0), size=(0.25, 0.25), kind="rust", strength=0.8)
L.decal("d_warn", cab, (0.0, -0.301, 0.5), rot=(90, 0, 0), size=(0.32, 0.12), kind="warning", text="HIGH VOLTAGE", strength=1.0)
L.decal("d_lab", cab, (-0.22, -0.301, -0.2), rot=(90, 0, 0), size=(0.2, 0.08), kind="label", text="UNIT 4", strength=1.0)
ball = L.sphere("ball", 0.08, (-2.0, -0.8, 0.9), L.mat("ball", (0.8, 0.2, 0.1)), seg=24)


def reset_all():
    L.clear_anim([ball])
    L.CUTS.clear()


def shot_cuts(n):
    """3 hard cuts: wide push -> close orbit -> punch zoom on impact + shake; ball cabinet se takrati hai f60 pe."""
    L.key_loc(ball, 1, (-2.0, -0.8, 0.9))
    L.key_loc(ball, 60, (-0.42, -0.8, 0.9))
    L.key_loc(ball, 75, (-0.9, -1.2, 0.3))
    L.linear(ball)
    L.cam_cut(n, [
        (0.33, lambda k, s: L.cam_push(k, (0, 0, 0.8), 3.2, 2.8, az=-30, el=8, lens=35, start=s)),
        (0.33, lambda k, s: L.cam_orbit(k, (0, -0.3, 1.0), 1.2, az0=-50, az1=-20, el=15, lens=50, start=s, dof=((1.2, 4.0)))),
        (0.34, lambda k, s: L.cam_hold(k, (-1.2, -1.8, 1.0), (-0.3, -0.3, 0.85), lens=45, start=s)),
    ])
    L.punch(60, amt=0.10, dur=8, shake_amt=0.006)
    L.shake(60, 72, amt=0.004)


def shot_ramp(n):
    """Speed ramp: ball f1..f30 normal, f30..f45 4x slow (15 -> 60 frames), phir normal; camera bhi retime."""
    L.key_loc(ball, 1, (-2.0, -0.8, 0.9))
    L.key_loc(ball, 60, (-0.42, -0.8, 0.9))
    L.linear(ball)
    L.cam_push(60, (-0.6, -0.6, 0.9), 2.0, 1.4, az=-40, el=10, lens=40)
    extra = L.speed_ramp([ball, L.cam, L.cam.data], 30, 45, 4.0)
    print("[test] ramp extra frames", extra, flush=True)


SHOTS = {"cuts": (90, shot_cuts, {"zone": "bottom"}), "ramp": (105, shot_ramp, {"lint": False})}
L.run(SHOTS, reset_all)
