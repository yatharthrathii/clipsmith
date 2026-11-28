"""Expressway ka set: 3+3 lane, beech me median (W-beam + jhaadiyan + lamp post), kinare shoulder + barrier + tatbandh,
khet, ped, bijli ke tower, gaon, sign board, overbridge, hoarding, chidiya. Sab +x ki taraf chalti sadak ke hisaab se (India: baayein
chalna = median -y pe, shoulder +y pe). Episode poore set ko ek WORLD root ke neeche rakhta hai aur root ko -x chalata hai (gaadi
origin ke paas rehti hai: door ke coordinates pe Eevee ki parchhai toot-ti hai).

    import highway as HW        # L.setup() ke baad
    H = HW.build(G)             # dict: root, traffic lanes, sign positions...
    HW.rebind()                 # scene cache load ke baad (materials naam se)

scene_cache ke hash me ye file nahi: badlo to episode me CACHE_V badhao.
"""
import math
import random
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

import assets as A
import lib as L
from assets import M, empty
from lib import box, cone, cylinder, mat

TEX = L.ROOT / ".cache" / "blender" / "tex" / "highway"   # make: sims/explain/data/make_highway_tex.py

# ----------------------------------------------------------------------------- naap (m)
X0, X1 = -1300.0, 1700.0
LANE = 3.5
LY = (3.5, 0.0, -3.5)            # lane ke beech: baayaan (dheema), beech, daayaan (tez)
CW = 5.25                        # carriageway ki aadhi chaudai
SH_L = 7.9                       # pakke shoulder ka bahari kinara (+y)
BAR_L = 8.55                     # kinare ka crash barrier
MED0, MED1 = -6.05, -10.35       # median ke dono barrier
MEDC = (MED0 + MED1) / 2
OPP = -16.25                     # saamne wali carriageway ka beech
BAR_R = -24.9
EMB = 2.3                        # sadak kheton se itni oonchi
LAMP_STEP = 45.0
XB = 760.0                       # overbridge
XG = 330.0                       # gantry


# ----------------------------------------------------------------------------- numpy mesh
def np_mesh(name, verts, faces, material=None, smooth=False, uv=None, mat_idx=None, mats=None):
    """verts (n,3), faces (m,3|4) ek hi tarah ke. uv = (m*k, 2) loop order me."""
    v = np.asarray(verts, dtype=np.float32)
    f = np.asarray(faces, dtype=np.int32)
    k = f.shape[1]
    me = bpy.data.meshes.new(name)
    me.vertices.add(len(v))
    me.vertices.foreach_set("co", v.reshape(-1))
    me.loops.add(f.size)
    me.loops.foreach_set("vertex_index", f.reshape(-1))
    me.polygons.add(len(f))
    me.polygons.foreach_set("loop_start", np.arange(0, f.size, k, dtype=np.int32))
    me.polygons.foreach_set("loop_total", np.full(len(f), k, dtype=np.int32))
    if mat_idx is not None:
        me.polygons.foreach_set("material_index", np.asarray(mat_idx, dtype=np.int32))
    me.update(calc_edges=True)
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(f))
    else:
        try:
            me.shade_flat()
        except AttributeError:
            pass
    if uv is not None:
        lay = me.uv_layers.new(name="UVMap")
        lay.data.foreach_set("uv", np.asarray(uv, dtype=np.float32).reshape(-1))
    for m in (mats or ([material] if material else [])):
        me.materials.append(m)
    o = bpy.data.objects.new(name, me)
    bpy.context.collection.objects.link(o)
    return o


_SG = np.array([[-1, -1, -1], [1, -1, -1], [-1, 1, -1], [1, 1, -1], [-1, -1, 1], [1, -1, 1], [-1, 1, 1], [1, 1, 1]], dtype=np.float32)
_BF = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]], dtype=np.int32)


def boxes(name, items, material, mats=None, idx=None):
    """items = [((cx, cy, cz), (sx, sy, sz)[, rot_z]), ...] -> ek mesh. idx = har dabbe ka material slot (mats ke saath)."""
    n = len(items)
    c = np.array([it[0] for it in items], dtype=np.float32)
    h = np.array([it[1] for it in items], dtype=np.float32) * 0.5
    rz = np.array([it[2] if len(it) > 2 else 0.0 for it in items], dtype=np.float32)
    v = _SG[None] * h[:, None, :]
    cs, sn = np.cos(rz)[:, None], np.sin(rz)[:, None]
    x = v[:, :, 0] * cs - v[:, :, 1] * sn
    y = v[:, :, 0] * sn + v[:, :, 1] * cs
    v = np.stack([x, y, v[:, :, 2]], axis=2) + c[:, None, :]
    f = (_BF[None] + (np.arange(n, dtype=np.int32) * 8)[:, None, None]).reshape(-1, 4)
    mi = np.repeat(np.asarray(idx, dtype=np.int32), 6) if idx is not None else None
    return np_mesh(name, v.reshape(-1, 3), f, material, mat_idx=mi, mats=mats)


def beams(name, segs, material, w=0.1):
    """Kisi bhi disha ke chaukor member: segs = [(p0, p1[, w])] -> ek mesh (lattice tower, truss)."""
    vs = []
    for sg in segs:
        a, b = np.array(sg[0], dtype=np.float64), np.array(sg[1], dtype=np.float64)
        ww = (sg[2] if len(sg) > 2 else w) * 0.5
        d = b - a
        ln = np.linalg.norm(d)
        if ln < 1e-6:
            continue
        d /= ln
        ref = np.array([0.0, 0.0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        u = np.cross(d, ref)
        u /= np.linalg.norm(u)
        v = np.cross(d, u)
        for sz in (0.0, ln):
            for su, sv in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
                vs.append(a + d * sz + u * su * ww + v * sv * ww)
    V = np.array(vs, dtype=np.float32)
    n = len(V) // 8
    fb = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]], dtype=np.int32)
    F = (fb[None] + (np.arange(n, dtype=np.int32) * 8)[:, None, None]).reshape(-1, 4)
    return np_mesh(name, V, F, material)


def sweep_x(name, prof, x0, x1, material, nx=1, smooth=False):
    """(y, z) profile ko x0..x1 tak kheencho (nx tukde)."""
    p = np.array(prof, dtype=np.float32)
    n = len(p)
    xs = np.linspace(x0, x1, nx + 1, dtype=np.float32)
    V = np.concatenate([np.column_stack([np.full(n, x, dtype=np.float32), p[:, 0], p[:, 1]]) for x in xs])
    F = []
    for i in range(nx):
        for j in range(n - 1):
            a = i * n + j
            F.append((a, a + 1, a + n + 1, a + n))
    return np_mesh(name, V, F, material, smooth=smooth)


def quad_uv(name, w, h, material, normal="-x"):
    """Khada board (YZ me), neecha kinara z=0. normal -x = +x ki taraf jaate traffic ko dikhe; +x = saamne se aate ko."""
    s = 1.0 if normal == "-x" else -1.0
    V = [(0, s * w / 2, 0), (0, -s * w / 2, 0), (0, -s * w / 2, h), (0, s * w / 2, h)]
    return np_mesh(name, V, [(0, 1, 2, 3)], material, uv=[(0, 0), (1, 0), (1, 1), (0, 1)])


_ICO = {}


def _ico(sub):
    if sub not in _ICO:
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
        bm.verts.ensure_lookup_table()
        _ICO[sub] = (np.array([v.co[:] for v in bm.verts], dtype=np.float32), np.array([[v.index for v in f.verts] for f in bm.faces], dtype=np.int32))
        bm.free()
    return _ICO[sub]


def blobs(name, pts, material, sub=1, jitter=0.0, seed=1, smooth=True):
    """pts = [(x, y, z, rx, ry, rz)] gole (andakaar) ek mesh me; jitter = vertex ka shor (guchhe gol na lagen)."""
    tv, tf = _ico(sub)
    P = np.array(pts, dtype=np.float32)
    n, nv = len(P), len(tv)
    v = tv[None] * P[:, None, 3:6] + P[:, None, :3]
    if jitter:
        rg = np.random.default_rng(seed)
        v += rg.normal(0.0, 1.0, v.shape).astype(np.float32) * (P[:, None, 3:6] * jitter)
    f = (tf[None] + (np.arange(n, dtype=np.int32) * nv)[:, None, None]).reshape(-1, 3)
    return np_mesh(name, v.reshape(-1, 3), f, material, smooth=smooth)


# ----------------------------------------------------------------------------- materials
MATS = {}


def _reg(key, m):
    m.use_fake_user = True
    m["_hw"] = key
    MATS[key] = m
    return m


def rebind():
    """Scene cache load ke baad: materials naam (prop) se wapas."""
    for m in bpy.data.materials:
        k = m.get("_hw")
        if k:
            MATS[k] = m


def _mix_mul(m, fac_sock, amount):
    """Base Color ko (1 - amount*fac) se gunaa."""
    nt = m.node_tree
    b = L.bsdf(m)
    src = b.inputs["Base Color"].links[0].from_socket if b.inputs["Base Color"].links else None
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    if src is not None:
        nt.links.new(src, mx.inputs[6])
    else:
        mx.inputs[6].default_value = b.inputs["Base Color"].default_value
    mx.inputs[7].default_value = (1 - amount, 1 - amount, 1 - amount, 1.0)
    nt.links.new(fac_sock, mx.inputs[0])
    nt.links.new(mx.outputs[2], b.inputs["Base Color"])
    return mx


def road_mat(key, tex="clean_asphalt", tint=(0.74, 0.74, 0.76), lanes=True, y_off=0.0):
    """Asphalt (CC0 photo) + lambai me ghisi dhaariyan + har lane ke beech tel ki gehri patti."""
    m = L.pbr(tex, scale=3.2, tint=tint, rough=1.0, bump=0.55, mat_name="hw_" + key)
    nt = m.node_tree
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (0.016, 1.3, 1.0)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 3.0
    nt.links.new(mp.outputs["Vector"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.38, 0.72
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    _mix_mul(m, mr.outputs["Result"], 0.16)
    if lanes:
        sp = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sp.inputs[0])

        def mth(op, a, b_=None):
            nd = nt.nodes.new("ShaderNodeMath")
            nd.operation = op
            for i, v in enumerate((a, b_)):
                if v is None:
                    continue
                if isinstance(v, (int, float)):
                    nd.inputs[i].default_value = v
                else:
                    nt.links.new(v, nd.inputs[i])
            return nd.outputs[0]
        fr = mth("FRACT", mth("DIVIDE", mth("ADD", sp.outputs["Y"], 1.75 - y_off), LANE))
        d = mth("ABSOLUTE", mth("SUBTRACT", fr, 0.5))
        band = nt.nodes.new("ShaderNodeMapRange")
        band.interpolation_type = "SMOOTHSTEP"
        band.inputs["From Min"].default_value, band.inputs["From Max"].default_value = 0.0, 0.17
        band.inputs["To Min"].default_value, band.inputs["To Max"].default_value = 1.0, 0.0
        nt.links.new(d, band.inputs["Value"])
        _mix_mul(m, mth("MULTIPLY", band.outputs["Result"], mth("ADD", mth("MULTIPLY", mr.outputs["Result"], 0.6), 0.4)), 0.22)
    return _reg(key, m)


def img_mat(key, file, emit=0.0, rough=0.5, alpha=False):
    """UV wala image material (sign board, dial). emit = halki apni chamak (retro-reflective board jaisa)."""
    m = bpy.data.materials.new("hw_" + key)
    m.use_nodes = True
    nt = m.node_tree
    b = L.bsdf(m)
    tx = nt.nodes.new("ShaderNodeTexImage")
    tx.image = bpy.data.images.load(str(TEX / file), check_existing=True)
    tx.extension = "EXTEND"
    nt.links.new(tx.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    if emit:
        nt.links.new(tx.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit
    if alpha:
        nt.links.new(tx.outputs["Alpha"], b.inputs["Alpha"])
        try:
            m.surface_render_method = "DITHERED"
        except (AttributeError, TypeError):
            pass
    return _reg(key, m)


def leaf_mat(key, color, color2, scale=3.2, cut=0.66, rough=0.6):
    """Patton wala material: Voronoi se chhed (patte ke beech aasmaan), do rang ka shor, peeche se chhanti roshni."""
    m = mat("hw_" + key, color, rough=rough)
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    vo = nt.nodes.new("ShaderNodeTexVoronoi")
    vo.inputs["Scale"].default_value = scale
    nt.links.new(tc.outputs["Object"], vo.inputs["Vector"])
    lt = nt.nodes.new("ShaderNodeMath")
    lt.operation = "LESS_THAN"
    lt.inputs[1].default_value = cut
    nt.links.new(vo.outputs["Distance"], lt.inputs[0])
    nt.links.new(lt.outputs[0], b.inputs["Alpha"])
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.55
    nz.inputs["Detail"].default_value = 2.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    oi = nt.nodes.new("ShaderNodeObjectInfo")
    ad = nt.nodes.new("ShaderNodeMath")
    ad.operation = "ADD"
    nt.links.new(nz.outputs["Fac"], ad.inputs[0])
    sc = nt.nodes.new("ShaderNodeMath")
    sc.operation = "MULTIPLY"
    sc.inputs[1].default_value = 0.35
    nt.links.new(oi.outputs["Random"], sc.inputs[0])
    nt.links.new(sc.outputs[0], ad.inputs[1])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.42, 0.95
    nt.links.new(ad.outputs[0], mr.inputs["Value"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.inputs[6].default_value = (*color, 1.0)
    mx.inputs[7].default_value = (*color2, 1.0)
    nt.links.new(mr.outputs["Result"], mx.inputs[0])
    nt.links.new(mx.outputs[2], b.inputs["Base Color"])
    if "Subsurface Weight" in b.inputs:
        b.inputs["Subsurface Weight"].default_value = 0.0
    m.use_backface_culling = False
    try:
        m.surface_render_method = "DITHERED"
    except (AttributeError, TypeError):
        pass
    return _reg(key, m)


def field_mat(key="field"):
    """Kheton ka patchwork: chaukor-se Voronoi cell = ek khet (gehun hara, sarson peeli-hari, juti mitti, sookhi parali, ganna)."""
    m = L.pbr("soil_dry", scale=7.0, tint=(1.0, 1.0, 1.0), rough=1.0, bump=0.4, mat_name="hw_" + key)
    nt = m.node_tree
    b = L.bsdf(m)
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / 95.0, 1 / 60.0, 1.0)
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(17))
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    vo = nt.nodes.new("ShaderNodeTexVoronoi")
    vo.distance = "CHEBYCHEV"
    vo.inputs["Scale"].default_value = 1.0
    vo.inputs["Randomness"].default_value = 0.75
    nt.links.new(mp.outputs["Vector"], vo.inputs["Vector"])
    sp = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(vo.outputs["Color"], sp.inputs[0])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    cr = ramp.color_ramp
    cr.interpolation = "CONSTANT"
    cols = [(0.0, (0.13, 0.25, 0.06)), (0.24, (0.34, 0.36, 0.07)), (0.40, (0.30, 0.22, 0.14)), (0.56, (0.17, 0.30, 0.08)),
            (0.72, (0.47, 0.40, 0.22)), (0.86, (0.09, 0.19, 0.05))]
    cr.elements[0].position, cr.elements[0].color = cols[0][0], (*cols[0][1], 1.0)
    cr.elements[1].position, cr.elements[1].color = cols[1][0], (*cols[1][1], 1.0)
    for p, c in cols[2:]:
        e = cr.elements.new(p)
        e.color = (*c, 1.0)
    nt.links.new(sp.outputs[0], ramp.inputs["Fac"])
    # khet ke andar ka shor + qataron ki halki dhaariyan
    nz = nt.nodes.new("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 0.09
    nz.inputs["Detail"].default_value = 4.0
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.3, 0.75
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.72, 1.18
    nt.links.new(nz.outputs["Fac"], mr.inputs["Value"])
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = "RGBA"
    mx.blend_type = "MULTIPLY"
    mx.inputs[0].default_value = 1.0
    nt.links.new(ramp.outputs["Color"], mx.inputs[6])
    nt.links.new(mr.outputs["Result"], mx.inputs[7])
    src = b.inputs["Base Color"].links[0].from_socket
    m2 = nt.nodes.new("ShaderNodeMix")
    m2.data_type = "RGBA"
    m2.blend_type = "MIX"
    m2.inputs[0].default_value = 0.78
    nt.links.new(src, m2.inputs[6])
    nt.links.new(mx.outputs[2], m2.inputs[7])
    nt.links.new(m2.outputs[2], b.inputs["Base Color"])
    return _reg(key, m)


def haze(m, near=160.0, far=1900.0, amount=0.82):
    """Door ki dhundh (aerial perspective) material ke andar: camera se doori ke saath aasmaan ke kshitij ke rang me ghulta hai.
    (Poore set pe Eevee volume lagane se paas ke dhool/dhuaan ke gole gayab ho jaate the aur render dheema.) Rang: haze_set()."""
    nt = m.node_tree
    out = next((n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"), None)
    if out is None or not out.inputs["Surface"].links or "hz_em" in nt.nodes:
        return m
    src = out.inputs["Surface"].links[0].from_socket
    cd = nt.nodes.new("ShaderNodeCameraData")
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.name = "hz_mr"
    nt.links.new(cd.outputs["View Distance"], mr.inputs["Value"])
    mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = near, far
    mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.0, amount
    em = nt.nodes.new("ShaderNodeEmission")
    em.name = "hz_em"
    em.inputs["Color"].default_value = (0.62, 0.66, 0.72, 1.0)
    mx = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(mr.outputs["Result"], mx.inputs[0])
    nt.links.new(src, mx.inputs[1])
    nt.links.new(em.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], out.inputs["Surface"])
    return m


def haze_set(color, strength=1.0):
    for m in bpy.data.materials:
        if m.node_tree and "hz_em" in m.node_tree.nodes:
            nd = m.node_tree.nodes["hz_em"]
            nd.inputs["Color"].default_value = (*color, 1.0)
            nd.inputs["Strength"].default_value = strength


def make_materials():
    if MATS:
        return
    road_mat("road", "clean_asphalt", (0.70, 0.70, 0.73))
    road_mat("road_opp", "clean_asphalt", (0.72, 0.72, 0.74), y_off=OPP)
    road_mat("shoulder", "clean_asphalt", (0.60, 0.60, 0.62), lanes=False)      # asphalt_track upar se lagbhag kaala dikhta tha
    _reg("line_w", mat("hw_line_w", (0.80, 0.80, 0.76), rough=0.5))
    L.detail(MATS["line_w"], scale=0.25, color_var=0.14, rough_var=0.2)
    _reg("line_y", mat("hw_line_y", (0.80, 0.56, 0.05), rough=0.5))
    L.detail(MATS["line_y"], scale=0.25, color_var=0.14, rough_var=0.2)
    _reg("cat_w", mat("hw_cat_w", (0.9, 0.9, 0.85), rough=0.25, emit=0.6))
    _reg("cat_r", mat("hw_cat_r", (0.8, 0.08, 0.05), rough=0.25, emit=0.5, emit_color=(1.0, 0.1, 0.05)))
    _reg("kerb_y", mat("hw_kerb_y", (0.82, 0.60, 0.06), rough=0.75))
    _reg("kerb_k", mat("hw_kerb_k", (0.035, 0.035, 0.04), rough=0.8))
    for k in ("kerb_y", "kerb_k"):
        L.detail(MATS[k], scale=0.2, color_var=0.2, rough_var=0.1, bump=0.15)
    g = _reg("galv", mat("hw_galv", (0.60, 0.62, 0.64), rough=0.40, metal=0.85))
    L.wear(g, scratches=0.25, dust=0.45, scale=0.8)
    _reg("post", mat("hw_post", (0.42, 0.43, 0.44), rough=0.5, metal=0.8))
    _reg("pole", mat("hw_pole", (0.55, 0.57, 0.60), rough=0.38, metal=0.8))
    _reg("led", mat("hw_led", (0.85, 0.87, 0.9), rough=0.3))
    _reg("conc", L.pbr("concrete_smooth", scale=2.5, tint=(0.82, 0.81, 0.78), mat_name="hw_conc"))
    _reg("conc_d", L.pbr("concrete_wall_008", scale=3.0, tint=(0.72, 0.71, 0.68), mat_name="hw_conc_d"))
    _reg("soil", L.pbr("soil_dry", scale=4.0, tint=(0.95, 0.9, 0.82), mat_name="hw_soil"))
    _reg("grass", L.pbr("aerial_grass_rock", scale=14.0, tint=(0.62, 0.74, 0.36), mat_name="hw_grass"))     # pbr pe L.detail nahi (safed ho jaata hai)
    _reg("rumble", mat("hw_rumble", (0.30, 0.30, 0.31), rough=0.7))
    field_mat()
    leaf_mat("leaf_a", (0.06, 0.16, 0.035), (0.16, 0.30, 0.07), scale=6.0, cut=0.60)
    leaf_mat("leaf_b", (0.10, 0.19, 0.06), (0.24, 0.33, 0.10), scale=7.0, cut=0.58)
    leaf_mat("leaf_c", (0.13, 0.20, 0.09), (0.30, 0.36, 0.16), scale=8.0, cut=0.56)
    leaf_mat("bush", (0.07, 0.18, 0.04), (0.18, 0.32, 0.08), scale=9.0, cut=0.64)
    tf = _reg("tuft", mat("hw_tuft", (0.30, 0.36, 0.12), rough=0.75))
    L.detail(tf, scale=1.5, color_var=0.45, rough_var=0.1)
    tf.use_backface_culling = False
    leaf_mat("flower_p", (0.62, 0.06, 0.26), (0.85, 0.22, 0.45), scale=11.0, cut=0.60)
    leaf_mat("flower_w", (0.82, 0.80, 0.74), (0.95, 0.93, 0.88), scale=11.0, cut=0.60)
    leaf_mat("flower_o", (0.80, 0.30, 0.04), (0.92, 0.50, 0.10), scale=11.0, cut=0.60)
    tr = _reg("trunk", mat("hw_trunk", (0.20, 0.15, 0.11), rough=0.9))
    L.detail(tr, scale=0.12, color_var=0.3, rough_var=0.1, bump=0.5)
    _reg("far_tree", mat("hw_far_tree", (0.07, 0.14, 0.05), rough=0.95))
    L.detail(MATS["far_tree"], scale=0.06, color_var=0.45, rough_var=0.0, bump=0.6)
    _reg("steel_d", mat("hw_steel_d", (0.30, 0.31, 0.33), rough=0.5, metal=0.7))
    _reg("pylon", mat("hw_pylon", (0.58, 0.60, 0.62), rough=0.45, metal=0.7))
    _reg("wire", mat("hw_wire", (0.12, 0.12, 0.12), rough=0.6, metal=0.5))
    _reg("brick", L.pbr("red_sandstone", scale=2.0, tint=(1.0, 0.72, 0.6), mat_name="hw_brick"))
    for i, c in enumerate(((0.86, 0.80, 0.68), (0.78, 0.62, 0.56), (0.62, 0.74, 0.80), (0.88, 0.86, 0.80), (0.82, 0.74, 0.50))):
        w = _reg(f"wall{i}", mat(f"hw_wall{i}", c, rough=0.9))
        L.detail(w, scale=0.6, color_var=0.14, rough_var=0.05, bump=0.2)
    _reg("win", mat("hw_win", (0.05, 0.07, 0.09), rough=0.15, metal=0.3))
    _reg("bird", mat("hw_bird", (0.03, 0.03, 0.035), rough=0.7))
    _reg("sign_back", mat("hw_sign_back", (0.45, 0.46, 0.47), rough=0.5, metal=0.6))
    for k, f, e in (("gantry_a", "gantry_a.png", 0.25), ("gantry_b", "gantry_b.png", 0.25), ("speed", "speed.png", 0.2), ("tyre_board", "tyre_board.png", 0.2),
                    ("hoarding", "hoarding.png", 0.15), ("hoarding2", "hoarding2.png", 0.1), ("km", "km.png", 0.0), ("sos", "sos.png", 0.15),
                    ("air", "air.png", 0.15), ("hazard", "hazard.png", 0.1), ("plate", "plate.png", 0.1)):
        img_mat(k, f, emit=e)
    for k, m in list(MATS.items()):
        if k not in ("plate", "cat_w", "cat_r", "bird"):
            haze(m)
    img_mat("speedo", "speedo.png", emit=0.9, rough=0.3, alpha=True)
    img_mat("gauge", "gauge.png", emit=0.25, rough=0.3, alpha=True)


# ----------------------------------------------------------------------------- sadak
def _wbeam(name, yb, s):
    """W-beam ki patti (s = +1: traffic +y ki taraf) + post + block + reflector."""
    prof = [(0.0, 0.450), (0.022, 0.456), (0.078, 0.500), (0.083, 0.545), (0.034, 0.590), (0.034, 0.622), (0.083, 0.667), (0.078, 0.712), (0.022, 0.756), (0.0, 0.762)]
    rail = sweep_x(name + "_rail", [(yb + s * d, z) for d, z in prof], X0, X1, MATS["galv"], nx=60, smooth=True)
    posts, blocks, refl = [], [], []
    x = X0 + 1.0
    k = 0
    while x < X1:
        posts.append(((x, yb - s * 0.115, 0.36), (0.075, 0.13, 0.86)))
        blocks.append(((x, yb - s * 0.035, 0.61), (0.11, 0.07, 0.30)))
        if k % 4 == 0:
            refl.append(((x, yb + s * 0.040, 0.606), (0.05, 0.012, 0.045)))
        x += 2.0
        k += 1
    return [rail, boxes(name + "_posts", posts + blocks, MATS["post"]), boxes(name + "_refl", refl, MATS["cat_r"] if s < 0 else MATS["cat_w"])]


def _lines(name, yc, median_side):
    """Ek carriageway ki pattiyan. yc = beech; median_side = +1 agar median +y ki taraf hai."""
    out = []
    dash, cat = [], []
    x = X0
    while x < X1:
        for yo in (-1.75, 1.75):
            dash.append(((x + 1.5, yc + yo, 0.004), (3.0, 0.15, 0.006)))
            cat.append(((x + 6.0, yc + yo, 0.008), (0.10, 0.10, 0.016)))
        x += 9.0
    out.append(boxes(name + "_dash", dash, MATS["line_w"]))
    out.append(boxes(name + "_cat", cat, MATS["cat_w"]))
    ln = X1 - X0
    out.append(boxes(name + "_edge_w", [(((X0 + X1) / 2, yc - median_side * CW, 0.004), (ln, 0.15, 0.006))], MATS["line_w"]))
    out.append(boxes(name + "_edge_y", [(((X0 + X1) / 2, yc + median_side * (CW - 0.1), 0.004), (ln, 0.15, 0.006))], MATS["line_y"]))
    rum = []
    x = X0
    while x < X1:
        rum.append(((x, yc - median_side * (CW + 0.36), 0.004), (0.11, 0.26, 0.008)))
        x += 0.45
    out.append(boxes(name + "_rumble", rum, MATS["rumble"]))
    return out


def road():
    out = []
    # hamari carriageway + shoulder, saamne wali, median, tatbandh
    out.append(np_mesh("hw_asph", [(X0, MED0 + 0.3, 0), (X1, MED0 + 0.3, 0), (X1, CW + 0.08, 0), (X0, CW + 0.08, 0)], [(0, 1, 2, 3)], MATS["road"]))
    out.append(np_mesh("hw_shoulder", [(X0, CW + 0.08, 0), (X1, CW + 0.08, 0), (X1, SH_L, 0), (X0, SH_L, 0)], [(0, 1, 2, 3)], MATS["shoulder"]))
    out.append(np_mesh("hw_asph_opp", [(X0, BAR_R + 0.5, 0), (X1, BAR_R + 0.5, 0), (X1, MED1 - 0.3, 0), (X0, MED1 - 0.3, 0)], [(0, 1, 2, 3)], MATS["road_opp"]))
    out += _lines("hw_ln", 0.0, -1.0)
    out += _lines("hw_lno", OPP, 1.0)
    # median: kerb (peela-kaala) + mitti
    kb, idx = [], []
    x = X0
    k = 0
    while x < X1:
        for yy in (MED0 + 0.18, MED1 - 0.18):
            kb.append(((x + 0.5, yy, 0.11), (1.0, 0.26, 0.22)))
            idx.append(k % 2)
        x += 1.0
        k += 1
    out.append(boxes("hw_kerb", kb, None, mats=[MATS["kerb_y"], MATS["kerb_k"]], idx=idx))
    out.append(sweep_x("hw_med", [(MED0 + 0.05, 0.20), (MED0 - 0.6, 0.30), (MED1 + 0.6, 0.30), (MED1 - 0.05, 0.20)], X0, X1, MATS["grass"]))
    out += _wbeam("hw_bar_m0", MED0 - 0.45, 1.0)
    out += _wbeam("hw_bar_m1", MED1 + 0.45, -1.0)
    out += _wbeam("hw_bar_l", BAR_L, -1.0)
    out += _wbeam("hw_bar_r", BAR_R, 1.0)
    # kachcha kinara + tatbandh ki dhalaan (dono taraf)
    out.append(sweep_x("hw_berm_l", [(SH_L, 0.0), (BAR_L + 0.9, -0.05), (BAR_L + 6.5, -EMB), (BAR_L + 7.5, -EMB - 0.02)], X0, X1, MATS["grass"]))
    out.append(sweep_x("hw_berm_r", [(BAR_R - 7.5, -EMB - 0.02), (BAR_R - 6.5, -EMB), (BAR_R - 0.9, -0.05), (BAR_R + 0.5, 0.0)], X0, X1, MATS["grass"]))
    out.append(sweep_x("hw_gravel_l", [(SH_L - 0.02, 0.004), (BAR_L + 0.5, -0.02)], X0, X1, MATS["soil"]))
    return out


def ground():
    g = np_mesh("hw_ground", [(-4200, -4200, -EMB - 0.03), (4600, -4200, -EMB - 0.03), (4600, 4200, -EMB - 0.03), (-4200, 4200, -EMB - 0.03)], [(0, 1, 2, 3)], MATS["field"])
    return [g]


# ----------------------------------------------------------------------------- lamp post, sign, pul
def lamp_proto(name="hw_lamp_p"):
    """Median ka do-baazu wala lamp post (12 m): aath-pahlu khamba, base plate + bolt, do jhuke baazu, LED head."""
    h = 12.0
    parts = [cone(name + "_pole", 0.13, 0.065, h, (0, 0, h / 2 + 0.3), material=MATS["pole"], verts=8),
             box(name + "_base", (0.42, 0.42, 0.03), (0, 0, 0.315), MATS["pole"]),
             box(name + "_ped", (0.6, 0.6, 0.3), (0, 0, 0.15), MATS["conc"]),
             box(name + "_door", (0.006, 0.12, 0.3), (0.118, 0, 1.0), MATS["post"])]
    for s in (-1, 1):
        parts.append(A.to_mesh(A.tube(f"{name}_arm{s}", [(0, 0, h + 0.1), (0, s * 0.5, h + 0.55), (0, s * 1.6, h + 0.85), (0, s * 2.5, h + 0.9)], 0.035, MATS["pole"], res=2)))
        parts.append(box(f"{name}_head{s}", (0.34, 0.85, 0.09), (0, s * 2.85, h + 0.9), MATS["pole"], bevel=0.02))
        parts.append(box(f"{name}_led{s}", (0.26, 0.66, 0.012), (0, s * 2.87, h + 0.852), MATS["led"]))
    o = L.join(parts, name)
    o["_nolint"] = 1
    return o


def _post(name, x, y, h, z0=-EMB, r=0.05):
    return ((x, y, z0 + (h - z0) / 2), (r * 2, r * 2, h - z0))


def signboard(name, key, w, h, x, y, z, posts=2, face="-x", back=True):
    """Board + peeche ki chaadar + khambe (zameen se z tak). z = board ka neecha kinara (sadak se)."""
    out = []
    b = quad_uv(name, w, h, MATS[key], normal=face)
    b.location = (x, y, z)
    out.append(b)
    s = 1.0 if face == "-x" else -1.0
    if back:
        out.append(boxes(name + "_bk", [((x + s * 0.03, y, z + h / 2), (0.04, w + 0.06, h + 0.06))], MATS["sign_back"]))
    ps = []
    ys = [y] if posts == 1 else [y - w * 0.32, y + w * 0.32]
    for yy in ys:
        ps.append(_post(name, x + s * 0.09, yy, z + h * 0.9, r=0.045 if posts == 1 else 0.06))
    out.append(boxes(name + "_ps", ps, MATS["post"]))
    return out


def gantry(x=XG):
    """Sadak ke upar ka portal: do khambe + jaali wala beam + do hare board."""
    out = []
    ya, yb = SH_L + 1.6, MED0 - 0.9
    zt = 7.6
    segs = []
    for yy in (ya, yb):
        for dx in (-0.35, 0.35):
            segs.append(((x + dx, yy, -EMB if yy > 0 else 0.0), (x + dx, yy, zt + 0.5), 0.22))
        for k in range(8):
            z0, z1 = k * 1.0, k * 1.0 + 1.0
            segs.append(((x - 0.35, yy, z0), (x + 0.35, yy, z1), 0.07))
    n = 14
    for dz in (0.0, 1.1):
        for dx in (-0.35, 0.35):
            segs.append(((x + dx, ya, zt - 0.6 + dz), (x + dx, yb, zt - 0.6 + dz), 0.16))
    for k in range(n):
        y0 = ya + (yb - ya) * k / n
        y1 = ya + (yb - ya) * (k + 1) / n
        for dx in (-0.35, 0.35):
            segs.append(((x + dx, y0, zt - 0.6 + (1.1 if k % 2 else 0.0)), (x + dx, y1, zt - 0.6 + (0.0 if k % 2 else 1.1)), 0.07))
        segs.append(((x - 0.35, y0, zt - 0.6), (x + 0.35, y0, zt - 0.6), 0.06))
        segs.append(((x - 0.35, y0, zt + 0.5), (x + 0.35, y0, zt + 0.5), 0.06))
    out.append(beams("hw_gantry", segs, MATS["pole"]))
    for nm, key, w, h, yy in (("hw_gs_a", "gantry_a", 7.4, 3.25, -1.55), ("hw_gs_b", "gantry_b", 4.6, 2.7, 4.75)):
        b = quad_uv(nm, w, h, MATS[key], normal="-x")
        b.location = (x - 0.47, yy, zt - h / 2 - 0.05)
        out.append(b)
        out.append(boxes(nm + "_bk", [((x - 0.43, yy, zt - 0.05), (0.05, w + 0.08, h + 0.08))], MATS["sign_back"]))
    return out


def overbridge(x=XB):
    """Sadak ke upar se guzarta pul: deck + parapet + khambe (peeli-kaali patti) + dono taraf mitti ka chadhav."""
    out = []
    zb, th, wd = 6.3, 1.5, 10.0
    ya, yb = BAR_L + 5.0, BAR_R - 5.0
    its = [((x, (ya + yb) / 2, zb + th / 2), (wd, ya - yb, th)),
           ((x - wd / 2 + 0.15, (ya + yb) / 2, zb + th + 0.55), (0.3, ya - yb + 120, 1.1)), ((x + wd / 2 - 0.15, (ya + yb) / 2, zb + th + 0.55), (0.3, ya - yb + 120, 1.1))]
    for yy in (MEDC, ya - 1.0, yb + 1.0):
        its.append(((x, yy, zb / 2 - (0 if yy == MEDC else EMB / 2)), (1.5, 1.2, zb + (0 if yy == MEDC else EMB))))
        its.append(((x, yy, zb - 0.3), (wd - 1.0, 2.0, 0.6)))
    out.append(boxes("hw_ob", its, MATS["conc"]))
    for yy in (MEDC,):
        hz = quad_uv("hw_ob_hz", 1.2, 2.4, MATS["hazard"], normal="-x")
        hz.location = (x - 0.76, yy, 0.3)
        out.append(hz)
    # chadhav (mitti ki dhalaan) dono taraf
    for nm, y0, y1 in (("hw_ob_rl", ya, ya + 170.0), ("hw_ob_rr", yb, yb - 170.0)):
        zt = zb + th
        V = [(x - wd / 2 - 7, y0, -EMB), (x + wd / 2 + 7, y0, -EMB), (x + wd / 2, y0, zt), (x - wd / 2, y0, zt),
             (x - wd / 2 - 1.0, y1, -EMB), (x + wd / 2 + 1.0, y1, -EMB), (x + wd / 2, y1, -EMB + 0.2), (x - wd / 2, y1, -EMB + 0.2)]
        F = [(0, 1, 2, 3), (3, 2, 6, 7), (0, 3, 7, 4), (1, 5, 6, 2), (4, 7, 6, 5)]
        out.append(np_mesh(nm, V, F, MATS["grass"]))
        out.append(np_mesh(nm + "_rd", [(x - wd / 2 + 0.4, y0, zt + 0.02), (x + wd / 2 - 0.4, y0, zt + 0.02), (x + wd / 2 - 0.4, y1, -EMB + 0.22), (x - wd / 2 + 0.4, y1, -EMB + 0.22)],
                           [(0, 1, 2, 3)], MATS["shoulder"]))
    out.append(np_mesh("hw_ob_rd", [(x - wd / 2 + 0.4, yb, zb + th + 0.02), (x + wd / 2 - 0.4, yb, zb + th + 0.02), (x + wd / 2 - 0.4, ya, zb + th + 0.02), (x - wd / 2 + 0.4, ya, zb + th + 0.02)],
                       [(0, 1, 2, 3)], MATS["shoulder"]))
    return out


def hoarding(name, key, x, y, w=12.0, h=6.0, z=5.5, rot=18.0):
    """Bada hoarding: do khambe + jaali ka frame + board; traffic ki taraf thoda ghooma."""
    root = empty(name + "_root", loc=(x, y, 0))
    root.rotation_euler = (0, 0, math.radians(rot))
    b = quad_uv(name, w, h, MATS[key], normal="-x")
    b.location = (0, 0, z)
    segs = []
    for yy in (-w * 0.3, w * 0.3):
        segs.append(((0.5, yy, -EMB), (0.5, yy, z + h), 0.34))
        segs.append(((0.5, yy, z), (2.4, yy, -EMB), 0.14))
    for k in range(5):
        zz = z + h * k / 4
        segs.append(((0.2, -w / 2, zz), (0.2, w / 2, zz), 0.10))
    for k in range(7):
        yy = -w / 2 + w * k / 6
        segs.append(((0.2, yy, z), (0.2, yy, z + h), 0.08))
    fr = beams(name + "_fr", segs, MATS["steel_d"])
    bk = boxes(name + "_bk", [((0.08, 0, z + h / 2), (0.06, w + 0.3, h + 0.3))], MATS["sign_back"])
    for o in (b, fr, bk):
        o.parent = root
    return [root, b, fr, bk]


def signs():
    """Chhote board: gati seema, tyre ki hawa, km ka patthar, SOS. Return objects + jagah (episode shots ke liye)."""
    out = []
    ys = BAR_L + 1.3
    pos = {"speed": 140.0, "tyre_board": 520.0, "km": 60.0, "sos": 240.0, "speed2": 980.0, "tyre_board2": -260.0}
    out += signboard("hw_s_speed", "speed", 0.9, 1.5, pos["speed"], ys, 1.9, posts=1)
    out += signboard("hw_s_speed2", "speed", 0.9, 1.5, pos["speed2"], ys, 1.9, posts=1)
    out += signboard("hw_s_tyre", "tyre_board", 2.7, 1.5, pos["tyre_board"], ys + 0.9, 1.8, posts=2)
    out += signboard("hw_s_tyre2", "tyre_board", 2.7, 1.5, pos["tyre_board2"], ys + 0.9, 1.8, posts=2)
    # km ka patthar (concrete block, saamne chitra)
    for k, xx in enumerate((pos["km"], pos["km"] + 1000.0, pos["km"] - 1000.0)):
        out.append(boxes(f"hw_km{k}_b", [((xx + 0.09, BAR_L + 0.75, 0.24), (0.16, 0.5, 0.68))], MATS["conc"]))
        q = quad_uv(f"hw_km{k}", 0.5, 0.62, MATS["km"], normal="-x")
        q.location = (xx, BAR_L + 0.75, -0.06)
        out.append(q)
    # SOS dabba
    for k, xx in enumerate((pos["sos"], pos["sos"] + 900.0, pos["sos"] - 900.0)):
        out.append(boxes(f"hw_sos{k}_b", [((xx + 0.16, BAR_L + 0.9, 1.35), (0.3, 0.42, 0.66)), ((xx + 0.16, BAR_L + 0.9, 0.5 - EMB / 2 + 0.26), (0.09, 0.09, 1.02 + EMB))], MATS["kerb_y"]))
        q = quad_uv(f"hw_sos{k}", 0.40, 0.60, MATS["sos"], normal="-x")
        q.location = (xx, BAR_L + 0.9, 1.05)
        out.append(q)
    return out, pos


# ----------------------------------------------------------------------------- ped, jhaadi
def tree_proto(name, kind, rng):
    """Ek ped (tana + shaakhein + patton ke guchhe) ek mesh me. kind: neem | euca | babool | scrub."""
    pts = []
    segs = []
    if kind == "neem":
        hh = rng.uniform(9.0, 12.5)
        rx, rz, cz = rng.uniform(3.2, 4.4), rng.uniform(2.4, 3.2), hh * 0.68
        core = [(0, 0, cz + rz * 0.05, rx * 0.72, rx * 0.72, rz * 0.72)]
        for _ in range(110):
            th, ph = rng.uniform(0, 6.283), math.acos(rng.uniform(-0.6, 1.0))
            rr = rng.uniform(0.62, 1.03)
            s = rng.uniform(0.50, 0.92)
            pts.append((rx * rr * math.sin(ph) * math.cos(th), rx * rr * math.sin(ph) * math.sin(th), cz + rz * rr * math.cos(ph), s, s, s * 0.8))
        segs.append(((0, 0, 0), (rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), cz - 0.6), 0.48))
        for _ in range(6):
            a = rng.uniform(0, 6.283)
            segs.append(((0, 0, cz * rng.uniform(0.42, 0.7)), (rx * 0.6 * math.cos(a), rx * 0.6 * math.sin(a), cz + rng.uniform(-0.3, 0.9)), 0.17))
        leaf = "leaf_a"
    elif kind == "euca":
        hh = rng.uniform(14.0, 18.0)
        core = [(0, 0, hh * 0.68, 0.95, 0.95, hh * 0.27)]
        for _ in range(80):
            t = rng.uniform(0.38, 1.0)
            rr = 1.6 * (1.0 - 0.55 * abs(t - 0.62) / 0.4)
            a = rng.uniform(0, 6.283)
            s = rng.uniform(0.42, 0.78)
            pts.append((rr * rng.uniform(0.2, 1.0) * math.cos(a), rr * rng.uniform(0.2, 1.0) * math.sin(a), hh * t, s, s, s * 1.25))
        segs.append(((0, 0, 0), (rng.uniform(-0.4, 0.4), rng.uniform(-0.4, 0.4), hh * 0.92), 0.30))
        leaf = "leaf_c"
    elif kind == "babool":
        hh = rng.uniform(5.0, 6.8)
        rx = rng.uniform(2.6, 3.6)
        core = [(0, 0, hh * 0.86, rx * 0.72, rx * 0.72, 0.42)]
        for _ in range(70):
            a = rng.uniform(0, 6.283)
            rr = rx * math.sqrt(rng.uniform(0.05, 1.0))
            s = rng.uniform(0.42, 0.72)
            pts.append((rr * math.cos(a), rr * math.sin(a), hh * 0.86 + rng.uniform(-0.35, 0.45), s, s, s * 0.55))
        segs.append(((0, 0, 0), (rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), hh * 0.6), 0.30))
        for _ in range(5):
            a = rng.uniform(0, 6.283)
            segs.append(((0, 0, hh * 0.5), (rx * 0.7 * math.cos(a), rx * 0.7 * math.sin(a), hh * 0.84), 0.11))
        leaf = "leaf_b"
    else:
        hh = rng.uniform(1.6, 2.6)
        core = [(0, 0, hh * 0.55, 0.7, 0.7, hh * 0.3)]
        for _ in range(14):
            a = rng.uniform(0, 6.283)
            rr = rng.uniform(0.0, 1.1)
            s = rng.uniform(0.5, 0.85)
            pts.append((rr * math.cos(a), rr * math.sin(a), hh * rng.uniform(0.35, 0.8), s, s, s * 0.8))
        segs.append(((0, 0, 0), (0, 0, hh * 0.5), 0.10))
        leaf = "bush"
    can = blobs(name + "_can", pts, MATS[leaf], sub=1, jitter=0.16, seed=rng.randint(1, 9999))
    cr = blobs(name + "_core", core, MATS["far_tree"], sub=2, jitter=0.05, seed=3)       # andar ka gehra bharav: chhedon se aasmaan nahi, gehra hara dikhe
    tr = beams(name + "_tr", segs, MATS["trunk"])
    o = L.join([tr, cr, can], name)
    o["_nolint"] = 1
    o["_h"] = hh
    return o


def trees(rng):
    """Sadak ke dono taraf ki qataar + kheton me jhund (linked copies) + door ki haryali (ek mesh)."""
    out = []
    protos = []
    for k, kind in enumerate(("neem", "neem", "neem", "euca", "euca", "babool", "babool", "scrub", "scrub")):
        p = tree_proto(f"hw_treep{k}", kind, rng)
        p.location = (0, 900.0 + 30.0 * k, -200.0)
        protos.append((kind, p))
        out.append(p)
    by = {}
    for kind, p in protos:
        by.setdefault(kind, []).append(p)
    n = 0

    def put(kind, x, y, z=-EMB, s=None):
        nonlocal n
        p = rng.choice(by[kind])
        s = s or rng.uniform(0.82, 1.22)
        c = A.inst(p, f"hw_tree{n}", loc=(x, y, z), rot=(0, 0, rng.uniform(0, 6.283)), scale=(s, s, s * rng.uniform(0.92, 1.1)))
        c.hide_render = c.hide_viewport = False
        c["_nolint"] = 1
        out.append(c)
        n += 1
    # qataar: baayein (+y) aur daayein (-y) tatbandh ke neeche
    for side, y0 in ((1, BAR_L + 10.5), (-1, BAR_R - 10.5)):
        x = X0 + 20
        while x < X1 - 20:
            if abs(x - XB) > 26 and rng.random() < 0.80:
                kind = rng.choices(("neem", "euca", "babool"), (0.5, 0.3, 0.2))[0]
                put(kind, x + rng.uniform(-2, 2), y0 + side * rng.uniform(0, 6.0))
            x += rng.uniform(8.0, 15.0)
    # kheton me jhund (paas ke: 40..260 m)
    for _ in range(60):
        cx, side = rng.uniform(X0 + 50, X1 - 50), rng.choice((1, -1))
        cy = (BAR_L + rng.uniform(45, 260)) if side > 0 else (BAR_R - rng.uniform(45, 260))
        for _ in range(rng.randint(2, 7)):
            kind = rng.choices(("neem", "euca", "babool", "scrub"), (0.42, 0.2, 0.25, 0.13))[0]
            put(kind, cx + rng.uniform(-14, 14), cy + rng.uniform(-14, 14))
    # door ki haryali: 280 m se 1600 m, ek hi mesh (kam poly)
    far = []
    for _ in range(1500):
        side = rng.choice((1, -1))
        d = 280.0 + 1350.0 * rng.random() ** 1.6
        x = rng.uniform(X0 - 600, X1 + 900)
        r = rng.uniform(4.5, 8.5)
        far.append((x, side * d + (BAR_L if side > 0 else BAR_R), -EMB + r * 0.75, r, r, r * rng.uniform(0.75, 1.1)))
    # sadak ke dono siron pe (aage/peeche) bhi haryali ki deewar: sadak kshitij tak khaali na dikhe
    for _ in range(260):
        side = rng.choice((1, -1))
        x = rng.choice((rng.uniform(X1 - 100, X1 + 900), rng.uniform(X0 - 600, X0 + 100)))
        r = rng.uniform(5.0, 8.0)
        far.append((x, side * rng.uniform(30, 280) + (BAR_L if side > 0 else BAR_R), -EMB + r * 0.75, r, r, r))
    ft = blobs("hw_far_trees", far, MATS["far_tree"], sub=1, jitter=0.12, seed=7)
    ft["_nolint"] = 1
    out.append(ft)
    print(f"[hw] trees: {n} linked + {len(far)} door ke", flush=True)
    return out


def median_shrubs(rng):
    """Median ki jhaadiyan: bougainvillea (gulabi/safed/narangi phool) + hari jhaadi; har rang ek mesh."""
    groups = {"bush": [], "flower_p": [], "flower_w": [], "flower_o": []}
    x = X0 + 2
    while x < X1:
        if abs(((x - X0) % LAMP_STEP) - 0.0) > 2.0:
            base = rng.uniform(0.75, 1.15)
            col = rng.choices(("flower_p", "flower_w", "flower_o", "bush"), (0.38, 0.18, 0.12, 0.32))[0]
            for _ in range(5):
                r = base * rng.uniform(0.4, 0.75)
                groups["bush"].append((x + rng.uniform(-0.6, 0.6), MEDC + rng.uniform(-0.8, 0.8), 0.3 + r * rng.uniform(0.7, 1.3), r, r, r * 0.9))
            if col != "bush":
                for _ in range(5):
                    r = base * rng.uniform(0.3, 0.55)
                    groups[col].append((x + rng.uniform(-0.8, 0.8), MEDC + rng.uniform(-0.95, 0.95), 0.55 + base * rng.uniform(0.5, 1.25), r, r, r * 0.85))
        x += rng.uniform(2.2, 3.4)
    out = []
    for k, pts in groups.items():
        if pts:
            o = blobs("hw_med_" + k, pts, MATS[k], sub=1, jitter=0.2, seed=len(pts))
            o["_nolint"] = 1
            out.append(o)
    return out


def blades(name, tufts, material, per=8, seed=1):
    """Ghaas ke guchhe: tufts = [(x, y, z, h, r)]; har guchhe me `per` nukeeli pattiyan (tikon), bahar ko jhuki. Ek mesh."""
    rg = np.random.default_rng(seed)
    Tf = np.array(tufts, dtype=np.float32)
    n = len(Tf)
    ang = rg.uniform(0, 2 * np.pi, (n, per)).astype(np.float32)
    rad = (rg.uniform(0.0, 1.0, (n, per)).astype(np.float32) ** 0.5) * Tf[:, None, 4]
    hh = Tf[:, None, 3] * rg.uniform(0.55, 1.15, (n, per)).astype(np.float32)
    bx = Tf[:, None, 0] + rad * np.cos(ang)
    by = Tf[:, None, 1] + rad * np.sin(ang)
    bz = np.repeat(Tf[:, None, 2], per, axis=1)
    w = 0.012 + 0.03 * hh
    pa = ang + np.pi / 2
    lean = hh * rg.uniform(0.15, 0.6, (n, per)).astype(np.float32)
    v0 = np.stack([bx - w * np.cos(pa), by - w * np.sin(pa), bz], axis=2)
    v1 = np.stack([bx + w * np.cos(pa), by + w * np.sin(pa), bz], axis=2)
    v2 = np.stack([bx + lean * np.cos(ang), by + lean * np.sin(ang), bz + hh], axis=2)
    V = np.stack([v0, v1, v2], axis=2).reshape(-1, 3)
    F = np.arange(len(V), dtype=np.int32).reshape(-1, 3)
    return np_mesh(name, V, F, material)


def roadside_grass(rng):
    """Barrier ke paas aur tatbandh pe ghaas/jhaad ke guchhe (ek mesh)."""
    pts = []
    for _ in range(16000):
        x = rng.uniform(X0, X1)
        side = rng.choice((1, -1))
        d = rng.uniform(0.15, 6.3)
        y = (BAR_L + d) if side > 0 else (BAR_R - d)
        z = -0.05 - max(0.0, d - 0.9) / 5.6 * EMB if d < 6.5 else -EMB
        pts.append((x, y, z - 0.02, rng.uniform(0.18, 0.55), rng.uniform(0.05, 0.16)))
    for _ in range(2500):                                   # median me bhi
        pts.append((rng.uniform(X0, X1), MEDC + rng.uniform(-1.4, 1.4), 0.29, rng.uniform(0.12, 0.35), rng.uniform(0.04, 0.12)))
    o = blades("hw_tufts", pts, MATS["tuft"], per=8, seed=3)
    o["_nolint"] = 1
    return [o]


# ----------------------------------------------------------------------------- khet ki cheezein
def pylon_proto(name="hw_pylon_p", h=34.0):
    segs = []
    w0, w1 = 3.6, 0.7
    nb = 9
    zs = [h * 0.86 * (k / nb) ** 0.9 for k in range(nb + 1)]
    ws = [w0 + (w1 - w0) * (z / (h * 0.86)) ** 0.8 for z in zs]
    for k in range(nb):
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            segs.append(((sx * ws[k], sy * ws[k], zs[k]), (sx * ws[k + 1], sy * ws[k + 1], zs[k + 1]), 0.20))
        for a, b in (((-1, -1), (1, -1)), ((1, -1), (1, 1)), ((1, 1), (-1, 1)), ((-1, 1), (-1, -1))):
            segs.append(((a[0] * ws[k], a[1] * ws[k], zs[k]), (b[0] * ws[k + 1], b[1] * ws[k + 1], zs[k + 1]), 0.09))
            segs.append(((b[0] * ws[k], b[1] * ws[k], zs[k]), (a[0] * ws[k + 1], a[1] * ws[k + 1], zs[k + 1]), 0.09))
            segs.append(((a[0] * ws[k + 1], a[1] * ws[k + 1], zs[k + 1]), (b[0] * ws[k + 1], b[1] * ws[k + 1], zs[k + 1]), 0.08))
    segs.append(((0, 0, h * 0.86), (0, 0, h), 0.16))
    arms = []
    for k, zz in enumerate((h * 0.66, h * 0.76, h * 0.86)):
        ln = 5.2 - 0.6 * k
        for s in (-1, 1):
            segs.append(((0, s * 0.6, zz), (0, s * ln, zz + 0.25), 0.13))
            segs.append(((0, s * 0.6, zz + 1.1), (0, s * ln, zz + 0.25), 0.09))
            segs.append(((0, s * ln, zz + 0.25), (0, s * ln, zz - 1.2), 0.06))
            arms.append((0.0, s * ln, zz - 1.2))
    o = beams(name, segs, MATS["pylon"])
    o["_nolint"] = 1
    o["_arms"] = [c for a in arms for c in a]
    return o


def power_line(rng):
    """Bijli ki line jo sadak ko tirchha paar karti hai: 6 tower + 6 taar."""
    out = []
    p = pylon_proto()
    p.location = (0, 1200, -300)
    out.append(p)
    arms = [tuple(p["_arms"][i:i + 3]) for i in range(0, len(p["_arms"]), 3)]
    pts = [(-420.0, 560.0), (-120.0, 300.0), (160.0, 60.0), (470.0, -210.0), (760.0, -470.0), (1050.0, -730.0)]
    rz = math.atan2(pts[1][1] - pts[0][1], pts[1][0] - pts[0][0])
    tops = []
    for k, (x, y) in enumerate(pts):
        c = A.inst(p, f"hw_pylon{k}", loc=(x, y, -EMB), rot=(0, 0, rz))
        c.hide_render = c.hide_viewport = False
        c["_nolint"] = 1
        out.append(c)
        cs, sn = math.cos(rz), math.sin(rz)
        tops.append([(x + a[0] * cs - a[1] * sn, y + a[0] * sn + a[1] * cs, a[2] - EMB) for a in arms])
    segs = []
    for k in range(len(pts) - 1):
        for j in range(len(arms)):
            a, b = Vector(tops[k][j]), Vector(tops[k + 1][j])
            prev = a
            for i in range(1, 11):
                u = i / 10
                q = a.lerp(b, u) - Vector((0, 0, 7.5 * math.sin(math.pi * u)))
                segs.append((tuple(prev), tuple(q), 0.07))
                prev = q
    w = beams("hw_pwire", segs, MATS["wire"])
    w["_nolint"] = 1
    out.append(w)
    return out


def villages(rng):
    """Door ke gaon/farmhouse (dabbe: deewar ke 5 rang + khidki), tube-well ke kamre, eent-bhatte ki chimney."""
    its, idx = [], []
    wins = []
    for _ in range(26):
        side = rng.choice((1, -1))
        cx = rng.uniform(X0, X1 + 300)
        cy = side * rng.uniform(110, 620) + (BAR_L if side > 0 else BAR_R)
        for _ in range(rng.randint(3, 14)):
            w, d, h = rng.uniform(5, 11), rng.uniform(5, 9), rng.choice((3.2, 3.2, 6.4, 6.4, 9.6))
            x, y = cx + rng.uniform(-40, 40), cy + rng.uniform(-40, 40)
            rz = rng.choice((0.0, 0.2, -0.15))
            its.append(((x, y, -EMB + h / 2), (w, d, h), rz))
            idx.append(rng.randint(0, 4))
            its.append(((x, y, -EMB + h + 0.35), (w + 0.2, d + 0.2, 0.7), rz))        # munder
            idx.append(rng.randint(0, 4))
            if rng.random() < 0.5:
                its.append(((x + rng.uniform(-2, 2), y + rng.uniform(-2, 2), -EMB + h + 1.3), (1.4, 1.4, 1.2), rz))   # paani ki tanki
                idx.append(5)
            for fl in range(int(h / 3.2)):
                for kx in (-0.25, 0.25):
                    wins.append(((x + kx * w * math.cos(rz) + (d / 2 + 0.02) * math.sin(rz) * -1, y + kx * w * math.sin(rz) - (d / 2 + 0.02) * math.cos(rz),
                                  -EMB + fl * 3.2 + 1.8), (1.2, 0.06, 1.3), rz))
    mats = [MATS[f"wall{i}"] for i in range(5)] + [MATS["kerb_k"]]
    out = [boxes("hw_village", its, None, mats=mats, idx=idx), boxes("hw_village_win", wins, MATS["win"])]
    # eent-bhatta
    for k, (x, y) in enumerate(((420.0, 330.0), (-520.0, -420.0), (1250.0, 520.0))):
        ch = cone(f"hw_kiln{k}", 2.4, 1.1, 36.0, (x, y, -EMB + 18.0), material=MATS["brick"], verts=20)
        ch["_nolint"] = 1
        out.append(ch)
        out.append(boxes(f"hw_kiln{k}_b", [((x, y + 14, -EMB + 2.0), (60, 26, 4.0))], MATS["brick"]))
    return out


# ----------------------------------------------------------------------------- chidiya
def bird_proto(name="hw_bird_p"):
    """Chidiya: dhad + sir + poonchh (ek mesh) aur do pankh (alag: phadphadane ke liye)."""
    body = blobs(name + "_b", [(0, 0, 0, 0.16, 0.055, 0.05), (0.15, 0, 0.012, 0.05, 0.04, 0.038)], MATS["bird"], sub=1)
    tail = np_mesh(name + "_t", [(-0.13, 0, 0.0), (-0.34, 0.07, 0.0), (-0.34, -0.07, 0.0)], [(0, 1, 2)], MATS["bird"])
    body = L.join([body, tail], name)
    wings = []
    for s in (-1, 1):
        V = [(0.09, 0, 0), (-0.07, 0, 0), (-0.10, s * 0.30, 0.02), (0.06, s * 0.32, 0.02), (-0.05, s * 0.62, 0.0), (0.0, s * 0.66, 0.0)]
        w = np_mesh(f"{name}_w{s}", V, [(0, 1, 2, 3), (3, 2, 4, 5)], MATS["bird"])
        w.parent = body
        wings.append(w)
    return body, wings


def birds(rng, n=16):
    """Jhund: har chidiya = root(body) + 2 pankh. Return list of (body, wingL, wingR, phase, rate, offset)."""
    out, flock = [], []
    root = empty("hw_flock")
    out.append(root)
    for i in range(n):
        b, ws = bird_proto(f"hw_bird{i}")
        b.parent = root
        off = (rng.uniform(-16, 16) - abs(i - n / 2) * 1.2, (i - n / 2) * rng.uniform(1.6, 2.6), rng.uniform(-2.5, 2.5))
        b.location = off
        for o in [b] + ws:
            o["_nolint"] = 1
            A.noshadow(o)
            out.append(o)
        flock.append({"body": b, "wl": ws[0], "wr": ws[1], "ph": rng.uniform(0, 6.283), "rate": rng.uniform(0.85, 1.2)})
    return out, root, flock


def flock_fly(root, flock, f0, f1, p0, p1, size=1.0, hz=3.4, fps=30):
    """Jhund p0 -> p1 (parent ke hisaab se), pankh phadphadate. Frames f0..f1."""
    p0, p1 = Vector(p0), Vector(p1)
    d = p1 - p0
    root.rotation_euler = (0, 0, math.atan2(d.y, d.x))
    root.scale = (size, size, size)
    root.location = p0
    root.keyframe_insert("location", frame=f0)
    root.location = p1
    root.keyframe_insert("location", frame=f1)
    L.linear(root)
    for b in flock:
        for f in range(f0, f1 + 1):
            t = f / fps
            a = 0.25 + 0.75 * math.sin(t * 2 * math.pi * hz * b["rate"] + b["ph"])
            b["wl"].rotation_euler = (a * 0.9, 0, 0)
            b["wr"].rotation_euler = (-a * 0.9, 0, 0)
            b["wl"].keyframe_insert("rotation_euler", frame=f)
            b["wr"].keyframe_insert("rotation_euler", frame=f)


# ----------------------------------------------------------------------------- poora set
def build(G, seed=24):
    """Poora expressway. G = L.group. Return dict: root (WORLD), sign positions, flock, lamp list."""
    make_materials()
    rng = random.Random(seed)
    root = empty("hw_world")
    objs = []
    objs += road()
    objs += ground()
    lp = lamp_proto()
    lp.location = (0, 1000, -300)
    objs.append(lp)
    x = X0
    k = 0
    while x < X1:
        if abs(x - XB) > 8:
            c = A.inst(lp, f"hw_lamp{k}", loc=(x, MEDC, 0.3))
            c.hide_render = c.hide_viewport = False
            c["_nolint"] = 1
            objs.append(c)
        x += LAMP_STEP
        k += 1
    objs += median_shrubs(rng)
    objs += roadside_grass(rng)
    objs += gantry()
    objs += overbridge()
    so, pos = signs()
    objs += so
    objs += hoarding("hw_hoard_a", "hoarding", 610.0, BAR_L + 24.0, rot=16.0)
    objs += hoarding("hw_hoard_b", "hoarding2", -90.0, BAR_L + 26.0, w=10.0, h=5.0, rot=14.0)
    objs += hoarding("hw_hoard_c", "hoarding", 1320.0, BAR_L + 24.0, rot=16.0)
    objs += trees(rng)
    objs += power_line(rng)
    objs += villages(rng)
    bo, froot, flock = birds(rng)
    objs += bo
    for o in objs:
        if o.parent is None:
            o.parent = root
    G.add(objs, root)
    return {"root": root, "pos": pos, "flock_root": froot,
            "flock": [[b["body"], b["wl"], b["wr"], float(b["ph"]), float(b["rate"])] for b in flock]}
