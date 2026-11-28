"""Vande Bharat (generic saffron-grey semi high-speed EMU, koi IR logo/number nahi).
Episode: `L.setup()` ke BAAD `import rail as R; from rail import *; import vb as VB`. Scene cache load ke baad `R.rebind(); VB.rebind()`.
Train +x aage; `VB.vande_bharat(name, n)` -> Part (prop), P["wheels"], P["panto"], P["x_nose"]=VB_L, P["x_tail"].
"""
import math
import sys

import bmesh  # noqa: E402
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bpy  # noqa: E402
import lib as L  # noqa: E402
import assets as A  # noqa: E402
from assets import M, Part, empty  # noqa: E402
from lib import box, sphere, mat  # noqa: E402
import rail as R  # noqa: E402
from rail import *  # noqa: E402,F401,F403

# ----------------------------------------------------------------------------- dimensions
VB_W, VB_FLOOR, VB_TOP, VB_L = 3.24, 1.0, 4.10, 24.0
WR_VB = 0.46
VB_NOSE = 4.8                           # nose loft ki lambai (tip se straight body tak)

# ----------------------------------------------------------------------------- materials
M_VB_OR = M("paint", (0.88, 0.25, 0.05))        # saffron-laal (ref: orange VB), peela nahi
M_VB_BAND = M("paint", (0.11, 0.11, 0.12))     # khidki band: matte dark paint
M_VB_LAMP = mat("vb_lamp", (1.0, 0.97, 0.9), rough=0.2, emit=7.0, emit_color=(1.0, 0.95, 0.85))
M_VB_GR = M("paint", (0.40, 0.42, 0.45))
M_VB_LG = M("paint", (0.78, 0.79, 0.80))
M_VB_DK = M("paint", (0.10, 0.10, 0.11))
M_VB_GLASS = mat("vb_glass", (0.03, 0.035, 0.05), rough=0.12, metal=0.35)
M_VB_INT = mat("vb_int", (0.85, 0.83, 0.8), rough=0.85)


# ----------------------------------------------------------------------------- Vande Bharat
VB_ST = [(0.0, 1.20, 1.00, 1.50, 0.38), (0.45, 1.40, 0.98, 1.95, 0.45), (1.0, 1.52, 0.97, 2.45, 0.5), (1.6, 1.58, 0.98, 3.05, 0.5),
         (2.4, 1.61, 1.0, 3.70, 0.5), (3.4, 1.62, 1.0, 4.0, 0.5), (4.8, 1.62, 1.0, 4.10, 0.5)]       # wedge: chaudi neechi chin, ~45 deg windscreen


def vb_stations(step=0.3, d0=0.0, d1=None):
    pts = VB_ST
    d1 = pts[-1][0] if d1 is None else d1
    out = []
    d = d0
    while d <= d1 + 1e-6:
        i = 0
        while i < len(pts) - 2 and pts[i + 1][0] <= d:
            i += 1
        p0, p1, p2, p3 = pts[max(i - 1, 0)], pts[i], pts[i + 1], pts[min(i + 2, len(pts) - 1)]
        t = (d - p1[0]) / (p2[0] - p1[0])
        out.append((d, *[R._cr(p0[k], p1[k], p2[k], p3[k], t) for k in range(1, 5)]))
        d += step
    if out[-1][0] < d1 - 1e-6:
        out.append((d1, *pts[-1][1:]))
    return out


_VB_SD = []


def vb_surface_d(y, z, d1=5.0):
    """Nose surface pe (y, z) ka d (tip se doori): pehla station jahan point section ke andar aata hai (stations cache)."""
    global _VB_SD
    if not _VB_SD:
        _VB_SD = vb_stations(0.02, 0.0, 5.0)
    for d, hw, zb, zt, r in _VB_SD:
        if d > d1 + 1e-6:
            break
        if R._rrect_sd(y, z, hw, zb, zt, r) <= 0:
            return d
    return d1


def vb_patch(name, tip, sgn, rows, material, off=0.012, nc=10):
    """Nose surface pe chipka graphic (decal): rows = [(z, y0, y1), ...] upar se neeche; har row nc columns me sample, surface se off aage."""
    bm = bmesh.new()
    grid = []
    for z, y0, y1 in rows:
        row = []
        for k in range(nc + 1):
            y = y0 + (y1 - y0) * k / nc
            d = vb_surface_d(y, z, 5.0)
            row.append(bm.verts.new((tip - sgn * (d - off), y, z)))
        grid.append(row)
    for i in range(len(grid) - 1):
        for k in range(nc):
            bm.faces.new((grid[i][k], grid[i][k + 1], grid[i + 1][k + 1], grid[i + 1][k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    return A._mesh_obj(name, bm, material, smooth=True)


def vb_zt(d):
    return vb_stations(0.01, d, d)[0][3]


def vb_car(P, pre, x0, kind="mid"):
    """Ek dabba x0 (peechla sira) se aage +x, lambai VB_L. kind: cab (nose tip x0+VB_L), mid, tail (nose tip x0 pe)."""
    objs = []
    Lc = VB_L
    hw = VB_W / 2
    if kind == "mid":
        st = [(x0, hw, VB_FLOOR, VB_TOP, 0.5), (x0 + Lc, hw, VB_FLOOR, VB_TOP, 0.5)]
    elif kind == "cab":
        st = sorted([(x0 + Lc - d, h, zb, zt, r) for d, h, zb, zt, r in vb_stations()] + [(x0, hw, VB_FLOOR, VB_TOP, 0.5)], key=lambda q: q[0])
    else:
        st = [(x0 + d, h, zb, zt, r) for d, h, zb, zt, r in vb_stations()] + [(x0 + Lc, hw, VB_FLOOR, VB_TOP, 0.5)]
    objs.append(A.loft(f"{pre}_body", st, M_VB_OR, n=10))
    xa = x0 + (VB_NOSE if kind == "tail" else 0.0)
    xb = x0 + Lc - (VB_NOSE if kind == "cab" else 0.0)
    # livery (ref orange VB): neeche dark-grey skirt, orange, silver waist band (1.5-2.02), kaala window band, upar orange
    objs.append(A.loft(f"{pre}_band", [(xa, hw + 0.008, 2.05, 3.02, 0.03), (xb, hw + 0.008, 2.05, 3.02, 0.03)], M_VB_BAND, n=2))
    objs.append(A.loft(f"{pre}_skirt", [(xa, hw + 0.006, VB_FLOOR - 0.02, 1.28, 0.03), (xb, hw + 0.006, VB_FLOOR - 0.02, 1.28, 0.03)], M_VB_GR, n=2))
    if kind == "mid":
        wst_ = [(xa, hw + 0.007, 1.5, 2.02, 0.03), (xb, hw + 0.007, 1.5, 2.02, 0.03)]
    else:
        tip_ = x0 + Lc if kind == "cab" else x0
        sg_ = 1 if kind == "cab" else -1
        wst_ = sorted([(tip_ - sg_ * d, h + 0.007, 1.5, 2.02, 0.03) for d, h, zb, zt, r in vb_stations(0.2, 1.0, 4.8)]
                      + [((x0 if kind == "cab" else x0 + Lc), hw + 0.007, 1.5, 2.02, 0.03)], key=lambda q: q[0])
    objs.append(A.loft(f"{pre}_waist", wst_, M_VB_LG, n=2))
    frames, doors, dwin, pillars = [], [], [], []
    for d in (xa + 2.3, xb - 2.3):
        for s in (1, -1):
            doors.append(((d, s * (hw + 0.004), 2.05), (1.0, 0.02, 2.05)))
            dwin.append(((d, s * (hw + 0.012), 2.5), (0.6, 0.02, 0.8)))
            frames += frame4(d, s * (hw + 0.012), 2.05, 1.0, 2.05, 0.045, 0.02)
            frames.append(((d + 0.38, s * (hw + 0.02), 1.55), (0.06, 0.012, 0.18)))
    wins = []
    for xw in [xa + 4.6 + i * 1.6 for i in range(int((xb - xa - 9.0) / 1.6) + 1)]:
        for s in (1, -1):
            pillars.append(((xw, s * (hw + 0.012), 2.53), (0.08, 0.012, 0.98)))
            wins.append(((xw + 0.8, s * (hw + 0.016), 2.55), (1.22, 0.012, 0.76)))       # alag-alag glossy khidkiyan (asli VB jaisi)
            frames += frame4(xw + 0.8, s * (hw + 0.02), 2.55, 1.22, 0.76, 0.03, 0.012)
    objs.append(A.multi_box(f"{pre}_wins", wins, M_VB_GLASS))
    objs.append(A.multi_box(f"{pre}_doors", doors, M_VB_OR))
    objs.append(A.multi_box(f"{pre}_dwin", dwin, M_VB_GLASS))
    objs.append(A.multi_box(f"{pre}_frames", frames, M_VB_GR))
    objs.append(A.multi_box(f"{pre}_pillars", pillars, M_VB_DK))
    objs.append(A.multi_box(f"{pre}_ac", [((xr, 0, VB_TOP + 0.1), (2.6, 2.0, 0.26)) for xr in (xa + 7.0, xb - 7.0)], M_VB_GR))
    objs.append(multi_cyl(f"{pre}_rcond", [((xa + 0.4, s * 0.95, VB_TOP + 0.03), (xb - 0.4, s * 0.95, VB_TOP + 0.03), 0.035) for s in (1, -1)], M_VB_GR, verts=8))
    if kind in ("cab", "tail"):
        tip = x0 + Lc if kind == "cab" else x0
        sgn = 1 if kind == "cab" else -1
        # windscreen: kaala surround ring (d 0.95-2.55) + glass ring andar (d 1.1-2.4); ring body ke upar (slope) hi dikhta hai, sides andar
        blk = sorted([(tip - sgn * d, h - 0.08, zt - 0.78, zt + 0.012, 0.45) for d, h, zb, zt, r in vb_stations(0.15, 0.95, 2.2)], key=lambda q: q[0])       # top ~3.55: upar orange brow dikhe
        objs.append(A.loft(f"{pre}_wsb", blk, M_VB_BAND, n=8))
        gls = sorted([(tip - sgn * d, h - 0.25, zt - 0.6, zt + 0.02, 0.12) for d, h, zb, zt, r in vb_stations(0.15, 1.1, 2.08)], key=lambda q: q[0])
        objs.append(A.loft(f"{pre}_ws", gls, M_VB_GLASS, n=6))
        # nose graphics surface pe (patch): kaala panel windscreen ke neeche, kaale wings (lamp pods), grey V chevron, silver lip, LED board
        objs.append(vb_patch(f"{pre}_npan", tip, sgn, [(2.42, -0.86, 0.86), (2.2, -0.86, 0.86), (1.98, -0.84, 0.84)], M_VB_BAND))
        for s in (1, -1):
            objs.append(vb_patch(f"{pre}_wing{s}", tip, sgn, [(2.34, s * 0.9, s * 1.32), (2.1, s * 0.9, s * 1.34), (1.84, s * 0.95, s * 1.3)], M_VB_BAND, nc=4))
        vrows = [(1.94 - 0.64 * k / 6, -(1.3 - 1.18 * k / 6), (1.3 - 1.18 * k / 6)) for k in range(7)]
        objs.append(vb_patch(f"{pre}_vgrey", tip, sgn, vrows, M_VB_LG))
        objs.append(vb_patch(f"{pre}_lip", tip, sgn, [(1.14, -1.05, 1.05), (1.0, -1.0, 1.0)], M_VB_LG))
        objs.append(vb_patch(f"{pre}_led", tip, sgn, [(3.74, -0.55, 0.55), (3.62, -0.55, 0.55)], M_VB_BAND, nc=4))
        # lamps: brow pe centre headlight, wings pe white + red
        dt = vb_surface_d(0.0, 3.86)
        hl = sphere(f"{pre}_hl0", 0.11, (tip - sgn * (dt - 0.02), 0, 3.86), M_VB_LAMP, seg=12)
        hl.scale = (0.4, 1.0, 0.8)
        objs.append(hl)
        for s in (1, -1):
            dl = vb_surface_d(s * 1.12, 2.14)
            ml = sphere(f"{pre}_mk{s}", 0.075, (tip - sgn * (dl - 0.015), s * 1.12, 2.14), M_VB_LAMP, seg=10)
            ml.scale = (0.5, 1, 1)
            objs.append(ml)
            dl2 = vb_surface_d(s * 1.12, 1.96)
            tl = sphere(f"{pre}_tl{s}", 0.055, (tip - sgn * (dl2 - 0.015), s * 1.12, 1.96), M_TAIL, seg=10)
            tl.scale = (0.5, 1, 1)
            objs.append(tl)
        objs.append(multi_cyl(f"{pre}_wiper", [((tip - sgn * 1.2, s * 0.85, vb_zt(1.2) + 0.03), (tip - sgn * 1.42, s * 0.12, vb_zt(1.42) + 0.03), 0.014) for s in (1, -1)], M_UNDER, verts=6))
        objs.append(multi_cyl(f"{pre}_horns", [((tip - sgn * 3.5, s * 0.55, VB_TOP + 0.1), (tip - sgn * 3.8, s * 0.55, VB_TOP + 0.1), 0.08) for s in (1, -1)], M_VB_DK, verts=10))
        objs.append(box(f"{pre}_cplr", (1.4, 2.3, 0.4), (tip - sgn * 1.0, 0, 0.8), M_VB_DK, bevel=0.06))
        objs.append(A.multi_box(f"{pre}_cabdoor", [((tip - sgn * 6.4, s * (hw + 0.004), 2.1), (0.8, 0.02, 2.0)) for s in (1, -1)], M_VB_OR))
        objs.append(A.multi_box(f"{pre}_cabdf", sum((frame4(tip - sgn * 6.4, s * (hw + 0.012), 2.1, 0.8, 2.0, 0.04, 0.02) for s in (1, -1)), []), M_VB_GR))
        objs.append(A.multi_box(f"{pre}_cabwin", [((tip - sgn * 5.2, s * (hw + 0.012), 2.6), (0.7, 0.02, 0.7)) for s in (1, -1)], M_VB_GLASS))
        objs.append(box(f"{pre}_cabwall", (0.06, VB_W - 0.2, 2.9), (tip - sgn * 4.6, 0, 2.5), M_VB_INT))
        objs.append(box(f"{pre}_desk", (1.0, 2.2, 0.5), (tip - sgn * 2.4, 0, 1.85), M_VB_DK, bevel=0.03))
    objs.append(box(f"{pre}_under", (Lc - 2.0, 2.6, 0.45), (x0 + Lc / 2, 0, VB_FLOOR - 0.25), M_UNDER))
    eqs = (x0 + Lc - 10.0, x0 + 4.0) if kind == "cab" else ((x0 + 10.0, x0 + Lc - 4.0) if kind == "tail" else (x0 + 5.0, x0 + Lc - 5.0))
    objs.append(A.multi_box(f"{pre}_eq", [((xe, 0, VB_FLOOR - 0.32), (3.0, 2.9, 0.55)) for xe in eqs]
                            + [((xe + dx, s * 1.455, VB_FLOOR - 0.32), (0.03, 0.02, 0.45)) for xe in eqs for dx in (-1.0, -0.5, 0.0, 0.5, 1.0) for s in (1, -1)], M_UNDER))
    if kind != "tail":
        objs.append(box(f"{pre}_gang", (0.6, 2.4, 2.6), (x0 - 0.1, 0, 2.3), M_BELLOW, bevel=0.1))
    for o in objs:
        P.add(o)
    wheels = []
    bx = (x0 + 3.0, x0 + Lc - 3.0) if kind == "mid" else ((x0 + 3.0, x0 + Lc - VB_NOSE - 2.0) if kind == "cab" else (x0 + VB_NOSE + 2.0, x0 + Lc - 3.0))
    for i, bxx in enumerate(bx):
        r, bo, ws = bogie(f"{pre}_bg{i}", P.root, bxx, G_BG, WR_VB, wb=2.6)
        P["all"] += [r] + bo + ws
        wheels += ws
    return objs, wheels


def vande_bharat(name, n=8):
    """Part kind prop; nose tip local x = VB_L (aage +x), peeche -x (tail cab)."""
    P = Part(name, kind="prop")
    P["wheels"] = []
    x = 0.0
    o, w = vb_car(P, f"{name}_c0", x, "cab")
    P["wheels"] += w
    for i in range(1, n - 1):
        x -= VB_L + 0.5
        o, w = vb_car(P, f"{name}_c{i}", x, "mid")
        P["wheels"] += w
        if i in (1, n - 3):
            pantograph(P, f"{name}_c{i}", x + 12.0, z_base=VB_TOP)
    x -= VB_L + 0.5
    o, w = vb_car(P, f"{name}_c{n - 1}", x, "tail")
    P["wheels"] += w
    P["x_tail"] = x
    P["x_nose"] = VB_L
    th = panto_theta(VB_TOP, WIRE_Z)
    for pan in P.get("panto", []):
        pan["piv"].rotation_euler = (0, math.radians(90 - th), 0)
        pan["piv2"].rotation_euler = (0, -2 * math.radians(90 - th), 0)
        pan["hd"].rotation_euler = (0, math.radians(90 - th), 0)
    return P


# ----------------------------------------------------------------------------- scene cache rebind
_MATVARS = {k: v.name for k, v in list(globals().items()) if k.startswith("M_VB") and isinstance(v, bpy.types.Material)}
for _m in list(bpy.data.materials):
    _m.use_fake_user = True


def rebind():
    """Scene cache load ke baad module ke material globals wapas bpy.data.materials se."""
    for k, nm in _MATVARS.items():
        m = bpy.data.materials.get(nm)
        if m is not None:
            globals()[k] = m
