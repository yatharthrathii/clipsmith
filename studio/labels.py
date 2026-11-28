"""2D callout labels + clip meta (Blender se aaya sidecar): build ke waqt video ke upar bante hain.

Pehle labels ("700 m", "SIMULATION") Blender ke andar 3D tag the (kaala card + text): DOF se dhundhle, cheezon ke peeche,
captions se takraav, aur har galti = re-render. Ab Blender sirf ye batata hai KYA, KAHAN, KAB (aur kis cheez ki taraf):

    <clip>.meta.json = {"v": 1, "fps": 30, "frames": N,
        "cuts": [f, ...],                                   # hard cut frames (hookcheck + cut whoosh)
        "sfx": [{"f": 31, "name": "impact_wrench", "vol": 0.4}],   # frame-sync sound
        "labels": [{"id": "t700", "text": "700 m", "kind": "num", "f0": 80, "f1": 160, "fx": 0.3, "fy": 0.3,
                    "track": {"80": [x, y], ...}}]}         # track = jis cheez ki taraf line jaaye (0..1 screen, y neeche)

fx, fy = label ka centre, -1..1 (Blender tag_view jaisa: +x daayein, +y upar). kind: txt (chhota naam) | num (bada number) |
note (kone ka chhota tag, laal bindi: SIMULATION). Build me: Chrome se crisp text, patli line + ring target tak, wipe-in,
caption se takraaye to khud khisak jaata hai (re-render nahi).
"""
from __future__ import annotations

import hashlib
import html
import json
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw

from .config import CACHE_DIR, H, W, find_chrome

FONT = '"Segoe UI","Nirmala UI","Noto Sans Devanagari",sans-serif'
ACCENT = (57, 213, 255)
ROW_H = 220
T_LINE = 0.16        # line target se label tak
T_WIPE = 0.20        # text wipe-in
T_OUT = 0.14
SAFE = (44, 250, W - 44, 1500)     # labels is box ke andar (upar/neeche app ka UI)


def meta_path(clip: Path) -> Path:
    return clip.with_suffix(".meta.json")


def load_meta(clip: Path | None) -> dict | None:
    if not clip:
        return None
    p = meta_path(clip)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def merge_meta(parts: list[dict]) -> dict:
    """Chunked render: har chunk ka meta (labels same, track alag frames) -> ek."""
    if not parts:
        return {}
    out = json.loads(json.dumps(parts[0]))
    by_id = {l["id"]: l for l in out.get("labels", [])}
    for p in parts[1:]:
        for l in p.get("labels", []):
            tgt = by_id.get(l["id"])
            if tgt is None:
                out.setdefault("labels", []).append(l)
                by_id[l["id"]] = l
            elif l.get("track"):
                tgt.setdefault("track", {}).update(l["track"])
    return out


def remap_meta(meta: dict, ranges: list[list[float]]) -> dict:
    """Shot.recut (clip ke tukdon ka naya order) ke hisaab se frames badlo. Label ka jo hissa kisi range me hai wahi bachta hai."""
    fps = float(meta.get("fps", 30))
    segs = []          # (src_f0, src_f1, new_f0)
    pos = 1
    for a, b in ranges:
        f0, f1 = int(round(a * fps)) + 1, int(round(b * fps))
        if f1 < f0:
            continue
        segs.append((f0, f1, pos))
        pos += f1 - f0 + 1
    out = {"v": meta.get("v", 1), "fps": fps, "frames": pos - 1, "cuts": [], "sfx": [], "labels": []}
    for f0, f1, n0 in segs:
        if n0 > 1:
            out["cuts"].append(n0)
        for c in meta.get("cuts", []):
            if f0 < c <= f1:
                out["cuts"].append(n0 + c - f0)
        for s in meta.get("sfx", []):
            if f0 <= s["f"] <= f1:
                out["sfx"].append({**s, "f": n0 + s["f"] - f0})
        for l in meta.get("labels", []):
            a = max(f0, int(l.get("f0", 1)))
            b = min(f1, int(l["f1"]) if l.get("f1") else int(meta.get("frames", f1)))
            if b < a:
                continue
            nl = {**l, "id": f"{l['id']}@{n0}", "f0": n0 + a - f0, "f1": n0 + b - f0}
            if l.get("track"):
                nl["track"] = {str(n0 + int(k) - f0): v for k, v in l["track"].items() if a <= int(k) <= b}
            out["labels"].append(nl)
    out["cuts"] = sorted(set(out["cuts"]))
    return out


# ---------------------------------------------------------------- label images (Chrome, cache)

def _key(text: str, kind: str) -> str:
    return hashlib.sha1(f"L3|{kind}|{text}".encode("utf-8")).hexdigest()[:16]


_CSS = f"""
html,body{{margin:0;background:transparent}}
.row{{width:{W}px;height:{ROW_H}px;display:flex;align-items:center;justify-content:center}}
.lab{{font-family:{FONT};white-space:nowrap;color:#fff;font-weight:800;letter-spacing:1.5px;
  -webkit-text-stroke:1.6px rgba(0,0,0,.66);paint-order:stroke fill;
  text-shadow:0 2px 6px rgba(0,0,0,.95),0 0 18px rgba(0,0,0,.62);border:1px solid rgba(0,0,0,.012);padding:4px 6px 0 6px}}
.lab .u{{display:block;height:5px;border-radius:3px;background:#39d5ff;margin-top:7px;
  box-shadow:0 0 10px rgba(57,213,255,.45),0 2px 6px rgba(0,0,0,.85)}}
.txt{{font-size:38px}}
.num{{font-size:76px;font-weight:900;letter-spacing:0;line-height:1.02}}
.num .u{{height:6px;margin-top:5px}}
.num small{{font-size:44px;font-weight:800;margin-left:8px;letter-spacing:.5px}}
.note{{font-size:28px;font-weight:700;letter-spacing:4.5px;color:rgba(255,255,255,.92);-webkit-text-stroke:1.2px rgba(0,0,0,.62)}}
.note i{{display:inline-block;width:12px;height:12px;border-radius:50%;background:#ff5a4d;margin-right:12px;vertical-align:middle;
  margin-bottom:5px;box-shadow:0 0 9px rgba(255,90,77,.85)}}
"""


def _label_html(text: str, kind: str) -> str:
    t = html.escape(text)
    if kind == "note":
        return f'<div class="lab note"><i></i>{t}</div>'
    if kind == "num":
        # "700 m" -> bada number + chhoti unit
        head, _, unit = text.partition(" ")
        body = html.escape(head) + (f"<small>{html.escape(unit)}</small>" if unit else "")
        return f'<div class="lab num">{body}<span class="u"></span></div>'
    return f'<div class="lab txt">{t}<span class="u"></span></div>'


def render_labels(items: list[tuple[str, str]]) -> list[Image.Image | None]:
    """[(text, kind)] -> RGBA images (cropped). Cache .cache/labels/."""
    ldir = CACHE_DIR / "labels"
    ldir.mkdir(parents=True, exist_ok=True)
    res: list[Image.Image | None] = [None] * len(items)
    todo = []
    for i, (text, kind) in enumerate(items):
        p = ldir / f"{_key(text, kind)}.png"
        if p.exists():
            res[i] = Image.open(p).convert("RGBA")
        else:
            todo.append((i, text, kind, p))
    if not todo:
        return res
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome ya Edge nahi mila: labels render nahi ho sakte.")
    for b0 in range(0, len(todo), 40):
        batch = todo[b0:b0 + 40]
        rows = "".join(f'<div class="row">{_label_html(t, k)}</div>' for _, t, k, _ in batch)
        page = f'<!doctype html><html><head><meta charset="utf-8"><style>{_CSS}</style></head><body>{rows}</body></html>'
        with tempfile.TemporaryDirectory() as tmp:
            src, shot = Path(tmp) / "l.html", Path(tmp) / "l.png"
            src.write_text(page, encoding="utf-8")
            subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                            "--default-background-color=00000000", f"--window-size={W},{ROW_H * len(batch)}",
                            f"--screenshot={shot}", src.as_uri()], capture_output=True, timeout=180)
            if not shot.exists():
                raise RuntimeError("Chrome screenshot fail hua (labels).")
            sheet = Image.open(shot).convert("RGBA")
        for k, (i, _, _, p) in enumerate(batch):
            row = sheet.crop((0, k * ROW_H, W, (k + 1) * ROW_H))
            box = row.getbbox()
            img = row.crop(box) if box else None
            if img is not None:
                img.save(p)
            res[i] = img
    return res


# ---------------------------------------------------------------- instances + drawing

@dataclass
class LabelInst:
    id: str
    kind: str
    text: str
    t0: float                 # absolute seconds (timeline)
    t1: float
    img: Image.Image          # scale ke hisaab se
    xy: tuple[int, int]       # top-left
    clip_t0: float            # clip ka timeline start
    rate: float               # clip playback rate (slow-mo < 1)
    fps: float                # meta fps
    track: dict = field(default_factory=dict)     # frame -> (x, y) 0..1
    intro: bool = True        # False = shuru se dikhe (video ka pehla frame)

    def rect(self) -> tuple[int, int, int, int]:
        return self.xy[0], self.xy[1], self.xy[0] + self.img.width, self.xy[1] + self.img.height

    def target(self, now: float, w: int, h: int) -> tuple[float, float] | None:
        if not self.track:
            return None
        f = (now - self.clip_t0) * self.rate * self.fps + 1.0
        keys = self._keys
        if not keys:
            return None
        if f <= keys[0]:
            x, y = self.track[keys[0]]
        elif f >= keys[-1]:
            x, y = self.track[keys[-1]]
        else:
            lo = max(k for k in keys if k <= f)
            hi = min(k for k in keys if k >= f)
            if hi == lo:
                x, y = self.track[lo]
            else:
                u = (f - lo) / (hi - lo)
                (x0, y0), (x1, y1) = self.track[lo], self.track[hi]
                x, y = x0 + (x1 - x0) * u, y0 + (y1 - y0) * u
        return x * w, y * h

    @property
    def _keys(self) -> list[int]:
        k = self.__dict__.get("_k")
        if k is None:
            k = sorted(self.track)
            self.__dict__["_k"] = k
        return k


def _overlap(a, b, pad: int = 0) -> bool:
    return not (a[2] + pad <= b[0] or b[2] + pad <= a[0] or a[3] + pad <= b[1] or b[3] + pad <= a[1])


def build_instances(runs: list[dict], scale: float, caption_rects: list[tuple[float, float, tuple[int, int, int, int]]],
                    log=None) -> list[LabelInst]:
    """runs: [{"clip": Path, "t0": s, "dur": s, "rate": r, "meta": dict}] -> saare labels ke instances.
    caption_rects: [(t0, t1, (x0, y0, x1, y1))] final-scale px me: label inse takraaye to upar/neeche khisakta hai."""
    todo = []
    for r in runs:
        for l in (r.get("meta") or {}).get("labels", []):
            todo.append((r, l))
    if not todo:
        return []
    imgs = render_labels([(l["text"], l.get("kind", "txt")) for _, l in todo])
    w, h = int(W * scale), int(H * scale)
    sx0, sy0, sx1, sy1 = (int(v * scale) for v in SAFE)
    out: list[LabelInst] = []
    for (r, l), im in zip(todo, imgs):
        if im is None:
            continue
        if scale != 1.0:
            im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.LANCZOS)
        fps = float(r["meta"].get("fps", 30))
        k = fps * r["rate"]
        t0 = r["t0"] + (float(l.get("f0", 1)) - 1) / k
        t1 = r["t0"] + (float(l["f1"]) - 1) / k if l.get("f1") else r["t0"] + r["dur"]
        t1 = min(t1, r["t0"] + r["dur"])
        if t1 - t0 < 0.15:
            continue
        cx = (float(l.get("fx", 0.0)) + 1) / 2 * w
        cy = (1 - float(l.get("fy", 0.0))) / 2 * h
        x = int(min(max(cx - im.width / 2, sx0), sx1 - im.width))
        y = int(min(max(cy - im.height / 2, sy0), sy1 - im.height))
        # captions se takraav: label ke poore samay me jo caption dikhte hain unse bachao (ek hi baar tay, hilta nahi)
        pad = int(18 * scale)
        hits = [rc for (a, b, rc) in caption_rects if a < t1 and b > t0 and _overlap((x, y, x + im.width, y + im.height), rc, pad)]
        if hits:
            top = min(rc[1] for rc in hits)
            bot = max(rc[3] for rc in hits)
            up_y = top - pad - im.height
            dn_y = bot + pad
            cand = [c for c in (up_y, dn_y) if sy0 <= c <= sy1 - im.height]
            if cand:
                ny = min(cand, key=lambda c: abs(c - y))
                if log:
                    log(f"[labels] '{l['text']}' caption se takra raha tha: {y} -> {ny} px (khud khiska)")
                y = ny
        track = {int(kf): (float(v[0]), float(v[1])) for kf, v in (l.get("track") or {}).items()}
        out.append(LabelInst(id=str(l.get("id", l["text"])), kind=l.get("kind", "txt"), text=l["text"], t0=t0, t1=t1,
                             img=im, xy=(x, y), clip_t0=r["t0"], rate=r["rate"], fps=fps, track=track,
                             intro=not (t0 <= 0.05)))
    # labels aapas me takraayen to baad wale ko neeche khiskao
    for i, a in enumerate(out):
        for b in out[:i]:
            if a.t0 < b.t1 and b.t0 < a.t1 and _overlap(a.rect(), b.rect(), int(10 * scale)):
                ny = b.rect()[3] + int(14 * scale)
                if ny + a.img.height <= sy1:
                    a.xy = (a.xy[0], ny)
    return out


def _ease(t: float) -> float:
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3


def _leader(frame: Image.Image, p0: tuple[float, float], p1: tuple[float, float], k: float, alpha: float, scale: float) -> None:
    """Target p0 pe ring + p0 se p1 ki taraf line (k = 0..1 kitni bani). 3x supersample (smooth kinare)."""
    ss = 3
    r = 11 * scale
    x1 = p0[0] + (p1[0] - p0[0]) * k
    y1 = p0[1] + (p1[1] - p0[1]) * k
    pad = int(r + 8 * scale) + 2
    bx0, by0 = int(min(p0[0], x1)) - pad, int(min(p0[1], y1)) - pad
    bx1, by1 = int(max(p0[0], x1)) + pad, int(max(p0[1], y1)) + pad
    bx0, by0 = max(0, bx0), max(0, by0)
    bx1, by1 = min(frame.width, bx1), min(frame.height, by1)
    if bx1 - bx0 < 2 or by1 - by0 < 2:
        return
    lay = Image.new("RGBA", ((bx1 - bx0) * ss, (by1 - by0) * ss), (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)

    def P(x, y):
        return ((x - bx0) * ss, (y - by0) * ss)

    a = int(255 * alpha)
    # line ring ke kinare se shuru (ring ke andar nahi)
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    ln = (dx * dx + dy * dy) ** 0.5 or 1.0
    sx, sy = p0[0] + dx / ln * r, p0[1] + dy / ln * r
    if k * ln > r + 1:
        d.line([P(sx, sy), P(x1, y1)], fill=(0, 0, 0, int(a * 0.5)), width=int(7 * scale * ss))
        d.line([P(sx, sy), P(x1, y1)], fill=(255, 255, 255, a), width=max(1, int(3 * scale * ss)))
    rk = min(1.0, k * 2.2)
    rr = r * (0.4 + 0.6 * rk)
    c = P(*p0)
    for rad, col, wd in ((rr * ss, (0, 0, 0, int(a * 0.5)), int(8 * scale * ss)),
                         (rr * ss, (*ACCENT, a), max(1, int(4 * scale * ss)))):
        d.ellipse([c[0] - rad, c[1] - rad, c[0] + rad, c[1] + rad], outline=col, width=wd)
    d.ellipse([c[0] - 3.5 * scale * ss, c[1] - 3.5 * scale * ss, c[0] + 3.5 * scale * ss, c[1] + 3.5 * scale * ss],
              fill=(255, 255, 255, a))
    lay = lay.resize((bx1 - bx0, by1 - by0), Image.LANCZOS)
    frame.paste(lay, (bx0, by0), lay)


def draw(frame: Image.Image, insts: list[LabelInst], now: float, scale: float) -> None:
    """Is frame ke active labels banao (frame in-place)."""
    for li in insts:
        if not (li.t0 <= now < li.t1):
            continue
        t_in = (now - li.t0) if li.intro else 9.0
        alpha = max(0.0, min(1.0, (li.t1 - now) / T_OUT))
        tgt = li.target(now, frame.width, frame.height)
        x, y = li.xy
        img = li.img
        has_line = tgt is not None and li.kind != "note"
        t_text = t_in - (T_LINE * 0.7 if has_line else 0.0)
        if has_line:
            # line label ke us sire pe judti hai jo target ke paas hai (underline ke level pe)
            left = tgt[0] < x + img.width / 2
            ax = x + (4 * scale if left else img.width - 4 * scale)
            ay = y + img.height - 5 * scale
            _leader(frame, tgt, (ax, ay), _ease(t_in / T_LINE), alpha, scale)
            side_left = left
        else:
            side_left = True
        k = _ease(t_text / T_WIPE)
        if k <= 0.0:
            continue
        out = img
        if k < 1.0:
            cw = max(1, int(img.width * k))
            out = img.crop((0, 0, cw, img.height)) if side_left else img.crop((img.width - cw, 0, img.width, img.height))
            px = x if side_left else x + img.width - cw
        else:
            px = x
        if alpha < 1.0:
            out = out.copy()
            out.putalpha(out.getchannel("A").point(lambda v: int(v * alpha)))
        frame.paste(out, (int(px), int(y)), out)
