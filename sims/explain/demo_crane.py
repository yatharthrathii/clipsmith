"""crane.py builders ka check: mast + pinjra + upar ka hissa + latka section + tie + luffer + hoist -> stills.
    blender -b --python sims/explain/demo_crane.py -- --out .cache/blender/out/p20_demo --stills --pick 1
"""
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import lib as L  # noqa: E402
import assets as A  # noqa: E402
from lib import Vector  # noqa: E402

L.setup(seed=3)
import crane as C  # noqa: E402

scene = L.scene
L.set_time("day")
floor = L.plane("floor", (400, 400), (0, 0, 0), A.M("concrete"))
N = 4
ZT = N * C.SEC_H
root = A.empty("crane_root")
protos = C.mast_section("ms")
for o in protos:
    o.hide_render = True
C.stack(protos, "m", N, root)
UP = C.upper("up", loc=(0, 0, ZT))
CG = C.cage("cg", UP.root)
J1, _ = C.bolt_set("j1", UP.root, 0.0)
new = C.mast_section("new", bolts=False)
for o in new:
    o.parent = UP.root
    o.location = (C.SEC_X, 0, C.SEC_TOP - C.SEC_H)
HB = C.hook_block("hb")
HB.root.location = (C.SEC_X, 0, ZT - 3.0)
TI = C.tie("tie", 9.0, [(-3.5, 4.5, 9.0), (3.5, 4.5, 9.0), (0.5, 4.5, 9.0)])
LF = C.luffer("lf", loc=(40, 30, 0), mast_n=2, board="ClipSmith", mast_protos=protos)
HO = C.hoist("ho", loc=(-14, 0, 14.0), board="ClipSmith")
print("[ex] demo objects", len(scene.objects), "verts", sum(len(o.data.vertices) for o in scene.objects if o.type == "MESH"), flush=True)


def reset_all():
    pass


def s_wide(n):
    L.cam_hold(n, (38.0, -62.0, 14.0), (10.0, 0, ZT - 2.0), lens=24)


def s_cage(n):
    L.cam_hold(n, (-8.5, -11.0, ZT - 1.0), (0.3, 0, ZT - 3.6), lens=28)


def s_joint(n):
    L.cam_hold(n, (2.6, -3.4, ZT - 0.3), (0.9, -0.9, ZT + 0.05), lens=50, dof=(3.2, 5.6))


def s_cyl(n):
    L.cam_hold(n, (-5.2, -3.6, ZT - 3.4), (-1.2, 0.0, ZT - 4.2), lens=35)


def s_cab(n):
    L.cam_hold(n, (9.5, -9.0, ZT + 4.0), (0.6, -0.6, ZT + 2.2), lens=35)


def s_tie(n):
    L.cam_hold(n, (-5.5, -4.5, 10.6), (0.0, 2.0, 9.0), lens=28)


def s_luf(n):
    L.cam_hold(n, (62.0, -18.0, 22.0), (44.0, 30.0, 26.0), lens=28)


def s_hoist(n):
    L.cam_hold(n, (-16.5, -6.0, 15.6), (-14.0, -1.2, 15.2), lens=30)


SHOTS = {k: (4, f, {"lint": False}) for k, f in (("wide", s_wide), ("cage", s_cage), ("joint", s_joint), ("cyl", s_cyl), ("cab", s_cab),
                                                  ("tie", s_tie), ("luf", s_luf), ("hoist", s_hoist))}
L.run(SHOTS, reset_all)
