"""Chenab rail bridge + gorge builder. Naap verified (Wikipedia/PIB/ENR/Structurae): deck 359 m riverbed se, arch span
467 m, lambai ~1315 m (yahan 1277: west viaduct 5 piers + arch 7 spans + east 4 piers), 17 spans, deck 13.5 m, arch = 2 ribs,
har rib = 2 trusses 2.6 m apart (9 m deep), box chords 0.7 x 0.9 m concrete se bhare; approach piers = tapered lattice steel
(sabse ooncha ~134 m). Arch rise yahan 149 m (illustrative; span ka 0.32, photos jaisa). Paint: olive-grey-green.

World: track axis +x (west = -x, Bakkal viaduct; east = +x, Kauri), rail top z = 0, river z = RIVER_Z = -359 along y (meander).
Episode: `L.setup()` ke baad `import chenab as C` (C.H(x, y) terrain height). Scene cache load ke baad `C.rebind()`.
"""
import math
import random
import sys
from pathlib import Path

import bmesh  # noqa: E402
import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import bpy  # noqa: E402
import lib as L  # noqa: E402
import assets as A  # noqa: E402
from assets import M, Part, empty  # noqa: E402
from lib import Matrix, Vector, box, cone, cylinder, mat, plane, sphere  # noqa: E402
import rail as R  # noqa: E402
from rail import multi_cyl, profile_x  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MODELS = ROOT / ".cache/blender/models"
RNG = random.Random(17)

# ----------------------------------------------------------------------------- dimensions
RIVER_Z = -359.0
DECK_W = 13.5
DECK_D = 3.6                      # girder depth (deck top plate -0.35 .. bottom -3.95)
DECK_TOP = -0.35                  # top plate z (rail top 0)
DECK_BOT = DECK_TOP - DECK_D
X_W_ABUT, X_E_ABUT = -657.0, 620.0
ARCH_HALF = 233.5                 # arch span 467 m
ARCH_Z0 = -165.0                  # springing (arch axis) z
ARCH_RISE = 149.0                 # axis crown z = -16
RIB_Y = 5.0                       # do ribs y = +-RIB_Y (centre); har rib ke 2 trusses +-1.3
TRUSS_HALF = 1.3
RIB_DEPTH = 9.0
CHORD_W, CHORD_H = 0.7, 0.9
PIERS_W = [-580.0, -503.0, -426.0, -349.0, -272.0]       # west approach lattice piers
PIERS_E = [311.0, 388.0, 466.0, 543.0]                   # east approach
TRESTLES = [-156.0, -78.0, 0.0, 78.0, 156.0]             # spandrel trestles on the arch
X_FAIL = -349.0                                          # hook: ye pier tootta hai
WIRE_Z = 5.5

# ----------------------------------------------------------------------------- materials
M_PAINT = mat("bridge_paint", (0.30, 0.36, 0.31), rough=0.58, metal=0.15)
L.detail(M_PAINT, scale=1.4, color_var=0.10, rough_var=0.30, bump=0.25)
L.wear(M_PAINT, scratches=0.25, dust=0.22, scale=1.2, dust_color=(0.4, 0.37, 0.3))
M_PAINT_D = mat("bridge_paint_dark", (0.22, 0.26, 0.23), rough=0.65, metal=0.15)
L.detail(M_PAINT_D, scale=1.2, color_var=0.08, rough_var=0.25, bump=0.2)
M_STEEL_RAW = mat("steel_raw", (0.45, 0.46, 0.48), rough=0.45, metal=0.9)
L.detail(M_STEEL_RAW, scale=0.6, color_var=0.08, rough_var=0.3, bump=0.1)
M_CONC = L.pbr("concrete_floor_worn", scale=5.0, tint=(0.95, 0.93, 0.9), rough=1.0, bump=0.5, bump_dist=0.03, mat_name="bridge_concrete")
L.wear(M_CONC, scratches=0.0, dust=0.3, scale=2.0, dust_color=(0.35, 0.33, 0.3))
M_CONC_S = L.pbr("concrete_smooth", scale=4.0, tint=(0.9, 0.9, 0.88), rough=1.0, bump=0.3, bump_dist=0.02, mat_name="deck_concrete")
M_ROCK = L.pbr("aerial_rocks_02", scale=70.0, tint=(0.95, 0.9, 0.84), rough=1.0, bump=0.8, bump_dist=0.8, mat_name="gorge_rock")
L.wear(M_ROCK, scratches=0.0, dust=0.25, scale=0.01, dust_color=(0.5, 0.46, 0.38))        # detail() pbr ka texture link tod deta hai
M_SCRUB = L.pbr("aerial_grass_rock", scale=55.0, tint=(0.88, 0.86, 0.72), rough=1.0, bump=0.7, bump_dist=0.6, mat_name="gorge_scrub")
L.wear(M_SCRUB, scratches=0.0, dust=0.2, scale=0.008, dust_color=(0.55, 0.48, 0.34))
M_FAR = mat("far_hills", (0.36, 0.36, 0.3), rough=1.0)
L.detail(M_FAR, scale=0.003, color_var=0.2, rough_var=0.0, bump=0.0)
M_SAND = L.pbr("river_pebbles", scale=12.0, tint=(0.85, 0.8, 0.7), rough=1.0, bump=0.6, bump_dist=0.2, mat_name="river_bank")
M_ASPHALT = L.pbr("asphalt", scale=6.0, tint=(0.8, 0.8, 0.8), rough=1.0, bump=0.4, bump_dist=0.02, mat_name="gorge_road")
M_GRATE = mat("deck_grating", (0.42, 0.44, 0.45), rough=0.55, metal=0.6)
M_RAILING = M("metal_painted", (0.32, 0.36, 0.33))
M_LAMP = mat("deck_lamp", (0.9, 0.9, 0.85), rough=0.3, emit=1.5, emit_color=(1.0, 0.95, 0.8))
M_TRUNK = M("trunk")
LEAF_PAL = [(0.045, 0.11, 0.04), (0.06, 0.14, 0.05), (0.08, 0.13, 0.045), (0.04, 0.09, 0.04)]
M_LEAF = []
for _i, _c in enumerate(LEAF_PAL):
    _m = mat(f"gorge_leaf{_i}", _c, rough=0.95)
    L.detail(_m, scale=0.25, color_var=0.25, rough_var=0.1, bump=1.2)
    M_LEAF.append(_m)
M_HOUSE = mat("village_wall", (0.85, 0.82, 0.74), rough=0.9)
M_ROOF = mat("village_roof", (0.35, 0.38, 0.42), rough=0.6, metal=0.3)
M_PORTAL = L.pbr("concrete_smooth", scale=3.0, tint=(0.8, 0.8, 0.78), rough=1.0, bump=0.3, bump_dist=0.02, mat_name="portal_concrete")
M_BLACK = mat("tunnel_dark", (0.01, 0.01, 0.012), rough=1.0)
M_CONC_FILL = L.pbr("concrete_floor_worn", scale=0.9, tint=(0.8, 0.78, 0.72), rough=1.0, bump=0.9, bump_dist=0.03, mat_name="chord_concrete")
M_BOLT = mat("bolt_steel", (0.28, 0.3, 0.32), rough=0.5, metal=0.8)
M_INT_WALL = mat("coach_wall", (0.88, 0.87, 0.84), rough=0.7)
M_INT_FLOOR = mat("coach_floor", (0.35, 0.36, 0.38), rough=0.8)
M_SEAT = mat("coach_seat", (0.18, 0.2, 0.55), rough=0.85)
M_SEAT_HR = mat("coach_seat_hr", (0.9, 0.9, 0.9), rough=0.9)
M_INT_GLASS = mat("coach_glass", (0.9, 0.95, 1.0), rough=0.03, alpha=0.08)
M_INT_LIGHT = mat("coach_light", (1, 1, 1), rough=0.5, emit=3.0, emit_color=(1.0, 0.98, 0.92))
M_CABLE = M("metal_black")


def grating(m, pitch=0.035, lw=0.3):
    """Steel grating look: do direction ki patli lines (bump + halka dark) Object coords me."""
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    sx = R._math(nt, "SINE", R._math(nt, "MULTIPLY", sep.outputs["X"], 2 * math.pi / pitch))
    sy = R._math(nt, "SINE", R._math(nt, "MULTIPLY", sep.outputs["Y"], 2 * math.pi / (pitch * 3.0)))
    h = R._math(nt, "MAXIMUM", sx, sy)
    bu = nt.nodes.new("ShaderNodeBump")
    bu.inputs["Strength"].default_value = 0.8
    bu.inputs["Distance"].default_value = 0.004
    nt.links.new(h, bu.inputs["Height"])
    nt.links.new(bu.outputs["Normal"], b.inputs["Normal"])
    return m


grating(M_GRATE)


# ----------------------------------------------------------------------------- terrain / eiffel materials (r4)
def _img(nt, name, key, mp, non_color=True, blend=0.3):
    """PBR library image node (box projection) mapping node se; lib ke image cache me share."""
    import json
    d = L.PBR_DIR / name
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    fn = man.get(key)
    if not fn:
        return None
    path = str(d / fn)
    im = L._PBR_CACHE.get(path)
    if im is None:
        im = bpy.data.images.load(path, check_existing=True)
        if non_color:
            try:
                im.colorspace_settings.name = "Non-Color"
            except TypeError:
                pass
        L._PBR_CACHE[path] = im
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = im
    n.projection = "BOX"
    n.projection_blend = blend
    n.interpolation = "Linear"
    nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
    return n


def terrain_mat(name="gorge_terrain"):
    """Gorge ka ek material (refs: Reasi ki dhalanein hari chir-pine/jhaadi, nadi ke paas bhoore-grey chattan + scree, upar
    halke tan terrace khet): slope (normal z) + oonchai se rock/scrub blend, 2 scale anti-tile mix, canopy ke gehre-hare
    dhabbe (door se jungle), terrace patches, 400 m colour variation, rough/bump maps blend."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")

    def is_sock(x):
        return hasattr(x, "links")

    def mapping(scale, rot=0.0):
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Scale"].default_value = (1.0 / scale, 1.0 / scale, 1.0 / scale)
        mp.inputs["Rotation"].default_value = (0.0, 0.0, rot)
        nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
        return mp

    def noise(scale, detail=2.0, rough=0.5):
        nz = nt.nodes.new("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 1.0 / scale
        nz.inputs["Detail"].default_value = detail
        nz.inputs["Roughness"].default_value = rough
        nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
        return nz.outputs["Fac"]

    def mrange(sock, a, b_, c_, d_):
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.clamp = True
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = a, b_
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = c_, d_
        nt.links.new(sock, mr.inputs["Value"])
        return mr.outputs["Result"]

    def math_(op, a, b_=None, clamp=False):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        for i, v in enumerate((a, b_)):
            if v is None:
                continue
            if is_sock(v):
                nt.links.new(v, n.inputs[i])
            else:
                n.inputs[i].default_value = v
        return n.outputs[0]

    def mixc(a, b_, fac):
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        for v, i in ((a, 6), (b_, 7)):
            if is_sock(v):
                nt.links.new(v, mx.inputs[i])
            else:
                mx.inputs[i].default_value = (*v, 1.0)
        if is_sock(fac):
            nt.links.new(fac, mx.inputs[0])
        else:
            mx.inputs[0].default_value = fac
        return mx.outputs[2]

    def mixf(a, b_, fac):
        mx = nt.nodes.new("ShaderNodeMix")
        mx.data_type = "FLOAT"
        for v, i in ((a, 2), (b_, 3)):
            if is_sock(v):
                nt.links.new(v, mx.inputs[i])
            else:
                mx.inputs[i].default_value = v
        nt.links.new(fac, mx.inputs[0])
        return mx.outputs[0]

    mpR, mpR2, mpG, mpG2 = mapping(24.0), mapping(53.0, 1.9), mapping(34.0), mapping(67.0, 0.7)
    rc = _img(nt, "aerial_rocks_02", "color", mpR, False)
    rr_ = _img(nt, "aerial_rocks_02", "rough", mpR)
    rd = _img(nt, "aerial_rocks_02", "disp", mpR)
    rc2 = _img(nt, "aerial_rocks_02", "color", mpR2, False)
    gc = _img(nt, "aerial_grass_rock", "color", mpG, False)
    gr = _img(nt, "aerial_grass_rock", "rough", mpG)
    gd = _img(nt, "aerial_grass_rock", "disp", mpG)
    gc2 = _img(nt, "aerial_grass_rock", "color", mpG2, False)
    tile = mrange(noise(160.0, 2.0), 0.38, 0.62, 0.0, 1.0)
    rock_c = mixc(rc.outputs["Color"], rc2.outputs["Color"], tile)
    grass_c = mixc(gc.outputs["Color"], gc2.outputs["Color"], tile)
    grass_c = mixc(grass_c, (0.36, 0.42, 0.22), 0.22)                   # thoda hara (texture khud bhoora-hara hai)
    # slope: world normal z -> steep = rock
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sepn = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Normal"], sepn.inputs["Vector"])
    slope_f = mrange(sepn.outputs["Z"], 0.62, 0.88, 1.0, 0.0)
    jit = mrange(noise(28.0, 3.0), 0.3, 0.7, -0.3, 0.3)
    slope_f = math_("ADD", slope_f, jit, clamp=True)
    # altitude (terrain origin 0 -> Object = world)
    sepo = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sepo.inputs["Vector"])
    alt = mrange(sepo.outputs["Z"], RIVER_Z + 25.0, RIVER_Z + 320.0, 0.0, 1.0)
    alt = math_("ADD", alt, mrange(noise(90.0, 2.0), 0.3, 0.7, -0.14, 0.14), clamp=True)   # band seedhi na dikhe
    low = mrange(alt, 0.0, 0.55, 0.5, 0.0)                              # nadi ke paas scree / nangi chattan
    rock_f = math_("ADD", slope_f, low, clamp=True)
    # canopy: gehre-hare dhabbe gentle slopes pe (door se jungle)
    can = mrange(noise(48.0, 4.0, 0.55), 0.47, 0.60, 0.0, 1.0)
    can = math_("MULTIPLY", can, mrange(rock_f, 0.0, 0.6, 1.0, 0.0))
    can = math_("MULTIPLY", can, mrange(alt, 0.78, 0.98, 1.0, 0.25))
    g2 = mixc(grass_c, (0.03, 0.07, 0.025), can)
    # terrace khet: halke tan patches, sirf gentle + mid altitude
    fld = mrange(noise(210.0, 1.0), 0.585, 0.64, 0.0, 1.0)
    fld = math_("MULTIPLY", fld, mrange(rock_f, 0.0, 0.3, 1.0, 0.0))
    fld = math_("MULTIPLY", fld, mrange(alt, 0.25, 0.45, 0.0, 1.0))
    fld = math_("MULTIPLY", fld, mrange(alt, 0.80, 0.95, 1.0, 0.0))   # choti pe nahi (barf jaisa lagta)
    g2 = mixc(g2, (0.58, 0.50, 0.30), math_("MULTIPLY", fld, 0.75))
    col = mixc(g2, rock_c, rock_f)
    var = mrange(noise(430.0, 1.0), 0.35, 0.65, 0.80, 1.18)
    vm = nt.nodes.new("ShaderNodeVectorMath")
    vm.operation = "SCALE"
    nt.links.new(col, vm.inputs[0])
    nt.links.new(var, vm.inputs["Scale"])
    nt.links.new(vm.outputs["Vector"], b.inputs["Base Color"])
    nt.links.new(mixf(gr.outputs["Color"], rr_.outputs["Color"], rock_f), b.inputs["Roughness"])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = 0.6
    bp.inputs["Distance"].default_value = 0.5
    nt.links.new(mixf(gd.outputs["Color"], rd.outputs["Color"], rock_f), bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    try:
        b.inputs["Specular IOR Level"].default_value = 0.25
    except KeyError:
        pass
    m.use_fake_user = True
    return m


def eiffel_mat(name="eiffel_iron"):
    """Eiffel scale-ghost: garam loha + halki amber emission (dark gorge me padhe), neeche se 'banta hua' wipe: world z > 'eh'
    cut (alpha 0), cut ke neeche 7 m chamakti band. Value nodes 'eh' (world z cut), 'ea' (alpha) shot me key hote hain."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (0.09, 0.075, 0.065, 1.0)
    b.inputs["Roughness"].default_value = 0.6
    b.inputs["Metallic"].default_value = 0.2
    b.inputs["Emission Color"].default_value = (1.0, 0.62, 0.3, 1.0)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(geo.outputs["Position"], sep.inputs["Vector"])
    eh = nt.nodes.new("ShaderNodeValue")
    eh.name = "eh"
    eh.outputs[0].default_value = 1000.0
    ea = nt.nodes.new("ShaderNodeValue")
    ea.name = "ea"
    ea.outputs[0].default_value = 1.0
    d = nt.nodes.new("ShaderNodeMath")
    d.operation = "SUBTRACT"
    nt.links.new(eh.outputs[0], d.inputs[0])
    nt.links.new(sep.outputs["Z"], d.inputs[1])
    vis = nt.nodes.new("ShaderNodeMath")
    vis.operation = "GREATER_THAN"
    vis.inputs[1].default_value = 0.0
    nt.links.new(d.outputs[0], vis.inputs[0])
    al = nt.nodes.new("ShaderNodeMath")
    al.operation = "MULTIPLY"
    nt.links.new(vis.outputs[0], al.inputs[0])
    nt.links.new(ea.outputs[0], al.inputs[1])
    nt.links.new(al.outputs[0], b.inputs["Alpha"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = True
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.0, 7.0
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 1.0, 0.0
    nt.links.new(d.outputs[0], mr.inputs["Value"])
    ed = nt.nodes.new("ShaderNodeMath")
    ed.operation = "MULTIPLY"
    nt.links.new(mr.outputs["Result"], ed.inputs[0])
    nt.links.new(vis.outputs[0], ed.inputs[1])
    em = nt.nodes.new("ShaderNodeMath")
    em.operation = "MULTIPLY_ADD"
    nt.links.new(ed.outputs[0], em.inputs[0])
    em.inputs[1].default_value = 6.0
    em.inputs[2].default_value = 0.015
    nt.links.new(em.outputs[0], b.inputs["Emission Strength"])
    for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
        try:
            setattr(m, attr, val)
        except (AttributeError, TypeError):
            pass
    try:
        m.use_backface_culling = False
    except AttributeError:
        pass
    m.use_fake_user = True
    return m


M_TERR = terrain_mat("gorge_terrain")
M_EIFFEL = eiffel_mat("eiffel_iron")


# ----------------------------------------------------------------------------- terrain
_PX = np.array([-3000, -1600, -1200, -900, -700, -640, -580, -503, -426, -349, -272, -240, -200, -140, -80, -46, 0, 46, 80, 140, 200,
                233, 280, 311, 388, 466, 543, 620, 700, 900, 1200, 1600, 3000], dtype=float)
_PZ = np.array([420, 400, 300, 140, 20, -6, -45, -72, -98, -122, -138, -185, -250, -310, -348, -359, -359, -359, -345, -300, -238,
                -200, -150, -125, -85, -55, -32, -12, 10, 120, 280, 400, 420], dtype=float)


def meander(y):
    return 35.0 * math.sin(y / 260.0) + 18.0 * math.sin(y / 97.0 + 1.3)


def river_w(y):
    return 92.0 + 22.0 * math.sin(y / 180.0 + 0.5)


def _noise(x, y):
    return (0.5 * math.sin(x / 61.0 + 0.4) * math.cos(y / 53.0) + 0.3 * math.sin(x / 23.0 + y / 31.0) * math.cos(y / 19.0 + 1.0)
            + 0.2 * math.sin(x / 9.0 + 2.0) * math.sin(y / 11.0) + 0.6 * math.sin(x / 140.0 + y / 170.0) * math.cos(y / 210.0 + 0.7))


def H(x, y):
    """Gorge height field (m): V-valley across x (river along y, meander), far mountains |x| > 700 aur |y| > 700."""
    xm = x - meander(y)
    base = float(np.interp(xm, _PX, _PZ))
    # valley across-profile thoda y ke saath badle (gorge kabhi tang kabhi chaudi)
    base += 6.0 * math.sin(y / 330.0) * min(1.0, abs(xm) / 200.0)
    rv = min(1.0, max(0.0, (abs(xm) - 40.0) / 160.0))          # river bed flat, kinare ke upar noise
    amp = 4.0 + 46.0 * rv + 0.05 * max(0.0, abs(xm) - 700.0)
    z = base + amp * _noise(x, y)
    # ridged relief (spurs + gullies): 3 tirchhe ridged terms, domain warp se grid nahi banta
    wp = 14.0 * _noise(x * 0.7 + 11.0, y * 0.7 - 5.0)
    rg = 0.0
    for lam, phi, amp_ in ((47.0, 0.35, 1.0), (29.0, 1.9, 0.45), (113.0, 4.1, 1.3)):
        xr = x * math.cos(phi) - y * math.sin(phi)
        yr = x * math.sin(phi) + y * math.cos(phi)
        rg += amp_ * (1.0 - abs(math.sin((xr + wp) / lam))) ** 1.6 * (0.55 + 0.45 * math.sin((yr - wp) / (lam * 1.7) + 1.0))
    z += (5.0 + 14.0 * rv) * rg - 6.0 * rv
    # chhoti gullies / ledges (paas ke shots me relief)
    xr = x * 0.62 - y * 0.78
    z += (0.5 + 1.8 * rv) * (1.0 - abs(math.sin((xr + 0.5 * wp) / 11.0))) ** 2.2 * (0.5 + 0.5 * math.sin((x * 0.78 + y * 0.62) / 14.0))
    # nadi ka channel: bed paani (RIVER_Z+1.6) se neeche (pehle zameen paani ke upar jhaank rahi thi = 'patch'), kinare pe
    # gravel bars (noise se bed kahin kahin paani ke upar), channel ke bahar zameen hamesha paani se upar
    hw = river_w(y) * 0.5
    axm = abs(xm)
    if axm < hw + 14.0:
        u = min(1.0, axm / hw)
        bed = RIVER_Z - 1.5 - 7.0 * (1.0 - u * u) + 3.2 * _noise(x * 1.5 + 7.0, y * 0.7)
        if axm < hw:
            z = min(z, bed)
        else:
            t = (axm - hw) / 14.0
            z = max(min(z, bed + (z - bed) * t), RIVER_Z + 0.9 * t)
    elif axm < 80.0:
        z = max(z, RIVER_Z + 0.9 + 0.15 * (axm - hw - 14.0))
    ay = abs(y)
    if ay > 700.0:
        z += min(520.0, 0.38 * (ay - 700.0)) * (1.0 + 0.25 * math.sin(x / 300.0)) + 60.0 * _noise(x * 0.5, y * 0.5)
    # bridge line ke paas zameen bridge se upar na aaye (abutment hill pe deck zameen se 6-12 m upar)
    if abs(y) < 60.0 and X_W_ABUT - 40.0 <= x <= X_E_ABUT + 40.0:
        z = min(z, -8.0)
    return z


def slope(x, y, d=3.0):
    dx = (H(x + d, y) - H(x - d, y)) / (2 * d)
    dy = (H(x, y + d) - H(x, y - d)) / (2 * d)
    return math.hypot(dx, dy)


def heightfield(name, x0, x1, y0, y1, step, skip_inner=None, split_rock=0.62):
    """Grid mesh z = H(x, y); faces slope ke hisaab se 2 objects (rock steep / scrub) me. skip_inner = (x0,x1,y0,y1) hole."""
    nx = int((x1 - x0) / step) + 1
    ny = int((y1 - y0) / step) + 1
    xs = [x0 + i * step for i in range(nx)]
    ys = [y0 + j * step for j in range(ny)]
    zs = [[H(x, y) for y in ys] for x in xs]
    bms = {"rock": bmesh.new(), "scrub": bmesh.new(), "bank": bmesh.new()}
    vcache = {"rock": {}, "scrub": {}, "bank": {}}

    def vert(k, i, j):
        c = vcache[k]
        if (i, j) not in c:
            c[(i, j)] = bms[k].verts.new((xs[i], ys[j], zs[i][j]))
        return c[(i, j)]
    for i in range(nx - 1):
        for j in range(ny - 1):
            if skip_inner:
                a, b, c_, d = skip_inner
                if a <= xs[i] and xs[i + 1] <= b and c_ <= ys[j] and ys[j + 1] <= d:
                    continue
            dzx = (zs[i + 1][j] - zs[i][j] + zs[i + 1][j + 1] - zs[i][j + 1]) / (2 * step)
            dzy = (zs[i][j + 1] - zs[i][j] + zs[i + 1][j + 1] - zs[i + 1][j]) / (2 * step)
            k = "rock" if math.hypot(dzx, dzy) > split_rock else "scrub"
            if min(zs[i][j], zs[i + 1][j], zs[i][j + 1], zs[i + 1][j + 1]) < RIVER_Z + 9.0:
                k = "bank"
            bms[k].faces.new((vert(k, i, j), vert(k, i + 1, j), vert(k, i + 1, j + 1), vert(k, i, j + 1)))
    out = []
    for k, bm in bms.items():
        if not bm.faces:
            bm.free()
            continue
        o = A._mesh_obj(f"{name}_{k}", bm, M_SAND if k == "bank" else M_TERR, smooth=True)
        o["_nolint"] = 1
        out.append(o)
    return out


def river(name, y0=-1700.0, y1=1700.0, step=6.0, z=RIVER_Z + 1.6, material=None):
    """Paani ki patti meander ke saath (x = meander(y) +- w/2)."""
    bm = bmesh.new()
    rows = []
    y = y0
    while y <= y1 + 1e-6:
        w = river_w(y) + 6.0
        cx = meander(y)
        rows.append([bm.verts.new((cx - w / 2 - 20.0, y, z - 0.4)), bm.verts.new((cx - w / 2, y, z)), bm.verts.new((cx, y, z)),
                     bm.verts.new((cx + w / 2, y, z)), bm.verts.new((cx + w / 2 + 20.0, y, z - 0.4))])
        y += step
    for r0, r1 in zip(rows, rows[1:]):
        for k in range(4):
            bm.faces.new((r0[k], r0[k + 1], r1[k + 1], r1[k]))
    o = A._mesh_obj(name, bm, material, smooth=True)
    o["_nolint"] = 1
    A.noshadow(o)
    return o


def road(name, pts, width=7.0, lift=0.5, material=None):
    """Polyline (x, y) -> terrain pe chipki sadak (segments 10 m me subdivide, z = H + lift)."""
    bm = bmesh.new()
    rows = []
    P = [Vector((x, y, 0)) for x, y in pts]
    for a, b in zip(P, P[1:]):
        d = b - a
        n = max(2, int(d.length / 10.0))
        for k in range(n):
            p = a + d * (k / n)
            t = d.normalized()
            side = Vector((-t.y, t.x, 0)) * width / 2
            rows.append((p + side, p - side))
    rows.append((P[-1] + side, P[-1] - side))
    vs = [(bm.verts.new((l.x, l.y, H(l.x, l.y) + lift)), bm.verts.new((r.x, r.y, H(r.x, r.y) + lift))) for l, r in rows]
    for (l0, r0), (l1, r1) in zip(vs, vs[1:]):
        bm.faces.new((l0, r0, r1, l1))
    o = A._mesh_obj(name, bm, material or M_ASPHALT, smooth=True)
    o["_nolint"] = 1
    return o


def tree_protos(prefix):
    """6 joined tree meshes: 4 chir-pine (trunk + 5 stacked cones, thoda offset/tilt) + 2 broadleaf (chapte leaf blobs);
    instances ke liye (h = 10 m proto, forest me scale 1.2-2.3 = 12-23 m)."""
    protos = []
    for k in range(6):
        rr = random.Random(100 + k)
        h = 10.0
        objs = [cylinder(f"{prefix}_tr{k}", 0.018 * h, h * 0.6, (0, 0, h * 0.3), material=M_TRUNK, verts=7)]
        if k < 4:
            for t in range(5):
                z0 = h * (0.30 + 0.14 * t)
                r = h * (0.27 - 0.042 * t) * rr.uniform(0.85, 1.15)
                objs.append(cone(f"{prefix}_cn{k}{t}", r, 0.0, h * 0.27, (rr.uniform(-0.03, 0.03) * h, rr.uniform(-0.03, 0.03) * h, z0 + h * 0.135),
                                 rot=(math.radians(rr.uniform(-6, 6)), math.radians(rr.uniform(-6, 6)), rr.uniform(0, 3.0)),
                                 material=M_LEAF[(k + t) % len(M_LEAF)], verts=9))
        else:
            for b in range(2):
                a = rr.uniform(0, 6.28)
                tilt = math.radians(rr.uniform(25, 40))
                bl = h * 0.3
                objs.append(cylinder(f"{prefix}_br{k}{b}", 0.03 * h, bl, (math.sin(tilt) * math.cos(a) * bl * 0.5, math.sin(tilt) * math.sin(a) * bl * 0.5,
                                                                        h * 0.45 + math.cos(tilt) * bl * 0.5), rot=(tilt * math.sin(a), -tilt * math.cos(a), 0),
                                    material=M_TRUNK, verts=6))
            for b in range(9):
                a = rr.uniform(0, 6.28)
                d = rr.uniform(0.05, 0.34) * h
                zz = h * rr.uniform(0.5, 0.95)
                s = sphere(f"{prefix}_lf{k}{b}", h * rr.uniform(0.13, 0.21) * (1.15 - 0.4 * (zz / h - 0.5)), (d * math.cos(a), d * math.sin(a), zz),
                           M_LEAF[(k + b) % len(M_LEAF)], seg=8)
                s.scale = (1.0, rr.uniform(0.75, 1.1), rr.uniform(0.45, 0.7))
                s.rotation_euler = (0, 0, rr.uniform(0, 3.0))
                objs.append(s)
        for o in objs[1:]:
            A.apply_mods(o)
        bpy.context.view_layer.update()      # warna matrix_world identity = sab pattiyan tane ke base pe collapse (r1-r4 bug)
        o = L.join(objs, f"{prefix}_proto{k}")
        o["_nolint"] = 1
        o.hide_render = o.hide_viewport = True
        protos.append(o)
    return protos


def boulders(prefix, n=70, seed=9):
    """Nadi me aadhe doobe patthar (instances), rapids ka ehsaas."""
    rr = random.Random(seed)
    proto = sphere(f"{prefix}_proto", 1.0, (0, 0, 0), M_ROCK, seg=10)
    proto.hide_render = proto.hide_viewport = True
    proto["_nolint"] = 1
    out = [proto]
    for i in range(n):
        y = rr.uniform(-900, 900)
        hw = river_w(y) * 0.5
        x = meander(y) + rr.uniform(-hw * 1.05, hw * 1.05)
        s = rr.uniform(1.5, 4.5)
        o = A.inst(proto, f"{prefix}_{i}", (x, y, RIVER_Z + 0.2 + rr.uniform(-1.0, 0.8)),
                   (rr.uniform(0, 3), rr.uniform(0, 3), rr.uniform(0, 3)), (s * rr.uniform(0.8, 1.3), s, s * rr.uniform(0.5, 0.8)))
        o.hide_render = o.hide_viewport = False
        o["_nolint"] = 1
        out.append(o)
    return out


def forest(prefix, protos, n=5000, seed=3, box_=(-1050, 1050, -900, 900)):
    """Terrain pe ped: random spots, slope < 0.55, paani/bridge line ke bahar; linked instances (ek mesh)."""
    rr = random.Random(seed)
    out = []
    x0, x1, y0, y1 = box_
    tries = 0
    while len(out) < n and tries < n * 12:
        tries += 1
        x, y = rr.uniform(x0, x1), rr.uniform(y0, y1)
        z = H(x, y)
        if z < RIVER_Z + 6.0 or slope(x, y) > 0.55:
            continue
        if abs(y) < 16.0 and X_W_ABUT - 30 < x < X_E_ABUT + 30:
            continue
        if abs(x - meander(y)) < 70.0:
            continue
        # density: clusters (jungle ke dhabbe, khule patch), nadi ke paas kam, upar zyada
        cl = _noise(x * 0.9 + 3.0, y * 0.9)
        p = (0.12 + 0.88 * max(0.0, min(1.0, (cl + 0.5) / 1.3))) * (0.45 + 0.55 * min(1.0, (z - RIVER_Z) / 300.0))
        if rr.random() > p:
            continue
        s = rr.uniform(1.4, 2.6)
        o = A.inst(protos[rr.randrange(4) if rr.random() < 0.88 else 4 + rr.randrange(2)], f"{prefix}_{len(out)}", (x, y, z - 0.3), (0, 0, rr.uniform(0, 6.28)), (s, s, s))
        o.hide_render = o.hide_viewport = False
        o["_nolint"] = 1
        out.append(o)
    return out


def village(prefix, spots, seed=5):
    rr = random.Random(seed)
    items_w, items_r = [], []
    for (x, y) in spots:
        z = H(x, y)
        w, d, h = rr.uniform(5, 8), rr.uniform(4, 7), rr.uniform(3.0, 6.0)
        rz = rr.uniform(0, 6.28)
        items_w.append(((x, y, z + h / 2 - 0.5), (w, d, h), rz))
        items_r.append(((x, y, z + h + 0.15 - 0.5), (w + 0.8, d + 0.8, 0.3), rz))
    return [A.multi_box(f"{prefix}_walls", items_w, M_HOUSE), A.multi_box(f"{prefix}_roofs", items_r, M_ROOF)]


# ----------------------------------------------------------------------------- steel helpers
def sweep_box(name, pts, w, h, material, up=Vector((0, 0, 1)), caps=True):
    """Polyline ke saath rectangular box (w across, h along up): continuous bends (chords ke liye)."""
    P = [Vector(p) for p in pts]
    bm = bmesh.new()
    rings = []
    for i, p in enumerate(P):
        t = (P[min(i + 1, len(P) - 1)] - P[max(i - 1, 0)]).normalized()
        n = (up - t * up.dot(t))
        if n.length < 1e-4:
            n = Vector((0, 1, 0))
        n.normalize()
        b = t.cross(n).normalized()
        rings.append([bm.verts.new(p + b * (w / 2) * sb + n * (h / 2) * sn) for sb, sn in ((-1, -1), (1, -1), (1, 1), (-1, 1))])
    for r0, r1 in zip(rings, rings[1:]):
        for k in range(4):
            bm.faces.new((r0[k], r0[(k + 1) % 4], r1[(k + 1) % 4], r1[k]))
    if caps:
        bm.faces.new(list(reversed(rings[0])))
        bm.faces.new(rings[-1])
    return A._mesh_obj(name, bm, material, smooth=False)


def lattice_tower(name, base_c, top_c, bx, by, tx, ty, panel=10.0, leg_r=0.42, web_r=0.17, material=None, segments=1):
    """Tapered 4-leg lattice: base centre (x,y,z), top centre; half-widths base (bx long x, by transverse y), top (tx, ty).
    Panels: horizontal struts 4 faces + X-diagonals 4 faces + internal cross at every 2nd level. segments>1: alag meshes
    z ke hisse (toot-ne wale pier ke liye)."""
    b, t = Vector(base_c), Vector(top_c)
    hgt = t.z - b.z
    n = max(2, int(round(hgt / panel)))
    mat_ = material or M_PAINT

    def corner(k, s):
        """k = 0..3 corner, s = 0..1 height fraction."""
        hx = bx + (tx - bx) * s
        hy = by + (ty - by) * s
        c = b.lerp(t, s)
        sx, sy = ((-1, -1), (1, -1), (1, 1), (-1, 1))[k]
        return Vector((c.x + sx * hx, c.y + sy * hy, c.z))
    segs_all = [[] for _ in range(segments)]
    for i in range(n):
        s0, s1 = i / n, (i + 1) / n
        seg = segs_all[min(segments - 1, int(s0 * segments))]
        for k in range(4):
            seg.append((corner(k, s0), corner(k, s1), leg_r))
        for k in range(4):
            k2 = (k + 1) % 4
            seg.append((corner(k, s1), corner(k2, s1), web_r * 0.9))
            seg.append((corner(k, s0), corner(k2, s1), web_r))
            seg.append((corner(k2, s0), corner(k, s1), web_r))
        if i % 2 == 0:
            seg.append((corner(0, s1), corner(2, s1), web_r * 0.8))
            seg.append((corner(1, s1), corner(3, s1), web_r * 0.8))
    for k in range(4):
        segs_all[0].append((corner(k, 0.0), corner((k + 1) % 4, 0.0), web_r))
    objs = []
    for j, seg in enumerate(segs_all):
        if seg:
            objs.append(multi_cyl(f"{name}_s{j}" if segments > 1 else name, seg, mat_, verts=4, smooth=False))
    return objs


def pier(prefix, x, oy=0.0, fail_segments=1):
    """Approach pier: concrete pedestal (terrain me) + lattice tower + bearing cap. Return dict."""
    zg = H(x, 0.0)
    z_base = zg - 1.0
    h = DECK_BOT - 1.2 - z_base
    bx, by = 4.0 + 0.05 * h, 7.0 + 0.09 * h
    tx, ty = 2.8, 5.6
    out = {"tower": [], "base": [], "cap": [], "h": h, "z_base": z_base, "x": x}
    # pedestal: do concrete blocks (legs ke neeche) + ek chauda footing zameen me
    for sy in (1, -1):
        out["base"].append(box(f"{prefix}_ped{sy}", (bx * 2 + 3.0, 4.0, 6.0), (x, oy + sy * by, z_base - 2.0), M_CONC))
    out["base"].append(box(f"{prefix}_foot", (bx * 2 + 10.0, by * 2 + 10.0, 5.0), (x, oy, z_base - 6.5), M_CONC))
    out["tower"] = lattice_tower(f"{prefix}_tw", (x, oy, z_base + 1.0), (x, oy, DECK_BOT - 1.2), bx, by, tx, ty,
                                 panel=min(11.0, max(7.0, h / 12.0)), segments=fail_segments)
    out["cap"].append(box(f"{prefix}_cap", (tx * 2 + 1.0, ty * 2 + 1.2, 0.5), (x, oy, DECK_BOT - 0.95), M_PAINT_D))
    out["cap"].append(A.multi_box(f"{prefix}_brg", [((x, oy + sy * 4.6, DECK_BOT - 0.45), (1.6, 1.2, 0.5)) for sy in (1, -1)], M_STEEL_RAW))
    return out


def arch_z(x):
    return ARCH_Z0 + ARCH_RISE * (1.0 - (x / ARCH_HALF) ** 2)


def arch_pts(z_off, n=80, x0=-ARCH_HALF, x1=ARCH_HALF):
    """Arch axis + z_off (normal nahi, vertical offset: chords ke liye kaafi)."""
    return [Vector((x0 + (x1 - x0) * i / n, 0.0, arch_z(x0 + (x1 - x0) * i / n) + z_off)) for i in range(n + 1)]


def arch(prefix, oy=0.0, panel=11.0):
    """2 ribs (y = +-RIB_Y), har rib 2 trusses (+-TRUSS_HALF): top/bottom box chords (sweep), verticals + diagonals (Warren),
    rib ke andar lateral struts, ribs ke beech X-bracing top aur bottom chord level pe."""
    objs = {"chords": [], "web": [], "lat": []}
    half = RIB_DEPTH / 2
    # panel stations arc-length pe
    pts = arch_pts(0.0, 400)
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + (b - a).length)
    npan = int(cum[-1] / panel)
    st = []
    for i in range(npan + 1):
        s = cum[-1] * i / npan
        k = int(np.searchsorted(cum, s))
        k = min(max(k, 1), len(pts) - 1)
        u = (s - cum[k - 1]) / max(1e-6, cum[k] - cum[k - 1])
        st.append(pts[k - 1].lerp(pts[k], u).x)
    for ry in (-RIB_Y, RIB_Y):
        for ty in (-TRUSS_HALF, TRUSS_HALF):
            y = oy + ry + ty
            for zo, nm in ((half, "top"), (-half, "bot")):
                p = [Vector((q.x, y, q.z)) for q in arch_pts(zo, 120)]
                objs["chords"].append(sweep_box(f"{prefix}_ch_{nm}{int(ry)}{int(ty * 10)}", p, CHORD_W, CHORD_H, M_PAINT))
            web = []
            for i, x in enumerate(st):
                zt, zb = arch_z(x) + half, arch_z(x) - half
                web.append(((x, y, zb), (x, y, zt), 0.19))
                if i + 1 < len(st):
                    x2 = st[i + 1]
                    if i % 2 == 0:
                        web.append(((x, y, zb), (x2, y, arch_z(x2) + half), 0.17))
                    else:
                        web.append(((x, y, zt), (x2, y, arch_z(x2) - half), 0.17))
            objs["web"].append(multi_cyl(f"{prefix}_web{int(ry)}{int(ty * 10)}", web, M_PAINT, verts=4, smooth=False))
        # rib ke andar: dono trusses ke beech struts + X (top/bottom level)
        lat = []
        for i, x in enumerate(st):
            for zo in (half, -half):
                z = arch_z(x) + zo
                lat.append(((x, oy + ry - TRUSS_HALF, z), (x, oy + ry + TRUSS_HALF, z), 0.14))
            if i + 1 < len(st):
                x2 = st[i + 1]
                for zo in (half, -half):
                    lat.append(((x, oy + ry - TRUSS_HALF, arch_z(x) + zo), (x2, oy + ry + TRUSS_HALF, arch_z(x2) + zo), 0.11))
                    lat.append(((x, oy + ry + TRUSS_HALF, arch_z(x) + zo), (x2, oy + ry - TRUSS_HALF, arch_z(x2) + zo), 0.11))
        objs["lat"].append(multi_cyl(f"{prefix}_rlat{int(ry)}", lat, M_PAINT_D, verts=4, smooth=False))
    # ribs ke beech (10 m): har panel pe strut + X (top level), bottom level har 2nd panel
    br = []
    yA, yB = oy - RIB_Y + TRUSS_HALF, oy + RIB_Y - TRUSS_HALF
    for i, x in enumerate(st):
        for zo in (half, -half):
            z = arch_z(x) + zo
            br.append(((x, yA, z), (x, yB, z), 0.2))
        if i + 1 < len(st):
            x2 = st[i + 1]
            for zo in ((half,) if i % 2 else (half, -half)):
                br.append(((x, yA, arch_z(x) + zo), (x2, yB, arch_z(x2) + zo), 0.16))
                br.append(((x, yB, arch_z(x) + zo), (x2, yA, arch_z(x2) + zo), 0.16))
    objs["lat"].append(multi_cyl(f"{prefix}_xbrace", br, M_PAINT_D, verts=4, smooth=False))
    objs["stations"] = st
    return objs


def trestle(prefix, x, oy=0.0):
    """Spandrel trestle: arch top chord se deck tak (chhota lattice tower)."""
    z0 = arch_z(x) + RIB_DEPTH / 2 + 0.3
    z1 = DECK_BOT - 1.2
    h = z1 - z0
    if h < 3.0:
        return {"tower": [box(f"{prefix}_blk", (4.0, DECK_W - 2.0, max(0.5, h)), (x, oy, (z0 + z1) / 2), M_PAINT_D)], "cap": []}
    out = {"tower": lattice_tower(f"{prefix}_tw", (x, oy, z0), (x, oy, z1), 2.6 + 0.03 * h, RIB_Y + 0.6, 2.2, RIB_Y, panel=8.0,
                                  leg_r=0.3, web_r=0.13), "cap": []}
    out["cap"].append(box(f"{prefix}_cap", (5.4, 2 * RIB_Y + 2.0, 0.5), (x, oy, DECK_BOT - 0.95), M_PAINT_D))
    return out


def springing(prefix, sgn, oy=0.0):
    """Arch foundation: tiered concrete blocks slope me + pier (lattice) upar deck tak + retaining wall plates."""
    x = sgn * (ARCH_HALF + 14.0)
    zt = ARCH_Z0 - 6.0
    objs = []
    objs.append(box(f"{prefix}_blk0", (34.0, 30.0, 16.0), (x, oy, zt - 8.0), M_CONC))
    objs.append(box(f"{prefix}_blk1", (26.0, 24.0, 10.0), (x + sgn * 10.0, oy, zt + 5.0), M_CONC))
    objs.append(box(f"{prefix}_thrust", (14.0, 2 * RIB_Y + 6.0, 9.0), (sgn * (ARCH_HALF + 2.0), oy, ARCH_Z0 + 1.0), M_CONC_S))
    # retaining wall tiers upar slope me (rock-bolt plates grid)
    plates = []
    for t in range(3):
        wz = zt + 12.0 + t * 9.0
        wx = x + sgn * (16.0 + t * 7.0)
        objs.append(box(f"{prefix}_wall{t}", (3.0, 40.0 - t * 4.0, 9.0), (wx, oy, wz), M_CONC))
        for j in range(-4, 5):
            for k in range(2):
                plates.append(((wx - sgn * 1.6, oy + j * 4.0, wz - 2.0 + k * 4.0), (0.25, 0.7, 0.7)))
    objs.append(A.multi_box(f"{prefix}_plates", plates, M_STEEL_RAW))
    # springing pier: foundation top se deck tak
    pz0 = zt + 0.5
    pier_t = lattice_tower(f"{prefix}_pier", (x, oy, pz0), (x, oy, DECK_BOT - 1.2), 7.0, 12.0, 2.8, 5.6, panel=10.0)
    objs += pier_t
    objs.append(box(f"{prefix}_cap", (6.6, 12.4, 0.5), (x, oy, DECK_BOT - 0.95), M_PAINT_D))
    return objs


def deck(prefix, x0, x1, oy=0.0, lamps=True):
    """Continuous steel girder deck: 2 box girders + top plate + cross girders + bottom bracing + fascia stiffeners;
    upar: concrete track slab (ballastless), rails + rail seats, grating walkways, railings, cable troughs, lamp posts."""
    objs = []
    Lx = x1 - x0
    cx = (x0 + x1) / 2
    for sy in (1, -1):
        objs.append(box(f"{prefix}_gird{sy}", (Lx, 1.6, DECK_D - 0.3), (cx, oy + sy * 4.4, DECK_TOP - DECK_D / 2 - 0.1), M_PAINT))
    objs.append(box(f"{prefix}_top", (Lx, DECK_W, 0.3), (cx, oy, DECK_TOP - 0.15), M_PAINT))
    objs.append(box(f"{prefix}_fascia1", (Lx, 0.12, DECK_D - 0.5), (cx, oy + DECK_W / 2, DECK_TOP - DECK_D / 2 - 0.1), M_PAINT))
    objs.append(box(f"{prefix}_fascia2", (Lx, 0.12, DECK_D - 0.5), (cx, oy - DECK_W / 2, DECK_TOP - DECK_D / 2 - 0.1), M_PAINT))
    objs.append(box(f"{prefix}_botfl", (Lx, DECK_W - 1.0, 0.12), (cx, oy, DECK_BOT + 0.3), M_PAINT_D))
    n = int(Lx / 6.0)
    objs.append(A.multi_box(f"{prefix}_cross", [((x0 + 3.0 + i * 6.0, oy, DECK_TOP - DECK_D / 2 - 0.1), (0.4, DECK_W - 0.3, DECK_D - 0.6)) for i in range(n)], M_PAINT_D))
    stiff = []
    for i in range(int(Lx / 3.0)):
        x = x0 + 1.5 + i * 3.0
        for sy in (1, -1):
            stiff.append(((x, oy + sy * (DECK_W / 2 + 0.1), DECK_TOP - DECK_D / 2 - 0.1), (0.22, 0.14, DECK_D - 0.55)))
    objs.append(A.multi_box(f"{prefix}_stiff", stiff, M_PAINT))
    brace = []
    for i in range(n):
        x = x0 + 3.0 + i * 6.0
        brace.append(((x, oy + 4.0, DECK_BOT + 0.5), (x + 6.0, oy - 4.0, DECK_BOT + 0.5), 0.11))
        brace.append(((x, oy - 4.0, DECK_BOT + 0.5), (x + 6.0, oy + 4.0, DECK_BOT + 0.5), 0.11))
    objs.append(multi_cyl(f"{prefix}_brace", brace, M_PAINT_D, verts=4, smooth=False))
    # deck top: track slab + rails + seats, grating walkways, kerbs
    objs.append(box(f"{prefix}_slab", (Lx, 4.6, 0.28), (cx, oy, DECK_TOP + 0.14), M_CONC_S))
    objs += R.rails(f"{prefix}_rl", x0, x1, oy, R.G_BG, z_top=0.0)
    seats = []
    for i in range(int(Lx / 0.65)):
        x = x0 + 0.3 + i * 0.65
        for yc in (oy + R.G_BG / 2 + 0.036, oy - R.G_BG / 2 - 0.036):
            seats.append(((x, yc, DECK_TOP + 0.28 - 0.172 + 0.0), (0.28, 0.32, 0.06)))
    objs.append(A.multi_box(f"{prefix}_seats", seats, R.M_UNDER))
    for sy in (1, -1):
        objs.append(box(f"{prefix}_walk{sy}", (Lx, (DECK_W - 4.6) / 2 - 0.3, 0.06), (cx, oy + sy * (2.3 + (DECK_W - 4.6) / 4), DECK_TOP + 0.03), M_GRATE))
        objs.append(box(f"{prefix}_kerb{sy}", (Lx, 0.25, 0.3), (cx, oy + sy * (DECK_W / 2 - 0.12), DECK_TOP + 0.15), M_PAINT))
        objs.append(box(f"{prefix}_trough{sy}", (Lx, 0.5, 0.35), (cx, oy + sy * (DECK_W / 2 - 0.55), DECK_TOP + 0.2), M_PAINT_D))
    # railings (posts + 3 rails) both edges
    posts, rails_ = [], []
    for sy in (1, -1):
        y = oy + sy * (DECK_W / 2 - 0.1)
        for i in range(int(Lx / 2.0) + 1):
            posts.append(((x0 + i * 2.0, y, DECK_TOP + 0.95), (0.07, 0.07, 1.3)))
        for z in (DECK_TOP + 0.6, DECK_TOP + 1.05, DECK_TOP + 1.55):
            rails_.append(((x0, y, z), (x1, y, z), 0.03))
    objs.append(A.multi_box(f"{prefix}_posts", posts, M_RAILING))
    objs.append(multi_cyl(f"{prefix}_rails3", rails_, M_RAILING, verts=6))
    if lamps:
        lp, heads = [], []
        for i in range(int(Lx / 30.0)):
            x = x0 + 15.0 + i * 30.0
            lp.append(((x, oy + DECK_W / 2 - 0.5, DECK_TOP + 2.0), (0.14, 0.14, 3.2)))
            heads.append(((x, oy + DECK_W / 2 - 0.8, DECK_TOP + 3.55), (0.45, 0.9, 0.16)))
        objs.append(A.multi_box(f"{prefix}_lampposts", lp, M_RAILING))
        objs.append(A.multi_box(f"{prefix}_lampheads", heads, M_LAMP))
    return objs


def ohe_gantries(prefix, x0, x1, oy=0.0, pitch=55.0):
    """Portal gantries (lattice masts dono taraf + lattice beam) + messenger/contact wire + droppers + registration arm."""
    xs = [x0 + 20.0 + i * pitch for i in range(int((x1 - x0 - 40.0) / pitch) + 1)]
    masts, beams = [], []
    hm = 9.2
    for x in xs:
        for sy in (1, -1):
            yb = oy + sy * (DECK_W / 2 - 1.1)
            c0, c1 = (x - 0.35, yb - 0.35), (x + 0.35, yb + 0.35)
            for (ax, ay) in ((c0[0], c0[1]), (c1[0], c0[1]), (c1[0], c1[1]), (c0[0], c1[1])):
                masts.append(((ax, ay, DECK_TOP), (ax, ay, DECK_TOP + hm), 0.06))
            for k in range(8):
                z = DECK_TOP + 1.0 + k * 1.05
                masts.append(((c0[0], c0[1], z), (c1[0], c1[1], z + 1.05), 0.03))
                masts.append(((c1[0], c0[1], z), (c0[0], c1[1], z + 1.05), 0.03))
                masts.append(((c0[0], c0[1], z), (c1[0], c0[1], z), 0.03))
                masts.append(((c0[0], c1[1], z), (c1[0], c1[1], z), 0.03))
        y0b, y1b = oy - (DECK_W / 2 - 1.1), oy + (DECK_W / 2 - 1.1)
        for dz in (0.0, 0.8):
            beams.append(((x, y0b, DECK_TOP + hm - dz), (x, y1b, DECK_TOP + hm - dz), 0.06))
        for k in range(int((y1b - y0b) / 1.2)):
            yy = y0b + k * 1.2
            beams.append(((x, yy, DECK_TOP + hm), (x, yy + 1.2, DECK_TOP + hm - 0.8), 0.03))
        # registration: drop tube + arm to contact wire
        beams.append(((x, oy + 0.9, DECK_TOP + hm - 0.8), (x, oy + 0.3, WIRE_Z + 0.9), 0.04))
        beams.append(((x, oy + 0.3, WIRE_Z + 0.9), (x, oy, WIRE_Z), 0.03))
    objs = [multi_cyl(f"{prefix}_masts", masts, R.M_OHE, verts=6), multi_cyl(f"{prefix}_beams", beams, R.M_OHE, verts=6)]
    wires = [((x0, oy, WIRE_Z), (x1, oy, WIRE_Z), 0.012)]
    for xa, xb in zip(xs, xs[1:]):
        n = 10
        pts = [(xa + (xb - xa) * k / n, oy, WIRE_Z + 1.3 - 0.75 * math.sin(math.pi * k / n)) for k in range(n + 1)]
        for p, q in zip(pts, pts[1:]):
            wires.append((p, q, 0.012))
        for p in pts[1:-1]:
            wires.append((p, (p[0], oy, WIRE_Z), 0.006))
    objs.append(multi_cyl(f"{prefix}_wires", wires, M_CABLE, verts=5))
    for o in objs:
        A.noshadow(o)
    return objs


def portal(prefix, x, sgn, oy=0.0):
    """Tunnel portal: concrete face + dark bore (track andar jaata hai)."""
    objs = [box(f"{prefix}_face", (6.0, 22.0, 14.0), (x + sgn * 3.0, oy, 4.0), M_PORTAL),
            box(f"{prefix}_bore", (40.0, 9.0, 8.0), (x + sgn * 23.0, oy, 3.5), M_BLACK),
            box(f"{prefix}_wing1", (10.0, 3.0, 10.0), (x + sgn * 5.0, oy + 11.0, 2.0), M_PORTAL),
            box(f"{prefix}_wing2", (10.0, 3.0, 10.0), (x + sgn * 5.0, oy - 11.0, 2.0), M_PORTAL)]
    return objs


def eiffel(prefix, loc, height=330.0):
    """Sketchfab CC-BY 'Eiffel Tower' (Johnson Martin) -> ek joined silhouette object (iron material), base loc pe, height m."""
    d = MODELS / "eiffel_tower"
    f = next(iter(sorted(d.glob("*.gltf"))), None) or next(iter(sorted(d.glob("*.glb"))), None)
    if f is None:
        print("[chenab] eiffel model nahi mila", flush=True)
        return None
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(f), merge_vertices=True)
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH"]
    for o in meshes:
        mw = o.matrix_world.copy()
        o.parent = None
        o.matrix_world = mw
        A.apply_mods(o)
    for o in new:
        if o.type != "MESH":
            bpy.data.objects.remove(o)
    bpy.context.view_layer.update()
    # bake world transform into mesh so join is clean
    for o in meshes:
        o.data.transform(o.matrix_world)
        o.matrix_world = Matrix.Identity(4)
    tower = L.join(meshes, f"{prefix}_eiffel") if len(meshes) > 1 else meshes[0]
    tower.name = f"{prefix}_eiffel"
    for i in range(len(tower.data.materials)):
        tower.data.materials[i] = M_EIFFEL
    if not tower.data.materials:
        tower.data.materials.append(M_EIFFEL)
    bpy.context.view_layer.update()
    lo = min((tower.matrix_world @ Vector(c)).z for c in tower.bound_box)
    hi = max((tower.matrix_world @ Vector(c)).z for c in tower.bound_box)
    s = height / max(1e-6, hi - lo)
    cx = sum((tower.matrix_world @ Vector(c)).x for c in tower.bound_box) / 8
    cy = sum((tower.matrix_world @ Vector(c)).y for c in tower.bound_box) / 8
    L.set_origin(tower, (cx, cy, lo))
    tower.scale = (s, s, s)
    tower.location = loc
    tower["_model"] = "eiffel_tower"
    tower["_nolint"] = 1
    return tower


def coach_interior(prefix, x, oy=0.0, length=9.0):
    """Vande Bharat jaisa chair-car ka hissa (shot 7 POV): floor, deewar + badi khidki (-y side), seats 2+2, ceiling light, rack."""
    objs = []
    w = 3.1
    z0 = 1.0
    objs.append(box(f"{prefix}_floor", (length, w, 0.08), (x, oy, z0), M_INT_FLOOR))
    objs.append(box(f"{prefix}_ceil", (length, w, 0.08), (x, oy, z0 + 2.3), M_INT_WALL))
    objs.append(box(f"{prefix}_wallp", (length, 0.08, 2.3), (x, oy + w / 2, z0 + 1.15), M_INT_WALL))      # +y wall solid
    # -y wall: upar/neeche panel + window pillars, beech me glass
    objs.append(box(f"{prefix}_walln_lo", (length, 0.08, 0.85), (x, oy - w / 2, z0 + 0.45), M_INT_WALL))
    objs.append(box(f"{prefix}_walln_hi", (length, 0.08, 0.55), (x, oy - w / 2, z0 + 2.05), M_INT_WALL))
    objs.append(A.multi_box(f"{prefix}_pillars", [((x - length / 2 + 0.3 + k * 1.75, oy - w / 2, z0 + 1.35), (0.14, 0.09, 0.95)) for k in range(int(length / 1.75) + 1)], M_INT_WALL))
    objs.append(box(f"{prefix}_glass", (length, 0.02, 0.95), (x, oy - w / 2, z0 + 1.35), M_INT_GLASS))
    objs.append(box(f"{prefix}_sill", (length, 0.12, 0.04), (x, oy - w / 2 + 0.06, z0 + 0.88), M_INT_WALL))
    objs.append(box(f"{prefix}_light", (length - 0.6, 0.3, 0.03), (x, oy, z0 + 2.25), M_INT_LIGHT))
    objs.append(box(f"{prefix}_rack", (length, 0.5, 0.04), (x, oy - w / 2 + 0.35, z0 + 1.95), M_SEAT_HR))
    seats = {}
    for k in range(int(length / 1.0)):
        sx = x - length / 2 + 0.6 + k * 1.0
        for sy, nm in ((-1, "w"), (1, "a")):
            yy = oy + sy * 0.95
            base = box(f"{prefix}_seat{nm}{k}", (0.5, 0.95, 0.12), (sx, yy, z0 + 0.48), M_SEAT, bevel=0.03)
            back = box(f"{prefix}_back{nm}{k}", (0.12, 0.95, 0.75), (sx - 0.22, yy, z0 + 0.95), M_SEAT, bevel=0.03)
            hr = box(f"{prefix}_hr{nm}{k}", (0.1, 0.9, 0.2), (sx - 0.2, yy, z0 + 1.36), M_SEAT_HR, bevel=0.03)
            objs += [base, back, hr]
            seats[(nm, k)] = base
    return objs, seats


# ----------------------------------------------------------------------------- scene cache rebind
_MATVARS = {k: v.name for k, v in list(globals().items()) if k.startswith("M_") and isinstance(v, bpy.types.Material)}
for _m in list(bpy.data.materials):
    _m.use_fake_user = True


def rebind():
    for k, nm in _MATVARS.items():
        m = bpy.data.materials.get(nm)
        if m is not None:
            globals()[k] = m
