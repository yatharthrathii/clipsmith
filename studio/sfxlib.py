"""Asli recordings ki SFX library (CC0, freesound.org previews) + naam -> file resolution.

Pehle saare sound `sfxgen.py` ke synth (22 kHz mono) the: asli cheez jaise nahi lagte the. Ab:

    .cache/sfx/lib/<name>.wav        asli recording (44.1 kHz stereo, level normalised)
    .cache/sfx/lib/licenses.json     har file: freesound id, author, title, URL, license (CC0 1.0)
    rules/sfx_map.json               script ke purane naam -> library naam (alias), aur catalog ke search query

    python -m studio.sfxlib fetch [name ...]     catalog ke sound download (jo hain unhe chhodta hai; --force dobara)
    python -m studio.sfxlib list                 library + alias + kya missing
    python -m studio.sfxlib find "query" [--max 3 --min 0.3]   freesound pe CC0 candidates dekho (naya sound jodne se pehle)
    python -m studio.sfxlib add <name> <freesound_id>          ek khaas sound library me daalo

`resolve(story, name)`: story ke `06-sfx-music/real/<name>` (haath se rakha) > library (alias ke saath) > story ka synth.
Sirf CC0 (public domain dedication): credit zaroori nahi, phir bhi licenses.json me source rehta hai (policy/sawaal ke liye).
"""
from __future__ import annotations

import html as html_mod
import json
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

from .config import CACHE_DIR, RULES_DIR, ffmpeg_exe

LIB_DIR = CACHE_DIR / "sfx" / "lib"
MAP_FILE = RULES_DIR / "sfx_map.json"
EXTS = (".wav", ".mp3", ".ogg", ".flac", ".m4a")
UA = "Mozilla/5.0 (compatible; sfx-fetch)"
SEARCH = "https://freesound.org/search/"
_RESULT_RE = re.compile(
    r'data-sound-id="(\d+)".*?data-username="([^"]+)".*?data-mp3="([^"]+)".*?data-title="([^"]*)".*?'
    r'data-duration="([\d.]+)".*?data-num-downloads="(\d+)"', re.S)

_PAGE_RE = re.compile(
    r'data-sound-id="(\d+)".*?data-mp3="([^"]+)".*?data-title="([^"]*)".*?data-duration="([\d.]+)".*?'
    r'data-num-downloads="(\d+)"', re.S)

_MAP: dict | None = None


def load_map() -> dict:
    global _MAP
    if _MAP is None:
        _MAP = json.loads(MAP_FILE.read_text(encoding="utf-8")) if MAP_FILE.exists() else {"alias": {}, "catalog": {}}
    return _MAP


def lib_file(name: str) -> Path | None:
    for ext in EXTS:
        p = LIB_DIR / f"{name}{ext}"
        if p.exists():
            return p
    return None


def resolve(story, name: str, use_lib: bool = True) -> Path | None:
    """[SFX name] -> file. Asli recording pehle, warna story ka synth (06-sfx-music)."""
    d = story.path("sfx")
    for ext in EXTS:
        p = d / "real" / f"{name}{ext}"
        if p.exists():
            return p
    if use_lib:
        target = load_map().get("alias", {}).get(name, name)
        if target:                       # alias "" = jaan-boojh ke synth hi (tonal accent)
            p = lib_file(target)
            if p:
                return p
    for ext in EXTS:
        p = d / f"{name}{ext}"
        if p.exists():
            return p
    return None


def source_of(story, name: str, use_lib: bool = True) -> str:
    """real | lib | synth | missing (status/policy ke liye)."""
    p = resolve(story, name, use_lib)
    if p is None:
        return "missing"
    if p.parent.name == "real":
        return "real"
    return "lib" if LIB_DIR in p.parents else "synth"


# ---------------------------------------------------------------- freesound (CC0 only)

def _get(url: str, timeout: int = 40) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def search(query: str, dmin: float = 0.2, dmax: float = 30.0, sort: str = "Downloads (most first)") -> list[dict]:
    """freesound search, sirf CC0, lambai dmin..dmax sec. [{id, user, title, dur, downloads, preview}]"""
    f = f'license:"Creative Commons 0" duration:[{dmin} TO {dmax}]'
    url = SEARCH + "?" + urllib.parse.urlencode({"q": query, "f": f, "s": sort})
    page = _get(url).decode("utf-8", errors="ignore")
    out = []
    for m in _RESULT_RE.finditer(page):
        out.append({"id": int(m[1]), "user": html_mod.unescape(m[2]), "title": html_mod.unescape(m[4]),
                    "dur": round(float(m[5]), 2), "downloads": int(m[6]),
                    "preview": m[3].replace("-lq.mp3", "-hq.mp3")})
    return out


def sound_info(sound_id: int) -> dict | None:
    """Ek sound ka page: title/user/preview + license (CC0 pakka karne ke liye)."""
    req = urllib.request.Request(f"https://freesound.org/s/{sound_id}/", headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=40) as r:
        final = r.geturl()
        page = r.read().decode("utf-8", errors="ignore")
    m = _PAGE_RE.search(page)
    if not m:
        return None
    um = re.search(r"/people/([^/]+)/sounds/", final)
    cc0 = "creativecommons.org/publicdomain/zero" in page
    return {"id": int(m[1]), "user": urllib.parse.unquote(um[1]) if um else "", "title": html_mod.unescape(m[3]),
            "dur": round(float(m[4]), 2), "downloads": int(m[5]), "preview": m[2].replace("-lq.mp3", "-hq.mp3"), "cc0": cc0}


def _measure(path: Path) -> dict:
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="ignore")
    mean = re.search(r"mean_volume: ([\-\d.]+) dB", r.stderr)
    mx = re.search(r"max_volume: ([\-\d.]+) dB", r.stderr)
    d = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return {"mean": float(mean[1]) if mean else None, "max": float(mx[1]) if mx else None,
            "dur": (int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3])) if d else None}


def _install(src_mp3: Path, dst: Path, kind: str, trim: tuple[float, float] | None = None) -> dict:
    """mp3 preview -> 44.1 kHz stereo WAV, level ek jaisa: one-shot peak -3 dB; ambience mean ~ -24 dB (peak <= -3 dB).
    Shuru ki chuppi kaato (one-shot turant bajna chahiye), dono sire pe chhota fade (click nahi)."""
    m = _measure(src_mp3)
    af = []
    if trim:
        af.append(f"atrim=start={trim[0]}:end={trim[1]},asetpts=PTS-STARTPTS")
    if kind != "amb":
        af.append("silenceremove=start_periods=1:start_threshold=-42dB:start_silence=0.01")
    gain = 0.0
    if m["max"] is not None:
        if kind == "amb" and m["mean"] is not None:
            gain = min(-24.0 - m["mean"], -3.0 - m["max"])
        else:
            gain = -3.0 - m["max"]
    af.append(f"volume={gain:.2f}dB")
    dur = (trim[1] - trim[0]) if trim else (m["dur"] or 1.0)
    fade = 0.4 if kind == "amb" else 0.012
    af.append(f"afade=t=in:d={fade}")
    af.append(f"areverse,afade=t=in:d={0.5 if kind == 'amb' else 0.04},areverse")
    dst.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([ffmpeg_exe(), "-y", "-v", "error", "-i", str(src_mp3), "-af", ",".join(af),
                        "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(dst)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-400:])
    out = _measure(dst)
    return {"gain_db": round(gain, 1), "dur": round(out["dur"] or dur, 2), "mean_db": out["mean"], "peak_db": out["max"]}


def _licenses() -> dict:
    p = LIB_DIR / "licenses.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _save_licenses(d: dict) -> None:
    LIB_DIR.mkdir(parents=True, exist_ok=True)
    (LIB_DIR / "licenses.json").write_text(json.dumps(d, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


def add(name: str, sound_id: int, kind: str = "shot", trim: tuple[float, float] | None = None, log=print) -> bool:
    """Ek freesound id ko library me daalo (CC0 confirm karke)."""
    info = sound_info(sound_id)
    if not info:
        log(f"  {name}: sound {sound_id} ka page nahi padha gaya")
        return False
    if not info["cc0"]:
        log(f"  {name}: sound {sound_id} CC0 NAHI hai, chhoda")
        return False
    tmp = LIB_DIR / f"_{name}.mp3"
    LIB_DIR.mkdir(parents=True, exist_ok=True)
    tmp.write_bytes(_get(info["preview"], timeout=90))
    try:
        st = _install(tmp, LIB_DIR / f"{name}.wav", kind, trim)
    finally:
        tmp.unlink(missing_ok=True)
    lic = _licenses()
    lic[name] = {"source": "freesound.org", "id": info["id"], "author": info["user"], "title": info["title"],
                 "url": f"https://freesound.org/s/{info['id']}/", "license": "CC0 1.0", "kind": kind,
                 "downloads": info["downloads"], **st}
    _save_licenses(lic)
    log(f"  {name}: #{info['id']} '{info['title']}' by {info['user']} ({st['dur']} s, {info['downloads']} dl)")
    return True


def fetch(names: list[str] | None = None, force: bool = False, log=print) -> dict:
    """Catalog (rules/sfx_map.json) ke sound laao. Entry: {"q": query, "dur": [min, max], "kind": "shot"|"amb",
    "id": <pakka freesound id> (optional), "pick": n (0 = sabse zyada download wala), "trim": [a, b]}."""
    cat = load_map().get("catalog", {})
    got, miss = [], []
    for name, e in cat.items():
        if names and name not in names:
            continue
        if lib_file(name) and not force:
            continue
        try:
            sid = e.get("id")
            if not sid:
                dmin, dmax = e.get("dur", [0.2, 12.0])
                res = search(e["q"], dmin, dmax)
                bad = [w.lower() for w in e.get("avoid", [])]
                res = [r for r in res if not any(w in r["title"].lower() for w in bad)]
                need = [w.lower() for w in e.get("need", [])]
                if need:
                    res = [r for r in res if any(w in r["title"].lower() for w in need)] or res
                if not res:
                    log(f"  {name}: '{e['q']}' pe koi CC0 result nahi")
                    miss.append(name)
                    continue
                sid = res[min(int(e.get("pick", 0)), len(res) - 1)]["id"]
                time.sleep(0.6)
            ok = add(name, int(sid), e.get("kind", "shot"), tuple(e["trim"]) if e.get("trim") else None, log=log)
            (got if ok else miss).append(name)
        except Exception as ex:  # noqa: BLE001
            log(f"  {name}: FAIL {ex}")
            miss.append(name)
            if "403" in str(ex) and len(miss) >= 3 and not got:
                log("  freesound.org is refusing requests (403: rate limit or network block). Stopping here; "
                    "run `python -m studio.assets_fetch --only sfx` again later. Builds still work without these sounds.")
                break
        time.sleep(0.8)
    return {"fetched": got, "missing": miss}


def main(argv=None) -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    a = list(argv if argv is not None else sys.argv[1:])
    cmd = a[0] if a else "list"
    if cmd == "fetch":
        force = "--force" in a
        names = [x for x in a[1:] if not x.startswith("--")]
        print(json.dumps(fetch(names or None, force=force), ensure_ascii=False, indent=1))
    elif cmd == "find":
        q = a[1]
        mx = int(a[a.index("--max") + 1]) if "--max" in a else 12
        lo = float(a[a.index("--min") + 1]) if "--min" in a else 0.2
        hi = float(a[a.index("--dur") + 1]) if "--dur" in a else 30.0
        for r in search(q, lo, hi)[:mx]:
            print(f"  #{r['id']:<7} {r['dur']:6.2f}s  {r['downloads']:6d} dl  {r['title']}  (by {r['user']})")
    elif cmd == "add":
        kind = a[a.index("--kind") + 1] if "--kind" in a else "shot"
        add(a[1], int(a[2]), kind)
    else:
        m = load_map()
        lic = _licenses()
        cat = m.get("catalog", {})
        have = sorted(p.stem for p in LIB_DIR.glob("*.wav")) if LIB_DIR.exists() else []
        print(f"library: {len(have)} files ({LIB_DIR})")
        for n in have:
            e = lic.get(n, {})
            print(f"  {n:22} {e.get('dur', '?'):>6} s  #{e.get('id', '?')} {e.get('title', '')[:40]}")
        print("catalog me par library me nahi:", ", ".join(n for n in cat if n not in have) or "-")
        print("alias:", ", ".join(f"{k}->{v or '(synth)'}" for k, v in sorted(m.get("alias", {}).items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
