"""Tower crane builders: lattice mast sections (bolted flanges, ladder, climbing lugs),
climbing cage (platforms, railings, hydraulic cylinder + crossbeam, monorail), hammerhead upper (slewing unit, cabin, tower top,
jib, counter-jib, counterweights, trolley, hook), tie-in collar, luffing crane, construction hoist. Sab procedural, koi brand nahi.

Episode: `import crane as C` (L.setup() ke BAAD). Materials module-level: scene cache load ke baad `C.rebind()`.
Naap (m): mast 2.0 m square (leg centres), section 6.0 m, cage 3.1 m square. +x = jib ki taraf / cage ka khula munh,
-x = counter-jib / hydraulic cylinder. Upper ka origin = mast ke top ka centre.
"""
import math
import random
import sys
from pathlib import Path

import bmesh

sys.path.insert(0, str(Path(__file__).parent))
import bpy  # noqa: E402
import lib as L  # noqa: E402
import assets as A  # noqa: E402
from assets import Part, empty  # noqa: E402
from lib import Matrix, Vector, box, cylinder, mat  # noqa: E402

MW = 2.0            # mast leg centre-centre
LEG = 0.18
SEC_H = 6.0
CW = 3.1            # cage leg centre-centre
CLEG = 0.16
CAGE_BOT = -8.6     # cage ka neeche (upper origin se)
PLAT_UP = -1.6      # upar ka platform (joint J1 ke 1.6 m neeche)
PLAT_LO = -7.75     # neeche ka platform (climb ke baad naye joint ke paas)
LUGS = (1.3, 4.3)   # section-local climbing lug top (3 m pitch)
CYL_X = -1.27       # hydraulic cylinder axis
BEAM_X = -1.19      # climbing crossbeam (lugs pe baithta)
BARREL_BOT = -4.05  # barrel ka neeche (upper origin se)
SEC_X = 4.2         # monorail pe latka naya section (upper origin se x)
SEC_TOP = -0.12     # latke section ka top (upper origin se z)
JIB = 50.0
CJIB = 15.0
RNG = random.Random(20)
_MATS = {}


# ----------------------------------------------------------------------------- mesh builder (ek mesh me bahut saare members)
class MB:
    """Boxes / beams / rods / hex bolts ek hi bmesh me (object count kam). obj() -> smooth + sharp edges."""

    def __init__(self):
        self.bm = bmesh.new()
        self.n = 0

    def _add(self, vs, mtx):
        bmesh.ops.transform(self.bm, matrix=mtx, verts=vs)
        self.n += 1

    def box(self, c, s, rz=0.0, rot=None):
        vs = bmesh.ops.create_cube(self.bm, size=1.0)["verts"]
        r = rot.to_matrix().to_4x4() if rot is not None else Matrix.Rotation(rz, 4, "Z")
        self._add(vs, Matrix.Translation(Vector(c)) @ r @ Matrix.Diagonal((s[0], s[1], s[2], 1.0)))

    def beam(self, p0, p1, w, h=None):
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        if d.length < 1e-5:
            return
        vs = bmesh.ops.create_cube(self.bm, size=1.0)["verts"]
        q = d.to_track_quat("Z", "Y")
        self._add(vs, Matrix.Translation((p0 + p1) / 2) @ q.to_matrix().to_4x4() @ Matrix.Diagonal((w, h or w, d.length, 1.0)))

    def rod(self, p0, p1, r, verts=8, r1=None):
        p0, p1 = Vector(p0), Vector(p1)
        d = p1 - p0
        if d.length < 1e-5:
            return
        vs = bmesh.ops.create_cone(self.bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r, radius2=r if r1 is None else r1,
                                   depth=d.length)["verts"]
        q = d.to_track_quat("Z", "Y")
        self._add(vs, Matrix.Translation((p0 + p1) / 2) @ q.to_matrix().to_4x4())

    def cyl(self, c, r, h, verts=16, axis=(0, 0, 1)):
        a = Vector(axis).normalized() * (h / 2)
        self.rod(Vector(c) - a, Vector(c) + a, r, verts)

    def hexn(self, c, af, h, axis=(0, 0, 1)):
        self.cyl(c, af / (2 * math.cos(math.radians(30))), h, 6, axis)

    def bolt(self, xy, z_top, z_bot, d=0.05, af=0.092):
        """Khada bolt: head z_top ke upar, nut z_bot ke neeche, dono taraf washer."""
        x, y = xy
        self.rod((x, y, z_bot - 0.095), (x, y, z_top + 0.03), d / 2, 10)
        self.cyl((x, y, z_top + 0.005), af * 0.72, 0.01, 14)
        self.hexn((x, y, z_top + 0.03), af, 0.04)
        self.cyl((x, y, z_bot - 0.005), af * 0.72, 0.01, 14)
        self.hexn((x, y, z_bot - 0.035), af, 0.05)

    def railing(self, pts, h=1.1, every=0.95, closed=False, toe=True):
        """pts = farsh ke level pe polyline. Posts + top rail + mid rail (+ toe board)."""
        pts = [Vector(p) for p in pts]
        if closed:
            pts = pts + [pts[0]]
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            ln = (b - a).length
            n = max(1, int(round(ln / every)))
            for k in range(n + (1 if (i == len(pts) - 2 and not closed) else 0)):
                p = a.lerp(b, k / n)
                self.rod(p, p + Vector((0, 0, h)), 0.021, 8)
            up = Vector((0, 0, 1))
            self.rod(a + up * h, b + up * h, 0.023, 8)
            self.rod(a + up * h * 0.5, b + up * h * 0.5, 0.016, 6)
            if toe:
                self.beam(a + up * 0.07, b + up * 0.07, 0.012, 0.14)

    def lattice(self, a0, a1, b0, b1, n, w, verticals=True, start=0):
        """Do chords (a0->a1, b0->b1) ke beech n panel: verticals + zig-zag diagonals."""
        a0, a1, b0, b1 = Vector(a0), Vector(a1), Vector(b0), Vector(b1)
        for i in range(n + 1):
            if verticals:
                self.beam(a0.lerp(a1, i / n), b0.lerp(b1, i / n), w)
            if i < n:
                if (i + start) % 2 == 0:
                    self.beam(a0.lerp(a1, i / n), b0.lerp(b1, (i + 1) / n), w * 0.85)
                else:
                    self.beam(b0.lerp(b1, i / n), a0.lerp(a1, (i + 1) / n), w * 0.85)

    def obj(self, name, material, smooth=True, bevel=0.0):
        o = A._mesh_obj(name, self.bm, material, smooth=False)
        if smooth:
            L.shade_smooth(o, True)
        if bevel > 0:
            md = o.modifiers.new("Bevel", "BEVEL")
            md.width = bevel
            md.segments = 2
            md.limit_method = "ANGLE"
            md.angle_limit = math.radians(40)
            try:
                md.harden_normals = True
            except AttributeError:
                pass
        return o


class NK:
    """Shader node shortcuts: sab methods output socket lautate hain."""

    def __init__(self, nt):
        self.nt = nt

    def _in(self, node, idx, x):
        if x is None:
            return
        if isinstance(x, (int, float)):
            node.inputs[idx].default_value = x
        elif isinstance(x, tuple):
            node.inputs[idx].default_value = (*x, 1.0) if len(x) == 3 and len(node.inputs[idx].default_value) == 4 else x
        else:
            self.nt.links.new(x, node.inputs[idx])

    def m(self, op, a, b_=None, clamp=False):
        n = self.nt.nodes.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        self._in(n, 0, a)
        self._in(n, 1, b_)
        return n.outputs[0]

    def mr(self, v, a, b_, c=0.0, d=1.0):
        n = self.nt.nodes.new("ShaderNodeMapRange")
        self._in(n, "Value", v)
        for k, x in (("From Min", a), ("From Max", b_), ("To Min", c), ("To Max", d)):
            n.inputs[k].default_value = x
        return n.outputs["Result"]

    def mix(self, a, b_, f):
        n = self.nt.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        self._in(n, 0, f)
        self._in(n, 6, a)
        self._in(n, 7, b_)
        return n.outputs[2]

    def mixf(self, a, b_, f):
        n = self.nt.nodes.new("ShaderNodeMix")
        n.data_type = "FLOAT"
        self._in(n, 0, f)
        self._in(n, 2, a)
        self._in(n, 3, b_)
        return n.outputs[0]

    def sep(self, vec):
        n = self.nt.nodes.new("ShaderNodeSeparateXYZ")
        self.nt.links.new(vec, n.inputs[0])
        return n.outputs

    def comb(self, x, y, z):
        n = self.nt.nodes.new("ShaderNodeCombineXYZ")
        for i, v in enumerate((x, y, z)):
            self._in(n, i, v)
        return n.outputs[0]

    def noise(self, vec, scale, detail=2.0, rough=0.5):
        n = self.nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough
        if vec is not None:
            self.nt.links.new(vec, n.inputs["Vector"])
        return n.outputs["Fac"]

    def white(self, vec):
        n = self.nt.nodes.new("ShaderNodeTexWhiteNoise")
        n.noise_dimensions = "3D"
        self.nt.links.new(vec, n.inputs["Vector"])
        return n.outputs["Value"]

    def val(self, name, v):
        n = self.nt.nodes.new("ShaderNodeValue")
        n.name = name
        n.outputs[0].default_value = v
        return n.outputs[0]

    def node(self, kind):
        return self.nt.nodes.new(kind)


def fast_boxes(name, items, material):
    """Hazaaron boxes ek mesh me, numpy se seedha (bmesh ops har box pe poore mesh ke flags chhoote hain = O(N^2)).
    items = [((cx, cy, cz), (sx, sy, sz)[, rot_z]), ...]."""
    import numpy as np
    n = len(items)
    c = np.array([it[0] for it in items], dtype=np.float32)
    h = np.array([it[1] for it in items], dtype=np.float32) * 0.5
    rz = np.array([it[2] if len(it) > 2 else 0.0 for it in items], dtype=np.float32)
    sg = np.array([[-1, -1, -1], [1, -1, -1], [-1, 1, -1], [1, 1, -1], [-1, -1, 1], [1, -1, 1], [-1, 1, 1], [1, 1, 1]], dtype=np.float32)
    v = sg[None, :, :] * h[:, None, :]
    cs, sn = np.cos(rz)[:, None], np.sin(rz)[:, None]
    x = v[:, :, 0] * cs - v[:, :, 1] * sn
    y = v[:, :, 0] * sn + v[:, :, 1] * cs
    v = np.stack([x, y, v[:, :, 2]], axis=2) + c[:, None, :]
    faces = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]], dtype=np.int32)
    idx = (faces[None, :, :] + (np.arange(n, dtype=np.int32) * 8)[:, None, None]).reshape(-1)
    me = bpy.data.meshes.new(name)
    me.vertices.add(n * 8)
    me.vertices.foreach_set("co", v.reshape(-1).astype(np.float32))
    me.loops.add(n * 24)
    me.loops.foreach_set("vertex_index", idx)
    me.polygons.add(n * 6)
    me.polygons.foreach_set("loop_start", np.arange(0, n * 24, 4, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(n * 6, 4, dtype=np.int32))
    me.update(calc_edges=True)
    try:
        me.shade_flat()
    except AttributeError:
        me.polygons.foreach_set("use_smooth", [False] * (n * 6))
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if material:
        me.materials.append(material)
    return o


def fast_blobs(name, pts, material, squash=0.8):
    """Bahut saare icosphere (ped) ek mesh me numpy se. pts = [(x, y, z, r)]."""
    import numpy as np
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    bm.verts.ensure_lookup_table()
    tv = np.array([v.co[:] for v in bm.verts], dtype=np.float32)
    tf = np.array([[v.index for v in f.verts] for f in bm.faces], dtype=np.int32)
    bm.free()
    n, nv, nf = len(pts), len(tv), len(tf)
    P = np.array(pts, dtype=np.float32)
    v = tv[None, :, :] * P[:, None, 3:4] * np.array([1.0, 1.0, squash], dtype=np.float32) + P[:, None, :3]
    idx = (tf[None, :, :] + (np.arange(n, dtype=np.int32) * nv)[:, None, None]).reshape(-1)
    me = bpy.data.meshes.new(name)
    me.vertices.add(n * nv)
    me.vertices.foreach_set("co", v.reshape(-1).astype(np.float32))
    me.loops.add(n * nf * 3)
    me.loops.foreach_set("vertex_index", idx)
    me.polygons.add(n * nf)
    me.polygons.foreach_set("loop_start", np.arange(0, n * nf * 3, 3, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(n * nf, 3, dtype=np.int32))
    me.polygons.foreach_set("use_smooth", [True] * (n * nf))
    me.update(calc_edges=True)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if material:
        me.materials.append(material)
    return o


# ----------------------------------------------------------------------------- materials
def _reg(key, m):
    m.use_fake_user = True
    _MATS[key] = m.name
    return m


def paint(name, color, rust=0.3, tex="rusty_metal_02", tex_scale=1.4, rough=0.42, streak=0.3, metal=0.0, bump=0.5):
    """Purana paint kiya hua steel: flat rang + noise-mask ke andar asli rust photo texture (CC0) + khadi dhool ki lakeerein
    + per-object random offset (linked instances pe alag pattern)."""
    import json
    d = L.PBR_DIR / tex
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    off = nt.nodes.new("ShaderNodeVectorMath")
    off.operation = "SCALE"
    off.inputs[0].default_value = (37.0, 17.0, 11.0)
    nt.links.new(oi.outputs["Random"], off.inputs["Scale"])
    add = nt.nodes.new("ShaderNodeVectorMath")
    add.operation = "ADD"
    nt.links.new(tc.outputs["Object"], add.inputs[0])
    nt.links.new(off.outputs["Vector"], add.inputs[1])
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / tex_scale,) * 3
    nt.links.new(add.outputs["Vector"], mp.inputs["Vector"])

    def img(key, non_color=True):
        fn = man.get(key)
        if not fn:
            return None
        im = bpy.data.images.load(str(d / fn), check_existing=True)
        if non_color:
            try:
                im.colorspace_settings.name = "Non-Color"
            except TypeError:
                pass
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = im
        n.projection = "BOX"
        n.projection_blend = 0.3
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    def noise(scale, detail, vec, rough_=0.6, dist=0.0):
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value = scale
        n.inputs["Detail"].default_value = detail
        n.inputs["Roughness"].default_value = rough_
        n.inputs["Distortion"].default_value = dist
        nt.links.new(vec, n.inputs["Vector"])
        return n

    def mrange(src, a, b_, c=0.0, d_=1.0):
        n = nt.nodes.new("ShaderNodeMapRange")
        n.inputs["From Min"].default_value, n.inputs["From Max"].default_value = a, b_
        n.inputs["To Min"].default_value, n.inputs["To Max"].default_value = c, d_
        nt.links.new(src, n.inputs["Value"])
        return n

    def math_(op, a, b_=None, clamp=False):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        n.use_clamp = clamp
        for i, x in enumerate((a, b_)):
            if x is None:
                continue
            if isinstance(x, (int, float)):
                n.inputs[i].default_value = x
            else:
                nt.links.new(x, n.inputs[i])
        return n

    def mix(a, b_, fac):
        n = nt.nodes.new("ShaderNodeMix")
        n.data_type = "RGBA"
        for i, x in ((6, a), (7, b_)):
            if isinstance(x, tuple):
                n.inputs[i].default_value = (*x, 1.0)
            else:
                nt.links.new(x, n.inputs[i])
        if isinstance(fac, (int, float)):
            n.inputs[0].default_value = fac
        else:
            nt.links.new(fac, n.inputs[0])
        return n

    n1 = noise(0.9, 8.0, add.outputs["Vector"], 0.62, 0.6)
    t0 = 0.66 - 0.3 * rust
    m1 = mrange(n1.outputs["Fac"], t0, t0 + 0.09)
    n2 = noise(16.0, 4.0, add.outputs["Vector"])
    m2 = mrange(n2.outputs["Fac"], 0.3, 0.62, 0.3, 1.0)
    mask = math_("MULTIPLY", m1.outputs["Result"], m2.outputs["Result"], clamp=True)
    n4 = noise(55.0, 6.0, add.outputs["Vector"], 0.7)          # baareek chips (macro me dikhte)
    n5 = noise(4.0, 3.0, add.outputs["Vector"])
    chips = math_("MULTIPLY", mrange(n4.outputs["Fac"], 0.66, 0.70).outputs["Result"], mrange(n5.outputs["Fac"], 0.42, 0.6).outputs["Result"])
    mask = math_("MAXIMUM", mask.outputs[0], math_("MULTIPLY", chips.outputs[0], 0.85).outputs[0], clamp=True)
    mps = nt.nodes.new("ShaderNodeMapping")
    mps.inputs["Scale"].default_value = (9.0, 9.0, 0.3)
    nt.links.new(add.outputs["Vector"], mps.inputs["Vector"])
    ns = noise(1.0, 5.0, mps.outputs["Vector"])
    st = mrange(ns.outputs["Fac"], 0.45, 0.75, 0.0, streak)
    n3 = noise(2.6, 5.0, add.outputs["Vector"], 0.7)
    gr_ = mrange(n3.outputs["Fac"], 0.35, 0.75, 0.0, 0.3)
    dk_ = math_("MAXIMUM", st.outputs["Result"], gr_.outputs["Result"])
    dark = mix(tuple(color), tuple(c * 0.4 for c in color), dk_.outputs[0])
    col = img("color", non_color=False)
    base = mix(dark.outputs[2], col.outputs["Color"] if col else (0.25, 0.12, 0.06), mask.outputs[0])
    nt.links.new(base.outputs[2], b.inputs["Base Color"])
    rg = img("rough")
    rvar = math_("ADD", rough - 0.1, math_("ADD", math_("MULTIPLY", n2.outputs["Fac"], 0.14).outputs[0], math_("MULTIPLY", n4.outputs["Fac"], 0.12).outputs[0]).outputs[0])
    rmix = nt.nodes.new("ShaderNodeMix")
    rmix.data_type = "FLOAT"
    nt.links.new(mask.outputs[0], rmix.inputs[0])
    nt.links.new(rvar.outputs[0], rmix.inputs[2])
    if rg:
        nt.links.new(rg.outputs["Color"], rmix.inputs[3])
    else:
        rmix.inputs[3].default_value = 0.85
    nt.links.new(rmix.outputs[0], b.inputs["Roughness"])
    b.inputs["Metallic"].default_value = metal
    dp = img("disp")
    hgt = math_("ADD", math_("MULTIPLY", n2.outputs["Fac"], 0.12).outputs[0], math_("MULTIPLY", n4.outputs["Fac"], 0.05).outputs[0])
    if dp:
        hgt = math_("ADD", hgt.outputs[0], math_("MULTIPLY", dp.outputs["Color"], mask.outputs[0]).outputs[0])
    bp = nt.nodes.new("ShaderNodeBump")
    bp.inputs["Strength"].default_value = bump
    bp.inputs["Distance"].default_value = 0.006
    nt.links.new(hgt.outputs[0], bp.inputs["Height"])
    nt.links.new(bp.outputs["Normal"], b.inputs["Normal"])
    return m


def mesh_mat(name, color, pitch=0.05, wire=0.22, rough=0.5, metal=0.6, axes="XYZ"):
    """Jaali (wire mesh / safety net): Object coords me grid, taar ke beech alpha 0 (dithered)."""
    m = mat(name, color, rough=rough, metal=metal)
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1.0 / pitch,) * 3
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(mp.outputs["Vector"], sep.inputs[0])
    acc = None
    for ax in axes:
        fr = nt.nodes.new("ShaderNodeMath")
        fr.operation = "FRACT"
        nt.links.new(sep.outputs[ax], fr.inputs[0])
        lt = nt.nodes.new("ShaderNodeMath")
        lt.operation = "LESS_THAN"
        lt.inputs[1].default_value = wire
        nt.links.new(fr.outputs[0], lt.inputs[0])
        if acc is None:
            acc = lt
        else:
            mx = nt.nodes.new("ShaderNodeMath")
            mx.operation = "MAXIMUM"
            nt.links.new(acc.outputs[0], mx.inputs[0])
            nt.links.new(lt.outputs[0], mx.inputs[1])
            acc = mx
    nt.links.new(acc.outputs[0], b.inputs["Alpha"])
    for attr, val in (("surface_render_method", "DITHERED"), ("blend_method", "HASHED"), ("use_backface_culling", False)):
        try:
            setattr(m, attr, val)
        except (AttributeError, TypeError):
            pass
    return m


M_YEL = _reg("M_YEL", paint("cr_yellow", (0.78, 0.47, 0.03), rust=0.34, streak=0.45))
M_RED = _reg("M_RED", paint("cr_red", (0.60, 0.065, 0.045), rust=0.25))
M_WHITE = _reg("M_WHITE", paint("cr_white", (0.84, 0.84, 0.82), rust=0.3))
M_GALV = _reg("M_GALV", paint("cr_galv", (0.50, 0.52, 0.53), rust=0.2, rough=0.5, metal=0.55, streak=0.2))
M_HYD = _reg("M_HYD", paint("cr_hyd", (0.10, 0.20, 0.34), rust=0.18, rough=0.38))
M_CAB = _reg("M_CAB", paint("cr_cab", (0.86, 0.86, 0.84), rust=0.12, rough=0.4))
M_BOLT = _reg("M_BOLT", L.pbr("steel_scratched", scale=0.25, tint=(0.42, 0.42, 0.44), rough=1.1, metal=1.0, bump=0.3, bump_dist=0.001, mat_name="cr_bolt"))
M_CHROME = _reg("M_CHROME", L.pbr("steel_brushed", scale=0.3, tint=(1.25, 1.25, 1.28), rough=0.5, metal=1.0, bump=0.1, bump_dist=0.0004, mat_name="cr_chrome"))
M_GRATE = _reg("M_GRATE", mesh_mat("cr_grate", (0.40, 0.42, 0.43), pitch=0.045, wire=0.34, rough=0.45, metal=0.75, axes="XY"))
M_PLATE = _reg("M_PLATE", L.pbr("metal_plate", scale=1.2, tint=(0.8, 0.8, 0.82), rough=1.0, metal=0.6, bump=0.5, bump_dist=0.004, mat_name="cr_plate"))
M_CONC = _reg("M_CONC", L.pbr("concrete_wall_008", scale=2.2, tint=(0.92, 0.9, 0.87), rough=1.0, bump=0.5, bump_dist=0.01, mat_name="cr_conc"))
M_RUBBER = _reg("M_RUBBER", mat("cr_rubber", (0.025, 0.025, 0.027), rough=0.7))
M_ROPE = _reg("M_ROPE", mat("cr_rope", (0.16, 0.16, 0.17), rough=0.45, metal=0.9))
M_GLASS = _reg("M_GLASS", A.glass_mat("cr_glass", alpha=0.42, tint=(0.10, 0.16, 0.19), rough=0.03, edge=0.35))
M_SEAT = _reg("M_SEAT", mat("cr_seat", (0.05, 0.05, 0.055), rough=0.75))
M_SIGN = _reg("M_SIGN", mat("cr_sign", (0.9, 0.9, 0.88), rough=0.45))
M_SIGN_T = _reg("M_SIGN_T", mat("cr_sign_t", (0.03, 0.09, 0.22), rough=0.45))
M_WARN = _reg("M_WARN", mat("cr_warn", (0.95, 0.72, 0.05), rough=0.5))
M_BLACK = _reg("M_BLACK", mat("cr_black", (0.03, 0.03, 0.032), rough=0.6))
M_LAMP = _reg("M_LAMP", mat("cr_lamp", (1.0, 0.1, 0.05), rough=0.4, emit=3.0, emit_color=(1.0, 0.08, 0.04)))
M_MESH = _reg("M_MESH", mesh_mat("cr_mesh", (0.50, 0.52, 0.53), pitch=0.07, wire=0.1))
M_PLY = _reg("M_PLY", L.pbr("plywood", scale=1.2, tint=(0.9, 0.82, 0.62), rough=1.0, bump=0.3, bump_dist=0.003, mat_name="cr_ply"))
L.wear(M_BOLT, scratches=0.3, dust=0.25, scale=0.2)


def rebind():
    """Scene cache load ke baad: module-level materials naam se wapas."""
    g = globals()
    for key, nm in _MATS.items():
        m = bpy.data.materials.get(nm)
        if m is None:
            raise RuntimeError(f"[crane] material {nm} ({key}) cache me nahi: --rebuild chalao")
        g[key] = m


# ----------------------------------------------------------------------------- mast
def mast_section(prefix, bolts=True, steel=None, lugs=True):
    """Ek 6 m mast section (origin = base ka centre): 4 legs + flanges + gussets, 3-bay zig-zag bracing, andar seedhi + hoops +
    rest platform, power cable, climbing lugs (-x legs). bolts=True: neeche ke joint ke 16 bolt mesh me (static joints).
    Return [steel, galv, dark] (unparented; A.inst se linked copies)."""
    h = MW / 2
    st, gv, dk = MB(), MB(), MB()
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * h, sy * h
            st.box((x, y, SEC_H / 2), (LEG, LEG, SEC_H - 0.1))
            for z in (0.025, SEC_H - 0.025):
                st.box((x, y, z), (0.40, 0.40, 0.05))
            for z in (0.15, SEC_H - 0.15):
                st.box((x, y, z), (0.34, 0.022, 0.2))
                st.box((x, y, z), (0.022, 0.34, 0.2))
            if bolts:
                for bx in (-0.14, 0.14):
                    for by in (-0.14, 0.14):
                        dk.bolt((x + bx, y + by), 0.05, -0.05)
    zs = [0.16, 2.0, 4.0, SEC_H - 0.16]
    faces = [((-h, -h), (h, -h)), ((h, -h), (h, h)), ((h, h), (-h, h)), ((-h, h), (-h, -h))]
    for fi, (a, b_) in enumerate(faces):
        for z in zs:
            st.beam((a[0], a[1], z), (b_[0], b_[1], z), 0.09)
        for i in range(3):
            p, q = (a, b_) if (i + fi) % 2 == 0 else (b_, a)
            st.beam((p[0], p[1], zs[i] + 0.03), (q[0], q[1], zs[i + 1] - 0.03), 0.08)
            # node gusset plates
            for (gx, gy), gz in (((p[0], p[1]), zs[i]), ((q[0], q[1]), zs[i + 1])):
                nx, ny = (b_[0] - a[0]) / MW, (b_[1] - a[1]) / MW
                sgn = 1 if (gx, gy) == a else -1
                st.box((gx + sgn * nx * 0.2, gy + sgn * ny * 0.2, gz), (0.3 if nx else 0.014, 0.3 if ny else 0.014, 0.3))
    if lugs:
        for sy in (-1, 1):
            for z in LUGS:
                st.box((-h - LEG / 2 - 0.1, sy * h, z - 0.08), (0.2, 0.14, 0.16))
                st.box((-h - LEG / 2 - 0.19, sy * h, z + 0.03), (0.03, 0.14, 0.06))
                st.beam((-h - LEG / 2 - 0.18, sy * h, z - 0.16), (-h - LEG / 2, sy * h, z - 0.4), 0.05, 0.1)
    # andar seedhi (-y face ke paas) + hoops
    lx0, lx1, ly = 0.22, 0.62, -0.62
    for lx in (lx0, lx1):
        gv.beam((lx, ly, 0.0), (lx, ly, SEC_H), 0.045, 0.022)
    z = 0.15
    while z < SEC_H:
        gv.rod((lx0, ly, z), (lx1, ly, z), 0.012, 6)
        z += 0.3
    cx, cy, cr = (lx0 + lx1) / 2, ly + 0.36, 0.37
    for hz in (0.9, 2.1, 3.3, 4.5, 5.7):
        pts = [Vector((cx + cr * math.cos(a), cy + cr * 0.95 * math.sin(a), hz)) for a in [math.radians(-22 + 28 * k) for k in range(9)]]
        gv.rod((lx1, ly, hz), pts[0], 0.009, 5)
        gv.rod((lx0, ly, hz), pts[-1], 0.009, 5)
        for k in range(8):
            gv.rod(pts[k], pts[k + 1], 0.009, 5)
    for a in (40, 90, 140):
        px, py = cx + cr * math.cos(math.radians(a)), cy + cr * 0.95 * math.sin(math.radians(a))
        gv.rod((px, py, 0.9), (px, py, 5.7), 0.008, 5)
    # rest platform (+y aadha) + support
    gv.box((-0.3, 0.42, 0.44), (1.3, 0.95, 0.03))
    gv.beam((-h, 0.0, 0.4), (0.35, 0.0, 0.4), 0.06)
    gv.beam((-h, 0.86, 0.4), (0.35, 0.86, 0.4), 0.06)
    # power cable + clamps
    dk.rod((0.8, 0.8, 0.0), (0.8, 0.8, SEC_H), 0.028, 8)
    dk.rod((0.72, 0.8, 0.0), (0.72, 0.8, SEC_H), 0.016, 6)
    for z in (0.8, 2.3, 3.8, 5.3):
        gv.box((0.78, 0.8, z), (0.16, 0.08, 0.05))
        gv.beam((0.78, 0.8, z), (h, h, z), 0.03)
    return [st.obj(prefix + "_st", steel or M_YEL, bevel=0.007), gv.obj(prefix + "_gv", M_GALV), dk.obj(prefix + "_dk", M_BOLT)]


def stack(protos, prefix, n, parent, z0=0.0):
    """n linked sections ek ke upar ek (parent ke neeche). Return list of [objs] per section."""
    out = []
    for k in range(n):
        objs = [A.inst(o, f"{prefix}{k}_{o.name.rsplit('_', 1)[-1]}", loc=(0, 0, z0 + k * SEC_H), parent=parent) for o in protos]
        for o in objs:
            o.hide_render = o.hide_viewport = False
            if "_hidden" in o:
                del o["_hidden"]
        out.append(objs)
    return out


def bolt_set(prefix, parent, z, legs=((-1, -1), (1, -1), (1, 1), (-1, 1))):
    """Ek joint ke alag (animate hone wale) bolt + nut: har leg pe 4. Return list of (bolt, nut, (x, y)).
    bolt origin = head ke neeche ki satah (z + 0.05), nut origin = neeche ki flange ke neeche (z - 0.05)."""
    mb = MB()
    mb.rod((0, 0, -0.195), (0, 0, 0.03), 0.025, 10)
    mb.cyl((0, 0, 0.005), 0.066, 0.01, 14)
    mb.hexn((0, 0, 0.03), 0.092, 0.04)
    bolt0 = mb.obj(prefix + "_bolt_p", M_BOLT)
    mn = MB()
    mn.cyl((0, 0, -0.005), 0.066, 0.01, 14)
    mn.hexn((0, 0, -0.035), 0.092, 0.05)
    nut0 = mn.obj(prefix + "_nut_p", M_BOLT)
    out = []
    h = MW / 2
    k = 0
    for sx, sy in legs:
        for bx in (-0.14, 0.14):
            for by in (-0.14, 0.14):
                x, y = sx * h + bx, sy * h + by
                bo = A.inst(bolt0, f"{prefix}_bolt{k}", loc=(x, y, z + 0.05), parent=parent)
                nu = A.inst(nut0, f"{prefix}_nut{k}", loc=(x, y, z - 0.05), parent=parent)
                out.append((bo, nu, (x, y)))
                k += 1
    for o in (bolt0, nut0):
        o.hide_render = o.hide_viewport = True
        o["_hidden"] = True
        o.parent = parent
    return out, [bolt0, nut0]


# ----------------------------------------------------------------------------- climbing cage
def _platform(st, gr, gv, z, sides):
    """Cage ke bahar ring platform (grating + support beams + railing). sides: '-y','+y','-x','+x'."""
    c = CW / 2 + CLEG / 2 + 0.02
    o = c + 0.9
    strips = {"-y": ((-o, -o), (o, -c)), "+y": ((-o, c), (o, o)), "-x": ((-o, -c), (-c, c)), "+x": ((c, -c), (o, c))}
    for s in sides:
        (x0, y0), (x1, y1) = strips[s]
        gr.box(((x0 + x1) / 2, (y0 + y1) / 2, z - 0.02), (x1 - x0, y1 - y0, 0.04))
        # kinare ke beam + neeche cantilever brackets
        for (ax, ay, bx, by) in ((x0, y0, x1, y0), (x0, y1, x1, y1), (x0, y0, x0, y1), (x1, y0, x1, y1)):
            st.beam((ax, ay, z - 0.09), (bx, by, z - 0.09), 0.07, 0.1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = sx * CW / 2, sy * CW / 2
            for dx, dy in ((sx, 0), (0, sy)):
                if (dx > 0 and "+x" not in sides) or (dx < 0 and "-x" not in sides) or (dy < 0 and "-y" not in sides) or (dy > 0 and "+y" not in sides):
                    continue
                e = Vector((px + dx * 0.95, py + dy * 0.95, z - 0.09))
                st.beam((px, py, z - 0.09), e, 0.08, 0.1)
                st.beam((px, py, z - 0.85), e, 0.06)
    if "+x" in sides:
        gv.railing([(-o, -o, z), (o, -o, z), (o, o, z), (-o, o, z)], closed=True)
    else:
        gv.railing([(o, -c, z), (o, -o, z), (-o, -o, z), (-o, o, z), (o, o, z), (o, c, z)])


def cage(prefix, parent):
    """Climbing cage (upper ke neeche): 3.1 m sleeve, 2 platform, guide rollers, hydraulic cylinder (barrel + rod + crossbeam),
    power pack + hoses, monorail + trolley (naya section isi pe latakta hai). Keys: rod (unit cyl, z neeche), beam (crossbeam),
    mono_trolley, pack."""
    P = Part(prefix)
    P.root.parent = parent
    st, gv, gr, dk = MB(), MB(), MB(), MB()
    c = CW / 2
    top, bot = -0.04, CAGE_BOT
    ctop = 0.86
    for sx in (-1, 1):
        for sy in (-1, 1):
            st.box((sx * c, sy * c, (ctop + bot) / 2), (CLEG, CLEG, ctop - bot))
    for sy in (-1, 1):                       # upar ka ring (joint ke upar, taaki joint saaf dikhe) + slewing support se jod
        st.beam((-c, sy * c, 0.78), (c, sy * c, 0.78), 0.14)
        st.beam((sy * c, -c, 0.78), (sy * c, c, 0.78), 0.14)
        st.beam((0.0, sy * c, 0.78), (0.0, sy * MW / 2, 0.78), 0.2, 0.22)
        st.beam((sy * c, 0.0, 0.78), (sy * MW / 2, 0.0, 0.78), 0.2, 0.22)
    lv = [bot + 0.08, -6.45, -4.3, -2.15, -0.62]
    for sy in (-1, 1):
        y = sy * c
        for z in lv:
            st.beam((-c, y, z), (c, y, z), 0.12)
        for i in range(4):
            a, b_ = (-c, c) if (i + (sy > 0)) % 2 == 0 else (c, -c)
            st.beam((a, y, lv[i] + 0.04), (b_, y, lv[i + 1] - 0.04), 0.075)
    for z in (lv[0], lv[1], lv[4]):
        st.beam((-c, -c, z), (-c, c, z), 0.12)
    st.beam((-c, -c, lv[0] + 0.04), (-c, c, lv[1] - 0.04), 0.075)
    for z in (lv[0], lv[1]):
        st.beam((c, -c, z), (c, c, z), 0.12)
    st.beam((c, c, lv[0] + 0.04), (c, -c, lv[1] - 0.04), 0.075)
    # guide rollers (mast legs ko chhoote hue) do level pe
    h = MW / 2
    for z in (bot + 0.4, -6.9, -0.55):
        for sx in (-1, 1):
            for sy in (-1, 1):
                if z > -1 and sx > 0:
                    continue
                dk.cyl((sx * (h + LEG / 2 + 0.085), sy * h, z), 0.085, 0.13, 16, axis=(0, 1, 0))
                st.beam((sx * (h + LEG / 2 + 0.085), sy * h, z), (sx * c, sy * c, z), 0.07)
                dk.cyl((sx * h, sy * (h + LEG / 2 + 0.085), z), 0.085, 0.13, 16, axis=(1, 0, 0))
                st.beam((sx * h, sy * (h + LEG / 2 + 0.085), z), (sx * c, sy * c, z), 0.07)
    _platform(st, gr, gv, PLAT_UP, ("-y", "+y", "-x"))
    _platform(st, gr, gv, PLAT_LO, ("-y", "+y", "-x", "+x"))
    # do platform ke beech seedhi (+y bahar)
    o = c + CLEG / 2 + 0.02
    for lx in (-0.3, 0.3):
        gv.beam((lx, o + 0.12, PLAT_LO), (lx, o + 0.12, PLAT_UP + 1.1), 0.045, 0.022)
    z = PLAT_LO + 0.3
    while z < PLAT_UP + 1.0:
        gv.rod((-0.3, o + 0.12, z), (0.3, o + 0.12, z), 0.012, 6)
        z += 0.3
    # hydraulic: head beam + clevis, pawl blocks
    st.beam((CYL_X, -c, -0.95), (CYL_X, c, -0.95), 0.22, 0.26)
    st.box((CYL_X, 0, -1.12), (0.3, 0.34, 0.14))
    dk.cyl((CYL_X, 0, -1.12), 0.045, 0.42, 12, axis=(0, 1, 0))
    for sy in (-1, 1):
        st.box((BEAM_X, sy * 1.0, -4.98), (0.2, 0.16, 0.22))
        st.beam((BEAM_X, sy * 1.0, -4.98), (-c, sy * c, -4.98), 0.08)
    # monorail (do rail, upar +x ki taraf bahar) + supports
    for sy in (-1, 1):
        st.beam((-0.6, sy * 1.28, 0.5), (5.6, sy * 1.28, 0.5), 0.1, 0.2)
        st.beam((5.6, sy * 1.28, 0.5), (c, sy * c, -2.15), 0.07)
        st.beam((3.4, sy * 1.28, 0.5), (c, sy * c, -1.0), 0.06)
        st.box((5.62, sy * 1.28, 0.5), (0.06, 0.2, 0.3))
    st.beam((5.6, -1.28, 0.5), (5.6, 1.28, 0.5), 0.1, 0.16)
    P.add(st.obj(prefix + "_st", M_YEL, bevel=0.007), "steel")
    P.add(gv.obj(prefix + "_gv", M_GALV), "galv")
    P.add(gr.obj(prefix + "_gr", M_GRATE, smooth=False), "grate")
    P.add(dk.obj(prefix + "_dk", M_BOLT), "dark")
    # barrel + gland
    bl = -1.2 - BARREL_BOT
    P.add(cylinder(prefix + "_barrel", 0.165, bl, (CYL_X, 0, -1.2 - bl / 2), material=M_HYD, verts=28), "barrel")
    P.add(cylinder(prefix + "_gland", 0.19, 0.16, (CYL_X, 0, BARREL_BOT + 0.02), material=M_BOLT, verts=28), "gland")
    P.add(cylinder(prefix + "_cap", 0.185, 0.1, (CYL_X, 0, -1.22), material=M_BOLT, verts=28))
    rod = L.unit_cyl(prefix + "_rod", 0.085, M_CHROME, verts=24)
    rod.rotation_euler = (math.pi, 0, 0)            # unit cyl +z -> neeche
    rod.location = (CYL_X, 0, BARREL_BOT)
    rod.scale = (1, 1, 0.3)
    P.add(rod, "rod")
    # climbing crossbeam (alag: duniya me lug pe baithta, shots me key hota)
    cb = MB()
    cb.box((0, 0, 0.13), (0.2, 2.5, 0.26))
    for sy in (-1, 1):
        cb.box((0, sy * 1.0, -0.03), (0.2, 0.2, 0.08))
        cb.box((0.11, sy * 1.0, 0.02), (0.03, 0.2, 0.18))
    cb.box((CYL_X - BEAM_X, 0, 0.3), (0.26, 0.3, 0.12))
    beam = cb.obj(prefix + "_xbeam", M_YEL)
    P.add(beam, "beam")
    beam.location = (BEAM_X, 0, -4.7)
    pin = cylinder(prefix + "_xpin", 0.04, 0.4, (CYL_X - BEAM_X, 0, 0.32), rot=(math.pi / 2, 0, 0), material=M_BOLT, verts=12)
    pin.parent = beam
    P["all"].append(pin)
    # power pack (upar ke platform ke -x strip pe) + hoses
    px = -(c + 0.55)
    pk = MB()
    pk.box((px, 0.9, PLAT_UP + 0.42), (0.6, 0.85, 0.6))
    pk.box((px, 0.9, PLAT_UP + 0.08), (0.7, 0.95, 0.08))
    pk.box((px + 0.1, 0.2, PLAT_UP + 0.62), (0.3, 0.34, 0.5))
    P.add(pk.obj(prefix + "_pack", M_HYD), "pack")
    pd = MB()
    pd.cyl((px, 0.9, PLAT_UP + 0.88), 0.14, 0.36, 20)
    pd.cyl((px, 0.9, PLAT_UP + 1.08), 0.05, 0.06, 12)
    for k in range(3):
        pd.rod((px + 0.1, 0.1 + 0.1 * k, PLAT_UP + 0.87), (px + 0.1, 0.1 + 0.1 * k, PLAT_UP + 1.06), 0.012, 6)
        pd.cyl((px + 0.1, 0.1 + 0.1 * k, PLAT_UP + 1.07), 0.022, 0.04, 8)
    P.add(pd.obj(prefix + "_packd", M_BOLT))
    for k, yy in enumerate((0.75, 0.9)):
        hs = A.tube(f"{prefix}_hose{k}", [(px + 0.2, yy, PLAT_UP + 0.6), (px + 0.5, yy * 0.7, PLAT_UP + 0.9), (CYL_X - 0.25, 0.3 * (k + 1) - 0.2, -1.9 - 1.1 * k),
                                          (CYL_X - 0.17, 0.05 * (1 - 2 * k), -1.5 - 2.4 * k)], 0.022, M_RUBBER, res=2)
        P.add(hs)
    # monorail trolley (naya section isi se latakta): x pe chalta
    tr = MB()
    tr.beam((0, -1.28, 0.68), (0, 1.28, 0.68), 0.12, 0.14)
    tr.beam((1.4, -1.28, 0.68), (1.4, 1.28, 0.68), 0.12, 0.14)
    tr.beam((0, -1.0, 0.68), (1.4, -1.0, 0.68), 0.08)
    tr.beam((0, 1.0, 0.68), (1.4, 1.0, 0.68), 0.08)
    for xx in (0, 1.4):
        for sy in (-1, 1):
            tr.cyl((xx, sy * 1.28, 0.66), 0.07, 0.08, 12, axis=(0, 1, 0))
            tr.rod((xx - 0.2 + 0.0, sy * 1.0, 0.68), (xx - 0.2 + 0.0, sy * 1.0, SEC_TOP - 0.02), 0.018, 6)
    mt = tr.obj(prefix + "_mtrolley", M_GALV)
    mt.location = (SEC_X - 0.7 + 0.2, 0, 0)
    P.add(mt, "mono_trolley")
    return P


# ----------------------------------------------------------------------------- upper (slewing unit + jib + counter-jib + cabin)
def upper(prefix, parent=None, loc=(0, 0, 0), board="ClipSmith", steel=None):
    """Hammerhead crane ka upar ka hissa. Root origin = mast top ka centre. Keys: trolley (root, x = jib pe doori), apex, cabin_seat,
    board, sign. Hook block alag: hook_block()."""
    steel = steel or M_YEL
    P = Part(prefix, loc)
    if parent is not None:
        P.root.parent = parent
    st, gv, gr, dk = MB(), MB(), MB(), MB()
    h = MW / 2
    # slewing support (z 0..1.0): 4 post + plates + flanges
    for sx in (-1, 1):
        for sy in (-1, 1):
            st.box((sx * h, sy * h, 0.52), (0.2, 0.2, 0.96))
            st.box((sx * h, sy * h, 0.025), (0.40, 0.40, 0.05))
            st.box((sx * h, sy * h, 0.16), (0.34, 0.022, 0.2))
            st.box((sx * h, sy * h, 0.16), (0.022, 0.34, 0.2))
    for sy in (-1, 1):
        st.box((0, sy * h, 0.62), (MW, 0.03, 0.72))
        st.box((sy * h, 0, 0.62), (0.03, MW, 0.72))
        st.beam((-h, sy * h, 0.3), (h, sy * h, 0.3), 0.1)
        st.beam((sy * h, -h, 0.3), (sy * h, h, 0.3), 0.1)
    st.box((0, 0, 1.0), (MW + 0.3, MW + 0.3, 0.06))
    # slewing ring + gear teeth + pinion drive
    dk.cyl((0, 0, 1.13), 1.12, 0.2, 64)
    dk.cyl((0, 0, 1.27), 1.0, 0.1, 64)
    for k in range(72):
        a = 2 * math.pi * k / 72
        dk.box((1.15 * math.cos(a), 1.15 * math.sin(a), 1.13), (0.07, 0.045, 0.16), rz=a)
    dk.cyl((1.32, 0.35, 1.13), 0.13, 0.18, 14)
    st.cyl((1.32, 0.35, 1.5), 0.14, 0.55, 16)
    st.box((1.32, 0.35, 1.82), (0.22, 0.22, 0.1))
    # turntable deck (z 1.32..1.5) + platform + railing
    st.box((0, 0, 1.41), (2.9, 2.6, 0.18))
    gr.box((0.1, 0, 1.52), (3.6, 3.4, 0.04))
    gv.railing([(1.9, -1.7, 1.54), (-1.7, -1.7, 1.54), (-1.7, 1.7, 1.54), (1.9, 1.7, 1.54)])
    # tower top (cat head): 4 leg -> apex z 9.2, bracing, apex block + sheaves + light, ladder
    az = 9.2
    for sx in (-1, 1):
        for sy in (-1, 1):
            st.beam((sx * 0.85, sy * 0.85, 1.5), (sx * 0.12, sy * 0.12, az), 0.15)
    for z, f in ((3.4, 0.76), (5.4, 0.52), (7.3, 0.28)):
        w = 0.12 + (0.85 - 0.12) * f
        for a, b_ in (((-w, -w), (w, -w)), ((w, -w), (w, w)), ((w, w), (-w, w)), ((-w, w), (-w, -w))):
            st.beam((a[0], a[1], z), (b_[0], b_[1], z), 0.07)
    lvl = [(1.5, 0.85), (3.4, 0.675), (5.4, 0.50), (7.3, 0.324)]
    for i in range(3):
        (z0, w0), (z1, w1) = lvl[i], lvl[i + 1]
        for sy in (-1, 1):
            a, b_ = (-1, 1) if i % 2 == 0 else (1, -1)
            st.beam((a * w0, sy * w0, z0), (b_ * w1, sy * w1, z1), 0.06)
            st.beam((sy * w0, a * w0, z0), (sy * w1, b_ * w1, z1), 0.06)
    st.box((0, 0, az + 0.1), (0.5, 0.5, 0.3))
    dk.cyl((0.0, 0, az + 0.1), 0.22, 0.6, 20, axis=(0, 1, 0))
    for lx in (-0.18, 0.18):
        gv.beam((lx, -0.6, 1.6), (lx * 0.3, -0.12, az - 0.3), 0.04, 0.02)
    for k in range(24):
        f = k / 24
        gv.rod((-0.18 + 0.126 * f, -0.6 + 0.48 * f, 1.8 + (az - 2.2) * f), (0.18 - 0.126 * f, -0.6 + 0.48 * f, 1.8 + (az - 2.2) * f), 0.011, 6)
    # jib: triangular truss, bottom chords y +-0.62 z 2.0, top chord z 3.45 (tip pe 2.9)
    jb, jt = 2.0, 3.45
    x0, x1 = 1.25, JIB
    np_ = 24
    for sy in (-1, 1):
        st.beam((x0, sy * 0.62, jb), (x1, sy * 0.62, jb), 0.13, 0.15)
    st.beam((x0, 0, jt), (x1 - 2.0, 0, jt - 0.55), 0.15)
    st.beam((x1 - 2.0, 0, jt - 0.55), (x1, 0, jb + 0.1), 0.12)
    for sy in (-1, 1):
        st.lattice((x0, sy * 0.62, jb), (x1 - 2.0, sy * 0.62, jb), (x0, 0, jt), (x1 - 2.0, 0, jt - 0.55), np_, 0.055, verticals=False, start=(sy > 0))
    st.lattice((x0, -0.62, jb), (x1, -0.62, jb), (x0, 0.62, jb), (x1, 0.62, jb), np_ + 1, 0.05)
    for xj in (10.0, 20.0, 30.0, 40.0):                       # jib section joints (pin plates)
        for sy in (-1, 1):
            st.box((xj, sy * 0.62, jb), (0.5, 0.2, 0.26))
            dk.cyl((xj - 0.12, sy * 0.62, jb), 0.03, 0.24, 8, axis=(0, 1, 0))
            dk.cyl((xj + 0.12, sy * 0.62, jb), 0.03, 0.24, 8, axis=(0, 1, 0))
        f = (xj - x0) / (x1 - 2.0 - x0)
        st.box((xj, 0, jt - 0.55 * f), (0.5, 0.22, 0.24))
    st.box((x1 + 0.1, 0, jb + 0.05), (0.2, 1.5, 0.3))
    # jib ke root pe pivot plates
    for sy in (-1, 1):
        st.box((1.05, sy * 0.62, jb), (0.5, 0.06, 0.5))
    # pendants (apex -> jib top chord), tie bars + link plates
    for xp in (19.0, 37.0):
        f = (xp - x0) / (x1 - 2.0 - x0)
        dk.rod((0.1, 0, az + 0.1), (xp, 0, jt - 0.55 * f + 0.12), 0.035, 8)
        st.box((xp, 0, jt - 0.55 * f + 0.14), (0.4, 0.05, 0.3))
    # counter-jib: do I-beam + deck + railing + winch + cabinet + counterweights
    cz = 2.0
    for sy in (-1, 1):
        st.beam((-1.25, sy * 0.85, cz), (-CJIB, sy * 0.85, cz), 0.16, 0.34)
        st.box((-1.05, sy * 0.85, cz), (0.5, 0.06, 0.5))
    for k in range(8):
        xx = -1.6 - k * (CJIB - 2.0) / 7
        st.beam((xx, -0.85, cz), (xx, 0.85, cz), 0.1, 0.16)
    gr.box((-(CJIB + 1.25) / 2 + 1.0, 0, cz + 0.19), (CJIB - 3.6, 1.9, 0.04))
    for sy in (-1, 1):
        gv.railing([(-1.7, sy * 0.98, cz + 0.21), (-CJIB + 2.2, sy * 0.98, cz + 0.21)])
    dk.rod((-0.1, 0.3, az + 0.1), (-CJIB + 1.2, 0.75, cz + 0.3), 0.035, 8)
    dk.rod((-0.1, -0.3, az + 0.1), (-CJIB + 1.2, -0.75, cz + 0.3), 0.035, 8)
    # winch: drum + flanges + motor + gearbox + rope wraps
    dk.cyl((-6.2, 0, cz + 0.85), 0.42, 1.25, 28, axis=(0, 1, 0))
    for sy in (-1, 1):
        st.cyl((-6.2, sy * 0.66, cz + 0.85), 0.6, 0.05, 28, axis=(0, 1, 0))
        st.box((-6.2, sy * 0.74, cz + 0.55), (0.9, 0.08, 0.7))
    st.box((-7.35, 0.55, cz + 0.6), (0.7, 0.5, 0.7))
    st.cyl((-8.1, 0.55, cz + 0.62), 0.24, 0.8, 20, axis=(1, 0, 0))
    for k in range(9):
        dk.cyl((-8.1 + 0.08 * (k - 4), 0.55, cz + 0.62), 0.255, 0.02, 20, axis=(1, 0, 0))
    # electrical cabinet
    gv.box((-9.9, 0.0, cz + 1.15), (0.7, 1.5, 1.9))
    dk.box((-9.54, 0.0, cz + 1.15), (0.012, 0.02, 1.7))
    for sy in (-1, 1):
        dk.box((-9.54, sy * 0.12, cz + 1.2), (0.03, 0.03, 0.16))
        for k in range(6):
            dk.box((-9.545, sy * 0.45, cz + 0.45 + 0.05 * k), (0.01, 0.4, 0.015))
    # counterweight slabs (latke hue) + frame
    cwx = [-CJIB + 0.35 + 0.44 * k for k in range(5)]
    P.add(st.obj(prefix + "_st", steel, bevel=0.007), "steel")
    cw = MB()
    for xx in cwx:
        cw.box((xx, 0, cz - 0.75), (0.38, 2.3, 2.5))
    P.add(cw.obj(prefix + "_cw", M_CONC), "cw")
    st2 = MB()
    for xx in cwx:
        for sy in (-1, 1):
            st2.box((xx, sy * 0.7, cz + 0.62), (0.06, 0.1, 0.3))
            st2.cyl((xx, sy * 0.7, cz + 0.74), 0.07, 0.07, 10, axis=(1, 0, 0))
    st2.beam((-CJIB - 0.1, -1.2, cz + 0.45), (-CJIB - 0.1, 1.2, cz + 0.45), 0.14, 0.2)
    st2.beam((cwx[-1] + 0.3, -1.2, cz + 0.45), (cwx[-1] + 0.3, 1.2, cz + 0.45), 0.14, 0.2)
    for sy in (-1, 1):
        st2.beam((-CJIB - 0.1, sy * 1.2, cz + 0.45), (cwx[-1] + 0.3, sy * 1.2, cz + 0.45), 0.14, 0.2)
    P.add(st2.obj(prefix + "_st2", steel))
    # cabin (+x, -y kona): frame + glass + roof AC + seat + console
    cx, cy, cz0 = 2.15, -1.95, 1.0
    cb = MB()
    w, d, ht = 1.5, 1.25, 2.05
    cf = MB()
    for sx in (-1, 1):
        for sy in (-1, 1):
            cf.box((cx + sx * w / 2, cy + sy * d / 2, cz0 + ht / 2), (0.075, 0.075, ht))
    for sy in (-1, 1):
        cf.box((cx + 0.3, cy + sy * d / 2, cz0 + 0.94), (0.95, 0.06, 0.05))
    for zz in (cz0 + 0.1, cz0 + ht - 0.1):
        cf.box((cx + w / 2, cy, zz), (0.06, d, 0.06))
    cf.rod((cx + w / 2 + 0.03, cy - 0.2, cz0 + 0.5), (cx + w / 2 + 0.03, cy + 0.25, cz0 + 1.3), 0.012, 6)      # wiper
    P.add(cf.obj(prefix + "_cabf", M_BLACK), "cabin_frame")
    for z in (cz0, cz0 + ht):
        cb.box((cx, cy, z), (w + 0.08, d + 0.08, 0.08))
    cb.box((cx - w / 2, cy, cz0 + ht / 2), (0.05, d, ht))                 # peeche ki deewar (-x)
    cb.box((cx, cy, cz0 + 0.42), (w, 0.04, 0.02))
    for sy in (-1, 1):
        cb.box((cx - 0.2, cy + sy * d / 2, cz0 + 0.5), (w - 0.4, 0.04, 0.9))    # sides ka neeche ka panel
    cb.box((cx + 0.1, cy, cz0 + ht + 0.2), (0.8, 0.7, 0.3))               # AC unit
    cb.beam((cx - w / 2, cy + d / 2, cz0), (0.6, -1.3, 1.5), 0.1)        # support arms
    cb.beam((cx - w / 2, cy - d / 2, cz0), (0.6, -1.3, 1.2), 0.1)
    cb.beam((cx + w / 2, cy + d / 2, cz0), (1.3, -1.25, 1.45), 0.08)
    P.add(cb.obj(prefix + "_cab", M_CAB), "cabin")
    gl = MB()
    gl.box((cx + w / 2, cy, cz0 + ht / 2 + 0.05), (0.02, d - 0.06, ht - 0.2))                 # saamne (+x)
    for sy in (-1, 1):
        gl.box((cx + 0.3, cy + sy * d / 2, cz0 + 1.45), (0.92, 0.02, 1.0))
        gl.box((cx + 0.48, cy + sy * d / 2, cz0 + 0.5), (0.5, 0.02, 0.86))
    gl.box((cx + 0.45, cy, cz0 + 0.03), (0.6, d - 0.1, 0.02))                                 # farsh ka sheesha
    P.add(gl.obj(prefix + "_glass", M_GLASS, smooth=False), "glass")
    seat = MB()
    seat.box((cx - 0.25, cy, cz0 + 0.52), (0.5, 0.5, 0.1))
    seat.box((cx - 0.48, cy, cz0 + 0.95), (0.1, 0.5, 0.8))
    seat.box((cx - 0.25, cy, cz0 + 0.27), (0.12, 0.12, 0.42))
    for sy in (-1, 1):
        seat.box((cx - 0.12, cy + sy * 0.37, cz0 + 0.62), (0.5, 0.16, 0.22))
        seat.rod((cx + 0.02, cy + sy * 0.37, cz0 + 0.73), (cx + 0.02, cy + sy * 0.37, cz0 + 0.9), 0.014, 6)
        seat.cyl((cx + 0.02, cy + sy * 0.37, cz0 + 0.92), 0.028, 0.04, 8)
    P.add(seat.obj(prefix + "_seat", M_SEAT), "seat")
    sb = box(prefix + "_seatbox", (0.44, 0.46, 0.04), (cx - 0.25, cy, cz0 + 0.57), M_SEAT)
    sb.hide_render = True
    sb["_hidden"] = True
    P.add(sb, "cabin_seat")
    P.add(gv.obj(prefix + "_gv", M_GALV), "galv")
    P.add(gr.obj(prefix + "_gr", M_GRATE), "grate")
    P.add(dk.obj(prefix + "_dk", M_BOLT), "dark")
    # aviation light
    lp = L.sphere(prefix + "_avl", 0.09, (0, 0, az + 0.34), material=M_LAMP, seg=12)
    A.noshadow(lp)
    P.add(lp)
    # naam ka board (counter-jib ki railing pe, -y ki taraf) + jib ke root pe
    if board:
        sg = box(prefix + "_sign", (4.5, 0.05, 1.0), (-10.4, -1.05, cz + 0.86), M_SIGN)
        P.add(sg, "sign")
        tx = L.text3d(prefix + "_sign_t", board, 0.64, (-10.4, -1.085, cz + 0.84), (math.pi / 2, 0, 0), M_SIGN_T)
        tx.data.extrude = 0.004
        P.add(tx, "sign_t")
        fr = MB()
        for z in (cz + 0.33, cz + 1.39):
            fr.box((-10.4, -1.05, z), (4.6, 0.07, 0.05))
        for xx in (-12.68, -8.12):
            fr.box((xx, -1.05, cz + 0.86), (0.05, 0.07, 1.1))
        P.add(fr.obj(prefix + "_sign_f", M_GALV))
    # trolley (jib ke neeche ke chords pe)
    T = Part(prefix + "_trolley")
    T.root.parent = P.root
    T.root.location = (SEC_X, 0, jb)
    tm = MB()
    for sy in (-1, 1):
        tm.box((0, sy * 0.62, -0.22), (1.5, 0.08, 0.3))
        for xx in (-0.55, 0.55):
            tm.cyl((xx, sy * 0.62, 0.12), 0.09, 0.06, 14, axis=(0, 1, 0))
            tm.cyl((xx, sy * 0.72, -0.1), 0.06, 0.06, 12, axis=(0, 0, 1))
    tm.box((0, 0, -0.34), (1.5, 1.3, 0.08))
    for xx in (-0.3, 0.3):
        tm.cyl((xx, 0, -0.5), 0.2, 0.08, 20, axis=(0, 1, 0))
    T.add(tm.obj(prefix + "_trolley_m", M_GALV), "mesh")
    P["trolley"] = T
    P["all"] += [T.root] + T["all"]
    P["apex"] = (0, 0, az)
    P["jib_z"] = jb
    return P


def hook_block(prefix):
    """Hook block (origin = sheave ka centre): housing + 2 sheave + swivel + hook. Rope ka attach z = +0.25."""
    P = Part(prefix)
    hb = MB()
    for sy in (-1, 1):
        hb.box((0, sy * 0.13, -0.05), (0.62, 0.03, 0.75))
    hb.box((0, 0, -0.45), (0.4, 0.3, 0.14))
    P.add(hb.obj(prefix + "_h", M_WARN), "housing")
    dk = MB()
    for xx in (-0.16, 0.16):
        dk.cyl((xx, 0, 0.05), 0.2, 0.07, 20, axis=(0, 1, 0))
    dk.cyl((0, 0, -0.6), 0.07, 0.24, 12)
    P.add(dk.obj(prefix + "_d", M_BOLT))
    hk = A.tube(prefix + "_hook", [(0, 0, -0.7), (0, 0, -0.95), (0.16, 0, -1.2), (0.0, 0, -1.4), (-0.2, 0, -1.25), (-0.2, 0, -1.05)], 0.06, M_BOLT, res=3)
    P.add(hk, "hook")
    # kaali-peeli dhaariyan
    for k in range(3):
        s = box(f"{prefix}_stripe{k}", (0.12, 0.3, 0.75), (-0.2 + 0.2 * k, 0, -0.05), M_BLACK, rot=(0, math.radians(20), 0))
        s.scale = (1, 1.02, 0.6)
        P.add(s)
    return P


def sling(prefix, parent, top=(0, 0, 1.6), half=MW / 2, z0=SEC_H):
    """4 zanjeer hook se section ke upar ke charon konon tak (parent = section ka steel object)."""
    mb = MB()
    for sx in (-1, 1):
        for sy in (-1, 1):
            mb.rod((sx * half, sy * half, z0), (top[0], top[1], z0 + top[2]), 0.016, 6)
            mb.cyl((sx * half, sy * half, z0 + 0.02), 0.05, 0.05, 8)
    o = mb.obj(prefix, M_ROPE)
    o.parent = parent
    return o


# ----------------------------------------------------------------------------- tie-in (mast ko building se baandhna)
def tie(prefix, z, anchors, parent=None, mast_xy=(0.0, 0.0)):
    """Collar frame mast ke gird + struts building ke anchors tak. anchors = [(x, y, z)] (duniya). Return Part (keys steel, dark)."""
    P = Part(prefix)
    if parent is not None:
        P.root.parent = parent
    st, dk = MB(), MB()
    mx, my = mast_xy
    c = MW / 2 + LEG / 2 + 0.08
    for (a, b_) in (((-c, -c), (c, -c)), ((c, -c), (c, c)), ((c, c), (-c, c)), ((-c, c), (-c, -c))):
        for dz in (-0.14, 0.14):
            st.beam((mx + a[0], my + a[1], z + dz), (mx + b_[0], my + b_[1], z + dz), 0.14, 0.12)
    for sx in (-1, 1):
        for sy in (-1, 1):
            st.box((mx + sx * c, my + sy * c, z), (0.2, 0.2, 0.44))
            dk.cyl((mx + sx * c, my + sy * c, z + 0.26), 0.04, 0.1, 10)
    lugs = [(mx - c, my + c), (mx + c, my + c), (mx + c, my + c), (mx - c, my + c)]
    for k, an in enumerate(anchors):
        lg = lugs[k % len(lugs)]
        p0 = Vector((lg[0], lg[1], z))
        p1 = Vector(an)
        st.box(p0 + Vector((0, 0.14, 0)), (0.22, 0.3, 0.06))
        dk.cyl(p0 + Vector((0, 0.2, 0)), 0.04, 0.2, 10)
        d = (p1 - p0).normalized()
        dk.rod(p0 + Vector((0, 0.2, 0)), p1 - d * 0.25, 0.085, 14)
        st.rod(p0 + Vector((0, 0.2, 0)) + d * 0.5, p0 + Vector((0, 0.2, 0)) + d * 1.0, 0.1, 14)         # turnbuckle sleeve
        st.box(p1 - d * 0.12, (0.32, 0.26, 0.06))
        dk.cyl(p1 - d * 0.2, 0.04, 0.22, 10)
        st.box(p1 + Vector((0, 0.03, 0)), (0.6, 0.06, 0.5))                 # anchor plate (slab ke kinare pe)
        for bx in (-0.2, 0.2):
            for bz in (-0.16, 0.16):
                dk.cyl(p1 + Vector((bx, -0.02, bz)), 0.03, 0.06, 6, axis=(0, 1, 0))
    P.add(st.obj(prefix + "_st", M_YEL), "steel")
    P.add(dk.obj(prefix + "_dk", M_BOLT), "dark")
    return P


# ----------------------------------------------------------------------------- luffing crane (Burj ke top jaisi)
def luffer(prefix, loc=(0, 0, 0), boom_len=46.0, angle=62.0, mast_n=0, board=None, boom_mat=None, body_mat=None, mast_protos=None):
    """Luffing-jib crane: (mast_n sections) + slewing deck + machinery house + cabin + A-frame + counterweight + lattice boom
    (pivot pe ghoomta: P['boom'] root, rotation_euler.y = -angle). Root origin = mast ka base. +x = boom ki taraf."""
    boom_mat = boom_mat or M_RED
    body_mat = body_mat or M_WHITE
    P = Part(prefix, loc)
    z0 = mast_n * SEC_H
    if mast_n and mast_protos:
        P["mast"] = stack(mast_protos, prefix + "_m", mast_n, P.root)
        for objs in P["mast"]:
            P["all"] += objs
    U = empty(prefix + "_up", (0, 0, z0), parent=P.root)
    P["up"] = U
    P["all"].append(U)
    st, gv, gr, dk = MB(), MB(), MB(), MB()
    h = MW / 2
    for sx in (-1, 1):
        for sy in (-1, 1):
            st.box((sx * h, sy * h, 0.4), (0.2, 0.2, 0.8))
    st.box((0, 0, 0.82), (MW + 0.3, MW + 0.3, 0.06))
    dk.cyl((0, 0, 0.97), 1.15, 0.24, 48)
    # deck (x -5.2..3.0) + machinery house + counterweight
    st.box((-1.1, 0, 1.22), (8.2, 2.7, 0.26))
    gr.box((-1.1, 0, 1.37), (8.6, 3.5, 0.04))
    gv.railing([(3.2, -1.75, 1.39), (-5.4, -1.75, 1.39), (-5.4, 1.75, 1.39), (3.2, 1.75, 1.39)])
    P_house = MB()
    P_house.box((-2.4, 0, 2.5), (3.4, 2.2, 2.2))
    P_house.box((-2.4, 0, 3.66), (3.6, 2.4, 0.12))
    cwm = MB()
    for k in range(4):
        cwm.box((-4.75, 0, 1.75 + 0.5 * k), (1.1, 2.9, 0.46))
    # A-frame: do aage ke leg (deck x 0.6) + do peeche (x -4.2), apex (x -1.9, z 9.0)
    ax, azz = -1.9, 9.4
    for sy in (-1, 1):
        st.beam((0.7, sy * 1.0, 1.35), (ax, sy * 0.35, azz), 0.16)
        st.beam((-4.3, sy * 1.0, 1.35), (ax, sy * 0.35, azz), 0.14)
        st.beam((0.7, sy * 1.0, 1.35), (-4.3, sy * 1.0, 1.35), 0.1)
    for f in (0.35, 0.7):
        st.beam((0.7 + (ax - 0.7) * f, -1.0 + 0.65 * f, 1.35 + (azz - 1.35) * f), (0.7 + (ax - 0.7) * f, 1.0 - 0.65 * f, 1.35 + (azz - 1.35) * f), 0.08)
        st.beam((-4.3 + (ax + 4.3) * f, -1.0 + 0.65 * f, 1.35 + (azz - 1.35) * f), (-4.3 + (ax + 4.3) * f, 1.0 - 0.65 * f, 1.35 + (azz - 1.35) * f), 0.08)
    st.box((ax, 0, azz + 0.05), (0.5, 0.9, 0.3))
    dk.cyl((ax, 0, azz + 0.1), 0.2, 0.8, 18, axis=(0, 1, 0))
    # cabin (aage, +x -y)
    cb = MB()
    cx, cy, cz0 = 2.2, -1.2, 1.4
    cb.box((cx, cy, cz0 + 0.03), (1.5, 1.2, 0.06))
    cb.box((cx, cy, cz0 + 2.0), (1.6, 1.3, 0.08))
    cb.box((cx - 0.72, cy, cz0 + 1.0), (0.06, 1.2, 2.0))
    for sy in (-1, 1):
        cb.box((cx + 0.72, cy + sy * 0.58, cz0 + 1.0), (0.06, 0.06, 2.0))
        cb.box((cx - 0.2, cy + sy * 0.58, cz0 + 0.45), (1.0, 0.04, 0.85))
    gl = MB()
    gl.box((cx + 0.74, cy, cz0 + 1.05), (0.02, 1.1, 1.8))
    for sy in (-1, 1):
        gl.box((cx + 0.1, cy + sy * 0.58, cz0 + 1.4), (1.25, 0.02, 1.05))
    # boom: pivot (x 3.0, z 1.9); lattice box truss local +x
    px, pz = 3.0, 1.9
    for sy in (-1, 1):
        st.box((px, sy * 0.85, pz - 0.2), (0.6, 0.08, 0.7))
    dk.cyl((px, 0, pz), 0.06, 1.9, 12, axis=(0, 1, 0))
    for o_, key, m_ in ((st.obj(prefix + "_st", body_mat), "steel", None), (gv.obj(prefix + "_gv", M_GALV), "galv", None),
                        (gr.obj(prefix + "_gr", M_GRATE), "grate", None), (dk.obj(prefix + "_dk", M_BOLT), "dark", None),
                        (P_house.obj(prefix + "_house", M_CAB), "house", None), (cwm.obj(prefix + "_cw", M_CONC), "cw", None),
                        (cb.obj(prefix + "_cab", M_CAB), "cabin", None), (gl.obj(prefix + "_glass", M_GLASS, smooth=False), "glass", None)):
        P.add(o_, key, parent=U)
    B = empty(prefix + "_boom", (px, 0, pz), parent=U)
    B.rotation_euler = (0, -math.radians(angle), 0)
    P["boom"] = B
    P["all"].append(B)
    bm_ = MB()
    w0, w1 = 0.75, 0.3
    n = 18
    ch = []
    for sy in (-1, 1):
        for sz in (-1, 1):
            ch.append(((0.4, sy * w0, sz * w0), (boom_len - 1.2, sy * w1, sz * w1)))
            bm_.beam(ch[-1][0], ch[-1][1], 0.11)
            bm_.beam((0, 0, 0), ch[-1][0], 0.1)
            bm_.beam(ch[-1][1], (boom_len, 0, 0), 0.09)
    for a, b_, s in ((0, 1, 0), (2, 3, 1), (0, 2, 1), (1, 3, 0)):
        bm_.lattice(ch[a][0], ch[a][1], ch[b_][0], ch[b_][1], n, 0.05, verticals=True, start=s)
    bm_.box((boom_len, 0, 0), (0.5, 0.5, 0.4))
    P.add(bm_.obj(prefix + "_boom_m", boom_mat), "boom_mesh", parent=B)
    bd = MB()
    bd.cyl((boom_len, 0, 0), 0.25, 0.5, 18, axis=(0, 1, 0))
    for xj in (boom_len * 0.25, boom_len * 0.5, boom_len * 0.75):
        f = xj / boom_len
        ww = w0 + (w1 - w0) * f
        for sy in (-1, 1):
            for sz in (-1, 1):
                bd.cyl((xj, sy * ww, sz * ww), 0.035, 0.2, 8, axis=(0, 1, 0))
    P.add(bd.obj(prefix + "_boom_d", M_BOLT), parent=B)
    # luffing ropes (A-frame apex -> boom tip) + hoist rope (tip -> hook): static rods (duniya = U local) angle ke hisaab se
    a = math.radians(angle)
    tip = Vector((px + boom_len * math.cos(a), 0, pz + boom_len * math.sin(a)))
    rp = MB()
    for sy in (-0.25, 0.25):
        rp.rod((ax, sy, azz + 0.1), tip + Vector((0, sy, 0)), 0.022, 6)
    rp.rod((-3.6, 0, 2.6), (ax, 0, azz + 0.1), 0.02, 6)
    P.add(rp.obj(prefix + "_ropes", M_ROPE), "ropes", parent=U)
    P["tip"] = tuple(tip)
    P["z_up"] = z0
    if board:
        sg = box(prefix + "_sign", (3.3, 0.04, 0.8), (-2.4, -1.13, 2.55), M_SIGN)
        P.add(sg, "sign", parent=U)
        tx = L.text3d(prefix + "_sign_t", board, 0.5, (-2.4, -1.155, 2.53), (math.pi / 2, 0, 0), M_SIGN_T)
        tx.data.extrude = 0.003
        P.add(tx, "sign_t", parent=U)
        sg2 = box(prefix + "_sign2", (3.3, 0.04, 0.8), (-2.4, 1.13, 2.55), M_SIGN)          # doosri taraf bhi
        P.add(sg2, "sign2", parent=U)
        tx2 = L.text3d(prefix + "_sign2_t", board, 0.5, (-2.4, 1.155, 2.53), (math.pi / 2, 0, math.pi), M_SIGN_T)
        tx2.data.extrude = 0.003
        P.add(tx2, "sign2_t", parent=U)
    return P


# ----------------------------------------------------------------------------- construction hoist (mazdoor lift)
def hoist(prefix, loc=(0, 0, 0), mast_h=14.0, board=None):
    """Rack-pinion hoist: jaali wala mast (0.65 m) + cage (jaali ke panel, peeli frame, upar-neeche khulne wala gate).
    Keys: cage (root), gate. Root origin = mast ka base; cage -y ki taraf mast ke saamne."""
    P = Part(prefix, loc)
    ms = MB()
    w = 0.33
    for sx in (-1, 1):
        for sy in (-1, 1):
            ms.rod((sx * w, sy * w, -mast_h), (sx * w, sy * w, 3.2), 0.038, 8)
    z = -mast_h
    k = 0
    while z < 3.2 - 0.7:
        for a, b_ in (((-w, -w), (w, -w)), ((w, -w), (w, w)), ((w, w), (-w, w)), ((-w, w), (-w, -w))):
            ms.rod((a[0], a[1], z), (b_[0], b_[1], z), 0.018, 6)
            p, q = (a, b_) if k % 2 == 0 else (b_, a)
            ms.rod((p[0], p[1], z), (q[0], q[1], z + 0.75), 0.016, 6)
        z += 0.75
        k += 1
    ms.box((0, -w - 0.03, (3.2 - mast_h) / 2), (0.06, 0.05, mast_h + 3.2))          # rack
    P.add(ms.obj(prefix + "_mast", M_GALV), "mast")
    Cg = empty(prefix + "_cage", (0, -w - 1.0, 0.0), parent=P.root)
    P["cage"] = Cg
    P["all"].append(Cg)
    fr = MB()
    cw_, cd, chh = 1.5, 1.4, 2.4
    for sx in (-1, 1):
        for sy in (-1, 1):
            fr.box((sx * cw_, sy * cd / 2, chh / 2), (0.07, 0.07, chh))
    for zz in (0.035, chh):
        fr.box((0, 0, zz), (2 * cw_ + 0.07, cd + 0.07, 0.07))
    fr.box((0, 0, 1.15), (2 * cw_ + 0.07, cd + 0.07, 0.05))
    fr.box((0, cd / 2 + 0.2, chh + 0.25), (0.9, 0.5, 0.5))                # motor housing
    P.add(fr.obj(prefix + "_frame", M_YEL), "frame", parent=Cg)
    fl = MB()
    fl.box((0, 0, 0.08), (2 * cw_, cd, 0.03))
    P.add(fl.obj(prefix + "_floor", M_PLATE), "floor", parent=Cg)
    ps = MB()
    ps.box((0, cd / 2, chh / 2), (2 * cw_, 0.01, chh))                    # peeche
    ps.box((-cw_, 0, chh / 2), (0.01, cd, chh))
    ps.box((cw_, 0, chh / 2), (0.01, cd, chh))
    ps.box((0, 0, chh), (2 * cw_, cd, 0.01))
    P.add(ps.obj(prefix + "_mesh", M_MESH, smooth=False), "mesh", parent=Cg)
    gt = MB()
    gt.box((0, 0, 0.55), (2 * cw_ - 0.1, 0.012, 1.1))
    gate = gt.obj(prefix + "_gate", M_MESH, smooth=False)
    gate.location = (0, -cd / 2, 0.08)
    P.add(gate, "gate", parent=Cg)
    gf = MB()
    for zz in (0.02, 1.1):
        gf.box((0, 0, zz), (2 * cw_ - 0.06, 0.04, 0.04))
    for sx in (-1, 1):
        gf.box((sx * (cw_ - 0.05), 0, 0.56), (0.04, 0.04, 1.1))
    g2 = gf.obj(prefix + "_gate_f", M_YEL)
    g2.parent = gate
    P["all"].append(g2)
    if board:
        sg = box(prefix + "_sign", (1.7, 0.02, 0.36), (0, -cd / 2 - 0.045, chh - 0.25), M_SIGN)
        P.add(sg, "sign", parent=Cg)
        tx = L.text3d(prefix + "_sign_t", board, 0.24, (0, -cd / 2 - 0.058, chh - 0.26), (math.pi / 2, 0, 0), M_SIGN_T)
        tx.data.extrude = 0.002
        P.add(tx, "sign_t", parent=Cg)
    return P
