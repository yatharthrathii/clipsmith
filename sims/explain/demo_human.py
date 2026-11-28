"""Pipeline test: rigged humans (A.human/anim/walk/sit/hold) studio me. Stills: --stills, clips: normal run.
    blender -b --python sims/explain/demo_human.py -- --out .cache/blender/out/demo_human --stills
"""
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import lib as L  # noqa: E402
import assets as A  # noqa: E402

L.setup(seed=3)
L.set_hdri("studio_small_09", strength=0.8)
scene = L.scene

M_floor = L.pbr("concrete_floor_worn", scale=0.5, rough=0.9) if "concrete_floor_worn" in L.pbr_list() else L.mat("floor", (0.3, 0.3, 0.3))
floor = L.plane("floor", (12, 12), (0, 0, 0), M_floor)
back = L.box("back", (12, 0.2, 5), (0, 3.0, 2.5), L.mat("back", (0.22, 0.23, 0.26)))
L.studio_lights((0, 0, 1.0), dist=3.0)

seat = L.box("bench", (0.5, 0.5, 0.45), (1.2, 0.2, 0.225), L.mat("bench", (0.35, 0.25, 0.18)), bevel=0.01)
H1 = A.human("worker", "male_worker", loc=(-1.6, 0.8, 0), rot_z=0)
H2 = A.human("host", "male_worker", loc=(1.2, 0.2, 0), rot_z=0)
tool = L.cylinder("tool", 0.02, 0.35, (0, 0, 0), material=L.mat("tool", (0.8, 0.1, 0.1)))
A.hold(H2, tool, side="R", rot=(0, 0, 0), loc=(0, 0, 0.05))

A.AUTO_SETTLE = True


def reset_all():
    A.anim_clear(H1)
    A.anim_clear(H2)


def shot_walk(n):
    """worker -1.6,0.8 se 1.0,-0.6 chalta hai; host bench pe baitha (sitting_idle), haath me tool."""
    A.walk(H1, 1, (-1.6, 0.8), (0.9, -0.6), f1=n)
    A.sit(H2, seat, 1, n, rot_z=0)
    L.cam_push(n, (0, 0, 0.9), 4.2, 3.4, az=-20, el=8, lens=40, dof=((3.8, 4.0)))


def shot_face(n):
    """worker idle, camera chehre pe (85 mm)."""
    H1.place((0, 0, 0), 0)
    A.anim(H1, "talking", 1, n)
    scene.frame_set(1)
    head = H1["arm"].matrix_world @ H1["arm"].pose.bones["mixamorig:Head"].head
    L.cam_orbit(n, (head.x, head.y, head.z + 0.03), 0.9, az0=-25, az1=10, el=5, lens=85, dof=((0.9, 2.8)))


SHOTS = {"walk": (72, shot_walk, {"zone": "bottom"}), "face": (60, shot_face, {"lint": False})}
L.run(SHOTS, reset_all)
