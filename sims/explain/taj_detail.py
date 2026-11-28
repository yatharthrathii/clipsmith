"""Taj model detail layer: probe maps (taj_probe raycasts) -> per face: pishtaq calligraphy band, iwan arch outline inlay,
side-arch panels + outlines + jaali + dark recess, spandrel florals, dado band; plinth blind panels; marble AO.
Geometry har face ke LOCAL frame me banti hai: local x = u (face ke saath), local z = z, local y = oy * v (v = outward coordinate),
object rotation z se world me. Faces: north (+y), south (-y), east (+x), west (-x)."""
import collections
import math

import bpy
import bmesh
from mathutils import Vector

import lib as L
import taj_probe as TP

FACES = {"north": (0.0, 1.0), "south": (0.0, -1.0), "east": (math.pi / 2, -1.0), "west": (math.pi / 2, 1.0)}   # rot_z, oy
PROUD = 0.07


# ----------------------------------------------------------------------------- materials
def _nodes(m):
    nt = m.node_tree
    return nt, nt.nodes, nt.links, nt.nodes["Principled BSDF"]


def m_callig(name="taj_callig"):
    """Kaali patti + cream lehardar strokes (calligraphy ka ehsaas, asli text nahi)."""
    m = L.mat(name, (0.03, 0.03, 0.035), rough=0.35)
    nt, nodes, links, b = _nodes(m)
    tc = nodes.new("ShaderNodeTexCoord")
    mp = nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (2.2, 2.2, 0.45)          # strokes z me lambe (khadi lakeerein), u me ghane
    links.new(tc.outputs["Object"], mp.inputs["Vector"])
    wv = nodes.new("ShaderNodeTexWave")
    wv.wave_type = "BANDS"
    wv.bands_direction = "X"
    wv.inputs["Scale"].default_value = 1.6
    wv.inputs["Distortion"].default_value = 3.5
    wv.inputs["Detail"].default_value = 2.0
    wv.inputs["Detail Scale"].default_value = 1.5
    links.new(mp.outputs["Vector"], wv.inputs["Vector"])
    nz = nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 2.5
    nz.inputs["Detail"].default_value = 2.0
    links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    mul = nodes.new("ShaderNodeMath")
    mul.operation = "MULTIPLY"
    links.new(wv.outputs["Fac"], mul.inputs[0])
    links.new(nz.outputs["Fac"], mul.inputs[1])
    cr = nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.26
    cr.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    cr.color_ramp.elements[1].position = 0.34
    cr.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    links.new(mul.outputs[0], cr.inputs["Fac"])
    mx = nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.inputs[6].default_value = (0.03, 0.03, 0.035, 1.0)
    mx.inputs[7].default_value = (0.86, 0.82, 0.72, 1.0)
    links.new(cr.outputs["Color"], mx.inputs["Factor"])
    links.new(mx.outputs[2], b.inputs["Base Color"])
    return m


def m_floral(name="taj_floral", scale=2.4):
    """Marble pe pietra-dura jaise phool: Voronoi cells = petals (hara/laal/kaala), beech marble."""
    m = L.mat(name, (0.90, 0.88, 0.83), rough=0.3)
    nt, nodes, links, b = _nodes(m)
    tc = nodes.new("ShaderNodeTexCoord")
    mp = nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (scale, scale, scale)
    links.new(tc.outputs["Object"], mp.inputs["Vector"])
    vo = nodes.new("ShaderNodeTexVoronoi")
    vo.feature = "F1"
    vo.inputs["Scale"].default_value = 1.0
    vo.inputs["Randomness"].default_value = 0.7
    links.new(mp.outputs["Vector"], vo.inputs["Vector"])
    cr = nodes.new("ShaderNodeValToRGB")
    cr.color_ramp.elements[0].position = 0.17
    cr.color_ramp.elements[0].color = (1.0, 1.0, 1.0, 1.0)
    cr.color_ramp.elements[1].position = 0.23
    cr.color_ramp.elements[1].color = (0.0, 0.0, 0.0, 1.0)
    links.new(vo.outputs["Distance"], cr.inputs["Fac"])
    # petal colour: noise chooses green / red / black
    nz = nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.8
    links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    pc = nodes.new("ShaderNodeValToRGB")
    pc.color_ramp.interpolation = "CONSTANT"
    pc.color_ramp.elements[0].position = 0.0
    pc.color_ramp.elements[0].color = (0.08, 0.28, 0.12, 1.0)
    pc.color_ramp.elements[1].position = 0.45
    pc.color_ramp.elements[1].color = (0.40, 0.07, 0.06, 1.0)
    e3 = pc.color_ramp.elements.new(0.62)
    e3.color = (0.05, 0.05, 0.06, 1.0)
    links.new(nz.outputs["Fac"], pc.inputs["Fac"])
    mx = nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.inputs[6].default_value = (0.90, 0.88, 0.83, 1.0)
    links.new(pc.outputs["Color"], mx.inputs[7])
    links.new(cr.outputs["Color"], mx.inputs["Factor"])
    links.new(mx.outputs[2], b.inputs["Base Color"])
    # chhote stems/lines: second voronoi edges halke
    return m


def m_jaali(name="taj_jaali", pitch=0.45, bar=0.26):
    """Marble lattice screen: bars opaque, holes alpha 0 (Object coords x/z)."""
    m = L.mat(name, (0.88, 0.86, 0.80), rough=0.5)
    nt, nodes, links, b = _nodes(m)
    tc = nodes.new("ShaderNodeTexCoord")
    sep = nodes.new("ShaderNodeSeparateXYZ")
    links.new(tc.outputs["Object"], sep.inputs["Vector"])
    holes = []
    for comp in ("X", "Z"):
        dv = nodes.new("ShaderNodeMath")
        dv.operation = "DIVIDE"
        dv.inputs[1].default_value = pitch
        links.new(sep.outputs[comp], dv.inputs[0])
        fr = nodes.new("ShaderNodeMath")
        fr.operation = "FRACT"
        links.new(dv.outputs[0], fr.inputs[0])
        gt = nodes.new("ShaderNodeMath")
        gt.operation = "GREATER_THAN"
        gt.inputs[1].default_value = bar
        links.new(fr.outputs[0], gt.inputs[0])
        holes.append(gt)
    both = nodes.new("ShaderNodeMath")
    both.operation = "MULTIPLY"
    links.new(holes[0].outputs[0], both.inputs[0])
    links.new(holes[1].outputs[0], both.inputs[1])
    inv = nodes.new("ShaderNodeMath")
    inv.operation = "SUBTRACT"
    inv.inputs[0].default_value = 1.0
    links.new(both.outputs[0], inv.inputs[1])
    links.new(inv.outputs[0], b.inputs["Alpha"])
    for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
        try:
            setattr(m, attr, val)
        except (AttributeError, TypeError):
            pass
    try:
        m.use_backface_culling = False
    except AttributeError:
        pass
    return m


def marble_ao(m, dist=2.5, dark=0.62):
    """Marble ke recesses/joints me halki chhaya (AO node) -> gehrai; Base Color ka link beech me multiply."""
    nt, nodes, links, b = _nodes(m)
    sock = b.inputs["Base Color"]
    if not sock.links:
        return
    src = sock.links[0].from_socket
    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = dist
    ao.samples = 8
    ao.only_local = True
    mr = nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.0
    mr.inputs["From Max"].default_value = 1.0
    mr.inputs["To Min"].default_value = dark
    mr.inputs["To Max"].default_value = 1.0
    links.new(ao.outputs["AO"], mr.inputs["Value"])
    mx = nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    mx.inputs["Factor"].default_value = 1.0
    links.new(src, mx.inputs[6])
    links.new(mr.outputs["Result"], mx.inputs[7])
    links.new(mx.outputs[2], sock)


# ----------------------------------------------------------------------------- analysis
def _spans(row, us, lo, hi, u0, u1):
    out, cur = [], None
    for i, u in enumerate(us):
        v = row[i]
        ok = u0 <= u <= u1 and v is not None and lo <= v <= hi
        if ok:
            cur = [u, u] if cur is None else [cur[0], u]
        elif cur is not None:
            out.append(cur)
            cur = None
    if cur is not None:
        out.append(cur)
    return out


def _zi(zs, z):
    return min(range(len(zs)), key=lambda k: abs(zs[k] - z))


def analyze_face(rows, us, zs, plinth_z, umax=40.0):
    """rows[z][u] = outward coord v (None = miss). Return dict with pishtaq/iwan/wings/arches/plinth face."""
    vals = sorted(v for k in range(_zi(zs, plinth_z + 3), _zi(zs, plinth_z + 20)) for i, u in enumerate(us)
                  if abs(u) < umax and rows[k][i] is not None for v in [rows[k][i]])
    if not vals:
        return None
    v_pish = vals[int(len(vals) * 0.985)]
    c = collections.Counter(round(v, 1) for v in vals if v_pish - 2.6 <= v <= v_pish - 0.8)
    v_wing = c.most_common(1)[0][0] if c else v_pish - 1.3
    zrow = rows[_zi(zs, plinth_z + 5.0)]
    ps = _spans(zrow, us, v_pish - 0.6, v_pish + 0.6, -umax, umax)
    # pishtaq = face-level spans jo iwan opening (gap me v bahut kam) se alag hue: merge
    merged = []
    for sp in ps:
        if merged and sp[0] - merged[-1][1] < 18.0:
            gap = [zrow[i] for i, u in enumerate(us) if merged[-1][1] < u < sp[0]]
            if gap and all(v is None or v < v_pish - 3.0 for v in gap):
                merged[-1] = [merged[-1][0], sp[1]]
                continue
        merged.append(list(sp))
    p0, p1 = max(merged, key=lambda s: s[1] - s[0]) if merged else [-13.0, 13.0]
    # pishtaq top: highest z where a wide span at v_pish exists
    z_pish_top = plinth_z + 20.0
    for k in range(_zi(zs, plinth_z + 5.0), len(zs)):
        sp = _spans(rows[k], us, v_pish - 0.6, v_pish + 0.6, p0 - 1.0, p1 + 1.0)
        if sp and max(s[1] - s[0] for s in sp) > 0.6 * (p1 - p0):
            z_pish_top = zs[k]
    # iwan opening per z
    iwan = []
    for k in range(_zi(zs, plinth_z + 0.5), _zi(zs, z_pish_top)):
        sp = _spans(rows[k], us, -1e9, v_pish - 6.0, p0 + 0.5, p1 - 0.5)
        if not sp:
            if iwan:
                break
            continue
        s = max(sp, key=lambda q: q[1] - q[0])
        if iwan and s[1] - s[0] < 0.8:
            break
        iwan.append((zs[k], s[0], s[1]))
    v_iwan = min((rows[_zi(zs, z)][i] for z, a, b_ in iwan for i, u in enumerate(us) if a <= u <= b_ and rows[_zi(zs, z)][i] is not None),
                 default=v_pish - 7.0)
    # wings: tiers ke beech wali deewar (plinth + 9.5) pe span, taaki arches ka cut beech me na aaye
    zrow2 = rows[_zi(zs, plinth_z + 9.5)]
    ws = _spans(zrow2, us, v_wing - 0.6, v_wing + 0.6, -umax, umax)
    wl = max((s for s in ws if s[1] <= p0 + 0.5), key=lambda s: s[1] - s[0], default=[p0 - 10.0, p0])
    wr = max((s for s in ws if s[0] >= p1 - 0.5), key=lambda s: s[1] - s[0], default=[p1, p1 + 10.0])
    # side arches: v in [v_wing-6.5, v_wing-2.2], inside wings; tiers by z gaps
    arches = []
    for (a, b_) in (wl, wr):
        cols = {}
        for k in range(_zi(zs, plinth_z + 0.5), _zi(zs, plinth_z + 24.0)):
            for s in _spans(rows[k], us, v_wing - 6.5, v_wing - 2.2, a - 0.3, b_ + 0.3):
                if s[1] - s[0] < 2.0:
                    continue
                cols.setdefault(round((s[0] + s[1]) / 2 / 3.0), []).append((zs[k], s[0], s[1]))
        for key, pts in cols.items():
            pts.sort()
            tier = [pts[0]]
            for p in pts[1:]:
                if p[0] - tier[-1][0] > 1.2:
                    if len(tier) >= 4:
                        arches.append(_arch_dict(tier, rows, us, zs))
                    tier = [p]
                else:
                    tier.append(p)
            if len(tier) >= 4:
                arches.append(_arch_dict(tier, rows, us, zs))
    # plinth face
    cp = collections.Counter(round(rows[k][i], 1) for k in range(_zi(zs, plinth_z - 6.0), _zi(zs, plinth_z - 1.0))
                             for i, u in enumerate(us) if abs(u) < 50 and rows[k][i] is not None)
    v_plinth = cp.most_common(1)[0][0] if cp else v_pish + 27.0
    return {"v_pish": v_pish, "v_wing": v_wing, "v_iwan": v_iwan, "p0": p0, "p1": p1, "z_pish_top": z_pish_top, "iwan": iwan,
            "wl": wl, "wr": wr, "arches": arches, "v_plinth": v_plinth, "plinth_z": plinth_z}


def _arch_dict(tier, rows, us, zs):
    z0 = tier[0][0]
    z1 = tier[-1][0]
    u0 = min(p[1] for p in tier)
    u1 = max(p[2] for p in tier)
    vb = min((rows[_zi(zs, z)][i] for z, a, b_ in tier for i, u in enumerate(us) if a <= u <= b_ and rows[_zi(zs, z)][i] is not None),
             default=None)
    return {"z0": z0, "z1": z1, "u0": u0, "u1": u1, "outline": tier, "v_back": vb}


def analyze_top(top, xs, ys):
    def yi(y):
        return min(range(len(ys)), key=lambda k: abs(ys[k] - y))

    def xi(x):
        return min(range(len(xs)), key=lambda k: abs(xs[k] - x))
    pts = [(xs[i], ys[j], top[j][i]) for j in range(len(ys)) for i in range(len(xs)) if top[j][i] is not None]
    zmax = max(p[2] for p in pts)
    fin = [p for p in pts if p[2] > zmax - 9.0 and abs(p[0]) < 6 and abs(p[1]) < 6]
    cx = sum(p[0] for p in fin) / len(fin) if fin else 0.0
    cy = sum(p[1] for p in fin) / len(fin) if fin else 0.0
    # plinth z: mode at |x| 36..50, |y| < 20
    cpl = collections.Counter(round(p[2], 1) for p in pts if 36 < abs(p[0]) < 50 and abs(p[1]) < 20)
    plinth_z = cpl.most_common(1)[0][0] if cpl else 17.0
    roof = collections.Counter(round(p[2], 1) for p in pts if 15 < abs(p[0] - cx) < 22 and abs(p[1] - cy) < 5)
    roof_z = roof.most_common(1)[0][0] if roof else plinth_z + 22.0
    # chhatris: clusters above roof+6 away from centre
    ch = collections.defaultdict(list)
    for x, y, z in pts:
        if roof_z + 5.0 < z < roof_z + 12.5 and 9.0 < math.hypot(x - cx, y - cy) < 22.0:
            ch[(x > cx, y > cy)].append((x, y, z))
    chhatris = []
    for key, p in ch.items():
        zz = sorted(q[2] for q in p)
        ztop = zz[int(len(zz) * 0.97)]
        chhatris.append((sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p), ztop))
    minarets = []
    for sx, sy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
        p = [q for q in pts if q[0] * sx > 45 and q[1] * sy > 45 and q[2] > plinth_z + 20]
        if p:
            minarets.append((sum(q[0] for q in p) / len(p), sum(q[1] for q in p) / len(p), max(q[2] for q in p)))
    return {"cx": cx, "cy": cy, "zmax": zmax, "plinth_z": plinth_z, "roof_z": roof_z, "chhatris": chhatris, "minarets": minarets}


# ----------------------------------------------------------------------------- geometry
class _Mesh:
    def __init__(self):
        self.bm = bmesh.new()

    def quad(self, pts):
        vs = [self.bm.verts.new(p) for p in pts]
        try:
            self.bm.faces.new(vs)
        except ValueError:
            pass

    def obj(self, name, material, rot_z):
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts[:], dist=1e-4)
        me = bpy.data.meshes.new(name)
        self.bm.to_mesh(me)
        self.bm.free()
        me.materials.append(material)
        o = bpy.data.objects.new(name, me)
        bpy.context.collection.objects.link(o)
        o.rotation_euler = (0, 0, rot_z)
        return o


def _rect(mesh, u0, u1, z0, z1, y):
    mesh.quad([(u0, y, z0), (u1, y, z0), (u1, y, z1), (u0, y, z1)])


def _frame(mesh, u0, u1, z0, z1, w, y, top=True, bottom=False):
    _rect(mesh, u0 - w, u0, z0, z1 + (w if top else 0), y)
    _rect(mesh, u1, u1 + w, z0, z1 + (w if top else 0), y)
    if top:
        _rect(mesh, u0 - w, u1 + w, z1, z1 + w, y)
    if bottom:
        _rect(mesh, u0 - w, u1 + w, z0 - w, z0, y)


def _outline_pts(outline):
    """[(z, ul, ur)] -> closed polyline around the opening (left edge up, right edge down), (u, z)."""
    left = [(a, z) for z, a, b_ in outline]
    right = [(b_, z) for z, a, b_ in reversed(outline)]
    return left + right


def _strip_outline(mesh, outline, w, y):
    pts = _outline_pts(outline)
    n = len(pts)
    cu = sum(p[0] for p in pts) / n
    cz = sum(p[1] for p in pts) / n
    nrm = []
    for i in range(n):
        a = pts[i - 1] if i > 0 else pts[i]
        b_ = pts[i + 1] if i < n - 1 else pts[i]
        t = (b_[0] - a[0], b_[1] - a[1])
        ln = math.hypot(*t) or 1.0
        nn = (-t[1] / ln, t[0] / ln)
        if (pts[i][0] - cu) * nn[0] + (pts[i][1] - cz) * nn[1] < 0:
            nn = (-nn[0], -nn[1])
        nrm.append(nn)
    for i in range(n - 1):
        p, q = pts[i], pts[i + 1]
        np_, nq = nrm[i], nrm[i + 1]
        mesh.quad([(p[0], y, p[1]), (q[0], y, q[1]), (q[0] + nq[0] * w, y, q[1] + nq[1] * w), (p[0] + np_[0] * w, y, p[1] + np_[1] * w)])


def _spandrels(mesh, outline, uin0, uin1, y, ztop):
    """Arch ke dono taraf ke spandrel (straight chord se bahar ka hissa) -> 2 quads."""
    zs_ = [z for z, a, b_ in outline]
    ul0 = outline[0][1]
    ur0 = outline[0][2]
    # spring z: jahan se left edge andar aana shuru hota hai
    z_spring = outline[0][0]
    for z, a, b_ in outline:
        if a - ul0 > 0.35 or ur0 - b_ > 0.35:
            break
        z_spring = z
    za = zs_[-1]
    ua = (outline[-1][1] + outline[-1][2]) / 2
    mesh.quad([(uin0, y, z_spring), (ul0, y, z_spring), (ua, y, za + 0.4), (uin0, y, min(ztop, za + 0.4))])
    mesh.quad([(ur0, y, z_spring), (uin1, y, z_spring), (uin1, y, min(ztop, za + 0.4)), (ua, y, za + 0.4)])


def build_detail(meshes, minar, grp, prefix="taj", step=0.5):
    """Probe + per-face detail. Return {"objs": [...], "top": info, "faces": {name: analysis}}."""
    objs_all = list(meshes) + ([minar] if minar is not None else [])
    maps = TP.maps(objs_all, step=step)
    top_info = analyze_top(maps["top"], maps["xs"], maps["ys"])
    plinth_z = top_info["plinth_z"]
    mats = {"callig": m_callig(), "floral": m_floral(), "jaali": m_jaali(), "dark": L.mat("taj_recess_dark", (0.03, 0.03, 0.035), rough=0.85),
            "line": L.mat("taj_inlay_line", (0.05, 0.05, 0.06), rough=0.35)}
    out = []
    faces = {}
    for fname, (rot, oy) in FACES.items():
        rows = maps["face_rows"][fname]
        us = maps["xs"] if fname in ("north", "south") else maps["ys"]
        an = analyze_face(rows, us, maps["zs"], plinth_z)
        if an is None:
            continue
        faces[fname] = an
        yv = lambda v: oy * v  # noqa: E731
        # 1. pishtaq calligraphy band (3 sides) + inner thin line
        mc = _Mesh()
        bw = 1.3
        _frame(mc, an["p0"] + 0.35, an["p1"] - 0.35, plinth_z, an["z_pish_top"] - 1.6, bw, yv(an["v_pish"] + PROUD), top=True)
        out.append(mc.obj(f"{prefix}_{fname}_callig", mats["callig"], rot))
        ml = _Mesh()
        _frame(ml, an["p0"] + 0.35 - bw - 0.25, an["p1"] - 0.35 + bw + 0.25, plinth_z, an["z_pish_top"] - 1.6 + bw, 0.22, yv(an["v_pish"] + PROUD), top=True)
        # 2. iwan outline inlay
        if an["iwan"]:
            _strip_outline(ml, an["iwan"], 0.5, yv(an["v_pish"] + PROUD))
        # side arch panels + outlines
        for ar in an["arches"]:
            _frame(ml, ar["u0"] - 0.45, ar["u1"] + 0.45, ar["z0"] - 0.15, ar["z1"] + 0.9, 0.22, yv(an["v_wing"] + PROUD), top=True, bottom=True)
            _strip_outline(ml, ar["outline"], 0.3, yv(an["v_wing"] + PROUD))
        out.append(ml.obj(f"{prefix}_{fname}_lines", mats["line"], rot))
        # 3. spandrel florals (iwan + side arches)
        mf = _Mesh()
        if an["iwan"]:
            _spandrels(mf, an["iwan"], an["p0"] + 0.35 + 0.25, an["p1"] - 0.35 - 0.25, yv(an["v_pish"] + PROUD * 0.8), an["z_pish_top"] - 1.6 - 0.2)
        for ar in an["arches"]:
            _spandrels(mf, ar["outline"], ar["u0"] - 0.45, ar["u1"] + 0.45, yv(an["v_wing"] + PROUD * 0.8), ar["z1"] + 0.9)
        # 4. dado band at the base (openings chhod ke)
        zd0, zd1 = plinth_z + 0.45, plinth_z + 2.5
        segs = [(an["wl"][0] + 0.3, an["p0"], an["v_wing"]), (an["p0"], an["p1"], an["v_pish"]), (an["p1"], an["wr"][1] - 0.3, an["v_wing"])]
        holes = []
        if an["iwan"]:
            z1 = an["iwan"][0]
            holes.append((z1[1] - 0.6, z1[2] + 0.6))
        for ar in an["arches"]:
            if ar["z0"] < zd1:
                holes.append((ar["u0"] - 0.6, ar["u1"] + 0.6))
        for a, b_, v in segs:
            parts = [(a, b_)]
            for h0, h1 in holes:
                nxt = []
                for pa, pb in parts:
                    if h1 <= pa or h0 >= pb:
                        nxt.append((pa, pb))
                    else:
                        if h0 > pa:
                            nxt.append((pa, h0))
                        if h1 < pb:
                            nxt.append((h1, pb))
                parts = nxt
            for pa, pb in parts:
                if pb - pa > 0.4:
                    _rect(mf, pa, pb, zd0, zd1, yv(v + PROUD * 0.8))
        out.append(mf.obj(f"{prefix}_{fname}_floral", mats["floral"], rot))
        # dado frame lines
        md = _Mesh()
        for a, b_, v in segs:
            _rect(md, a, b_, zd1, zd1 + 0.18, yv(v + PROUD))
            _rect(md, a, b_, zd0 - 0.18, zd0, yv(v + PROUD))
        # 5. jaali + dark recess in side arches, iwan doorway
        mj = _Mesh()
        mk = _Mesh()
        for ar in an["arches"]:
            vb = ar["v_back"] if ar["v_back"] is not None else an["v_wing"] - 4.0
            _rect(mk, ar["u0"], ar["u1"], ar["z0"], ar["z1"] + 0.3, yv(vb + 0.06))
            _rect(mj, ar["u0"], ar["u1"], ar["z0"], ar["z1"] + 0.3, yv(vb + 0.3))
        if an["iwan"]:
            uc = (an["iwan"][0][1] + an["iwan"][0][2]) / 2
            _rect(mk, uc - 3.2, uc + 3.2, plinth_z, plinth_z + 9.5, yv(an["v_iwan"] + 0.06))
            _rect(mj, uc - 3.2, uc + 3.2, plinth_z, plinth_z + 9.5, yv(an["v_iwan"] + 0.3))
            _frame(md, uc - 3.2, uc + 3.2, plinth_z, plinth_z + 9.5, 0.35, yv(an["v_iwan"] + 0.4), top=True)
        out.append(md.obj(f"{prefix}_{fname}_dado_lines", mats["line"], rot))
        out.append(mk.obj(f"{prefix}_{fname}_recess", mats["dark"], rot))
        out.append(mj.obj(f"{prefix}_{fname}_jaali", mats["jaali"], rot))
        # 6. plinth blind panels
        mp_ = _Mesh()
        vpl = an["v_plinth"] + PROUD
        pz0, pz1 = plinth_z - 6.6, plinth_z - 1.0
        u = -51.0
        while u < 51.0 - 3.6:
            _frame(mp_, u, u + 3.6, pz0, pz1, 0.2, yv(vpl), top=True, bottom=True)
            u += 5.7
        out.append(mp_.obj(f"{prefix}_{fname}_plinth_panels", mats["line"], rot))
    for o in out:
        o["_nolint"] = True
        try:
            o.visible_shadow = False
        except AttributeError:
            pass
        grp.add(o)
    print(f"[taj_detail] faces {list(faces)} objs {len(out)} plinth_z {plinth_z:.1f} chhatris {len(top_info['chhatris'])} minarets {len(top_info['minarets'])}",
          flush=True)
    return {"objs": out, "top": top_info, "faces": faces}
