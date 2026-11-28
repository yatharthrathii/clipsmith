"""Rail/station helpers: rail profile track + ballast + OHE, wheel/bogie, loft2/frame4,
pantograph, clone_part, move_x/wheel_spin/accel_profile, platform/canopy, signal gantry, crowd protos, facade city, hud bar.
Episode: `import rail as R` (L.setup() ke baad). Materials module-level: scene cache load ke baad `R.rebind()` chalao."""
import math
import random
import sys

import bmesh  # noqa: E402
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bpy  # noqa: E402
import lib as L  # noqa: E402
import assets as A  # noqa: E402
from assets import M, Part, area_light, empty, tag  # noqa: E402
from lib import FPS, Matrix, Vector, box, cylinder, cone, ease, key_hide, key_loc, key_rot, key_scale, mat, plane, set_time, sphere  # noqa: E402

scene = L.scene
KEYED = []


G_BG, G_SG = 1.676, 1.435          # broad / standard gauge (m)
RAIL_H = 0.172                     # UIC60-ish height; rail top z = 0
WR_BT, WR_LC = 0.43, 0.46          # wheel radius bullet / local
WOFF = 0.05                        # wheel flange face = gauge/2 - WOFF (tread rail ke upar)
BT_W, BT_FLOOR, BT_TOP = 3.35, 0.95, 3.65
LC_W, LC_FLOOR, LC_TOP = 3.66, 1.05, 4.05
PLAT_Z = 0.90
PLAT_TOP = PLAT_Z + 0.03
WIRE_Z = 5.5
RNG = random.Random(12)


# ----------------------------------------------------------------------------- material helpers
def keyed(m):
    KEYED.append(m)
    return m


def blended(m, alpha, backface=False):
    L.bsdf(m).inputs["Alpha"].default_value = alpha
    for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND"), ("show_transparent_back", backface),
                      ("use_backface_culling", not backface)):
        try:
            setattr(m, attr, val)
        except (AttributeError, TypeError):
            pass
    return m


def _math(nt, op, a, b_=None, c_=None, clamp=False):
    n = nt.nodes.new("ShaderNodeMath")
    n.operation = op
    n.use_clamp = clamp
    for idx, x in enumerate((a, b_, c_)):
        if x is None:
            continue
        if isinstance(x, (int, float)):
            n.inputs[idx].default_value = x
        else:
            nt.links.new(x, n.inputs[idx])
    return n.outputs[0]


def ballast_mat(name):
    """Gitti: Voronoi cells (patthar) + noise colour + strong bump. Koi texture file nahi."""
    m = mat(name, (0.46, 0.44, 0.42), rough=0.95)
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = "F1"
    vor.inputs["Scale"].default_value = 14.0
    vor.inputs["Randomness"].default_value = 0.9
    nt.links.new(tc.outputs["Object"], vor.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 9.0
    nz.inputs["Detail"].default_value = 6.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    cr = nt.nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.3
    cr.color_ramp.elements[0].color = (0.2, 0.18, 0.17, 1)
    cr.color_ramp.elements[1].position = 0.75
    cr.color_ramp.elements[1].color = (0.55, 0.52, 0.48, 1)
    nt.links.new(nz.outputs["Fac"], cr.inputs["Fac"])
    nt.links.new(cr.outputs["Color"], b.inputs["Base Color"])
    inv = _math(nt, "SUBTRACT", 1.0, vor.outputs["Distance"])
    h = _math(nt, "MULTIPLY_ADD", inv, 1.0, nz.outputs["Fac"])
    bu = nt.nodes.new("ShaderNodeBump")
    bu.inputs["Strength"].default_value = 0.9
    bu.inputs["Distance"].default_value = 0.08
    nt.links.new(h, bu.inputs["Height"])
    nt.links.new(bu.outputs["Normal"], b.inputs["Normal"])
    return m


def sea_mat(name):
    m = mat(name, (0.03, 0.12, 0.16), rough=0.06, metal=0.0)
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.08
    nz.inputs["Detail"].default_value = 8.0
    nz.inputs["Roughness"].default_value = 0.55
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    bu = nt.nodes.new("ShaderNodeBump")
    bu.inputs["Strength"].default_value = 0.35
    bu.inputs["Distance"].default_value = 0.6
    nt.links.new(nz.outputs["Fac"], bu.inputs["Height"])
    nt.links.new(bu.outputs["Normal"], b.inputs["Normal"])
    try:
        b.inputs["Coat Weight"].default_value = 0.6
    except KeyError:
        pass
    return m


def corrugated(m, pitch=0.08, depth=0.35, axis="X"):
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    sn = _math(nt, "SINE", _math(nt, "MULTIPLY", sep.outputs[axis], 2 * math.pi / pitch))
    bu = nt.nodes.new("ShaderNodeBump")
    bu.inputs["Strength"].default_value = depth
    bu.inputs["Distance"].default_value = 0.01
    nt.links.new(sn, bu.inputs["Height"])
    nt.links.new(bu.outputs["Normal"], b.inputs["Normal"])
    return m


def facade_mat(name, color, px=3.0, pz=3.2, wx=(0.22, 0.72), wz=(0.28, 0.78), glass=(0.06, 0.08, 0.1), lit=0.0, rough=0.85):
    """Imaarat ka facade: Object coords me window grid (fract x/px, z/pz) -> glass rect vs deewar; sill/band bump.
    Checker nahi (r1 me checkerboard lagta tha)."""
    m = mat(name, color, rough=rough)
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc.outputs["Object"], sep.inputs[0])
    u = _math(nt, "ADD", sep.outputs["X"], sep.outputs["Y"])
    fu = _math(nt, "FRACT", _math(nt, "DIVIDE", u, px))
    fz = _math(nt, "FRACT", _math(nt, "DIVIDE", sep.outputs["Z"], pz))
    inu = _math(nt, "MULTIPLY", _math(nt, "GREATER_THAN", fu, wx[0]), _math(nt, "LESS_THAN", fu, wx[1]))
    inz = _math(nt, "MULTIPLY", _math(nt, "GREATER_THAN", fz, wz[0]), _math(nt, "LESS_THAN", fz, wz[1]))
    win = _math(nt, "MULTIPLY", inu, inz)
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.5
    nz.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    wallc = nt.nodes.new("ShaderNodeMix")
    wallc.data_type = "RGBA"
    wallc.inputs[6].default_value = (*color, 1.0)
    wallc.inputs[7].default_value = (color[0] * 0.75, color[1] * 0.75, color[2] * 0.75, 1.0)
    nt.links.new(nz.outputs["Fac"], wallc.inputs["Factor"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    nt.links.new(wallc.outputs[2], mx.inputs[6])
    mx.inputs[7].default_value = (*glass, 1.0)
    nt.links.new(win, mx.inputs["Factor"])
    nt.links.new(mx.outputs[2], b.inputs["Base Color"])
    rg = nt.nodes.new("ShaderNodeMix")
    nt.links.new(win, rg.inputs["Factor"])
    rg.inputs[2].default_value = rough
    rg.inputs[3].default_value = 0.15
    nt.links.new(rg.outputs[0], b.inputs["Roughness"])
    band = _math(nt, "LESS_THAN", fz, 0.08)
    hgt = _math(nt, "SUBTRACT", _math(nt, "MULTIPLY", band, 0.5), win)
    bu = nt.nodes.new("ShaderNodeBump")
    bu.inputs["Strength"].default_value = 0.6
    bu.inputs["Distance"].default_value = 0.12
    nt.links.new(hgt, bu.inputs["Height"])
    nt.links.new(bu.outputs["Normal"], b.inputs["Normal"])
    if lit:
        sn = nt.nodes.new("ShaderNodeVectorMath")
        sn.operation = "SNAP"
        sn.inputs[1].default_value = (px, px, pz)
        nt.links.new(tc.outputs["Object"], sn.inputs[0])
        wn = nt.nodes.new("ShaderNodeTexWhiteNoise")
        wn.noise_dimensions = "3D"
        nt.links.new(sn.outputs["Vector"], wn.inputs["Vector"])
        on = _math(nt, "MULTIPLY", win, _math(nt, "GREATER_THAN", wn.outputs["Value"], 1.0 - lit))
        em = nt.nodes.new("ShaderNodeMix")
        em.data_type = "RGBA"
        em.inputs[6].default_value = (0, 0, 0, 1)
        em.inputs[7].default_value = (1.0, 0.85, 0.6, 1.0)
        nt.links.new(on, em.inputs["Factor"])
        nt.links.new(em.outputs[2], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = 1.5
    return m


M_RAIL = mat("rail", (0.36, 0.30, 0.26), rough=0.6, metal=0.85)
L.detail(M_RAIL, scale=1.5, color_var=0.18, rough_var=0.2, bump=0.15)
M_RAILHEAD = mat("rail_head", (0.8, 0.8, 0.82), rough=0.22, metal=1.0)
M_SLEEPER = M("concrete_smooth", (0.62, 0.6, 0.57))
M_BALLAST = ballast_mat("ballast")
M_GROUND = mat("ground", (0.42, 0.38, 0.32), rough=1.0)
L.detail(M_GROUND, scale=0.08, color_var=0.2, rough_var=0.05, bump=0.3)
M_PLAT = M("concrete")
M_PLAT_SIDE = M("concrete_smooth", (0.5, 0.5, 0.5))
M_YEL = M("yellow")
M_TACT = mat("tactile", (0.85, 0.65, 0.12), rough=0.8)
L.detail(M_TACT, scale=0.05, color_var=0.05, rough_var=0.1, bump=0.4)
M_COL = M("metal_painted", (0.58, 0.6, 0.62))
M_TRUSS = M("metal_painted", (0.5, 0.52, 0.55))
M_ROOF = corrugated(mat("roof_sheet", (0.72, 0.73, 0.74), rough=0.55, metal=0.4), pitch=0.09, depth=0.3, axis="X")
M_ROOF_IN = mat("roof_in", (0.6, 0.6, 0.62), rough=0.8)
M_BT_BODY = M("paint", (0.94, 0.95, 0.96))
M_BT_BAND = M("paint", (0.0, 0.58, 0.78))
M_BT_SKIRT = M("paint", (0.3, 0.32, 0.35))
M_BT_GLASS = mat("bt_glass", (0.03, 0.04, 0.05), rough=0.08, metal=0.5)
M_BT_DOOR = M("paint", (0.86, 0.87, 0.89))
M_BT_INT = mat("bt_int", (0.82, 0.8, 0.76), rough=0.85)
M_BT_SEAT = mat("bt_seat", (0.18, 0.28, 0.42), rough=0.9)
M_LC_UP = M("paint", (0.93, 0.91, 0.87))
M_LC_LOW = M("paint", (0.36, 0.12, 0.56))
M_LC_YEL = M("paint", (0.95, 0.72, 0.1))
M_LC_INT = mat("lc_int", (0.72, 0.72, 0.7), rough=0.9)
M_LC_SEAT = mat("lc_seat", (0.2, 0.22, 0.26), rough=0.9)
M_LC_GLASS = mat("lc_glass", (0.04, 0.05, 0.07), rough=0.3, metal=0.25)
M_UNDER = M("metal_black", (0.6, 0.6, 0.62))
M_WHEEL = M("steel", (0.55, 0.52, 0.5))
M_TREAD = mat("tread", (0.75, 0.75, 0.78), rough=0.25, metal=1.0)
M_BOGIE = M("metal_painted", (0.25, 0.26, 0.28))
M_SPRING = mat("spring", (0.2, 0.2, 0.22), rough=0.5, metal=0.8)
M_RUBBER = M("rubber")
M_BELLOW = corrugated(mat("bellow", (0.07, 0.07, 0.08), rough=0.9), pitch=0.07, depth=0.7, axis="X")
M_LC_RUB = mat("lc_rub", (0.05, 0.05, 0.055), rough=0.75)
M_LC_PUR = M("paint", (0.42, 0.18, 0.6))
M_LAMP = mat("headlamp", (1.0, 0.97, 0.9), rough=0.2, emit=18.0, emit_color=(1.0, 0.95, 0.85))
M_TAIL = mat("taillamp", (0.9, 0.1, 0.05), rough=0.3, emit=6.0, emit_color=(1.0, 0.1, 0.05))
M_SIGN = M("sign", (0.1, 0.1, 0.12))
M_SIGN_TXT = mat("sign_txt", (0.95, 0.95, 0.95), rough=0.5, emit=0.3)
M_FAC = [facade_mat("fac_a", (0.76, 0.7, 0.6)), facade_mat("fac_b", (0.62, 0.64, 0.68), px=3.4, pz=3.4, wx=(0.12, 0.88), wz=(0.3, 0.85), glass=(0.1, 0.14, 0.18)),
         facade_mat("fac_c", (0.82, 0.78, 0.7), px=2.6, pz=3.0, wx=(0.3, 0.7), wz=(0.3, 0.75)), facade_mat("fac_d", (0.55, 0.5, 0.48), px=3.0, pz=3.3, wx=(0.2, 0.8), wz=(0.25, 0.8), glass=(0.08, 0.1, 0.12))]
M_SEA = sea_mat("sea")
M_ROAD = M("asphalt")
M_SAND = mat("promenade", (0.7, 0.66, 0.58), rough=1.0)
M_OHE = M("metal_painted", (0.45, 0.47, 0.5))
M_WIRE = mat("wire", (0.55, 0.4, 0.3), rough=0.4, metal=0.9)
M_INSUL = mat("insulator", (0.45, 0.25, 0.2), rough=0.4)
M_GLOW_C = keyed(mat("glow_c", (0.1, 0.8, 1.0), rough=0.5, emit=4.0, emit_color=(0.2, 0.85, 1.0)))
M_GLOW_R = keyed(mat("glow_r", (1.0, 0.25, 0.15), rough=0.5, emit=4.0, emit_color=(1.0, 0.3, 0.15)))
M_GLOW_W = keyed(mat("glow_w", (1.0, 1.0, 1.0), rough=0.5, emit=3.0, emit_color=(1.0, 1.0, 1.0)))
M_GLOW_Y = keyed(mat("glow_y", (1.0, 0.8, 0.2), rough=0.5, emit=4.0, emit_color=(1.0, 0.8, 0.25)))
M_GAP = blended(mat("gap_m", (1.0, 0.3, 0.15), rough=0.5, emit=2.5, emit_color=(1.0, 0.35, 0.2)), 0.7)
M_HUD_BG = blended(mat("hud_bg", (0.04, 0.045, 0.06), rough=0.9), 0.85)
M_BACK = M("backdrop", (0.035, 0.04, 0.06))
M_LINE_C = keyed(mat("line_c", (0.1, 0.75, 1.0), rough=0.5, emit=2.5, emit_color=(0.15, 0.8, 1.0)))
M_LINE_P = keyed(mat("line_p", (0.75, 0.35, 1.0), rough=0.5, emit=2.5, emit_color=(0.8, 0.4, 1.0)))
SKINS = ((0.55, 0.36, 0.25), (0.42, 0.27, 0.18), (0.68, 0.48, 0.34))
SHIRTS = ((0.85, 0.85, 0.82), (0.25, 0.35, 0.6), (0.7, 0.25, 0.2), (0.3, 0.55, 0.35), (0.9, 0.75, 0.3), (0.4, 0.4, 0.45), (0.8, 0.5, 0.6), (0.2, 0.22, 0.28))
M_CRANE = M("paint", (0.95, 0.6, 0.1))
M_SIGNAL_R = mat("sig_r", (0.6, 0.05, 0.02), rough=0.3, emit=5.0, emit_color=(1.0, 0.12, 0.05))
M_SIGNAL_G = mat("sig_g", (0.05, 0.5, 0.1), rough=0.3, emit=5.0, emit_color=(0.2, 1.0, 0.3))
M_SIGNAL_OFF = mat("sig_off", (0.08, 0.08, 0.08), rough=0.4)
M_PLASTIC_G = M("plastic", (0.2, 0.5, 0.3))
M_WHITE_LINE = M("white_line")


# ----------------------------------------------------------------------------- geometry helpers
def profile_x(name, prof, x0, x1, material, smooth=False):
    """2D (y,z) closed polygon ko x0..x1 extrude (rail, ballast bed, deck)."""
    bm = bmesh.new()
    v0 = [bm.verts.new((x0, y, z)) for y, z in prof]
    v1 = [bm.verts.new((x1, y, z)) for y, z in prof]
    n = len(prof)
    for i in range(n):
        bm.faces.new((v0[i], v0[(i + 1) % n], v1[(i + 1) % n], v1[i]))
    bm.faces.new(list(reversed(v0)))
    bm.faces.new(v1)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return A._mesh_obj(name, bm, material, smooth)


def multi_cyl(name, segs, material, verts=6, smooth=True):
    """Bahut saare cylinders ek mesh me: segs = [(p0, p1, r), ...] (OHE wires, braces, droppers)."""
    bm = bmesh.new()
    for p0, p1, r in segs:
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        Ln = d.length
        if Ln < 1e-5:
            continue
        res = bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r, radius2=r, depth=Ln)
        vs = res["verts"]
        q = d.to_track_quat("Z", "Y")
        mtx = Matrix.Translation((p0 + p1) / 2) @ q.to_matrix().to_4x4()
        bmesh.ops.transform(bm, matrix=mtx, verts=vs)
    return A._mesh_obj(name, bm, material, smooth)


RAIL_PROF = [(-0.075, 0.0), (0.075, 0.0), (0.075, 0.012), (0.014, 0.032), (0.009, 0.112), (0.036, 0.132), (0.036, 0.165),
             (0.022, 0.172), (-0.022, 0.172), (-0.036, 0.165), (-0.036, 0.132), (-0.009, 0.112), (-0.014, 0.032), (-0.075, 0.012)]


def rails(name, x0, x1, y, gauge, z_top=0.0, head=True):
    out = []
    for s, yc in (("l", y + gauge / 2 + 0.036), ("r", y - gauge / 2 - 0.036)):
        prof = [(py + yc, pz + z_top - RAIL_H) for py, pz in RAIL_PROF]
        out.append(profile_x(f"{name}_rail{s}", prof, x0, x1, M_RAIL))
        if head:
            out.append(box(f"{name}_head{s}", (x1 - x0, 0.052, 0.004), ((x0 + x1) / 2, yc, z_top - 0.001), M_RAILHEAD))
    return out


def track(G, name, x0, x1, y, gauge=G_BG, z_top=0.0, ballast=True, sleepers=True, clips=None, head=True, width=4.4):
    """Ek track: ballast bed (trapezoid), PSC sleepers, rails (+ shiny head). clips=(xa,xb): us hisse me baseplate/clips."""
    objs = []
    zb = z_top - RAIL_H - 0.03          # sleeper top
    if ballast:
        prof = [(y - width / 2 - 0.9, z_top - 0.62), (y + width / 2 + 0.9, z_top - 0.62), (y + width / 2, zb - 0.08), (y - width / 2, zb - 0.08)]
        objs.append(profile_x(f"{name}_ballast", prof, x0, x1, M_BALLAST))
        objs.append(box(f"{name}_ballast_mid", (x1 - x0, gauge - 0.5, 0.12), ((x0 + x1) / 2, y, zb - 0.1), M_BALLAST))
    if sleepers:
        n = int((x1 - x0) / 0.6)
        objs.append(A.multi_box(f"{name}_sleepers", [((x0 + 0.3 + i * 0.6, y, zb - 0.1), (0.26, gauge + 0.95, 0.2)) for i in range(n)], M_SLEEPER))
    objs += rails(name, x0, x1, y, gauge, z_top, head)
    if clips:
        xa, xb = clips
        items = []
        for i in range(int((xb - xa) / 0.6) + 1):
            xs = x0 + 0.3 + round((xa + i * 0.6 - x0) / 0.6) * 0.6
            for yc in (y + gauge / 2 + 0.036, y - gauge / 2 - 0.036):
                items.append(((xs, yc, zb + 0.008), (0.17, 0.22, 0.016)))
                for sgn in (1, -1):
                    items.append(((xs, yc + sgn * 0.085, zb + 0.03), (0.07, 0.03, 0.045)))
                    items.append(((xs, yc + sgn * 0.055, zb + 0.045), (0.04, 0.04, 0.03)))
        objs.append(A.multi_box(f"{name}_clips", items, M_UNDER))
    G.add(objs)
    return objs


def ohe(G, name, x0, x1, y_mast, track_ys, pitch=55.0, h=8.2, side=1, wire_z=WIRE_Z, cat_z=WIRE_Z + 1.4):
    """Overhead equipment (sab 4 meshes): masts, cantilevers, messenger (sag) + contact wire + droppers, insulators."""
    xs = [x0 + i * pitch for i in range(int((x1 - x0) / pitch) + 1)]
    masts = []
    for x in xs:
        masts.append(((x, y_mast, h / 2 - 0.6), (0.26, 0.3, h)))
        masts.append(((x, y_mast + side * 0.12, h / 2 - 0.6), (0.34, 0.14, h)))
        masts.append(((x, y_mast, -0.35), (0.9, 0.9, 0.5)))
    arms, wires, ins = [], [], []
    for x in xs:
        for ty in track_ys:
            arms.append(((x, y_mast, cat_z + 0.2), (x, ty - side * 0.35, cat_z + 0.2), 0.035))
            arms.append(((x, y_mast, cat_z + 1.8), (x, ty - side * 0.3, cat_z + 0.25), 0.03))
            arms.append(((x, ty + side * 0.35, wire_z + 1.4), (x, ty + side * 0.35, wire_z - 0.1), 0.025))
            arms.append(((x, ty + side * 0.35, wire_z - 0.05), (x, ty - side * 0.6, wire_z - 0.05), 0.02))
            ins.append(((x, y_mast - side * 0.6, cat_z + 0.2), (x, y_mast - side * 1.0, cat_z + 0.2), 0.07))
    for ty in track_ys:
        for i in range(len(xs) - 1):
            xa, xb = xs[i], xs[i + 1]
            pts = [(xa + (xb - xa) * k / 8, ty, cat_z - 1.25 * math.sin(math.pi * k / 8)) for k in range(9)]
            for k in range(8):
                wires.append((pts[k], pts[k + 1], 0.014))
            wires.append(((xa, ty, wire_z), (xb, ty, wire_z), 0.011))
            for k in range(1, 8):
                wires.append(((pts[k][0], ty, pts[k][2]), (pts[k][0], ty, wire_z), 0.006))
    objs = [A.multi_box(f"{name}_masts", masts, M_OHE), multi_cyl(f"{name}_arms", arms, M_OHE, verts=8),
            multi_cyl(f"{name}_wires", wires, M_WIRE, verts=5), multi_cyl(f"{name}_ins", ins, M_INSUL, verts=8)]
    for o in objs:
        A.noshadow(o)
    G.add(objs)
    return objs


def wheel_rail(name, r, side, parent, loc, flange=0.03):
    """Rail wheel (lathe, tread joined): flange andar ki taraf (track centre), tread bahar. side +1 = +y wheel."""
    f = flange
    prof = [(0.10, 0.0), (0.10, 0.165), (0.19, 0.165), (0.19, 0.12), (r - 0.07, 0.10), (r - 0.07, 0.14), (r - 0.006, 0.14),
            (r, f + 0.01), (r + f, f), (r + f - 0.006, 0.0), (r - 0.07, 0.0), (r - 0.07, 0.045), (0.19, 0.03)]
    o = A.lathe_z(name, prof, M_WHEEL, steps=40)
    tread = cylinder(name + "_tr", r + 0.0005, 0.09, (0, 0, f + 0.056), material=M_TREAD, verts=40)
    o = L.join([o, tread], name)
    o.rotation_euler = (-math.pi / 2 * side, 0, 0)       # local +z -> world +y*side: flange face (t=0) andar, tread bahar
    o.location = loc
    o.parent = parent
    return o


def bogie(name, parent, x, gauge, wr, wb=2.5):
    """Bogie: frame (ek mesh), 4 wheels + 4 axleboxes (alag: gauge slide ke liye)."""
    root = empty(name, (x, 0, wr), parent)
    hw = gauge / 2 + 0.33
    st = []
    for s in (1, -1):
        st.append(box(f"{name}_side{s}", (wb + 1.3, 0.18, 0.36), (0, s * hw, 0.22), M_BOGIE))
    st.append(box(f"{name}_cross", (0.3, hw * 2, 0.3), (0, 0, 0.25), M_BOGIE))
    st.append(box(f"{name}_bolster", (0.9, hw * 2 + 0.2, 0.22), (0, 0, 0.52), M_BOGIE))
    for s in (1, -1):
        for sx in (1, -1):
            st.append(cylinder(f"{name}_spr{s}{sx}", 0.16, 0.34, (sx * 0.9, s * (hw - 0.05), 0.5), material=M_SPRING, verts=12))
    for sx in (1, -1):
        ax = sx * wb / 2
        st.append(cylinder(f"{name}_axle{sx}", 0.085, gauge + 0.5, (ax, 0, 0), rot=(math.pi / 2, 0, 0), material=M_WHEEL, verts=14))
        st.append(box(f"{name}_motor{sx}", (0.7, gauge - 0.5, 0.5), (ax - sx * 0.65, 0, 0.05), M_UNDER))
        st.append(cylinder(f"{name}_disc{sx}", wr * 0.62, 0.11, (ax, 0.4, 0), rot=(math.pi / 2, 0, 0), material=M_TREAD, verts=28))
    st.append(box(f"{name}_pivot", (0.5, 0.5, 0.2), (0, 0, 0.72), M_BOGIE))
    frame = L.join(st, f"{name}_frame")
    frame.parent = root
    wheels = []
    for sx in (1, -1):
        ax = sx * wb / 2
        for s in (1, -1):
            yw = s * (gauge / 2 - WOFF)
            w = wheel_rail(f"{name}_w{sx}{s}", wr, s, root, (ax, yw, 0))
            w["_wheel"] = s
            w["_yo"] = WOFF
            wheels.append(w)
            ab = box(f"{name}_ab{sx}{s}", (0.32, 0.22, 0.34), (ax, s * (hw - 0.02), 0.0), M_BOGIE, bevel=0.03)
            ab.parent = root
            ab["_wheel"] = s
            ab["_yo"] = -(0.33 - 0.02)
            wheels.append(ab)
    return root, [frame], wheels


NOSE_ST = [(0.0, 0.42, 1.02, 1.28, 0.1), (1.0, 0.85, 0.99, 1.5, 0.3), (2.5, 1.22, 0.97, 1.8, 0.45), (4.5, 1.48, 0.95, 2.15, 0.55),
           (7.0, 1.61, 0.95, 2.55, 0.6), (9.5, 1.665, 0.95, 2.92, 0.58), (12.0, 1.675, 0.95, 3.28, 0.55), (14.5, 1.675, 0.95, 3.55, 0.5),
           (16.0, 1.675, 0.95, 3.65, 0.5)]
BT_L_NOSE, BT_L_MID = 26.0, 25.0
NOSE_STRAIGHT = 16.0


def _cr(p0, p1, p2, p3, t):
    return 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t + (-p0 + 3 * p1 - 3 * p2 + p3) * t * t * t)


def nose_stations(step=0.4, d0=0.0, d1=None):
    """NOSE_ST ko Catmull-Rom se smooth interpolate (lumpy loft se bachne ke liye): [(d, hw, zb, zt, r), ...]."""
    pts = NOSE_ST
    d1 = pts[-1][0] if d1 is None else d1
    out = []
    d = d0
    while d <= d1 + 1e-6:
        i = 0
        while i < len(pts) - 2 and pts[i + 1][0] <= d:
            i += 1
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        t = (d - p1[0]) / (p2[0] - p1[0])
        out.append((d, *[_cr(p0[k], p1[k], p2[k], p3[k], t) for k in range(1, 5)]))
        d += step
    if out[-1][0] < d1 - 1e-6:
        out.append((d1, *pts[-1][1:]))
    return out




def _rr2(hw, zb, zt, rt, rb, n=6):
    rt = min(rt, hw * 0.9, (zt - zb) * 0.6)
    rb = min(rb, hw * 0.5, (zt - zb) * 0.3)
    pts = []
    for cy, cz, a0, r in ((hw - rt, zt - rt, 0.0, rt), (-hw + rt, zt - rt, math.pi / 2, rt), (-hw + rb, zb + rb, math.pi, rb), (hw - rb, zb + rb, 1.5 * math.pi, rb)):
        for k in range(n + 1):
            a = a0 + (math.pi / 2) * k / n
            pts.append((cy + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def loft2(name, stations, material, n=6):
    """A.loft jaisa par upar/neeche alag corner radius: stations (x, hw, zb, zt, r_top, r_bot)."""
    bm = bmesh.new()
    rings = [[bm.verts.new((x, y, z)) for y, z in _rr2(hw, zb, zt, rt, rb, n)] for x, hw, zb, zt, rt, rb in stations]
    m = len(rings[0])
    for i in range(len(rings) - 1):
        for j in range(m):
            bm.faces.new((rings[i][j], rings[i][(j + 1) % m], rings[i + 1][(j + 1) % m], rings[i + 1][j]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return A._mesh_obj(name, bm, material, smooth=True)


def frame4(x, y, z, w, h, t, d, axis="y"):
    """Window ke chaar frame strips (multi_box items): axis y = side wall (w along x), axis x = front face (w along y)."""
    if axis == "y":
        return [((x, y, z + h / 2 + t / 2), (w + 2 * t, d, t)), ((x, y, z - h / 2 - t / 2), (w + 2 * t, d, t)),
                ((x + w / 2 + t / 2, y, z), (t, d, h + 2 * t)), ((x - w / 2 - t / 2, y, z), (t, d, h + 2 * t))]
    return [((x, y, z + h / 2 + t / 2), (d, w + 2 * t, t)), ((x, y, z - h / 2 - t / 2), (d, w + 2 * t, t)),
            ((x, y + w / 2 + t / 2, z), (d, t, h + 2 * t)), ((x, y - w / 2 - t / 2, z), (d, t, h + 2 * t))]


def _rrect_sd(y, z, hw, zb, zt, r):
    r = min(r, hw * 0.9, (zt - zb) * 0.45)
    cz = (zt + zb) / 2
    by, bz = hw - r, (zt - zb) / 2 - r
    qy, qz = abs(y) - by, abs(z - cz) - bz
    return math.hypot(max(qy, 0.0), max(qz, 0.0)) + min(max(qy, qz), 0.0) - r


def nose_surface_d(y, z, d1=8.0):
    """Nose surface pe (y, z) ka d (tip se doori): pehla station jahan point section ke andar aata hai."""
    for d, hw, zb, zt, r in nose_stations(0.02, 0.0, d1):
        if _rrect_sd(y, z, hw, zb, zt, r) <= 0:
            return d
    return d1


def nose_zt(d):
    return nose_stations(0.01, d, d)[0][3]



PAN_L = 1.7


def pantograph(P, pre, x, z_base=BT_TOP):
    """Hinge rig: piv (lower arm) -> piv2 (upper arm) -> head (level). theta = arm angle from horizontal (panto_set)."""
    objs = [box(f"{pre}_pbase", (2.4, 2.0, 0.25), (x, 0, z_base + 0.1), M_BT_SKIRT, bevel=0.03),
            A.multi_box(f"{pre}_pins", [((x - 0.9, s * 0.7, z_base + 0.35), (0.16, 0.16, 0.3)) for s in (1, -1)], M_INSUL),
            A.multi_box(f"{pre}_pfair", [((x, s * 1.12, z_base + 0.1), (2.8, 0.26, 0.28)) for s in (1, -1)], M_BT_SKIRT)]
    piv = empty(f"{pre}_ppiv", (x - 0.9, 0, z_base + 0.45), P.root)
    lo = multi_cyl(f"{pre}_plo", [((0, s * 0.45, 0), (0, s * 0.45, PAN_L), 0.055) for s in (1, -1)] + [((0, -0.45, PAN_L * 0.5), (0, 0.45, PAN_L * 0.5), 0.04)], M_OHE, verts=8)
    lo.parent = piv
    piv2 = empty(f"{pre}_ppiv2", (0, 0, PAN_L), piv)
    up = multi_cyl(f"{pre}_pup", [((0, s * 0.2, 0), (0, s * 0.2, PAN_L), 0.045) for s in (1, -1)] + [((0, -0.2, PAN_L * 0.5), (0, 0.2, PAN_L * 0.5), 0.03)], M_OHE, verts=8)
    up.parent = piv2
    hd = empty(f"{pre}_phead", (0, 0, PAN_L), piv2)
    head = A.multi_box(f"{pre}_phd", [((0, 0, 0.0), (0.35, 1.5, 0.05)), ((0, 0, 0.04), (0.06, 1.3, 0.03)), ((-0.25, 0, -0.05), (0.03, 1.2, 0.1)), ((0.25, 0, -0.05), (0.03, 1.2, 0.1))], M_OHE)
    head.parent = hd
    for o in objs:
        P.add(o)
    P.add(lo, parent=piv)
    P.add(up, parent=piv2)
    P.add(head, parent=hd)
    for e in (piv, piv2, hd):
        P["all"].append(e)
    P.setdefault("panto", []).append(dict(piv=piv, piv2=piv2, hd=hd))
    return objs


def panto_set(pan, f, theta_deg):
    psi = math.radians(90.0 - theta_deg)
    key_rot(pan["piv"], f, (0, psi, 0))
    key_rot(pan["piv2"], f, (0, -2 * psi, 0))
    key_rot(pan["hd"], f, (0, psi, 0))


def panto_theta(z_base, z_wire):
    return math.degrees(math.asin(max(0.05, min(0.95, (z_wire - z_base - 0.45 - 0.05) / (2 * PAN_L)))))



def clone_part(P, name, loc, rot_z=0.0):
    """Poora Part linked-copy (same meshes, nayi hierarchy): trains background/doosre groups me."""
    Q = Part(name, loc, (0, 0, math.radians(rot_z)), kind="prop")
    mp = {P.root: Q.root}
    allo = [o for o in P.root.children_recursive]
    for o in allo:
        c = o.copy()
        c.name = f"{name}_{o.name.split('_', 1)[-1]}"
        bpy.context.collection.objects.link(c)
        if c.animation_data:
            c.animation_data_clear()
        mp[o] = c
    for o in allo:
        c = mp[o]
        c.parent = mp.get(o.parent, Q.root)
        c.matrix_parent_inverse = o.matrix_parent_inverse.copy()
        Q["all"].append(c)
        try:
            c["_part"] = name
        except (TypeError, AttributeError):
            pass
    Q["wheels"] = [mp[w] for w in P.get("wheels", []) if w in mp]
    for k in ("x_tail", "x_front"):
        if k in P:
            Q[k] = P[k]
    return Q


def wheel_spin(wheels, f0, f1, dist_fn, r):
    for w in wheels:
        if w.get("_wheel") is None or "_ab" in w.name:
            continue
        s = w["_wheel"]
        for f in range(f0, f1 + 1, 2):
            ang = -dist_fn(f) / r
            w.rotation_euler = (-math.pi / 2 * s, 0, 0)
            w.rotation_euler.rotate_axis("Z", ang * s)
            w.keyframe_insert("rotation_euler", frame=f)
        L.linear(w)


def move_x(P, f0, f1, x0, x1, ease_fn=None, every=1):
    """Root ko x0 -> x1 (local y/z same), ease_fn(u); wheels spin saath. Return x(f)."""
    y, z = P.root.location.y, P.root.location.z
    e = ease_fn or (lambda u: u)

    def xf(f):
        u = min(1.0, max(0.0, (f - f0) / max(1, f1 - f0)))
        return x0 + (x1 - x0) * e(u)
    for f in range(f0, f1 + 1, every):
        P.root.location = (xf(f), y, z)
        P.root.keyframe_insert("location", frame=f)
    P.root.location = (xf(f1), y, z)
    P.root.keyframe_insert("location", frame=f1)
    L.linear(P.root)
    r = WR_BT if P.name.startswith("bt") else WR_LC
    wheel_spin(P["wheels"], f0, f1, lambda f: xf(f) - x0, r)
    return xf


def accel_profile(a, vmax, d_total):
    """Accelerate a (m/s^2) to vmax, cruise, brake a. Return x(t), v(t), t_end, vmax_reached."""
    t_acc = vmax / a
    d_acc = 0.5 * a * t_acc ** 2
    if 2 * d_acc > d_total:
        t_acc = math.sqrt(d_total / a)
        d_acc = 0.5 * a * t_acc ** 2
        vmax = a * t_acc
    d_cruise = d_total - 2 * d_acc
    t_cr = d_cruise / max(vmax, 1e-6)
    t_end = 2 * t_acc + t_cr

    def x(t):
        if t < t_acc:
            return 0.5 * a * t * t
        if t < t_acc + t_cr:
            return d_acc + vmax * (t - t_acc)
        tb = min(t - t_acc - t_cr, t_acc)
        return d_acc + d_cruise + vmax * tb - 0.5 * a * tb * tb

    def v(t):
        if t < t_acc:
            return a * t
        if t < t_acc + t_cr:
            return vmax
        return max(0.0, vmax - a * (t - t_acc - t_cr))
    return x, v, t_end, vmax



# ----------------------------------------------------------------------------- station pieces
def platform(G, name, x0, x1, y0, y1, canopy=True, col_y=None, roof_w=None, z=PLAT_Z):
    objs = []
    w = y1 - y0
    yc = (y0 + y1) / 2
    objs.append(box(f"{name}_slab", (x1 - x0, w, z + 0.6), ((x0 + x1) / 2, yc, (z - 0.6) / 2), M_PLAT_SIDE))
    objs.append(box(f"{name}_top", (x1 - x0, w - 0.1, 0.03), ((x0 + x1) / 2, yc, z + 0.015), M_PLAT))
    edges, yels, tacts = [], [], []
    for ye, s in ((y0, 1), (y1, -1)):
        edges.append((((x0 + x1) / 2, ye + s * 0.3, z + 0.035), (x1 - x0, 0.5, 0.02)))
        yels.append((((x0 + x1) / 2, ye + s * 0.7, z + 0.035), (x1 - x0, 0.12, 0.004)))
        tacts.append((((x0 + x1) / 2, ye + s * 0.95, z + 0.035), (x1 - x0, 0.3, 0.006)))
    objs.append(A.multi_box(f"{name}_edge", edges, M_PLAT_SIDE))
    objs.append(A.multi_box(f"{name}_yel", yels, M_YEL))
    objs.append(A.multi_box(f"{name}_tact", tacts, M_TACT))
    objs.append(box(f"{name}_ramp", (6.0, w, 0.3), (x1 + 3.0, yc, 0.15), M_PLAT_SIDE))
    if canopy:
        cy = yc if col_y is None else col_y
        rw = roof_w or (w + 1.5)
        zr = 5.6
        n = int((x1 - x0) / 10.0)
        cols, truss, braces, signs, signt, bench, bins, fans = [], [], [], [], [], [], [], []
        for i in range(n + 1):
            x = x0 + i * 10.0
            cols.append(((x, cy, (zr + z) / 2), (0.3, 0.3, zr - z)))
            cols.append(((x, cy, z + 0.3), (0.42, 0.42, 0.6)))
            truss.append(((x, cy, zr - 0.5), (0.4, rw * 0.8, 0.25)))
            for s in (1, -1):
                braces.append(((x, cy, zr - 1.7), (x, cy + s * rw * 0.42, zr - 0.55), 0.06))
            if i < n:
                truss.append(((x + 5.0, cy, zr - 0.15), (10.0, 0.14, 0.2)))
        for s in (1, -1):
            r = box(f"{name}_roof{s}", (x1 - x0 + 1.0, rw / 2 + 0.2, 0.06), ((x0 + x1) / 2, cy + s * rw / 4, zr + 0.25), M_ROOF)
            r.rotation_euler = (-s * math.radians(9), 0, 0)
            objs.append(r)
            rin = box(f"{name}_roofin{s}", (x1 - x0 + 1.0, rw / 2 + 0.2, 0.02), ((x0 + x1) / 2, cy + s * rw / 4, zr + 0.2), M_ROOF_IN)
            rin.rotation_euler = (-s * math.radians(9), 0, 0)
            objs.append(rin)
            cols.append((((x0 + x1) / 2, cy + s * (rw / 2 + 0.1), zr - 0.05), (x1 - x0 + 1.0, 0.05, 0.45)))
        cols.append((((x0 + x1) / 2, cy, zr + 0.62), (x1 - x0 + 1.0, 0.3, 0.12)))
        tubes = [((x0 + 5.0 + i * 10.0, cy + s * 1.6, zr - 0.6), (1.2, 0.1, 0.06)) for i in range(n) for s in (1, -1)]
        for i in range(n):
            x = x0 + 5.0 + i * 10.0
            fans.append(((x, cy, zr - 1.0), (0.04, 0.04, 0.7)))
            fans.append(((x, cy, zr - 1.38), (0.24, 0.24, 0.1)))
            fo = A.multi_box(f"{name}_fan{i}", [((0.33 * math.cos(2 * math.pi * k / 3), 0.33 * math.sin(2 * math.pi * k / 3), 0.0), (0.6, 0.12, 0.01), 2 * math.pi * k / 3) for k in range(3)], M_UNDER)
            fo.location = (x, cy, zr - 1.4)
            objs.append(fo)
        for i in range(1, n, 2):
            x = x0 + i * 10.0 + 2.0
            bench += [((x, cy + 0.9, z + 0.45), (1.8, 0.45, 0.06)), ((x, cy + 1.1, z + 0.68), (1.8, 0.06, 0.4)),
                      ((x - 0.8, cy + 0.9, z + 0.21), (0.06, 0.4, 0.42)), ((x + 0.8, cy + 0.9, z + 0.21), (0.06, 0.4, 0.42))]
            bins.append(((x - 2.5, cy - 0.9, z + 0.38), (0.4, 0.4, 0.75)))
        for i in range(0, n, 2):
            x = x0 + i * 10.0 + 5.0
            signs += [((x, cy, zr - 1.9), (1.6, 0.08, 0.5)), ((x, cy, zr - 1.2), (0.03, 0.03, 0.9))]
            signt += [((x, cy + 0.045, zr - 1.9), (1.4, 0.02, 0.26)), ((x, cy - 0.045, zr - 1.9), (1.4, 0.02, 0.26))]
        objs += [A.multi_box(f"{name}_cols", cols, M_COL), A.multi_box(f"{name}_truss", truss, M_TRUSS), multi_cyl(f"{name}_braces", braces, M_TRUSS, verts=6),
                 A.multi_box(f"{name}_tubes", tubes, M_GLOW_W), A.multi_box(f"{name}_fanrods", fans, M_UNDER), A.multi_box(f"{name}_bench", bench, M_COL),
                 A.multi_box(f"{name}_bins", bins, M_PLASTIC_G), A.multi_box(f"{name}_signs", signs, M_SIGN), A.multi_box(f"{name}_signt", signt, M_SIGN_TXT)]
    G.add(objs)
    return objs


def buffer_stop(G, name, x, y):
    objs = [box(f"{name}_blk", (1.2, 2.6, 1.2), (x, y, 0.3), M_PLAT_SIDE, bevel=0.04),
            box(f"{name}_beam", (0.3, 2.2, 0.4), (x + 0.75, y, 0.55), M_UNDER, bevel=0.03),
            multi_cyl(f"{name}_diag", [((x + 0.4, y + s * 0.9, 1.1), (x - 1.2, y + s * 0.9, -0.2), 0.1) for s in (1, -1)], M_UNDER, verts=6),
            box(f"{name}_red", (0.05, 0.8, 0.3), (x + 0.92, y, 0.6), M_SIGNAL_R)]
    G.add(objs)
    return objs


def signal_gantry(G, name, x, y0, y1, ys):
    h = 7.5
    items = [((x, y0, h / 2 - 0.5), (0.35, 0.35, h)), ((x, y1, h / 2 - 0.5), (0.35, 0.35, h)), ((x, (y0 + y1) / 2, h - 0.8), (0.6, abs(y1 - y0) + 0.4, 0.6))]
    for k in range(int(abs(y1 - y0) / 1.2)):
        items.append(((x, min(y0, y1) + 0.6 + k * 1.2, h - 0.8), (0.5, 0.08, 0.5)))
    heads = [((x + 0.2, y, h - 1.9), (0.25, 0.45, 1.3)) for y in ys]
    objs = [A.multi_box(f"{name}_frame", items, M_OHE), A.multi_box(f"{name}_heads", heads, M_SIGN)]
    for i, y in enumerate(ys):
        for k, m in enumerate((M_SIGNAL_OFF, M_SIGNAL_OFF, M_SIGNAL_G if i % 2 == 0 else M_SIGNAL_R)):
            objs.append(cylinder(f"{name}_asp{i}{k}", 0.12, 0.05, (x + 0.34, y, h - 1.5 - k * 0.4), rot=(0, math.pi / 2, 0), material=m, verts=12))
    G.add(objs)
    return objs


def fig_mesh(name, pose="stand"):
    """Stylised figure -> EK mesh object (origin paon ke beech, z=0), hidden proto; crowd = A.inst() copies."""
    i = RNG.randrange(len(SHIRTS))
    F = A.figure(name, pose, shirt=SHIRTS[i], pants=(0.16 + RNG.uniform(0, 0.15), 0.18, 0.24 + RNG.uniform(0, 0.2)),
                 skin=SKINS[RNG.randrange(3)], scale=RNG.uniform(0.92, 1.05))
    F.place((0, 0, 0), 0, settle=False)
    bpy.context.view_layer.update()
    ms = F.meshes()
    o = L.join(ms, name + "_m")
    mw = o.matrix_world.copy()
    o.parent = None
    o.matrix_world = mw
    L.set_origin(o, (0, 0, 0))
    for e in list(F.root.children_recursive) + [F.root]:
        if e.type == "EMPTY":
            bpy.data.objects.remove(e)
    if F in A.PARTS:
        A.PARTS.remove(F)
    o.hide_render = True
    o.hide_viewport = True
    o["_hidden"] = 1
    return o


def crowd_inst(protos, name, loc, rot_z):
    o = A.inst(protos[RNG.randrange(len(protos))], name, loc, (0, 0, math.radians(rot_z)))
    o.hide_render = False
    o.hide_viewport = False
    try:
        del o["_hidden"]
    except KeyError:
        pass
    return o


def city(G, pre, rng, xs, y_base, side, rows=2, big=False):
    """Door ki imaaratein: 4 facade materials ke 4 meshes (multi_box) + paani ki tankiyan."""
    groups = {i: [] for i in range(len(M_FAC))}
    tanks = []
    for r in range(rows):
        for i, x in enumerate(xs):
            w = rng.uniform(14, 30)
            d = rng.uniform(12, 24)
            h = rng.uniform(9, 22) if (not big or r == 0) else rng.uniform(18, 55)
            y = y_base + side * (r * 32 + d / 2 + rng.uniform(0, 6))
            xx = x + rng.uniform(-4, 4)
            groups[rng.randrange(len(M_FAC))].append(((xx, y, h / 2 - 0.6), (w, d, h)))
            if rng.random() < 0.5:
                tanks.append(((xx + rng.uniform(-4, 4), y, h - 0.6 + 1.1), (w * 0.3, d * 0.3, 2.2)))
    objs = [A.multi_box(f"{pre}_f{i}", items, M_FAC[i]) for i, items in groups.items() if items]
    objs.append(A.multi_box(f"{pre}_tanks", tanks, M_PLAT_SIDE))
    G.add(objs)
    return objs



def hud_bar(G, name):
    objs = [box(f"{name}_bg", (0.09, 0.012, 0.62), (0, 0, 0), M_HUD_BG, bevel=0.01)]
    fill = box(f"{name}_fill", (0.05, 0.01, 1.0), (0, 0.004, 0), M_GLOW_C)
    fill = L.set_origin(fill, (0, 0.004, -0.5))
    fill.location = (0, 0.004, -0.27)
    objs.append(fill)
    objs.append(box(f"{name}_m320", (0.11, 0.012, 0.006), (0, 0.005, 0.27), M_GLOW_W))
    objs.append(box(f"{name}_m110", (0.11, 0.012, 0.004), (0, 0.005, -0.27 + 0.54 * 110 / 320), M_GLOW_Y))
    root = empty(name + "_root")
    for o in objs:
        o.parent = root
        A.noshadow(o)
        o["_aux"] = 1
        o["_nolint"] = 1
    root["_aux"] = 1
    G.add(objs + [root])
    return dict(root=root, fill=fill, objs=objs)


def hud_attach(root, lens, dist, fx, fy):
    hh = dist * 18.0 / lens
    hw = hh * 9 / 16
    root.parent = L.cam
    root.matrix_parent_inverse = Matrix.Identity(4)
    root.location = (fx * hw, fy * hh, -dist)
    root.rotation_euler = (0, 0, 0)


def ruler(G, name, x0, x1, y, z, every, m, w=0.25):
    objs = [box(f"{name}_line", (x1 - x0, w, 0.06), ((x0 + x1) / 2, y, z), m),
            A.multi_box(f"{name}_ticks", [((x0 + i * every, y, z + 0.2), (w * 1.2, 3.0, 0.4)) for i in range(int((x1 - x0) / every) + 1)], m)]
    root = empty(name + "_root")
    for o in objs:
        o.parent = root
        A.noshadow(o)
        o["_aux"] = 1
        o["_nolint"] = 1
    root["_aux"] = 1
    G.add(objs + [root])
    return root




# ----------------------------------------------------------------------------- scene cache rebind
_MATVARS = {k: v.name for k, v in list(globals().items()) if isinstance(v, bpy.types.Material)}
_MATLISTS = {k: [m.name for m in v] for k, v in list(globals().items())
             if isinstance(v, list) and v and all(isinstance(m, bpy.types.Material) for m in v)}
_KEYED_NAMES = [m.name for m in KEYED]
for _m in list(bpy.data.materials):
    _m.use_fake_user = True


def rebind():
    """Scene cache load ke baad module ke material globals wapas bpy.data.materials se."""
    global scene
    for k, nm in _MATVARS.items():
        globals()[k] = bpy.data.materials[nm]
    for k, names in _MATLISTS.items():
        globals()[k] = [bpy.data.materials[n] for n in names]
    KEYED[:] = [bpy.data.materials[n] for n in _KEYED_NAMES]
    scene = L.scene
