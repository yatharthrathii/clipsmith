"""Download the free (CC0 / public domain) assets the Blender helpers use.

    python -m studio.assets_fetch                 # everything in rules/assets_catalog.json + the sound library
    python -m studio.assets_fetch --only pbr,hdri # just some groups (pbr, hdri, nasa, sfx)
    python -m studio.assets_fetch --list          # what is installed / missing, no downloads

Sources: Poly Haven (polyhaven.com, CC0), ambientCG (ambientcg.com, CC0), NASA Earth Observatory (public domain),
freesound.org (only CC0 recordings, see studio/sfxlib.py). Every download is recorded in a licenses.json next to it.

Not covered here (need the user's own accounts or manual install, see docs/assets.md): Mixamo animations,
MakeHuman/MPFB human assets, imported 3D models (Sketchfab etc.).
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

from .config import CACHE_DIR, RULES_DIR

UA = "ClipSmith-asset-fetch/1.0"
PBR_DIR = CACHE_DIR / "blender" / "pbr"
HDRI_DIR = CACHE_DIR / "blender" / "hdri"
TEX_DIR = CACHE_DIR / "blender" / "tex"

# Poly Haven texture map name -> our manifest key
PH_MAPS = {"Diffuse": "color", "nor_gl": "normal", "Rough": "rough", "Displacement": "disp", "AO": "ao", "Metal": "metal"}
# ambientCG file suffix -> our manifest key
ACG_MAPS = {"_Color.jpg": "color", "_NormalGL.jpg": "normal", "_Roughness.jpg": "rough", "_Displacement.jpg": "disp",
            "_AmbientOcclusion.jpg": "ao", "_Metalness.jpg": "metal"}


def _get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network hiccup: retry a little
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"download failed: {url} ({last})")


def _json(url: str) -> dict:
    return json.loads(_get(url, timeout=60).decode("utf-8"))


def catalog() -> dict:
    return json.loads((RULES_DIR / "assets_catalog.json").read_text(encoding="utf-8"))


def _licenses(folder: Path) -> dict:
    p = folder / "licenses.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save_licenses(folder: Path, d: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "licenses.json").write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------------------------------- PBR textures

def pbr_installed(name: str) -> bool:
    return (PBR_DIR / name / "manifest.json").exists()


def fetch_pbr(name: str, spec: dict, res: str = "2k", log=print) -> None:
    d = PBR_DIR / name
    d.mkdir(parents=True, exist_ok=True)
    man = {}
    if spec["src"] == "polyhaven":
        files = _json(f"https://api.polyhaven.com/files/{spec['id']}")
        if "Diffuse" not in files:                 # some fabrics name their colour maps col_1 / col_2 / col_03
            col = sorted(k for k in files if k.lower().startswith("col"))
            if col:
                files["Diffuse"] = files[col[0]]
        for ph_key, key in PH_MAPS.items():
            try:
                url = files[ph_key][res]["jpg"]["url"]
            except KeyError:
                continue
            fn = f"{spec['id']}_{key}.jpg"
            (d / fn).write_bytes(_get(url))
            man[key] = fn
        src = f"Poly Haven {spec['id']} (https://polyhaven.com/a/{spec['id']})"
    elif spec["src"] == "ambientcg":
        z = zipfile.ZipFile(io.BytesIO(_get(f"https://ambientcg.com/get?file={spec['id']}_{res.upper()}-JPG.zip")))
        for member in z.namelist():
            for suffix, key in ACG_MAPS.items():
                if member.endswith(suffix):
                    (d / Path(member).name).write_bytes(z.read(member))
                    man[key] = Path(member).name
        src = f"ambientCG {spec['id']} (https://ambientcg.com/view?id={spec['id']})"
    else:
        raise ValueError(f"unknown source {spec['src']}")
    if "color" not in man:
        raise RuntimeError(f"{name}: no colour map found for {spec}")
    (d / "manifest.json").write_text(json.dumps(man, indent=2), encoding="utf-8")
    lic = _licenses(PBR_DIR)
    lic[name] = {"source": src, "license": "CC0 1.0", "attribution": "", "ai": False}
    _save_licenses(PBR_DIR, lic)
    log(f"  pbr  {name:28} <- {src.split(' (')[0]}  ({len(man)} maps)")


# ---------------------------------------------------------------------------------------------------- HDRIs

def hdri_file(hid: str, res: str) -> Path:
    return HDRI_DIR / f"{hid}_{res}.hdr"


def fetch_hdri(hid: str, spec: dict, log=print) -> None:
    res = spec.get("res", "2k")
    files = _json(f"https://api.polyhaven.com/files/{hid}")
    url = files["hdri"][res]["hdr"]["url"]
    HDRI_DIR.mkdir(parents=True, exist_ok=True)
    hdri_file(hid, res).write_bytes(_get(url, timeout=300))
    lic = _licenses(HDRI_DIR)
    lic[hdri_file(hid, res).name] = {"source": "Poly Haven", "id": hid, "license": "CC0",
                                     "url": f"https://polyhaven.com/a/{hid}"}
    _save_licenses(HDRI_DIR, lic)
    log(f"  hdri {hid:28} ({res})")


# ---------------------------------------------------------------------------------------------------- NASA

def fetch_nasa(rel: str, url: str, log=print) -> None:
    dst = TEX_DIR / rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(_get(url, timeout=300))
    lic_p = dst.parent / "LICENSE.txt"
    line = f"- {dst.name}: {url} (NASA Earth Observatory, public domain; credit \"NASA Earth Observatory\")\n"
    old = lic_p.read_text(encoding="utf-8") if lic_p.exists() else "NASA imagery is not copyrighted (public domain).\n"
    if dst.name not in old:
        lic_p.write_text(old + line, encoding="utf-8")
    log(f"  nasa {rel}")


# ---------------------------------------------------------------------------------------------------- main

def status() -> dict:
    cat = catalog()
    return {
        "pbr": {n: pbr_installed(n) for n in cat["pbr"]},
        "hdri": {h: hdri_file(h, s.get("res", "2k")).exists() for h, s in cat["hdri"].items()},
        "nasa": {r: (TEX_DIR / r).exists() for r in cat["nasa"]},
    }


def run(groups: set[str], force: bool = False, log=print) -> int:
    cat = catalog()
    fails = []

    def attempt(label, fn):
        try:
            fn()
        except Exception as e:
            fails.append(label)
            log(f"  FAILED {label}: {e}")

    if "pbr" in groups:
        log(f"PBR textures -> {PBR_DIR}")
        for name, spec in cat["pbr"].items():
            if force or not pbr_installed(name):
                attempt(f"pbr {name}", lambda n=name, s=spec: fetch_pbr(n, s, log=log))
    if "hdri" in groups:
        log(f"HDRIs -> {HDRI_DIR}")
        for hid, spec in cat["hdri"].items():
            if force or not hdri_file(hid, spec.get("res", "2k")).exists():
                attempt(f"hdri {hid}", lambda h=hid, s=spec: fetch_hdri(h, s, log=log))
    if "nasa" in groups:
        log(f"NASA textures -> {TEX_DIR}")
        for rel, url in cat["nasa"].items():
            if force or not (TEX_DIR / rel).exists():
                attempt(f"nasa {rel}", lambda r=rel, u=url: fetch_nasa(r, u, log=log))
    if "sfx" in groups:
        log("Sound library (freesound CC0) -> .cache/sfx/lib")
        from . import sfxlib
        try:
            res = sfxlib.fetch(force=force, log=log)
            if res.get("missing"):
                fails.append(f"sfx ({len(res['missing'])} sounds)")
        except Exception as e:
            fails.append("sfx")
            log(f"  FAILED sfx: {e}")
    log("done." if not fails else f"done with {len(fails)} failure(s); run again to retry: {', '.join(fails)}")
    return 1 if fails else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", default="pbr,hdri,nasa,sfx", help="comma list of: pbr, hdri, nasa, sfx")
    ap.add_argument("--force", action="store_true", help="download again even if present")
    ap.add_argument("--list", action="store_true", help="only show what is installed")
    a = ap.parse_args(argv)
    if a.list:
        for group, items in status().items():
            have = sum(items.values())
            missing = [k for k, v in items.items() if not v]
            print(f"{group:5} {have}/{len(items)} installed" + (f"; missing: {', '.join(missing)}" if missing else ""))
        return 0
    return run({g.strip() for g in a.only.split(",") if g.strip()}, force=a.force)


if __name__ == "__main__":
    sys.exit(main())
