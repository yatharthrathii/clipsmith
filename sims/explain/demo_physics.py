"""Pipeline test: physics (PH.shatter / cloth_sheet / fluid_small).
    blender -b --python sims/explain/demo_physics.py -- --out .cache/blender/out/demo_physics --stills --pick 1,45,80
"""
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import lib as L  # noqa: E402
import assets as A  # noqa: E402
import physics as PH  # noqa: E402

L.setup(seed=3)
L.set_hdri("studio_small_09", strength=0.8)
scene = L.scene
M_floor = L.pbr("concrete_floor_worn", scale=0.5, rough=0.9) if "concrete_floor_worn" in L.pbr_list() else L.mat("floor", (0.3, 0.3, 0.3))
floor = L.plane("floor", (12, 12), (0, 0, 0), M_floor)
back = L.box("back", (12, 0.2, 5), (0, 3.0, 2.5), L.mat("back", (0.22, 0.23, 0.26)))
L.studio_lights((0, 0, 1.0), dist=3.0)

# shatter: tempered pane 0.6 x 0.4 standing in a frame on a table
table = L.box("table", (1.4, 0.8, 0.05), (0, 0, 0.75), L.mat("table", (0.5, 0.5, 0.52)), bevel=0.005)
M_glass = A.glass_mat("tg", alpha=0.10, tint=(0.80, 0.90, 0.96), rough=0.05, edge=0.12)
M_edge = L.mat("tg_edge", (0.75, 0.88, 0.90), rough=0.25, alpha=0.6)
pane = L.box("pane", (0.60, 0.006, 0.40), (0, 0, 0.775 + 0.20), M_glass)
ball = L.sphere("ball", 0.03, (0.12, -0.9, 0.98), L.mat("ball", (0.2, 0.2, 0.22)), seg=20)

# cloth: tarpaulin hanging over a rail
rail = L.cylinder("rail", 0.02, 1.4, (-1.8, 0.6, 1.9), rot=(0, 90, 0), material=L.mat("rail", (0.3, 0.3, 0.3)))
M_cloth = L.mat("tarp", (0.15, 0.35, 0.65), rough=0.8)

A.AUTO_SETTLE = True


def reset_all():
    PH.clear()
    L.clear_anim([pane, ball])
    pane.hide_render = False


def shot_shatter(n):
    """Ball pane se takrati hai f30 pe; tukde table pe girte hain, slow-mo f34..f70."""
    f_hit = 30
    L.key_loc(ball, 1, (0.12, -0.9, 0.98))
    L.key_loc(ball, f_hit, (0.12, -0.02, 0.98))
    L.key_loc(ball, f_hit + 12, (0.12, 0.25, 0.9))
    L.linear(ball)
    PH.shatter(pane, f_hit, impact=(0.12, -0.003, 0.98), v=(0, 2.5, 0), n=220, radius=0.12, inner_mat=M_edge, floor=[table, floor])
    PH.slowmo(f_hit + 4, f_hit + 50, 0.12)
    PH.bake(n)
    L.cam_push(n, (0, 0, 0.95), 1.6, 1.2, az=-35, el=10, lens=50, dof=((1.6, 4.0)))


def shot_cloth(n):
    """Tarpaulin rail se latka, hawa f10 se."""
    c = PH.cloth_sheet("tarp", 1.2, 1.4, (-1.8, 0.6, 0.5), M_cloth, segs=36, pin="top", colliders=[rail])
    PH.wind("wind", (-1.8, -1.5, 1.2), direction=(0, 1, 0), strength=4.0, noise=1.0, f0=10)
    PH.bake(n)
    L.cam_push(n, (-1.8, 0.6, 1.2), 3.0, 2.6, az=-20, el=5, lens=40)


SHOTS = {"shatter": (90, shot_shatter, {"zone": "bottom"}), "cloth": (80, shot_cloth, {"lint": False})}
L.run(SHOTS, reset_all)
