"""Overlays (title, end card, call/SMS screens, live counter, ticket, note, disclaimer, thumbnail).

HTML template -> headless Chrome screenshot (1080x1920 transparent PNG). Cache .cache/overlays/<hash>.png
"""
from __future__ import annotations

import hashlib
import html
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from .config import CACHE_DIR, H, W, find_chrome

FONT = '"Nirmala UI","Noto Sans Devanagari","Segoe UI",sans-serif'
MONO = "'Consolas','Courier New',monospace"

BASE_CSS = f"""
html,body{{margin:0;width:{W}px;height:{H}px;background:transparent;overflow:hidden;font-family:{FONT}}}
.abs{{position:absolute;left:0;right:0}}
.center{{display:flex;align-items:center;justify-content:center;text-align:center}}
.stroke{{-webkit-text-stroke:10px #000;paint-order:stroke fill;text-shadow:0 8px 24px rgba(0,0,0,.85)}}
"""


def _esc(s: str) -> str:
    return html.escape(s)


# ---------------------------------------------------------------- templates

def tpl_title(story_title: str, part: int, part_title: str, channel: str = "", top: int = 150,
              standalone: bool = False) -> str:
    brand = (f'<div style="font-size:34px;font-weight:700;letter-spacing:6px;color:#ffd166;opacity:.9">'
             f'{_esc(channel.upper())} PRESENTS</div>') if channel else ""
    if standalone:   # alag short: bada part title, series ka naam chhota
        return f"""
<div class="abs center" style="top:{top}px;flex-direction:column;gap:18px;padding:0 60px">
  {brand}
  <div class="stroke" style="font-size:96px;font-weight:900;color:#fff;line-height:1.15;text-align:center">{_esc(part_title)}</div>
  <div style="font-size:46px;font-weight:700;color:#ffd166;background:rgba(0,0,0,.55);padding:10px 36px;border-radius:14px">
    {_esc(story_title)}</div>
</div>"""
    return f"""
<div class="abs center" style="top:{top}px;flex-direction:column;gap:18px">
  {brand}
  <div class="stroke" style="font-size:112px;font-weight:900;color:#fff;letter-spacing:2px">{_esc(story_title)}</div>
  <div style="font-size:54px;font-weight:700;color:#ffd166;background:rgba(0,0,0,.55);padding:10px 36px;border-radius:14px">
    Part {part} · {_esc(part_title)}</div>
</div>"""


def tpl_endcard(question: str, cta: str = "कमेंट में बताओ 👇", channel: str = "", handle: str = "",
                standalone: bool = False) -> str:
    label = (f'<div style="font-size:40px;font-weight:800;letter-spacing:5px;color:#ffd166">'
             f'{_esc(channel.split()[-1].upper())} KA SAWAAL</div>') if channel else ""
    foot = " · ".join(x for x in (handle, "" if standalone else "agla part kal shaam 7 baje") if x)
    return f"""
<div class="abs" style="top:0;bottom:0;background:linear-gradient(to top,rgba(0,0,0,.92) 0%,rgba(0,0,0,.75) 55%,rgba(0,0,0,.2) 100%)"></div>
<div class="abs center" style="top:600px;flex-direction:column;gap:44px;padding:0 80px">
  {label}
  <div style="font-size:84px;font-weight:900;color:#fff;line-height:1.25">{_esc(question)}</div>
  <div style="font-size:56px;font-weight:700;color:#ffd166">{_esc(cta)}</div>
  <div style="font-size:34px;color:rgba(255,255,255,.7);margin-top:30px">{_esc(foot)}</div>
</div>"""


def tpl_disclaimer(text: str = "काल्पनिक कहानी · AI visuals") -> str:
    return f"""
<div class="abs" style="top:40px;display:flex;justify-content:center">
  <div style="font-size:30px;color:rgba(255,255,255,.75);background:rgba(0,0,0,.45);padding:8px 24px;border-radius:30px">{_esc(text)}</div>
</div>"""


def tpl_call(name: str, sub: str = "calling...") -> str:
    # purana keypad phone screen (chhota, beech me) — editor ise phone image ke screen pe rakhta hai
    return f"""
<div class="abs center" style="top:760px">
  <div style="width:520px;height:360px;background:#9fbf5a;border:14px solid #2b2b2b;border-radius:18px;
       display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;
       font-family:{MONO};color:#102010;box-shadow:0 20px 60px rgba(0,0,0,.7)">
    <div style="font-size:30px;letter-spacing:4px">▮▮▮ &nbsp; ☎ &nbsp; ▮▮</div>
    <div style="font-size:64px;font-weight:700">{_esc(name)}</div>
    <div style="font-size:40px">{_esc(sub)}</div>
  </div>
</div>"""


def tpl_sms(text: str, sender: str = "Unknown") -> str:
    return f"""
<div class="abs center" style="top:760px">
  <div style="width:430px;min-height:200px;background:#9fbf5a;border:10px solid #2b2b2b;border-radius:16px;
       display:flex;flex-direction:column;padding:20px 26px;gap:12px;font-family:{MONO};color:#102010;
       box-shadow:0 20px 60px rgba(0,0,0,.7);text-align:left">
    <div style="font-size:22px;border-bottom:3px solid #102010;padding-bottom:6px">1 new message · {_esc(sender)}</div>
    <div style="font-size:34px;line-height:1.3;font-weight:700;word-break:break-word">{_esc(text)}</div>
  </div>
</div>"""


def tpl_note(text: str) -> str:
    return f"""
<div class="abs center" style="top:700px">
  <div style="width:720px;background:#f3ecd2;transform:rotate(-3deg);padding:48px 56px;border-radius:6px;
       box-shadow:0 24px 70px rgba(0,0,0,.75);font-family:'Segoe Print','Comic Sans MS',cursive;
       font-size:50px;line-height:1.35;color:#1d2a66;text-align:left">{_esc(text)}</div>
</div>"""


def tpl_live(text: str) -> str:
    head, _, ticker = text.partition("|")
    return f"""
<div class="abs" style="top:330px;display:flex;justify-content:center">
  <div style="background:rgba(0,0,0,.72);border:3px solid #ff2d2d;border-radius:16px;padding:18px 40px;
       display:flex;flex-direction:column;gap:10px;align-items:center;font-family:{MONO};color:#fff">
    <div style="font-size:52px;font-weight:700;color:#ff2d2d">{_esc(head.strip())}</div>
    {f'<div style="font-size:36px;color:#ffd166">{_esc(ticker.strip())}</div>' if ticker.strip() else ''}
  </div>
</div>"""


def tpl_ticket(text: str) -> str:
    parts = [c.strip() for c in text.split("|")]
    cells = "".join(f'<div style="padding:0 26px;{"border-right:2px solid #555" if i < len(parts) - 1 else ""}">'
                    f'{_esc(c)}</div>' for i, c in enumerate(parts))
    return f"""
<div class="abs center" style="top:1000px">
  <div style="background:#efe9d6;transform:rotate(2deg);padding:36px 30px;border-radius:8px;
       box-shadow:0 24px 70px rgba(0,0,0,.75);font-family:{MONO};font-size:44px;color:#222;
       display:flex;align-items:center">{cells}</div>
</div>"""


def tpl_custom(text: str) -> str:
    return f"""
<div class="abs center" style="top:800px;padding:0 60px">
  <div class="stroke" style="font-size:72px;font-weight:900;color:#fff">{_esc(text)}</div>
</div>"""


def tpl_thumbnail(story_title: str, part: int, part_title: str, hook: str) -> str:
    return f"""
<div class="abs" style="top:0;bottom:0;background:linear-gradient(to bottom,rgba(0,0,0,.55),rgba(0,0,0,0) 35%,rgba(0,0,0,0) 60%,rgba(0,0,0,.9))"></div>
<div class="abs" style="top:110px;text-align:center">
  <div class="stroke" style="font-size:120px;font-weight:900;color:#fff">{_esc(story_title)}</div>
  <div style="font-size:60px;font-weight:800;color:#ffd166">PART {part}</div>
</div>
<div class="abs" style="bottom:140px;padding:0 70px;text-align:center">
  <div style="font-size:78px;font-weight:900;color:#fff;line-height:1.2;text-shadow:0 6px 24px #000">{_esc(part_title)}</div>
  <div style="font-size:48px;color:#ddd;margin-top:24px;line-height:1.3">{_esc(hook)}</div>
</div>"""


KINDS = {
    "call": lambda t: tpl_call(*([x.strip() for x in t.split("|")] + ["calling..."])[:2]),
    "sms": lambda t: tpl_sms(t),
    "note": tpl_note,
    "live": tpl_live,
    "ticket": tpl_ticket,
    "custom": tpl_custom,
}


# ---------------------------------------------------------------- render

def render_html(body: str, out: Path, w: int = W, h: int = H, bg: Image.Image | None = None) -> Path:
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome ya Edge nahi mila: overlay render nahi ho sakta.")
    page = f"<!doctype html><html><head><meta charset='utf-8'><style>{BASE_CSS}</style></head><body>{body}</body></html>"
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "o.html"
        shot = Path(tmp) / "o.png"
        src.write_text(page, encoding="utf-8")
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--default-background-color=00000000", f"--window-size={w},{h}",
                        f"--screenshot={shot}", src.as_uri()], capture_output=True, timeout=180)
        if not shot.exists():
            raise RuntimeError("Chrome screenshot fail hua (overlay).")
        im = Image.open(shot).convert("RGBA")
    out.parent.mkdir(parents=True, exist_ok=True)
    if bg is not None:
        base = bg.convert("RGBA").resize((w, h))
        base.alpha_composite(im)
        base.convert("RGB").save(out, quality=92)
    else:
        im.save(out)
    return out


def cached_overlay(kind: str, text: str) -> Path:
    """Segment overlay (call/sms/...) -> cached PNG path."""
    if kind not in KINDS:
        kind = "custom"
    key = hashlib.sha1(f"{kind}|{text}".encode("utf-8")).hexdigest()[:16]
    out = CACHE_DIR / "overlays" / f"{kind}_{key}.png"
    if not out.exists():
        render_html(KINDS[kind](text), out)
    return out


def load_overlay(path: Path) -> tuple[Image.Image, tuple[int, int]] | None:
    """Poore-frame wala transparent PNG -> (kata hua, position)."""
    if not path.exists():
        return None
    im = Image.open(path).convert("RGBA")
    if im.size != (W, H):
        im = im.resize((W, H))
    box = im.getbbox()
    if not box:
        return None
    return im.crop(box), (box[0], box[1])
