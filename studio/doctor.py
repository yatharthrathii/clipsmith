"""Check that this machine can make a video, and say exactly what is missing.

    python -m studio doctor

Each line is OK / WARN / FAIL with a fix. Exit code 1 if anything FAILs. Secrets are never printed.
"""
from __future__ import annotations

import importlib
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

from . import config

OK, WARN, FAIL = "OK  ", "WARN", "FAIL"


def _run(cmd: list[str], timeout: int = 60) -> str:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "") + (r.stderr or "")
    except Exception:
        return ""


def _mpfb_installed() -> bool:
    """MPFB (MakeHuman for Blender) is a Blender extension; look in the usual user folders."""
    roots = []
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        roots.append(Path(os.environ["APPDATA"]) / "Blender Foundation" / "Blender")
    elif sys.platform == "darwin":
        roots.append(Path.home() / "Library" / "Application Support" / "Blender")
    else:
        roots.append(Path.home() / ".config" / "blender")
    for root in roots:
        if root.exists() and any(p.name == "mpfb" for p in root.glob("*/extensions/*/mpfb")):
            return True
    return False


def checks() -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []

    def add(level, what, detail=""):
        out.append((level, what, detail))

    # Python + packages
    v = sys.version_info
    add(OK if v >= (3, 11) else FAIL, f"Python {v.major}.{v.minor}.{v.micro}",
        "" if v >= (3, 11) else "install Python 3.11 or newer")
    missing = []
    for mod in ("PIL", "numpy", "imageio_ffmpeg", "pydantic", "fastapi", "uvicorn", "jinja2", "requests", "dotenv", "psutil"):
        try:
            importlib.import_module(mod)
        except Exception:
            missing.append(mod)
    add(FAIL if missing else OK, "Python packages", f"missing {', '.join(missing)}: pip install -r requirements.txt" if missing else "")

    # Blender
    exe = config.blender_exe()
    if not exe:
        add(FAIL, "Blender", "not found: install Blender 5.x from blender.org, or set BLENDER_EXE in .env")
    else:
        txt = _run([exe, "--version"])
        m = re.search(r"Blender (\d+)\.(\d+)(?:\.(\d+))?", txt)
        ver = tuple(int(x or 0) for x in m.groups()) if m else None
        if ver is None:
            add(WARN, f"Blender at {exe}", "could not read version")
        elif ver < (5, 0):
            add(WARN, f"Blender {'.'.join(map(str, ver))}", "built and tested on Blender 5.x; older versions may break")
        else:
            add(OK, f"Blender {'.'.join(map(str, ver))}", exe)

    # ffmpeg + Chrome
    try:
        import imageio_ffmpeg
        add(OK, "ffmpeg", imageio_ffmpeg.get_ffmpeg_exe())
    except Exception as e:
        add(FAIL, "ffmpeg", f"pip install imageio-ffmpeg ({e})")
    ch = config.find_chrome()
    add(OK if ch else FAIL, "Chrome / Edge (captions, labels)", ch or "install Google Chrome or Microsoft Edge")

    # Hardware
    try:
        import psutil
        vm = psutil.virtual_memory()
        tot, avail = vm.total / 2**30, vm.available / 2**30
        lvl = OK if tot >= 15 else (WARN if tot >= 7.5 else FAIL)
        add(lvl, f"RAM {tot:.1f} GB total, {avail:.1f} GB free",
            "" if tot >= 15 else "8 GB works with care: close browsers while rendering, keep --lowmem for stills")
        free = shutil.disk_usage(config.ROOT).free / 2**30
        add(OK if free >= 30 else WARN, f"Disk {free:.0f} GB free", "" if free >= 30 else "renders need 5-15 GB per video")
    except Exception:
        add(WARN, "RAM / disk", "psutil missing")
    gpu = _run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"], 20).strip()
    if gpu and "failed" not in gpu.lower():
        add(OK, "GPU", gpu.splitlines()[0])
    else:
        add(WARN, "GPU", "no NVIDIA GPU found via nvidia-smi; Eevee still runs on AMD/Intel/Apple GPUs, but slower and untested")
    add(OK, "OS", f"{platform.system()} {platform.release()}" + ("" if sys.platform == "win32" else " (developed on Windows)"))

    # Keys (presence only)
    sv, el = bool(config.env("SARVAM_API_KEY")), bool(config.env("ELEVENLABS_API_KEY"))
    if sv or el:
        add(OK, "Voice API key", ", ".join(n for n, x in (("Sarvam", sv), ("ElevenLabs", el)) if x))
    else:
        add(WARN, "Voice API key", "none in .env: set SARVAM_API_KEY or ELEVENLABS_API_KEY, or record your own voice")
    add(OK, "Brand name", os.environ.get("CLIPSMITH_BRAND", "ClipSmith (default; set CLIPSMITH_BRAND in .env)"))

    # Assets
    try:
        from . import assets_fetch
        st = assets_fetch.status()
        for group, items in st.items():
            have = sum(items.values())
            lvl = OK if have == len(items) else WARN
            add(lvl, f"Assets {group}: {have}/{len(items)}", "" if lvl == OK else "python -m studio.assets_fetch")
    except Exception as e:
        add(WARN, "Assets catalog", str(e))
    sfx = config.CACHE_DIR / "sfx" / "lib"
    n_sfx = len(list(sfx.glob("*.wav"))) + len(list(sfx.glob("*.mp3"))) if sfx.exists() else 0
    add(OK if n_sfx else WARN, f"Sound library: {n_sfx} files", "" if n_sfx else "python -m studio.assets_fetch --only sfx")
    hb = config.CACHE_DIR / "blender" / "humans"
    presets = [p for p in hb.glob("*.blend") if p.name not in ("actions.blend",) and not p.name.startswith("actions_")] if hb.exists() else []
    mix = list((config.CACHE_DIR / "blender" / "mixamo").glob("*.fbx"))
    add(OK if _mpfb_installed() else WARN, "MPFB (MakeHuman) Blender extension",
        "" if _mpfb_installed() else "needed only for rigged people: see docs/assets.md")
    add(OK if presets else WARN, f"Human presets: {len(presets)}", "" if presets else "docs/assets.md -> humans")
    add(OK if mix else WARN, f"Mixamo clips: {len(mix)}", "" if mix else "docs/assets.md -> Mixamo (your own Adobe account)")
    models = [d for d in (config.CACHE_DIR / "blender" / "models").glob("*") if d.is_dir()]
    add(OK, f"Imported models: {len(models)}", "optional: CC0 / CC-BY models, see docs/assets.md")
    return out


def main(argv=None) -> int:
    rows = checks()
    w = max(len(r[1]) for r in rows)
    for level, what, detail in rows:
        print(f"[{level}] {what:<{w}}  {detail}")
    fails = sum(r[0] == FAIL for r in rows)
    warns = sum(r[0] == WARN for r in rows)
    print()
    if fails:
        print(f"{fails} problem(s) must be fixed before making a video.")
    elif warns:
        print(f"Ready for procedural scenes. {warns} optional item(s) missing (people, imported models, assets).")
    else:
        print("All set.")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
