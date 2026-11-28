"""Pipeline test: chhota Mantaflow liquid (PH.fluid_small): nal se paani glass me.
    blender -b --python sims/explain/demo_fluid.py -- --out .cache/blender/out/demo_fluid --stills --pick 12,28,44
"""
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import lib as L  # noqa: E402
import assets as A  # noqa: E402
import physics as PH  # noqa: E402

L.setup(seed=3)
L.set_hdri("studio_small_09", strength=0.8)
scene = L.scene
floor = L.plane("floor", (6, 6), (0, 0, 0), L.mat("floor", (0.18, 0.18, 0.19)))
L.studio_lights((0, 0, 0.3), dist=3.0, key=8, fill=5, rim=10)
M_water = A.glass_mat("water", alpha=0.25, tint=(0.75, 0.88, 0.95), rough=0.02)
M_water.blend_method = "BLEND"
glass = L.cylinder("glass", 0.045, 0.12, (0, 0, 0.06), material=A.glass_mat("gl", alpha=0.08), verts=32)
tap = L.cylinder("tap", 0.008, 0.06, (0, 0, 0.30), material=L.mat("tap", (0.7, 0.7, 0.72), metal=0.9, rough=0.3))
inflow = L.sphere("inflow", 0.009, (0, 0, 0.27), None, seg=12)


def reset_all():
    PH.clear()


def shot_pour(n):
    """Nal se paani 0.9 s, glass me ikattha."""
    t0 = time.time()
    dom = PH.fluid_small("pour", (0.3, 0.3, 0.42), (0, 0, 0.21), inflow, M_water, res=40, frames=n, inflow_vel=(0, 0, -1.2),
                         obstacles=[glass], use_inflow_until=int(n * 0.6))
    PH.fluid_bake(dom)
    print(f"[ph] fluid bake {time.time() - t0:.0f}s", flush=True)
    L.cam_push(n, (0, 0, 0.14), 0.55, 0.45, az=-30, el=12, lens=50, dof=((0.5, 4.0)))


SHOTS = {"pour": (48, shot_pour, {"lint": False})}
L.run(SHOTS, reset_all)
