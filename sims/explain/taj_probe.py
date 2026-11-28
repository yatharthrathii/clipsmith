"""Taj model geometry probe: facade depth maps (4 faces) + top height map via BVH raycasts.
Called from ep16_taj.py when `--probetaj` in argv (after scene cache load). Writes PNGs + JSON to .cache/blender/out/p14_probe/."""
import json
import math
from pathlib import Path

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def _bvhs(meshes):
    """BVH object-local hota hai: (bvh, matrix_world, inverse) rakho, ray ko local me le jao."""
    dg = bpy.context.evaluated_depsgraph_get()
    out = []
    for o in meshes:
        try:
            out.append((BVHTree.FromObject(o, dg), o.matrix_world.copy(), o.matrix_world.inverted()))
        except Exception as e:  # noqa: BLE001
            print("[probe] bvh fail", o.name, e)
    return out


def cast(bvhs, origin, direction, maxd=400.0):
    """World-space ray; return (world_hit_location, world_distance) ya None."""
    best = None
    far = origin + direction.normalized() * maxd
    for b, mw, inv in bvhs:
        p0 = inv @ origin
        p1 = inv @ far
        d = p1 - p0
        ln = d.length
        if ln < 1e-9:
            continue
        hit = b.ray_cast(p0, d / ln, ln)
        if hit[0] is not None:
            wl = mw @ hit[0]
            wd = (wl - origin).length
            if best is None or wd < best[1]:
                best = (wl, wd)
    return best


def _save_png(path, w, h, vals, vmin, vmax):
    img = bpy.data.images.new("probe_tmp", w, h, alpha=False)
    px = [0.0] * (w * h * 4)
    for j in range(h):
        for i in range(w):
            v = vals[j][i]
            g = 0.0 if v is None else max(0.0, min(1.0, (v - vmin) / max(1e-6, vmax - vmin)))
            k = (j * w + i) * 4
            px[k:k + 4] = (g, g, g, 1.0)
    img.pixels = px
    img.filepath_raw = str(path)
    img.file_format = "PNG"
    img.save()
    bpy.data.images.remove(img)


def maps(meshes, step=0.5):
    """Raycast maps bina file likhe: {xs, ys, zs, top, face_rows, bbox_min, bbox_max}."""
    bvhs = _bvhs(meshes)
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for o in meshes:
        for c in o.bound_box:
            p = o.matrix_world @ Vector(c)
            mn = Vector((min(mn.x, p.x), min(mn.y, p.y), min(mn.z, p.z)))
            mx = Vector((max(mx.x, p.x), max(mx.y, p.y), max(mx.z, p.z)))
    xs = [mn.x + step * i for i in range(int((mx.x - mn.x) / step) + 1)]
    ys = [mn.y + step * j for j in range(int((mx.y - mn.y) / step) + 1)]
    zs = [mn.z + step * k for k in range(int((mx.z - mn.z) / step) + 1)]
    top = []
    for y in ys:
        row = []
        for x in xs:
            h = cast(bvhs, Vector((x, y, mx.z + 5.0)), Vector((0, 0, -1)))
            row.append(None if h is None else h[0].z)
        top.append(row)
    face_rows = {}
    for name, axis, sign, u_range in (("north", 1, 1, xs), ("south", 1, -1, xs), ("east", 0, 1, ys), ("west", 0, -1, ys)):
        rows = []
        for z in zs:
            row = []
            for u in u_range:
                if axis == 1:
                    o = Vector((u, (mx.y + 10.0) if sign > 0 else (mn.y - 10.0), z))
                    d = Vector((0, -sign, 0))
                else:
                    o = Vector(((mx.x + 10.0) if sign > 0 else (mn.x - 10.0), u, z))
                    d = Vector((-sign, 0, 0))
                h = cast(bvhs, o, d)
                row.append(None if h is None else (h[0].y if axis == 1 else h[0].x) * sign)
            rows.append(row)
        face_rows[name] = rows
    return {"xs": xs, "ys": ys, "zs": zs, "top": top, "face_rows": face_rows, "bbox_min": mn, "bbox_max": mx}


def run(meshes, out_dir, step=0.5, extra=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    bvhs = _bvhs(meshes)
    # bbox
    mn = Vector((1e9, 1e9, 1e9))
    mx = Vector((-1e9, -1e9, -1e9))
    for o in meshes:
        for c in o.bound_box:
            p = o.matrix_world @ Vector(c)
            mn = Vector((min(mn.x, p.x), min(mn.y, p.y), min(mn.z, p.z)))
            mx = Vector((max(mx.x, p.x), max(mx.y, p.y), max(mx.z, p.z)))
    info = {"bbox_min": list(mn), "bbox_max": list(mx)}
    print("[probe] bbox", list(mn), list(mx))
    # top height map (z of first hit from above), grid x,y
    xs = [mn.x + step * i for i in range(int((mx.x - mn.x) / step) + 1)]
    ys = [mn.y + step * j for j in range(int((mx.y - mn.y) / step) + 1)]
    top = []
    for y in ys:
        row = []
        for x in xs:
            h = cast(bvhs, Vector((x, y, mx.z + 5.0)), Vector((0, 0, -1)))
            row.append(None if h is None else h[0].z)
        top.append(row)
    _save_png(out / "top_height.png", len(xs), len(ys), top, mn.z, mx.z)
    info["top"] = {"x0": xs[0], "y0": ys[0], "step": step, "w": len(xs), "h": len(ys)}
    # facades: for each side, ray toward the building from outside; store hit coordinate along the axis
    faces = {}
    face_rows = {}
    zs = [mn.z + step * k for k in range(int((mx.z - mn.z) / step) + 1)]
    for name, axis, sign, u_range in (("north", 1, 1, xs), ("south", 1, -1, xs), ("east", 0, 1, ys), ("west", 0, -1, ys)):
        rows = []
        for z in zs:
            row = []
            for u in u_range:
                if axis == 1:
                    o = Vector((u, (mx.y + 10.0) if sign > 0 else (mn.y - 10.0), z))
                    d = Vector((0, -sign, 0))
                else:
                    o = Vector(((mx.x + 10.0) if sign > 0 else (mn.x - 10.0), u, z))
                    d = Vector((-sign, 0, 0))
                h = cast(bvhs, o, d)
                row.append(None if h is None else (h[0].y if axis == 1 else h[0].x) * sign)
            rows.append(row)
        vals = [v for r in rows for v in r if v is not None]
        vmin, vmax = (min(vals), max(vals)) if vals else (0, 1)
        _save_png(out / f"face_{name}.png", len(u_range), len(zs), rows, vmin, vmax)
        faces[name] = {"u0": u_range[0], "z0": zs[0], "step": step, "w": len(u_range), "h": len(zs), "vmin": vmin, "vmax": vmax}
        face_rows[name] = rows
        print(f"[probe] face {name}: depth range {vmin:.2f}..{vmax:.2f}")
    info["faces"] = faces
    (out / "probe.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    # raw data for offline analysis
    import pickle
    with open(out / "maps.pkl", "wb") as f:
        pickle.dump({"xs": xs, "ys": ys, "zs": zs, "top": top, "face_rows": face_rows, "faces": faces}, f)
    return info
