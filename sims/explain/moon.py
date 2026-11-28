"""Chaand ka set: zameen (numpy heightfield + craters), regolith / pitch / pathar ke materials,
pathar, joote ke nishaan, aasmaan me Dharti, tiranga, lander (chhota + 1971 jaisa do-manzila), cricket ka saaman (bat, stump),
ball ka raasta (physics), chamakti lakeer/daayre, dhool (shape-key se ballistic: bake nahi, chunk render me bhi sahi).

`import moon as MN` (L.setup ke baad). Module-level material koi nahi: sab build() ke andar banta hai aur handles me jaata hai
(scene cache se wapas aane pe naam se milta hai). Is file ko badlo to episode ka CACHE_V badhao (cache hash me ye file nahi).
"""
from __future__ import annotations

import json
import math
import random

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector, noise as mnoise

import lib as L
import assets as A

PBR = L.ROOT / ".cache" / "blender" / "pbr"
TEX_EARTH = L.ROOT / ".cache" / "blender" / "tex" / "earth"
G_MOON = 1.62
G_EARTH = 9.81


# ----------------------------------------------------------------------------- chhote helper
def blended(m, alpha=1.0, backface=False):
    L.bsdf(m).inputs["Alpha"].default_value = alpha
    for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
        try:
            setattr(m, attr, val)
        except (AttributeError, TypeError):
            pass
    try:
        m.use_backface_culling = backface
    except AttributeError:
        pass
    return m


def emis(name, color, strength, base=None, rough=0.5, alpha=1.0):
    m = L.mat(name, base or tuple(c * 0.12 for c in color), rough=rough, emit=strength, emit_color=color)
    m.use_fake_user = True
    if alpha < 1.0:
        blended(m, alpha)
    return m


def nolint(o):
    for x in (o if isinstance(o, (list, tuple)) else [o]):
        x["_nolint"] = 1
    return o


def noshadow(o):
    for x in (o if isinstance(o, (list, tuple)) else [o]):
        A.noshadow(x)
    return o


def _pbr(name):
    d = PBR / name
    man = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    return {k: str(d / v) for k, v in man.items() if isinstance(v, str) and (d / v).exists()}


class NB:
    """Shader nodes ka chhota builder."""

    def __init__(self, m):
        self.m = m
        self.nt = m.node_tree
        self.b = self.nt.nodes["Principled BSDF"]

    def n(self, typ, **kw):
        nd = self.nt.nodes.new(typ)
        for k, v in kw.items():
            setattr(nd, k, v)
        return nd

    def put(self, sock, v):
        if v is None:
            return
        if isinstance(v, (int, float)):
            sock.default_value = v
        elif isinstance(v, (tuple, list)):
            sock.default_value = (*v, 1.0) if len(v) == 3 and len(sock.default_value) == 4 else v
        else:
            self.nt.links.new(v, sock)

    def math(self, op, a, b=None, clamp=False):
        nd = self.n("ShaderNodeMath", operation=op, use_clamp=clamp)
        self.put(nd.inputs[0], a)
        self.put(nd.inputs[1], b)
        return nd.outputs[0]

    def mix(self, fac, a, b, blend="MIX"):
        nd = self.n("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.put(nd.inputs["Factor"], fac)
        self.put(nd.inputs[6], a)
        self.put(nd.inputs[7], b)
        return nd.outputs[2]

    def mrange(self, v, a0, a1, b0=0.0, b1=1.0):
        nd = self.n("ShaderNodeMapRange")
        nd.clamp = True
        nd.inputs["From Min"].default_value, nd.inputs["From Max"].default_value = a0, a1
        nd.inputs["To Min"].default_value, nd.inputs["To Max"].default_value = b0, b1
        self.put(nd.inputs["Value"], v)
        return nd.outputs["Result"]

    def tc(self, kind="Object"):
        return self.n("ShaderNodeTexCoord").outputs[kind]

    def mapping(self, vec, scale=1.0, rot_z=0.0, loc=(0, 0, 0)):
        nd = self.n("ShaderNodeMapping")
        s = (scale, scale, scale) if isinstance(scale, (int, float)) else scale
        nd.inputs["Scale"].default_value = s
        nd.inputs["Rotation"].default_value = (0, 0, math.radians(rot_z))
        nd.inputs["Location"].default_value = loc
        self.put(nd.inputs["Vector"], vec)
        return nd.outputs["Vector"]

    def noise(self, vec, scale, detail=4.0, rough=0.55, out="Fac"):
        nd = self.n("ShaderNodeTexNoise")
        nd.inputs["Scale"].default_value = scale
        nd.inputs["Detail"].default_value = detail
        nd.inputs["Roughness"].default_value = rough
        self.put(nd.inputs["Vector"], vec)
        return nd.outputs[out]

    def img(self, path, vec=None, non_color=False, box=True, blend=0.25):
        im = bpy.data.images.load(path, check_existing=True)
        if non_color:
            try:
                im.colorspace_settings.name = "Non-Color"
            except TypeError:
                pass
        nd = self.n("ShaderNodeTexImage")
        nd.image = im
        if box:
            nd.projection = "BOX"
            nd.projection_blend = blend
        self.put(nd.inputs["Vector"], vec)
        return nd

    def ramp(self, v, stops, interp="LINEAR"):
        nd = self.n("ShaderNodeValToRGB")
        cr = nd.color_ramp
        cr.interpolation = interp
        while len(cr.elements) < len(stops):
            cr.elements.new(0.5)
        for el, (p, c) in zip(cr.elements, stops):
            el.position = p
            el.color = (c, c, c, 1.0) if isinstance(c, (int, float)) else (*c, 1.0)
        self.put(nd.inputs["Fac"], v)
        return nd.outputs["Color"]

    def bump(self, height, strength, dist, normal=None):
        nd = self.n("ShaderNodeBump")
        self.put(nd.inputs["Strength"], strength)
        nd.inputs["Distance"].default_value = dist
        self.put(nd.inputs["Height"], height)
        if normal is not None:
            self.nt.links.new(normal, nd.inputs["Normal"])
        return nd.outputs["Normal"]

    def sep(self, vec):
        nd = self.n("ShaderNodeSeparateXYZ")
        self.put(nd.inputs[0], vec)
        return nd.outputs

    def hsv(self, col, sat=1.0, val=1.0, hue=0.5):
        nd = self.n("ShaderNodeHueSaturation")
        nd.inputs["Hue"].default_value = hue
        nd.inputs["Saturation"].default_value = sat
        nd.inputs["Value"].default_value = val
        self.put(nd.inputs["Color"], col)
        return nd.outputs["Color"]

    def out(self, sock, name):
        self.nt.links.new(sock, self.b.inputs[name])


# ----------------------------------------------------------------------------- numpy noise
def _hash(ix, iy, seed):
    n = (ix.astype(np.int64) * 73856093) ^ (iy.astype(np.int64) * 19349663) ^ np.int64(seed * 83492791 + 1013904223)
    n = (n ^ (n >> 13)) * 1274126177
    n = n ^ (n >> 16)
    return (n & 0xFFFF).astype(np.float64) / 65535.0


def vnoise(x, y, seed=0):
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    xi = np.floor(x)
    yi = np.floor(y)
    xf = x - xi
    yf = y - yi
    u = xf * xf * (3 - 2 * xf)
    v = yf * yf * (3 - 2 * yf)
    a = _hash(xi, yi, seed)
    b = _hash(xi + 1, yi, seed)
    c = _hash(xi, yi + 1, seed)
    d = _hash(xi + 1, yi + 1, seed)
    return ((a + (b - a) * u) + ((c + (d - c) * u) - (a + (b - a) * u)) * v) * 2.0 - 1.0


def fbm(x, y, seed=0, octaves=4, lac=2.03, gain=0.5):
    x = np.asarray(x, dtype=np.float64)
    y = np.asarray(y, dtype=np.float64)
    tot = np.zeros(np.broadcast(x, y).shape)
    amp, fr, norm = 1.0, 1.0, 0.0
    for o in range(octaves):
        tot = tot + amp * vnoise(x * fr + 17.3 * o, y * fr - 9.1 * o, seed + o * 31)
        norm += amp
        amp *= gain
        fr *= lac
    return tot / norm


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


# ----------------------------------------------------------------------------- zameen
class Terrain:
    """Oonchai ka function: halki lehrein + craters (suchi) + door ke pahaad + sapaat hisse (pitch). Sab coords duniya ke
    (origin = set ka centre `org`)."""

    def __init__(self, seed=11, org=(0.0, 0.0), mountains=(1500.0, 3300.0, 1.0)):
        self.seed = seed
        self.org = org
        self.mnt = mountains
        self.cr = np.zeros((0, 5))            # cx, cy, R, gehrai, kinare ki oonchai
        self.flats = []                       # (cx, cy, hx, hy, falloff, z)
        self.z0 = 0.0
        self.z0 = float(self.base(np.array([org[0]]), np.array([org[1]]))[0])

    def base(self, X, Y):
        x = np.asarray(X, dtype=np.float64) - self.org[0]
        y = np.asarray(Y, dtype=np.float64) - self.org[1]
        s = self.seed
        z = 3.2 * fbm(x / 420.0, y / 420.0, s, 3) + 0.9 * fbm(x / 95.0, y / 95.0, s + 7, 3)
        z = z + 0.16 * fbm(x / 17.0, y / 17.0, s + 13, 3) + 0.035 * fbm(x / 3.1, y / 3.1, s + 19, 3)
        r0, r1, k = self.mnt
        if k > 0:
            r = np.hypot(x, y)
            t = _smooth((r - r0) / (r1 - r0))
            ridge = 1.0 - np.abs(fbm(x / 1500.0, y / 1500.0, s + 23, 4))
            m = 150.0 + 330.0 * ridge ** 2 + 60.0 * fbm(x / 330.0, y / 330.0, s + 29, 3)
            # gol-matol massif (Apollo 15/17 jaise): chotiyan naram
            z = z + k * t * m * (0.55 + 0.45 * _smooth(0.5 + 0.9 * fbm(x / 2100.0, y / 2100.0, s + 37, 2)))
        return z - self.z0

    def add_craters(self, n, rmin, rmax, bounds, seed, avoid=(), fresh=(0.3, 1.0), power=2.0):
        """n craters, R ~ power-law (chhote zyada). bounds = (x0, x1, y0, y1). avoid = [(cx, cy, r), ...]."""
        rng = np.random.default_rng(seed)
        out = []
        tries = 0
        while len(out) < n and tries < n * 30:
            tries += 1
            u = rng.random()
            R = rmin * (1 - u * (1 - (rmin / rmax) ** power)) ** (-1.0 / power)
            cx = rng.uniform(bounds[0], bounds[1])
            cy = rng.uniform(bounds[2], bounds[3])
            if any(math.hypot(cx - ax, cy - ay) < ar + R * 1.35 for ax, ay, ar in avoid):
                continue
            f = rng.uniform(*fresh)
            out.append((cx, cy, R, 0.40 * R * f, 0.085 * R * (0.35 + 0.65 * f)))
        if out:
            self.cr = np.vstack([self.cr, np.array(out)])
        return len(out)

    def add_crater(self, cx, cy, R, fresh=0.8):
        self.cr = np.vstack([self.cr, np.array([[cx, cy, R, 0.40 * R * fresh, 0.085 * R * (0.35 + 0.65 * fresh)]])])

    def flat(self, cx, cy, hx, hy, falloff=2.0, z=None):
        if z is None:
            z = float(self.base(np.array([cx]), np.array([cy]))[0])
        self.flats.append((cx, cy, hx, hy, falloff, z))
        return z

    @staticmethod
    def _profile(d, R, D, rim):
        t = d / R
        inner = -D * (1 - t * t) + rim * t ** 4
        outer = rim * np.clip(t, 1.0, None) ** -3.2 * _smooth((2.6 - t) / 0.8)
        return np.where(t < 1.0, inner, outer)

    def _flatten(self, X, Y, Z):
        for cx, cy, hx, hy, fo, z in self.flats:
            dx = np.clip((np.abs(X - cx) - hx) / fo, 0.0, 1.0)
            dy = np.clip((np.abs(Y - cy) - hy) / fo, 0.0, 1.0)
            w = 1.0 - _smooth(np.maximum(dx, dy))
            Z = Z * (1 - w) + z * w
        return Z

    def grid(self, xs, ys, rmin=0.0):
        """Regular grid ki oonchai (nx, ny). rmin se chhote crater chhod do (mote grid pe unka matlab nahi)."""
        xs = np.asarray(xs, dtype=np.float64)
        ys = np.asarray(ys, dtype=np.float64)
        X, Y = np.meshgrid(xs, ys, indexing="ij")
        Z = self.base(X, Y)
        sx = xs[1] - xs[0]
        sy = ys[1] - ys[0]
        for cx, cy, R, D, rim in self.cr:
            if R < rmin:
                continue
            ext = 2.6 * R
            i0 = int(max(0, math.floor((cx - ext - xs[0]) / sx)))
            i1 = int(min(len(xs), math.ceil((cx + ext - xs[0]) / sx) + 1))
            j0 = int(max(0, math.floor((cy - ext - ys[0]) / sy)))
            j1 = int(min(len(ys), math.ceil((cy + ext - ys[0]) / sy) + 1))
            if i0 >= i1 or j0 >= j1:
                continue
            d = np.hypot(X[i0:i1, j0:j1] - cx, Y[i0:i1, j0:j1] - cy)
            Z[i0:i1, j0:j1] += self._profile(d, R, D, rim)
        return self._flatten(X, Y, Z)

    def heights(self, x, y):
        x = np.atleast_1d(np.asarray(x, dtype=np.float64))
        y = np.atleast_1d(np.asarray(y, dtype=np.float64))
        z = self.base(x, y)
        for cx, cy, R, D, rim in self.cr:
            d = np.hypot(x - cx, y - cy)
            m = d < 2.6 * R
            if m.any():
                z[m] += self._profile(d[m], R, D, rim)
        return self._flatten(x, y, z)

    def h(self, x, y):
        return float(self.heights([x], [y])[0])


def grid_mesh(name, xs, ys, Z, material, hole=None, skirt=0.0):
    """Regular grid -> mesh (foreach_set). hole = (x0, x1, y0, y1): us ke andar ke quad nahi. skirt = kinare neeche (LOD ki daraar chhupe)."""
    xs = np.asarray(xs, dtype=np.float64)
    ys = np.asarray(ys, dtype=np.float64)
    nx, ny = len(xs), len(ys)
    X, Y = np.meshgrid(xs, ys, indexing="ij")
    co = np.stack([X, Y, Z], -1).reshape(-1, 3)
    idx = np.arange(nx * ny).reshape(nx, ny)
    a, b, c, d = idx[:-1, :-1], idx[1:, :-1], idx[1:, 1:], idx[:-1, 1:]
    quads = np.stack([a.ravel(), b.ravel(), c.ravel(), d.ravel()], 1)
    if hole is not None:
        qx = (X[:-1, :-1] + X[1:, 1:]).ravel() * 0.5
        qy = (Y[:-1, :-1] + Y[1:, 1:]).ravel() * 0.5
        keep = ~((qx > hole[0]) & (qx < hole[1]) & (qy > hole[2]) & (qy < hole[3]))
        quads = quads[keep]
    if skirt > 0:
        ring = np.concatenate([idx[:, 0], idx[-1, 1:], idx[-2::-1, -1], idx[0, -2:0:-1]])
        base_n = len(co)
        low = co[ring].copy()
        low[:, 2] -= skirt
        co = np.vstack([co, low])
        k = len(ring)
        i0 = np.arange(k)
        i1 = (i0 + 1) % k
        sk = np.stack([ring[i0], base_n + i0, base_n + i1, ring[i1]], 1)
        quads = np.vstack([quads, sk])
    used = np.unique(quads)
    remap = np.full(len(co), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    co = co[used]
    quads = remap[quads]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", co.astype(np.float32).ravel())
    nq = len(quads)
    me.loops.add(nq * 4)
    me.loops.foreach_set("vertex_index", quads.astype(np.int32).ravel())
    me.polygons.add(nq)
    me.polygons.foreach_set("loop_start", np.arange(0, nq * 4, 4, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(nq, 4, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set("use_smooth", np.ones(nq, dtype=bool))
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if material:
        me.materials.append(material)
    return o


def np_mesh(name, co, faces, material=None, smooth=True, uv=None):
    """numpy verts (n,3) + faces (m,3 ya m,4) -> mesh object."""
    co = np.asarray(co, dtype=np.float32)
    faces = np.asarray(faces, dtype=np.int32)
    k = faces.shape[1]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(co))
    me.vertices.foreach_set("co", co.ravel())
    nf = len(faces)
    me.loops.add(nf * k)
    me.loops.foreach_set("vertex_index", faces.ravel())
    me.polygons.add(nf)
    me.polygons.foreach_set("loop_start", np.arange(0, nf * k, k, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(nf, k, dtype=np.int32))
    me.update(calc_edges=True)
    me.polygons.foreach_set("use_smooth", np.full(nf, bool(smooth)))
    if uv is not None:
        layer = me.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", np.asarray(uv, dtype=np.float32).ravel())
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    if material:
        me.materials.append(material)
    return o


# ----------------------------------------------------------------------------- materials
def regolith(name, bright=1.0, bump=1.0, craters=True, rolled=False):
    """Chaand ki mitti: CC0 ret/kankar ki photo (rang nikaal ke grey) do naap pe + procedural lehrein + chhote crater (Voronoi bump)."""
    m = L.mat(name, (0.22, 0.22, 0.21), rough=0.95)
    m.use_fake_user = True
    nb = NB(m)
    obj = nb.tc("Object")
    fine = _pbr("soil_sand")
    mid = _pbr("river_sand")
    vf = nb.mapping(obj, 1 / 1.7)
    vm = nb.mapping(obj, 1 / 7.9, rot_z=37.0)
    vl = nb.mapping(obj, 1 / 46.0, rot_z=-21.0)
    cf = nb.img(fine["color"], vf).outputs["Color"]
    cm = nb.img(fine["color"], vm).outputs["Color"]
    cl = nb.img(mid["color"], vl).outputs["Color"]
    dist = nb.n("ShaderNodeCameraData").outputs["View Distance"]
    near_f = nb.mrange(dist, 6.0, 34.0, 1.0, 0.0)          # baareek photo sirf paas
    tex_f = nb.mrange(dist, 45.0, 210.0, 1.0, 0.0)         # door: photo nahi, sirf procedural (tile ka jaal nahi)
    cr_f = nb.mrange(dist, 30.0, 150.0, 1.0, 0.0)
    msk = nb.math("MAXIMUM", nb.mrange(nb.noise(obj, 0.085, 3.0), 0.38, 0.62), nb.math("SUBTRACT", 1.0, near_f))
    c = nb.mix(msk, cf, cm)
    c = nb.mix(0.30, c, cl)
    c = nb.hsv(c, sat=0.07)
    bc = nb.n("ShaderNodeBrightContrast")
    bc.inputs["Contrast"].default_value = 0.22
    nb.put(bc.inputs["Color"], c)
    far_c = nb.mix(nb.mrange(nb.noise(obj, 0.9, 4.0), 0.3, 0.7), (0.205, 0.205, 0.205), (0.255, 0.255, 0.255))
    c_tex = nb.mix(nb.math("SUBTRACT", 1.0, tex_f), bc.outputs["Color"], far_c)
    tint = nb.mix(nb.mrange(nb.noise(obj, 1 / 70.0, 3.0), 0.35, 0.65), (0.84, 0.82, 0.785), (0.74, 0.755, 0.78))
    c = nb.mix(1.0, c_tex, tint, "MULTIPLY")
    macro = nb.math("MULTIPLY", nb.mrange(nb.noise(obj, 1 / 190.0, 3.0), 0.3, 0.7, 0.78, 1.14),
                    nb.mrange(nb.noise(obj, 1 / 950.0, 2.0), 0.3, 0.7, 0.88, 1.08))
    macro = nb.math("MULTIPLY", macro, bright)
    c = nb.mix(1.0, c, macro, "MULTIPLY")
    # ubhaar: photo ki height + lehrein + chhote crater
    df = nb.img(fine["disp"], vf, non_color=True).outputs["Color"]
    dm = nb.img(fine["disp"], vm, non_color=True).outputs["Color"]
    nrm = nb.bump(nb.math("ADD", nb.math("MULTIPLY", df, 0.6), nb.math("MULTIPLY", dm, 0.4)), nb.math("MULTIPLY", near_f, 0.55 * bump), 0.03)
    nrm = nb.bump(nb.noise(obj, 2.6, 5.0), nb.math("MULTIPLY", tex_f, 0.22 * bump), 0.08, nrm)
    nrm = nb.bump(nb.noise(obj, 0.42, 3.0), 0.20 * bump, 0.30, nrm)
    if rolled:
        # roller ki halki lakeerein pitch ki lambai (x) ki taraf: noise ko x pe kheench ke (wave texture bunai jaisa jaal banata tha)
        st = nb.noise(nb.mapping(obj, (0.22, 7.0, 1.0)), 1.0, 3.0)
        nrm = nb.bump(st, 0.07, 0.015, nrm)
        c = nb.mix(1.0, c, nb.mrange(st, 0.3, 0.7, 0.95, 1.05), "MULTIPLY")
    if craters:
        occ = None
        for sc, st, bdist, keep in ((1.15, 0.80, 0.10, 0.17), (3.4, 0.5, 0.045, 0.22), (0.37, 0.70, 0.26, 0.20)):
            vor = nb.n("ShaderNodeTexVoronoi", voronoi_dimensions="2D")
            vor.inputs["Scale"].default_value = sc
            nb.put(vor.inputs["Vector"], obj)
            col = nb.n("ShaderNodeSeparateColor")
            nb.put(col.inputs["Color"], vor.outputs["Color"])
            rm = nb.math("MULTIPLY_ADD", col.outputs[0], 0.36)
            rm.node.inputs[2].default_value = 0.06
            t = nb.math("DIVIDE", vor.outputs["Distance"], rm)
            prof = nb.ramp(nb.math("MULTIPLY", t, 0.5, clamp=True),
                           [(0.0, 0.08), (0.34, 0.30), (0.50, 0.64), (0.64, 0.55), (0.82, 0.5), (1.0, 0.5)], interp="B_SPLINE")
            mask = nb.math("LESS_THAN", col.outputs[1], keep)
            hgt = nb.math("MULTIPLY", nb.math("SUBTRACT", prof, 0.5), mask)
            nrm = nb.bump(hgt, nb.math("MULTIPLY", cr_f, st * bump), bdist, nrm)
            o1 = nb.mrange(hgt, -0.5, -0.05, 0.80, 1.0)
            occ = o1 if occ is None else nb.math("MULTIPLY", occ, o1)
        c = nb.mix(1.0, c, occ, "MULTIPLY")
    nb.out(c, "Base Color")
    nb.out(nrm, "Normal")
    nb.b.inputs["Roughness"].default_value = 0.94
    nb.b.inputs["Specular IOR Level"].default_value = 0.12
    return m


def rock_mat(name="mn_rock"):
    m = L.mat(name, (0.14, 0.14, 0.14), rough=0.9)
    m.use_fake_user = True
    nb = NB(m)
    obj = nb.tc("Object")
    rk = _pbr("aerial_rocks_02")
    v = nb.mapping(obj, 1 / 0.9)
    c = nb.hsv(nb.img(rk["color"], v).outputs["Color"], sat=0.05, val=0.62)
    c = nb.mix(1.0, c, nb.mrange(nb.noise(obj, 3.0, 4.0), 0.3, 0.7, 0.75, 1.15), "MULTIPLY")
    geo = nb.n("ShaderNodeNewGeometry")
    up = nb.mrange(nb.sep(geo.outputs["Normal"])[2], 0.45, 0.92)
    dust = nb.math("MULTIPLY", up, nb.mrange(nb.noise(obj, 6.0, 3.0), 0.25, 0.7, 0.3, 1.0))
    c = nb.mix(dust, c, (0.30, 0.295, 0.285))
    nrm = nb.bump(nb.img(rk["disp"], v, non_color=True).outputs["Color"], 0.9, 0.05)
    nrm = nb.bump(nb.noise(obj, 14.0, 5.0), 0.25, 0.01, nrm)
    nb.out(c, "Base Color")
    nb.out(nrm, "Normal")
    nb.b.inputs["Roughness"].default_value = 0.88
    nb.b.inputs["Specular IOR Level"].default_value = 0.2
    return m


def print_mat(name="mn_bootprint"):
    """Joote ka nishaan (UV quad): bahar ki rekha + aadi dhaariyan; dabi mitti gehri."""
    m = blended(L.mat(name, (0.15, 0.148, 0.143), rough=0.95), 1.0)
    m.use_fake_user = True
    nb = NB(m)
    u, v, _ = nb.sep(nb.tc("UV"))
    au = nb.math("POWER", nb.math("ABSOLUTE", nb.math("MULTIPLY_ADD", u, 2.0)), 2.6)
    au.node.inputs[0].node.inputs[2].default_value = -1.0
    av = nb.math("POWER", nb.math("ABSOLUTE", nb.math("MULTIPLY_ADD", v, 2.0)), 4.0)
    av.node.inputs[0].node.inputs[2].default_value = -1.0
    shape = nb.mrange(nb.math("ADD", au, av), 0.72, 1.0, 1.0, 0.0)
    ribs = nb.math("SINE", nb.math("MULTIPLY", v, math.pi * 2 * 9.5))
    ribv = nb.mrange(ribs, -0.4, 0.4)
    c = nb.mix(ribv, (0.105, 0.103, 0.100), (0.19, 0.187, 0.180))
    nb.out(c, "Base Color")
    nb.out(nb.math("MULTIPLY", shape, 0.93), "Alpha")
    nb.out(nb.bump(nb.math("MULTIPLY", ribv, shape), 1.0, 0.012), "Normal")
    nb.b.inputs["Specular IOR Level"].default_value = 0.1
    return m


def foil_mat(name="mn_foil", color=(1.0, 0.70, 0.26), metal=0.85, rough=0.30, crinkle=1.0):
    """Sunehri MLI panni: metallic + silwatein."""
    m = L.mat(name, color, rough=rough, metal=metal)
    m.use_fake_user = True
    nb = NB(m)
    obj = nb.tc("Object")
    vor = nb.n("ShaderNodeTexVoronoi", feature="DISTANCE_TO_EDGE")
    vor.inputs["Scale"].default_value = 11.0
    nb.put(vor.inputs["Vector"], nb.mapping(obj, 1.0))
    nrm = nb.bump(nb.mrange(vor.outputs["Distance"], 0.0, 0.12), 0.55 * crinkle, 0.012)
    nrm = nb.bump(nb.noise(obj, 34.0, 5.0), 0.5 * crinkle, 0.006, nrm)
    nrm = nb.bump(nb.noise(obj, 6.0, 3.0), 0.35 * crinkle, 0.03, nrm)
    nb.out(nrm, "Normal")
    c = nb.mix(nb.mrange(nb.noise(obj, 9.0, 3.0), 0.3, 0.7), color, tuple(v * 0.72 for v in color))
    nb.out(c, "Base Color")
    return m


def panel_mat(name="mn_solar"):
    """Solar panel: neele cell + patli chaandi ki lakeerein (Object coords, panel local xy)."""
    m = L.mat(name, (0.015, 0.03, 0.10), rough=0.18, metal=0.3)
    m.use_fake_user = True
    nb = NB(m)
    x, y, _ = nb.sep(nb.tc("Object"))

    def grid(v, n, w):
        f = nb.math("FRACT", nb.math("MULTIPLY", v, n))
        return nb.math("LESS_THAN", f, w)
    line = nb.math("MAXIMUM", grid(x, 9.0, 0.045), grid(y, 9.0, 0.045))
    bus = nb.math("LESS_THAN", nb.math("FRACT", nb.math("MULTIPLY", x, 27.0)), 0.10)
    c = nb.mix(nb.math("MULTIPLY", bus, 0.25), (0.015, 0.03, 0.10), (0.25, 0.3, 0.42))
    c = nb.mix(line, c, (0.70, 0.72, 0.75))
    nb.out(c, "Base Color")
    return m


# ----------------------------------------------------------------------------- pathar
def rock_protos(material, n=6, seed=5):
    out = []
    rng = random.Random(seed)
    for i in range(n):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=3, radius=1.0)
        off = Vector((rng.uniform(-50, 50), rng.uniform(-50, 50), rng.uniform(-50, 50)))
        sc = Vector((rng.uniform(0.75, 1.25), rng.uniform(0.6, 1.0), rng.uniform(0.42, 0.78)))
        ang = rng.uniform(0.9, 1.6)
        for v in bm.verts:
            p = v.co.copy()
            r = 1.0 + 0.30 * mnoise.noise(p * 1.25 + off) + 0.14 * mnoise.noise(p * 2.9 + off) + 0.05 * mnoise.noise(p * 7.3 + off)
            # kone: kuch dishaon me kaat (chapti satah)
            for k in range(4):
                d = Vector((math.cos(k * ang + i), math.sin(k * ang * 1.3 + i), math.sin(k * 2.1 + i * 0.7))).normalized()
                lim = 0.78 + 0.12 * math.sin(k * 1.7 + i)
                proj = p.dot(d) * r
                if proj > lim:
                    r *= lim / proj
            q = p * r
            q.z = max(q.z, -0.42)
            v.co = Vector((q.x * sc.x, q.y * sc.y, q.z * sc.z))
        o = L._bm_obj(f"mn_rock_proto{i}", bm, material, smooth=True, sharp=True)
        o.hide_render = o.hide_viewport = True
        o["_hidden"] = 1
        out.append(o)
    return out


def scatter_rocks(prefix, protos, T, n, bounds, size=(0.05, 0.5), seed=1, avoid=(), power=2.2):
    """Paas ke pathar: linked copies (har ek alag object). Return list."""
    rng = random.Random(seed)
    out = []
    tries = 0
    while len(out) < n and tries < n * 40:
        tries += 1
        x = rng.uniform(bounds[0], bounds[1])
        y = rng.uniform(bounds[2], bounds[3])
        if any(abs(x - ax) < hx and abs(y - ay) < hy for ax, ay, hx, hy in avoid):
            continue
        u = rng.random()
        s = size[0] * (1 - u * (1 - (size[0] / size[1]) ** power)) ** (-1.0 / power)
        z = T.h(x, y) - s * rng.uniform(0.10, 0.30)
        src = rng.choice(protos)
        o = A.inst(src, f"{prefix}{len(out)}", (x, y, z), (rng.uniform(-0.25, 0.25), rng.uniform(-0.25, 0.25), rng.uniform(0, 6.28)),
                   (s * rng.uniform(0.8, 1.2), s * rng.uniform(0.8, 1.2), s * rng.uniform(0.7, 1.1)))
        o.hide_render = o.hide_viewport = False
        if "_hidden" in o:
            del o["_hidden"]
        out.append(o)
    return out


def merged_rocks(name, protos, T, n, bounds, size=(0.3, 2.5), seed=2, avoid=(), power=2.0):
    """Door ke pathar: sab ek mesh me (numpy)."""
    rng = np.random.default_rng(seed)
    pv = []
    for p in protos:
        me = p.data
        co = np.empty(len(me.vertices) * 3, dtype=np.float32)
        me.vertices.foreach_get("co", co)
        fc = np.empty(len(me.polygons) * 3, dtype=np.int32)
        me.polygons.foreach_get("vertices", fc)
        pv.append((co.reshape(-1, 3), fc.reshape(-1, 3)))
    cos, faces = [], []
    base = 0
    k = 0
    tries = 0
    while k < n and tries < n * 40:
        tries += 1
        x = rng.uniform(bounds[0], bounds[1])
        y = rng.uniform(bounds[2], bounds[3])
        if any(abs(x - ax) < hx and abs(y - ay) < hy for ax, ay, hx, hy in avoid):
            continue
        u = rng.random()
        s = size[0] * (1 - u * (1 - (size[0] / size[1]) ** power)) ** (-1.0 / power)
        co, fc = pv[int(rng.integers(len(pv)))]
        a = rng.uniform(0, 6.283)
        ca, sa = math.cos(a), math.sin(a)
        sx, sy, sz = s * rng.uniform(0.8, 1.2), s * rng.uniform(0.8, 1.2), s * rng.uniform(0.7, 1.1)
        c2 = np.empty_like(co)
        c2[:, 0] = (co[:, 0] * ca - co[:, 1] * sa) * sx + x
        c2[:, 1] = (co[:, 0] * sa + co[:, 1] * ca) * sy + y
        c2[:, 2] = co[:, 2] * sz + T.h(x, y) - s * 0.2
        cos.append(c2)
        faces.append(fc + base)
        base += len(co)
        k += 1
    if not cos:
        return None
    return np_mesh(name, np.vstack(cos), np.vstack(faces), protos[0].data.materials[0], smooth=True)


def footprints(name, T, paths, material, step=0.62, width=0.15, length=0.33, seed=3):
    """Joote ke nishaan: paths = [[(x, y), (x, y), ...], ...] (chalne ke raaste). Ek mesh (UV quads), zameen se 6 mm upar."""
    rng = random.Random(seed)
    co, faces, uv = [], [], []
    k = 0
    for path in paths:
        side = 1
        for (x0, y0), (x1, y1) in zip(path[:-1], path[1:]):
            d = math.hypot(x1 - x0, y1 - y0)
            if d < 1e-3:
                continue
            ux, uy = (x1 - x0) / d, (y1 - y0) / d
            nsteps = max(1, int(d / step))
            for i in range(nsteps):
                t = (i + rng.uniform(0.2, 0.8)) / nsteps
                side = -side
                a = math.atan2(uy, ux) + rng.uniform(-0.22, 0.22) + side * 0.12
                cx = x0 + ux * d * t - uy * side * 0.14 + rng.uniform(-0.03, 0.03)
                cy = y0 + uy * d * t + ux * side * 0.14 + rng.uniform(-0.03, 0.03)
                fx, fy = math.cos(a), math.sin(a)
                for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    px = cx + fx * sv * length / 2 - fy * su * width / 2
                    py = cy + fy * sv * length / 2 + fx * su * width / 2
                    co.append((px, py, T.h(px, py) + 0.006))
                    uv.append(((su + 1) / 2, (sv + 1) / 2))
                faces.append((k, k + 1, k + 2, k + 3))
                k += 4
    if not co:
        return None
    o = np_mesh(name, np.array(co), np.array(faces), material, smooth=False, uv=np.array(uv))
    noshadow(o)
    nolint(o)
    return o


# ----------------------------------------------------------------------------- Dharti (aasmaan me)
def sph_uv(nb):
    """bmesh sphere me UV nahi: Generated (0..1) se lon/lat."""
    x, y, z = nb.sep(nb.tc("Generated"))
    x, y, z = (nb.math("SUBTRACT", s, 0.5) for s in (x, y, z))
    u = nb.math("MULTIPLY_ADD", nb.math("ARCTAN2", y, x), 1.0 / (2 * math.pi))
    u.node.inputs[2].default_value = 0.5
    cl = nb.n("ShaderNodeClamp")
    cl.inputs["Min"].default_value, cl.inputs["Max"].default_value = -0.999, 0.999
    nb.put(cl.inputs["Value"], nb.math("MULTIPLY", z, 2.0))
    v = nb.math("MULTIPLY_ADD", nb.math("ARCSINE", cl.outputs[0]), 1.0 / math.pi)
    v.node.inputs[2].default_value = 0.5
    cmb = nb.n("ShaderNodeCombineXYZ")
    nb.put(cmb.inputs["X"], u)
    nb.put(cmb.inputs["Y"], v)
    return cmb.outputs[0]


def earth(name, loc, radius, lon=78.0, lat=21.0, face=(-1.0, 0.0, 0.0), bright=1.0):
    """NASA Blue Marble wali Dharti + baadal + neeli kinari. (lon, lat) wala hissa `face` disha ki taraf (dekhne wale ki taraf).
    Return dict(root, earth, clouds, atmo, mats)."""
    me_ = L.mat(name + "_surf", (0.02, 0.07, 0.20), rough=0.4)
    nb = NB(me_)
    day = nb.n("ShaderNodeTexImage")
    day.image = bpy.data.images.load(str(TEX_EARTH / "bluemarble_dec2004_5400.jpg"), check_existing=True)
    day.interpolation = "Cubic"
    nb.put(day.inputs["Vector"], sph_uv(nb))
    nb.out(nb.hsv(day.outputs["Color"], sat=1.18, val=1.0 * bright), "Base Color")
    nb.b.inputs["Specular IOR Level"].default_value = 0.3
    mc = blended(L.mat(name + "_cloud", (0.96, 0.97, 0.99), rough=0.9), 1.0)
    nb = NB(mc)
    cloud_file = TEX_EARTH / "clouds_2048.jpg"
    if cloud_file.exists():                      # NASA cloud map (optional; not on a public URL any more)
        ci = nb.n("ShaderNodeTexImage")
        ci.image = bpy.data.images.load(str(cloud_file), check_existing=True)
        nb.put(ci.inputs["Vector"], sph_uv(nb))
        nb.out(nb.mrange(ci.outputs["Color"], 0.16, 0.80), "Alpha")
    else:                                        # procedural fallback: patchy noise clouds on the sphere
        tc = nb.n("ShaderNodeTexCoord")
        nz = nb.n("ShaderNodeTexNoise")
        nz.inputs["Scale"].default_value = 2.6
        nz.inputs["Detail"].default_value = 6.0
        nz.inputs["Roughness"].default_value = 0.58
        nb.put(nz.inputs["Vector"], tc.outputs["Generated"])
        nb.out(nb.mrange(nz.outputs["Fac"], 0.50, 0.66), "Alpha")
    ma = blended(L.mat(name + "_atmo", (0.30, 0.55, 1.0), rough=1.0, emit=0.9, emit_color=(0.32, 0.58, 1.0)), 1.0)
    nb = NB(ma)
    lw = nb.n("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.72
    nb.out(nb.mrange(lw.outputs["Facing"], 0.70, 1.0, 0.0, 0.55), "Alpha")
    for m in (me_, mc, ma):
        m.use_fake_user = True
    root = A.empty(name + "_root", loc)
    e = L.sphere(name, radius, (0, 0, 0), me_, seg=96)
    c = L.sphere(name + "_clouds", radius * 1.006, (0, 0, 0), mc, seg=64)
    a = L.sphere(name + "_atmo", radius * 1.016, (0, 0, 0), ma, seg=64)
    spin = A.empty(name + "_spin", (0, 0, 0), parent=root)
    for o in (e, c):
        o.parent = spin
    a.parent = root
    # (lon, lat) -> face: pehle z pe ghumao (lon -> face ka azimuth), phir us disha ke lambvat aksh pe jhukao
    faz = math.atan2(face[1], face[0])
    spin.rotation_mode = "ZYX"
    spin.rotation_euler = (0.0, 0.0, faz - math.radians(lon))
    tilt = A.empty(name + "_tilt", (0, 0, 0), parent=root)
    spin.parent = tilt
    axis = Vector((-math.sin(faz), math.cos(faz), 0.0))
    fel = math.asin(max(-1.0, min(1.0, face[2] / max(1e-6, Vector(face).length))))
    tilt.rotation_mode = "QUATERNION"
    from mathutils import Quaternion
    tilt.rotation_quaternion = Quaternion(axis, math.radians(lat) - fel)
    objs = [root, tilt, spin, e, c, a]
    noshadow([e, c, a])
    nolint([e, c, a])
    return dict(root=root, earth=e, clouds=c, atmo=a, spin=spin, objs=objs, mats=[me_, mc, ma])


# ----------------------------------------------------------------------------- tiranga
def flag(name, loc, rot_z=0.0, pole_h=2.3, w=0.92, h=0.61, chakra=True):
    """Jhanda: khamba + upar aadi salaakh (Chaand pe hawa nahi, isliye salaakh se tana) + kapda (halki silwatein)."""
    m_pole = L.mat(name + "_pole", (0.78, 0.72, 0.55), rough=0.3, metal=0.9)
    cols = {"saffron": (1.0, 0.32, 0.035), "white": (0.92, 0.92, 0.90), "green": (0.012, 0.26, 0.012)}
    mats = []
    for k, c in cols.items():
        mm = L.mat(f"{name}_{k}", c, rough=0.75)
        nb = NB(mm)
        obj = nb.tc("Object")
        wv = nb.n("ShaderNodeTexWave")
        wv.inputs["Scale"].default_value = 260.0
        nb.put(wv.inputs["Vector"], obj)
        nb.out(nb.bump(wv.outputs["Fac"], 0.25, 0.001), "Normal")
        try:
            mm.use_backface_culling = False
        except AttributeError:
            pass
        mm.use_fake_user = True
        mats.append(mm)
    m_navy = L.mat(name + "_navy", (0.0, 0.0, 0.22), rough=0.7)
    root = A.empty(name + "_root", loc, rot=(0, 0, math.radians(rot_z)))
    pole = L.cylinder(name + "_p", 0.014, pole_h, (0, 0, pole_h / 2), material=m_pole, verts=12)
    rod = L.cylinder(name + "_r", 0.008, w + 0.06, ((w + 0.06) / 2, 0, pole_h - 0.03), rot=(0, math.pi / 2, 0), material=m_pole, verts=10)
    nx, nz = 30, 20
    co, faces = [], []
    mi = []
    for i in range(nx + 1):
        for j in range(nz + 1):
            u, v = i / nx, j / nz
            x = 0.02 + u * w
            z = pole_h - 0.04 - v * h
            # upar salaakh se bandha (v=0): silwat neeche zyada
            y = 0.035 * v * math.sin(u * 9.0 + v * 2.0) + 0.02 * v * math.sin(u * 23.0 + 1.3) + 0.012 * mnoise.noise(Vector((u * 5, v * 5, 1.7))) * v
            x -= 0.02 * v * u
            co.append((x, y, z))
    for i in range(nx):
        for j in range(nz):
            a = i * (nz + 1) + j
            faces.append((a, a + nz + 1, a + nz + 2, a + 1))
            v = (j + 0.5) / nz
            mi.append(0 if v < 1 / 3 else (1 if v < 2 / 3 else 2))
    cloth = np_mesh(name + "_cloth", np.array(co), np.array(faces), None, smooth=True)
    for mm in mats:
        cloth.data.materials.append(mm)
    cloth.data.polygons.foreach_set("material_index", np.array(mi, dtype=np.int32))
    objs = [pole, rod, cloth]
    if chakra:
        r = h / 3 * 0.42
        cz = pole_h - 0.04 - h / 2
        cx = 0.02 + w / 2 - 0.01
        items = []
        for sgn in (-1, 1):
            ring = L.torus(f"{name}_ch{sgn}", r, r * 0.07, (cx, sgn * 0.012, cz), rot=(math.pi / 2, 0, 0), material=m_navy, seg=40)
            objs.append(ring)
            for k in range(24):
                a = k * math.pi / 12
                sp = L.box(f"{name}_sp{sgn}_{k}", (r * 0.94, 0.0015, r * 0.035), (cx + math.cos(a) * r * 0.47, sgn * 0.012, cz + math.sin(a) * r * 0.47),
                           m_navy, rot=(0, -a, 0))
                items.append(sp)
        bpy.context.view_layer.update()
        objs.append(L.join(items, name + "_spokes"))
    for o in objs:
        o.parent = root
    return dict(root=root, objs=[root] + objs, cloth=cloth, mats=mats + [m_pole, m_navy])


# ----------------------------------------------------------------------------- lander
def _mats_lander(prefix):
    return dict(
        foil=foil_mat(prefix + "_foil"),
        foil_d=foil_mat(prefix + "_foil_dark", color=(0.20, 0.15, 0.10), metal=0.6, rough=0.42),
        alu=L.mat(prefix + "_alu", (0.72, 0.73, 0.74), rough=0.38, metal=0.85),
        grey=L.mat(prefix + "_grey", (0.36, 0.37, 0.38), rough=0.5, metal=0.5),
        dark=L.mat(prefix + "_dark", (0.03, 0.03, 0.035), rough=0.45, metal=0.6),
        white=L.mat(prefix + "_white", (0.86, 0.86, 0.84), rough=0.5),
        solar=panel_mat(prefix + "_solar"),
        glass=L.mat(prefix + "_glass", (0.02, 0.03, 0.05), rough=0.06, metal=0.6),
    )


def _strut(name, p0, p1, r, material):
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    o = L.cylinder(name, r, d.length, (p0 + p1) / 2, material=material, verts=10)
    o.rotation_euler = d.to_track_quat("Z", "Y").to_euler()
    return o


def _legs(prefix, M, n, r_top, z_top, r_foot, z_low, strut_r=0.035, pad_r=0.22, a0=math.pi / 4):
    objs = []
    for k in range(n):
        a = a0 + k * 2 * math.pi / n
        ca, sa = math.cos(a), math.sin(a)
        top = (ca * r_top, sa * r_top, z_top)
        foot = (ca * r_foot, sa * r_foot, 0.07)
        objs.append(_strut(f"{prefix}_leg{k}", top, foot, strut_r, M["alu"]))
        # neeche ke do sahaare (V)
        for s in (-1, 1):
            b = a + s * 0.42
            low = (math.cos(b) * r_top * 0.98, math.sin(b) * r_top * 0.98, z_low)
            mid = tuple(Vector(top).lerp(Vector(foot), 0.62))
            objs.append(_strut(f"{prefix}_leg{k}v{s}", low, mid, strut_r * 0.6, M["alu"]))
        objs.append(A.lathe_z(f"{prefix}_pad{k}", [(0.0, 0.0), (pad_r * 0.8, 0.0), (pad_r, 0.05), (pad_r * 0.96, 0.075), (0.0, 0.055)], M["foil"], steps=20))
        objs[-1].location = (foot[0], foot[1], 0.0)
        objs.append(L.sphere(f"{prefix}_ball{k}", strut_r * 1.6, foot, M["grey"], seg=10))
    return objs


def lander_small(name, loc, rot_z=0.0, brand=True):
    """Chhota lander (kisi asli yaan ki nakal nahi): sunehri panni wala ashtkon dabba, 4 paon, do solar panel, dish, ramp."""
    M = _mats_lander(name)
    P = A.Part(name, loc, kind="prop")
    parts = {k: [] for k in M}

    def add(o, key):
        parts[key].append(o)
        return o
    add(L.cylinder(name + "_body", 1.05, 0.95, (0, 0, 1.22), material=M["foil"], verts=8, smooth=False), "foil")
    add(L.cylinder(name + "_low", 0.80, 0.22, (0, 0, 0.66), material=M["foil_d"], verts=8, smooth=False), "foil_d")
    add(L.cylinder(name + "_deck", 1.0, 0.05, (0, 0, 1.72), material=M["alu"], verts=8, smooth=False), "alu")
    add(L.cone(name + "_nozzle", 0.30, 0.13, 0.36, (0, 0, 0.40), material=M["dark"], verts=20), "dark")
    for k in range(4):
        a = k * math.pi / 2
        add(L.cone(f"{name}_thr{k}", 0.07, 0.035, 0.12, (math.cos(a) * 0.62, math.sin(a) * 0.62, 0.52), material=M["dark"], verts=12), "dark")
    for o in _legs(name, M, 4, 0.98, 1.35, 1.78, 0.78):
        add(o, "foil" if "_pad" in o.name else ("grey" if "_ball" in o.name else "alu"))
    # deck ka saaman
    for i, (x, y, sx, sy, sz, mk) in enumerate(((0.35, 0.3, 0.42, 0.32, 0.26, "white"), (-0.38, 0.22, 0.3, 0.3, 0.2, "alu"), (0.1, -0.42, 0.5, 0.26, 0.16, "foil"),
                                                (-0.45, -0.3, 0.22, 0.22, 0.34, "white"), (0.55, -0.15, 0.16, 0.16, 0.12, "dark"))):
        add(L.box(f"{name}_inst{i}", (sx, sy, sz), (x, y, 1.745 + sz / 2), M[mk], bevel=0.012), mk)
    add(L.cylinder(name + "_mast", 0.02, 0.9, (-0.2, 0.55, 2.2), material=M["alu"], verts=8), "alu")
    dish = A.lathe_z(name + "_dish", [(0.0, 0.0), (0.12, 0.012), (0.24, 0.05), (0.33, 0.115), (0.335, 0.125), (0.24, 0.062), (0.12, 0.024), (0.0, 0.012)], M["white"], steps=28)
    dish.location = (-0.2, 0.55, 2.62)
    dish.rotation_euler = (math.radians(38), 0, math.radians(200))
    add(dish, "white")
    add(L.cylinder(name + "_feed", 0.012, 0.2, (-0.2, 0.55, 2.74), material=M["dark"], verts=6), "dark")
    for i, (x, y) in enumerate(((0.7, 0.55), (-0.75, -0.5))):
        add(L.cylinder(f"{name}_ant{i}", 0.006, 0.7, (x, y, 2.1), material=M["alu"], verts=6), "alu")
    add(L.box(name + "_cam", (0.1, 0.14, 0.1), (0.62, 0.62, 1.86), M["dark"], bevel=0.01), "dark")
    add(L.cylinder(name + "_lens", 0.035, 0.05, (0.62, 0.71, 1.86), rot=(math.pi / 2, 0, 0), material=M["glass"], verts=14), "glass")
    # do solar panel (+x, -x): upar se kabze pe, tirchhe
    panels = []
    for s in (-1, 1):
        ph = A.empty(f"{name}_ph{s}", (s * 1.0, 0, 1.70), parent=P.root)
        pn = L.box(f"{name}_panel{s}", (1.3, 0.035, 0.88), (0, 0, -0.44), M["solar"])
        fr = L.box(f"{name}_pframe{s}", (1.36, 0.03, 0.94), (0, 0.006, -0.44), M["alu"])
        hg = A.empty(f"{name}_ptilt{s}", (0, 0, 0), parent=ph, rot=(0, 0, s * math.pi / 2))
        for o in (pn, fr):
            o.parent = hg
        hg.rotation_euler = (math.radians(-38), 0, s * math.pi / 2)
        panels += [ph, hg, pn, fr]
    # ramp (-y): do patri + seedhiyan
    ramp = []
    for s in (-1, 1):
        ramp.append(_strut(f"{name}_rail{s}", (s * 0.28, -0.95, 0.80), (s * 0.28, -2.35, 0.06), 0.022, M["alu"]))
    for i in range(7):
        t = (i + 0.5) / 7
        ramp.append(L.box(f"{name}_rung{i}", (0.56, 0.05, 0.012), (0, -0.95 - 1.4 * t, 0.80 - 0.74 * t + 0.02), M["alu"], rot=(math.radians(-27.9), 0, 0)))
    for o in ramp:
        add(o, "alu")
    joined = []
    bpy.context.view_layer.update()
    for key, objs in parts.items():
        if objs:
            j = L.join(objs, f"{name}_{key}")
            L.shade_smooth(j, True, True)
            P.add(j, key)
            joined.append(j)
    for o in panels:
        if o.parent is None:
            o.parent = P.root
        P["all"].append(o)
    if brand:
        b = A.brand(name + "_brand", size=0.11, style="plate", parent=P.root, loc=(0, -0.985, 1.30), rot=(math.pi / 2, 0, 0))
        P["all"] += [b["root"], b["text"], b["plate"]]
        P["brand"] = b["text"]
    P.root.rotation_euler = (0, 0, math.radians(rot_z))
    P["mats"] = list(M.values())
    return P


def lander_lm(name, loc, rot_z=0.0):
    """1971 jaisa do-manzila lander (door se pehchaan ke liye; kisi asli yaan ka exact naksha nahi): neeche sunehri/kaali panni
    wala ashtkon + 4 paon + seedhi, upar chaandi sa kona-daar cabin, tirchhi khidkiyan, antenna, thruster ke guchhe."""
    M = _mats_lander(name)
    P = A.Part(name, loc, kind="prop")
    parts = {k: [] for k in M}

    def add(o, key):
        parts[key].append(o)
        return o
    # neeche ki manzil
    add(L.cylinder(name + "_d_body", 2.1, 1.55, (0, 0, 2.05), material=M["foil"], verts=8, smooth=False), "foil")
    for k in range(4):
        a = k * math.pi / 2
        add(L.box(f"{name}_d_blk{k}", (1.25, 0.06, 1.3), (math.cos(a) * 1.96, math.sin(a) * 1.96, 2.05), M["foil_d"], rot=(0, 0, a + math.pi / 2)), "foil_d")
    add(L.cone(name + "_d_noz", 0.75, 0.3, 0.95, (0, 0, 0.95), material=M["dark"], verts=24), "dark")
    add(L.cylinder(name + "_d_deck", 2.0, 0.08, (0, 0, 2.86), material=M["grey"], verts=8, smooth=False), "grey")
    for o in _legs(name, M, 4, 2.0, 2.55, 4.35, 1.4, strut_r=0.07, pad_r=0.46, a0=0.0):
        add(o, "foil" if "_pad" in o.name else ("grey" if "_ball" in o.name else "alu"))
    # seedhi + chabutra (-y wala paon a0=... : a = 3*pi/2)
    for s in (-1, 1):
        add(_strut(f"{name}_ladL{s}", (s * 0.22, -2.05, 2.55), (s * 0.22, -3.75, 0.65), 0.02, M["alu"]), "alu")
    for i in range(9):
        t = (i + 0.5) / 9
        add(L.cylinder(f"{name}_rung{i}", 0.015, 0.46, (0, -2.05 - 1.7 * t, 2.55 - 1.9 * t), rot=(0, math.pi / 2, 0), material=M["alu"], verts=8), "alu")
    add(L.box(name + "_porch", (0.9, 0.75, 0.05), (0, -2.15, 2.92), M["grey"]), "grey")
    # upar ki manzil (cabin)
    add(L.cylinder(name + "_a_cab", 1.15, 2.3, (0, 0.1, 4.05), rot=(0, math.pi / 2, 0), material=M["alu"], verts=12, smooth=False), "alu")
    add(L.box(name + "_a_front", (1.9, 0.9, 1.5), (0, -0.95, 4.05), M["alu"], bevel=0.12), "alu")
    add(L.box(name + "_a_mid", (2.6, 1.3, 0.9), (0, 0.15, 3.35), M["grey"], bevel=0.1), "grey")
    for s in (-1, 1):
        add(L.sphere(f"{name}_a_tank{s}", 0.62, (s * 1.55, 0.35, 3.75), M["foil"], seg=16), "foil")
        w = L.box(f"{name}_a_win{s}", (0.55, 0.04, 0.5), (s * 0.5, -1.41, 4.25), M["glass"])
        w.rotation_euler = (math.radians(-18), math.radians(s * 22), 0)
        add(w, "glass")
        # thruster ke guchhe
        qx, qy, qz = s * 1.55, -0.75, 4.75
        add(L.box(f"{name}_rcs_b{s}", (0.22, 0.22, 0.22), (qx, qy, qz), M["grey"]), "grey")
        for i, d in enumerate(((1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))):
            c = L.cone(f"{name}_rcs{s}_{i}", 0.07, 0.03, 0.16, (qx + d[0] * 0.19, qy + d[1] * 0.19, qz + d[2] * 0.19), material=M["dark"], verts=10)
            c.rotation_euler = Vector(d).to_track_quat("-Z", "Y").to_euler()
            add(c, "dark")
    add(L.cylinder(name + "_a_hatch", 0.42, 0.12, (0, -1.42, 3.72), rot=(math.pi / 2, 0, 0), material=M["grey"], verts=16), "grey")
    add(L.cylinder(name + "_a_tunnel", 0.48, 0.35, (0, 0.2, 5.3), material=M["grey"], verts=16), "grey")
    add(L.cylinder(name + "_a_mast", 0.025, 1.1, (0.75, 0.5, 5.6), material=M["alu"], verts=8), "alu")
    dish = A.lathe_z(name + "_a_dish", [(0.0, 0.0), (0.18, 0.02), (0.36, 0.08), (0.46, 0.15), (0.465, 0.16), (0.36, 0.095), (0.18, 0.034), (0.0, 0.015)], M["white"], steps=28)
    dish.location = (0.75, 0.5, 6.15)
    dish.rotation_euler = (math.radians(50), 0, math.radians(150))
    add(dish, "white")
    add(L.cylinder(name + "_a_ant", 0.008, 1.3, (-0.8, 0.6, 5.7), material=M["alu"], verts=6), "alu")
    bpy.context.view_layer.update()
    for key, objs in parts.items():
        if objs:
            j = L.join(objs, f"{name}_{key}")
            L.shade_smooth(j, True, True)
            P.add(j, key)
    P.root.rotation_euler = (0, 0, math.radians(rot_z))
    P["mats"] = list(M.values())
    return P


# ----------------------------------------------------------------------------- cricket ka saaman
def wood_mat(name, tint=(0.80, 0.66, 0.44), rough=0.5, scale=1.0):
    """Halki lakdi (willow/ash): resha Z ki taraf (bat aur stump dono Z pe lambe). Photo texture gehra tha, isliye procedural."""
    m = L.mat(name, tint, rough=rough)
    m.use_fake_user = True
    nb = NB(m)
    obj = nb.tc("Object")
    v = nb.mapping(obj, (95.0 * scale, 95.0 * scale, 3.2 * scale))
    g1 = nb.noise(v, 1.0, 5.0, 0.6)
    v2 = nb.mapping(obj, (260.0 * scale, 260.0 * scale, 9.0 * scale))
    g2 = nb.noise(v2, 1.0, 3.0)
    dark = tuple(c * 0.74 for c in tint)
    light = tuple(min(1.0, c * 1.10) for c in tint)
    c = nb.mix(nb.mrange(g1, 0.35, 0.65), dark, light)
    c = nb.mix(nb.mrange(g2, 0.42, 0.62, 0.0, 0.35), c, tuple(c_ * 0.62 for c_ in tint))
    nb.out(c, "Base Color")
    nb.out(nb.bump(g1, 0.25, 0.002), "Normal")
    nb.out(nb.mrange(g1, 0.3, 0.7, rough * 0.85, min(1.0, rough * 1.2)), "Roughness")
    return m


def cricket_bat(name, brand=True, sticker=(0.02, 0.45, 0.95)):
    """Bat (apna banaya, koi brand nahi). Local: +Z blade ki nok ki taraf, +Y sapaat chehra, origin handle pe (upar ke sire se 0.19 m).
    Kul lambai 0.93 m. Return Part (root)."""
    P = A.Part(name, (0, 0, 0), kind="prop")
    m_wood = wood_mat(name + "_willow")
    m_grip = L.mat(name + "_grip", sticker, rough=0.7)
    nb = NB(m_grip)
    wv = nb.n("ShaderNodeTexWave")
    wv.bands_direction = "Z"
    wv.inputs["Scale"].default_value = 95.0
    nb.put(wv.inputs["Vector"], nb.tc("Object"))
    nb.out(nb.bump(wv.outputs["Fac"], 0.8, 0.002), "Normal")
    m_tape = L.mat(name + "_tape", (0.9, 0.9, 0.88), rough=0.6)
    m_stk = L.mat(name + "_sticker", sticker, rough=0.35)
    m_stk2 = L.mat(name + "_sticker2", (0.95, 0.55, 0.05), rough=0.35)
    # blade: z 0.11 (kandha) .. 0.74 (nok); cross-section 10 bindu (chehra +y sapaat, peeth -y pe ubhri)
    secs = [  # z, chaudai, kinare ki motai, peeth ki motai
        (0.110, 0.040, 0.030, 0.034), (0.150, 0.075, 0.022, 0.034), (0.185, 0.106, 0.018, 0.036), (0.300, 0.108, 0.022, 0.044),
        (0.460, 0.108, 0.030, 0.060), (0.560, 0.108, 0.034, 0.064), (0.660, 0.108, 0.030, 0.050), (0.715, 0.104, 0.022, 0.034),
        (0.735, 0.092, 0.014, 0.020), (0.742, 0.070, 0.006, 0.008)]
    co, faces = [], []
    npts = 12
    for z, w, e, s in secs:
        hw = w / 2
        ring = [(-hw, 0.0), (-hw * 0.5, 0.004), (0.0, 0.006), (hw * 0.5, 0.004), (hw, 0.0),          # chehra (halka gol)
                (hw, -e * 0.55), (hw * 0.86, -e), (hw * 0.42, -(e + (s - e) * 0.72)), (0.0, -s),       # peeth
                (-hw * 0.42, -(e + (s - e) * 0.72)), (-hw * 0.86, -e), (-hw, -e * 0.55)]
        for x, y in ring:
            co.append((x, y + 0.012, z))
    for i in range(len(secs) - 1):
        for j in range(npts):
            a = i * npts + j
            b = i * npts + (j + 1) % npts
            faces.append((a, b, b + npts, a + npts))
    blade = np_mesh(name + "_blade", np.array(co), np.array(faces), m_wood, smooth=True)
    bmx = bmesh.new()
    bmx.from_mesh(blade.data)
    bmx.verts.ensure_lookup_table()
    bmesh.ops.contextual_create(bmx, geom=[v for v in bmx.verts if abs(v.co.z - secs[0][0]) < 1e-5])
    bmesh.ops.contextual_create(bmx, geom=[v for v in bmx.verts if abs(v.co.z - secs[-1][0]) < 1e-5])
    bmesh.ops.recalc_face_normals(bmx, faces=bmx.faces[:])
    bmx.to_mesh(blade.data)
    bmx.free()
    L.shade_smooth(blade, True, True)
    handle = L.cylinder(name + "_handle", 0.0165, 0.34, (0, 0, -0.02), material=m_grip, verts=20)
    cap = L.cylinder(name + "_cap", 0.0195, 0.022, (0, 0, -0.195), material=m_grip, verts=20)
    splice = L.cone(name + "_splice", 0.0165, 0.004, 0.16, (0, 0, 0.20), material=m_wood, verts=4)
    splice.rotation_euler = (math.pi, 0, math.pi / 4)
    tape = L.cylinder(name + "_tape", 0.0172, 0.018, (0, 0, 0.142), material=m_tape, verts=20)
    for o in (blade, handle, cap, tape):
        P.add(o)
    bpy.data.objects.remove(splice)
    # sticker: chehre pe do patti + naam (lambai ki taraf likha), peeth pe ek patti
    fy = 0.0185
    for i, (z, hgt, mm) in enumerate(((0.235, 0.05, m_stk), (0.275, 0.012, m_stk2), (0.655, 0.03, m_stk))):
        s = L.box(f"{name}_stk{i}", (0.100, 0.0008, hgt), (0, fy, z), mm)
        P.add(s)
    if brand:
        rot = Matrix(((0, 1, 0), (0, 0, 1), (1, 0, 0))).to_euler()
        b = A.brand(name + "_brand", size=0.058, style="paint", parent=P.root, loc=(0, fy + 0.0006, 0.455), rot=rot, color=(0.03, 0.07, 0.25))
        P["all"] += [b["root"], b["text"]]
        P["brand"] = b["text"]
    P["mats"] = [m_wood, m_grip, m_tape, m_stk, m_stk2]
    return P


def stumps(name, loc, rot_z=0.0, bails=True):
    """Teen stump + do gilli. Origin beech wale stump ki jad. Wicket ki chaudai y ki taraf (pitch x ki taraf ho to rot 0)."""
    m = wood_mat(name + "_ash", tint=(0.86, 0.72, 0.50), rough=0.4)
    m_band = L.mat(name + "_band", (0.02, 0.45, 0.95), rough=0.4)
    root = A.empty(name + "_root", loc, rot=(0, 0, math.radians(rot_z)))
    objs = []
    for k, y in enumerate((-0.0953, 0.0, 0.0953)):
        prof = [(0.0, -0.12), (0.006, -0.10), (0.019, -0.02), (0.019, 0.685), (0.0165, 0.692), (0.0165, 0.70), (0.019, 0.706), (0.017, 0.711), (0.0, 0.711)]
        s = A.lathe_z(f"{name}_s{k}", prof, m, steps=18, close=False)
        s.location = (0, y, 0)
        objs.append(s)
        objs.append(L.cylinder(f"{name}_b{k}", 0.0195, 0.05, (0, y, 0.52), material=m_band, verts=18))
    bl = []
    if bails:
        for k, y in enumerate((-0.0477, 0.0477)):
            prof = [(0.0, -0.055), (0.006, -0.052), (0.006, -0.03), (0.011, -0.024), (0.0125, 0.0), (0.011, 0.024), (0.006, 0.03), (0.006, 0.052), (0.0, 0.055)]
            b = A.lathe_z(f"{name}_bail{k}", prof, m, steps=14, close=False)
            b.rotation_euler = (math.pi / 2, 0, 0)
            b.location = (0, y, 0.716)
            bl.append(b)
    for o in objs + bl:
        o.parent = root
    return dict(root=root, objs=[root] + objs + bl, bails=bl, mats=[m, m_band])


def load_ball(name="ball", radius=0.036):
    """Sketchfab ki leather ball (CC-BY): do mesh jod ke ek, naap asli (7.2 cm)."""
    import models as MD
    objs = MD._import(MD.MODELS / "p23_ball_leather" / "scene.gltf")
    bpy.context.view_layer.update()
    meshes = [o for o in objs if o.type == "MESH"]
    others = [o.name for o in objs if o.type != "MESH"]
    j = L.join(meshes, "_ball_tmp") if len(meshes) > 1 else meshes[0]
    mw = j.matrix_world.copy()
    j.parent = None
    j.matrix_world = mw
    for nm in others:
        o = bpy.data.objects.get(nm)
        if o is not None and o is not j:
            bpy.data.objects.remove(o)
    bpy.context.view_layer.update()
    j.data.transform(j.matrix_world)
    j.matrix_world = Matrix.Identity(4)
    co = np.empty(len(j.data.vertices) * 3, dtype=np.float32)
    j.data.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    c = (co.max(0) + co.min(0)) / 2
    r = float((co.max(0) - co.min(0)).max()) / 2
    co = (co - c) * (radius / r)
    j.data.vertices.foreach_set("co", co.ravel())
    j.data.update()
    j.name = name
    return j


def import_baked(folder):
    """glTF import -> saare mesh ke vertex duniya ke coords me (numpy). Return objs, meshes, data, lo, hi."""
    import models as MD
    objs = MD._import(MD.MODELS / folder / "scene.gltf")
    bpy.context.view_layer.update()
    meshes = [o for o in objs if o.type == "MESH"]
    lo = np.array([1e18] * 3)
    hi = -lo
    data = []
    for o in meshes:
        n = len(o.data.vertices)
        co = np.empty(n * 3, dtype=np.float32)
        o.data.vertices.foreach_get("co", co)
        mw = np.array(o.matrix_world, dtype=np.float64)
        w = co.reshape(-1, 3).astype(np.float64) @ mw[:3, :3].T + mw[:3, 3]
        data.append(w)
        lo = np.minimum(lo, w.min(axis=0))
        hi = np.maximum(hi, w.max(axis=0))
    return objs, meshes, data, lo, hi


def bake(objs, meshes, data, fn):
    """Har mesh ke vertex fn(w) se badlo, object identity pe; baaki (empties) hatao."""
    for o, w in zip(meshes, data):
        w2 = fn(w).astype(np.float32)
        me = o.data
        if me.users > 1:
            me = o.data = me.copy()
        mw = o.matrix_world.copy()
        me.vertices.foreach_set("co", w2.reshape(-1))
        me.update()
        o.parent = None
        o.matrix_world = Matrix.Identity(4)
        if mw.determinant() < 0:
            me.flip_normals()
    names = [o.name for o in objs if o.type != "MESH"]
    for nm in names:
        o = bpy.data.objects.get(nm)
        if o is not None:
            bpy.data.objects.remove(o)
    return meshes


# ----------------------------------------------------------------------------- ball ka raasta (physics)
def traj_vacuum(v0, ang_deg, g, z0=1.0, n=400):
    """Bina hawa: (t, x, z) arrays, zameen (z=0) tak."""
    a = math.radians(ang_deg)
    vx, vz = v0 * math.cos(a), v0 * math.sin(a)
    tf = (vz + math.sqrt(vz * vz + 2 * g * z0)) / g
    t = np.linspace(0.0, tf, n)
    return t, vx * t, z0 + vz * t - 0.5 * g * t * t


def traj_drag(v0, ang_deg, g=G_EARTH, z0=1.0, mass=0.160, radius=0.0358, cd=0.45, rho=1.2, dt=0.002):
    """Hawa ke saath (Dharti): numeric. (t, x, z) arrays."""
    a = math.radians(ang_deg)
    vx, vz = v0 * math.cos(a), v0 * math.sin(a)
    k = 0.5 * rho * cd * math.pi * radius * radius / mass
    x, z, t = 0.0, z0, 0.0
    T, X, Z = [0.0], [0.0], [z0]
    while z > 0.0 and t < 60.0:
        v = math.hypot(vx, vz)
        vx += -k * v * vx * dt
        vz += (-g - k * v * vz) * dt
        x += vx * dt
        z += vz * dt
        t += dt
        T.append(t)
        X.append(x)
        Z.append(max(z, 0.0))
    return np.array(T), np.array(X), np.array(Z)


class Flight:
    """Ek shot ka raasta: start bindu p0 (duniya), disha (xy me kon), (t, x, z) table. at(t) -> duniya ka bindu."""

    def __init__(self, tab, p0, heading_deg=0.0, ground=None):
        self.t, self.x, self.z = tab
        self.p0 = Vector(p0)
        h = math.radians(heading_deg)
        self.dir = Vector((math.cos(h), math.sin(h), 0.0))
        self.tf = float(self.t[-1])
        self.range = float(self.x[-1])
        self.apex = float(self.z.max())
        self.ground = ground

    def at(self, t):
        t = min(max(t, 0.0), self.tf)
        x = float(np.interp(t, self.t, self.x))
        z = float(np.interp(t, self.t, self.z))
        p = self.p0 + self.dir * x
        return Vector((p.x, p.y, self.p0.z - float(self.z[0]) + z))

    def vel(self, t, dt=0.01):
        return (self.at(t + dt) - self.at(t - dt)) / (2 * dt)

    def points(self, n=120, t0=0.0, t1=None):
        t1 = self.tf if t1 is None else t1
        return [self.at(t0 + (t1 - t0) * i / (n - 1)) for i in range(n)]


def trail(name, pts, r, material, res=3):
    """Raaste ki chamakti lakeer (curve tube). Dikhana: o.data.bevel_factor_end 0 -> 1 (bindu waqt me barabar = waqt ka hissa)."""
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = res
    cu.use_fill_caps = True
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for i, p in enumerate(pts):
        sp.points[i].co = (p[0], p[1], p[2], 1.0)
    o = bpy.data.objects.new(name, cu)
    bpy.context.collection.objects.link(o)
    o.data.materials.append(material)
    noshadow(o)
    nolint(o)
    return o


def reveal(o, f0, f1, u0=0.0, u1=1.0):
    """trail ko f0..f1 me u0 -> u1 tak badhao (linear)."""
    cu = o.data
    cu.bevel_factor_start = 0.0
    for f, u in ((f0, u0), (f1, u1)):
        cu.bevel_factor_end = u
        cu.keyframe_insert("bevel_factor_end", frame=f)
    for fc in L.fcurves(cu):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def ring(name, T, centre, radius, width, material, seg=240, lift=0.35, arc=(0.0, 360.0)):
    """Zameen pe leti chamakti patti (doori ka daayra): zameen ki oonchai ke saath."""
    a0, a1 = math.radians(arc[0]), math.radians(arc[1])
    full = abs(arc[1] - arc[0]) >= 359.9
    n = seg if full else seg + 1
    ang = a0 + (a1 - a0) * np.arange(n) / (seg if True else n)
    co = []
    for rr in (radius - width / 2, radius + width / 2):
        x = centre[0] + rr * np.cos(ang)
        y = centre[1] + rr * np.sin(ang)
        z = T.heights(x, y) + lift
        co.append(np.stack([x, y, z], 1))
    co = np.vstack(co)
    faces = []
    for i in range(n - (0 if full else 1)):
        j = (i + 1) % n
        faces.append((i, j, n + j, n + i))
    o = np_mesh(name, co, np.array(faces), material, smooth=False)
    noshadow(o)
    nolint(o)
    return o


# ----------------------------------------------------------------------------- dhool (ballistic, shape keys)
def dust_burst(name, material, n=500, seed=1, speed=(1.2, 4.5), cone=(20.0, 75.0), size=(0.012, 0.04), fan=None):
    """Dhool ke daane jo bina hawa ke seedhe parabola me udte hain. Ek mesh: har daana ek tikon. Shape key 'V' (value = t sec) raftaar,
    'G' (value = t^2) gravity ki khinchai (1 m/s2 ke liye: fire() g se guna karta hai). cone = (min, max) uthaan degrees.
    fan = (azimuth, spread deg) to ek taraf ka pankha (paon ke peeche), None = chaaron taraf."""
    rng = np.random.default_rng(seed)
    el = np.radians(rng.uniform(cone[0], cone[1], n))
    az = rng.uniform(0, 2 * math.pi, n) if fan is None else np.radians(fan[0] + rng.normal(0, fan[1] / 2.2, n))
    sp = rng.uniform(speed[0], speed[1], n) * rng.uniform(0.35, 1.0, n) ** 0.7
    v = np.stack([np.cos(el) * np.cos(az) * sp, np.cos(el) * np.sin(az) * sp, np.sin(el) * sp], 1)
    p0 = np.stack([rng.normal(0, 0.06, n), rng.normal(0, 0.06, n), rng.uniform(0.0, 0.03, n)], 1)
    s = rng.uniform(size[0], size[1], n)
    tri = rng.normal(0, 1, (n, 3, 3))
    tri = tri / np.linalg.norm(tri, axis=2, keepdims=True) * s[:, None, None]
    co = (p0[:, None, :] + tri).reshape(-1, 3)
    faces = np.arange(n * 3).reshape(n, 3)
    o = np_mesh(name, co, faces, material, smooth=False)
    o.shape_key_add(name="Basis")
    kv = o.shape_key_add(name="V")
    kg = o.shape_key_add(name="G")
    kv.slider_max = kg.slider_max = 1000.0
    vv = (co + np.repeat(v, 3, axis=0)).astype(np.float32)
    gg = co.astype(np.float32).copy()
    gg[:, 2] -= 0.5
    kv.data.foreach_set("co", vv.ravel())
    kg.data.foreach_set("co", gg.ravel())
    kv.value = kg.value = 0.0
    noshadow(o)
    nolint(o)
    o.hide_render = o.hide_viewport = True
    return o


def fire(o, f0, loc, g=G_MOON, dur=4.0, fps=30, time_scale=1.0, rot_z=None, scale=1.0):
    """dust_burst ko frame f0 pe `loc` se chhodo. dur sec (asli waqt), time_scale < 1 = slow motion."""
    o.location = loc
    if rot_z is not None:
        o.rotation_euler = (0, 0, math.radians(rot_z))
    o.scale = (scale, scale, scale)
    kb = o.data.shape_keys.key_blocks
    nfr = int(dur / time_scale * fps)
    for i in range(0, nfr + 1):
        t = i / fps * time_scale
        kb["V"].value = t
        kb["G"].value = g * t * t
        kb["V"].keyframe_insert("value", frame=f0 + i)
        kb["G"].keyframe_insert("value", frame=f0 + i)
    for fc in L.fcurves(o.data.shape_keys):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    o.hide_render = o.hide_viewport = f0 > 1
    L.key_hide(o, 1, f0 > 1)
    if f0 > 1:
        L.key_hide(o, f0, False)
    L.key_hide(o, f0 + nfr, True)
    return f0 + nfr
