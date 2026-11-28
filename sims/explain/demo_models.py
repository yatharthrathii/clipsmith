"""Models check: har model ek shot (3/4 view, auto frame) -> stills se dekho kaunsa theek hai.
    blender -b --python sims/explain/demo_models.py -- --out .cache/blender/out/test_models --stills --pick 1
"""
import math
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import lib as L  # noqa: E402
import assets as A  # noqa: E402
import models as MD  # noqa: E402

L.setup(seed=3)
L.set_hdri("qwantani_dusk_2", strength=0.7) if any("qwantani" in p.name for p in L.HDRI.glob("*")) else L.set_hdri("studio_small_09", strength=0.8)
scene = L.scene
floor = L.plane("floor", (40, 40), (0, 0, 0), L.pbr("asphalt", scale=1.0) if "asphalt" in L.pbr_list() else L.mat("floor", (0.2, 0.2, 0.2)))
NAMES = [n for n in MD.CFG if (MD.MODELS / MD.CFG[n].get("src", n)).exists() and n in ("traffic_bus",)]
PARTS = {}
for i, n in enumerate(NAMES):
    try:
        PARTS[n] = MD.load(n, loc=(0, i * 12.0, 0), rot_z=0)
    except Exception as e:  # noqa: BLE001
        print(f"[models] {n}: FAIL {e}", flush=True)


def reset_all():
    pass


def mk(n):
    def shot(frames):
        P = PARTS[n]
        c = P.root.location
        d = max(P.dims[0], 2.5) * 1.45
        L.cam_orbit(frames, (c.x, c.y, P.dims[2] * 0.45), d, az0=35, az1=40, el=14, lens=40)   # aage-daayein 3/4: +x aage hona chahiye
    shot.__doc__ = n
    return shot


SHOTS = {n[:18].replace("-", "_"): (12, mk(n), {"lint": False}) for n in PARTS}
L.run(SHOTS, reset_all)
