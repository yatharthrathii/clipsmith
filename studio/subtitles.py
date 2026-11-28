"""Devanagari subtitles: Chrome se render (PIL matraein sahi nahi jodta). Cache .cache/subs/."""
from __future__ import annotations

import hashlib
import html
import re
import subprocess
import tempfile
from pathlib import Path

from PIL import Image

from .config import CACHE_DIR, W, find_chrome

ROW_H = 280
FONT = '"Nirmala UI","Noto Sans Devanagari","Mangal",sans-serif'


def chunk_text(text: str, max_words: int = 3, max_chars: int = 16) -> list[str]:
    """3–4 shabd ke tukde; vaakya ke ant pe tukda khatam."""
    out, cur = [], []
    for word in text.split():
        if cur and (len(cur) >= max_words or len(" ".join(cur + [word])) > max_chars):
            out.append(" ".join(cur))
            cur = []
        cur.append(word)
        if word.rstrip('"”').endswith(("।", "...", "…", "—", "?", "!")):
            out.append(" ".join(cur))
            cur = []
    if cur:
        out.append(" ".join(cur))
    return out


def _style_css(style: dict) -> str:
    color = style.get("color", "#ffffff")
    italic = "italic" if style.get("italic") else "normal"
    size = int(style.get("size", 86))
    return f"color:{color};font-style:{italic};font-size:{size}px;"


def _key(text: str, style: dict) -> str:
    return hashlib.sha1(f"{text}|{sorted(style.items())}".encode("utf-8")).hexdigest()[:16]


def render_chunks(items: list[tuple[str, dict]]) -> list[Image.Image | None]:
    """[(chunk_text, style)] -> cropped RGBA images (same order). Cache hit = Chrome call nahi."""
    sub_dir = CACHE_DIR / "subs"
    sub_dir.mkdir(exist_ok=True)
    results: list[Image.Image | None] = [None] * len(items)
    todo = []
    for i, (txt, style) in enumerate(items):
        p = sub_dir / f"{_key(txt, style)}.png"
        if p.exists():
            results[i] = Image.open(p).convert("RGBA")
        else:
            todo.append((i, txt, style, p))
    if not todo:
        return results
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome ya Edge nahi mila: subtitles render nahi ho sakte.")
    rows = "".join(
        f'<div class="c"><span style="{_style_css(st)}">{html.escape(t)}</span></div>'
        for _, t, st, _ in todo)
    page = f"""<!doctype html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;background:transparent}}
.c{{width:{W}px;height:{ROW_H}px;display:flex;align-items:center;justify-content:center}}
.c span{{font-family:{FONT};font-weight:800;-webkit-text-stroke:12px #000;
paint-order:stroke fill;text-shadow:0 6px 18px rgba(0,0,0,.8);white-space:nowrap}}
</style></head><body>{rows}</body></html>"""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "subs.html"
        shot = Path(tmp) / "subs.png"
        src.write_text(page, encoding="utf-8")
        subprocess.run(
            [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
             "--default-background-color=00000000",
             f"--window-size={W},{ROW_H * len(todo)}",
             f"--screenshot={shot}", src.as_uri()],
            capture_output=True, timeout=180)
        if not shot.exists():
            raise RuntimeError("Chrome screenshot fail hua (subtitles).")
        sheet = Image.open(shot).convert("RGBA")
    for k, (i, _, _, p) in enumerate(todo):
        row = sheet.crop((0, k * ROW_H, W, (k + 1) * ROW_H))
        box = row.getbbox()
        img = row.crop(box) if box else None
        if img is not None:
            img.save(p)
        results[i] = img
    return results


def clean_for_subtitle(text: str) -> str:
    # sirf tab quotes hatao jab poori line quote me lipti ho ("..."); beech ka quote (— "मत उठाना।") rehne do
    t = text.strip()
    if len(t) > 1 and t[0] in '“"' and t[-1] in '”"' and t.count('"') + t.count('“') + t.count('”') == 2:
        t = t[1:-1].strip()
    return t


CARD_ROW_H = 760


def render_cards(items: list[tuple[str, dict]]) -> list[Image.Image | None]:
    """Reel mode: poori line ek card pe (wrap, halka kaala box). [(text, style)] -> RGBA images."""
    card_dir = CACHE_DIR / "cards"
    card_dir.mkdir(exist_ok=True)
    results: list[Image.Image | None] = [None] * len(items)
    todo = []
    for i, (txt, style) in enumerate(items):
        p = card_dir / f"{_key('card|' + txt, style)}.png"
        if p.exists():
            results[i] = Image.open(p).convert("RGBA")
        else:
            todo.append((i, txt, style, p))
    if not todo:
        return results
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome ya Edge nahi mila: cards render nahi ho sakte.")
    rows = []
    for _, t, st, _ in todo:
        color = st.get("color", "#ffffff")
        italic = "italic" if st.get("italic") else "normal"
        label = st.get("label", "")
        lab = f'<div class="lab" style="color:{color}">{html.escape(label)}</div>' if label else ""
        rows.append(f'<div class="c"><div class="box">{lab}<div class="t" style="color:{color};'
                    f'font-style:{italic}">{html.escape(t)}</div></div></div>')
    page = f"""<!doctype html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;background:transparent}}
.c{{width:{W}px;height:{CARD_ROW_H}px;display:flex;align-items:center;justify-content:center}}
.box{{max-width:920px;padding:30px 44px;border-radius:26px;background:rgba(6,8,12,.62);
  box-shadow:0 10px 40px rgba(0,0,0,.5);text-align:center}}
.t{{font-family:"Segoe UI",{FONT};font-weight:800;font-size:64px;line-height:1.38;text-shadow:0 4px 14px rgba(0,0,0,.9)}}
.lab{{font-family:"Segoe UI",{FONT};font-weight:800;font-size:30px;letter-spacing:4px;margin-bottom:10px;opacity:.85}}
</style></head><body></body></html>"""
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "cards.html"
        shot = Path(tmp) / "cards.png"
        src.write_text(page, encoding="utf-8")
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                        "--default-background-color=00000000",
                        f"--window-size={W},{CARD_ROW_H * len(todo)}",
                        f"--screenshot={shot}", src.as_uri()], capture_output=True, timeout=180)
        if not shot.exists():
            raise RuntimeError("Chrome screenshot fail hua (cards).")
        sheet = Image.open(shot).convert("RGBA")
    for k, (i, _, _, p) in enumerate(todo):
        row = sheet.crop((0, k * CARD_ROW_H, W, (k + 1) * CARD_ROW_H))
        box = row.getbbox()
        img = row.crop(box) if box else None
        if img is not None:
            img.save(p)
        results[i] = img
    return results



BUBBLE_ROW_H = 900


def bubble_kind(speaker: str | None, mods: list[str], narrator_in_shot: bool = False) -> str:
    if "box" in mods:
        return "caption"
    if "think" in mods:
        return "thought"
    if not speaker:
        return "caption"
    if "phone" in mods:
        return "phone"
    if "whisper" in mods:
        return "whisper"
    return "speech"


def bubble_pos(kind: str, mods: list[str]) -> tuple[str, str]:
    v = next((m for m in mods if m in ("top", "mid", "bottom")),
             "bottom" if kind in ("caption", "thought") else "top")
    h = next((m for m in mods if m in ("left", "right", "center")), "center")
    return v, h


def _tail_svg(h: str, up: bool) -> str:
    """Tail bubble ke andar 34px ghusti hai: peeche wali (stroke) bubble ke neeche, aage wali (sirf safed) border chhupaati hai."""
    tip = {"left": 4, "center": 40, "right": 76}[h]
    left = {"left": "28%", "center": "50%", "right": "72%"}[h]
    if not up:
        back = f"M18 0 L{tip} 92 L62 0 Z"
        front = f"M23 0 L{tip + (2 if h == 'left' else -2 if h == 'right' else 0)} 84 L57 0 Z"
        pos = "bottom:-60px"
    else:
        back = f"M18 96 L{tip} 4 L62 96 Z"
        front = f"M23 96 L{tip + (2 if h == 'left' else -2 if h == 'right' else 0)} 12 L57 96 Z"
        pos = "top:-60px"
    common = f'width="80" height="96" viewBox="0 0 80 96" overflow="visible" style="{pos};left:calc({left} - 40px)"'
    return (f'<svg class="tail back" {common}><path d="{back}" fill="#fff" stroke="#111" stroke-width="5" '
            f'stroke-linejoin="round"/></svg>'
            f'<svg class="tail front" {common}><path d="{front}" fill="#fff"/></svg>')


def _thought_svg(h: str, up: bool) -> str:
    left = {"left": "26%", "center": "50%", "right": "74%"}[h]
    dx = {"left": -1, "center": 0, "right": 1}[h]
    circles = [(40, 16, 17), (40 + 12 * dx, 52, 12), (40 + 22 * dx, 80, 8)]
    if up:
        circles = [(x, 96 - y, r) for x, y, r in circles]
    pos = "bottom:-92px" if not up else "top:-92px"
    c = "".join(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#fff" stroke="#111" stroke-width="4"/>' for x, y, r in circles)
    return (f'<svg class="tail front" style="{pos};left:calc({left} - 40px)" width="80" height="96" '
            f'viewBox="0 0 80 96" overflow="visible">{c}</svg>')


def _hl(s: str) -> str:
    """*word* -> cyan highlight span (text pehle escape)."""
    return re.sub(r"\*(.+?)\*", r'<span class="hl">\1</span>', html.escape(s))


def doc_word_count(small: str, mini: bool = False) -> int:
    """Kinetic timing ke liye shabdon ki ginti; mini look me '|' sirf separator hai (shabd nahi)."""
    return len([w for w in small.split() if not (mini and w == "|")])


def _doc_words(small: str, reveal: int | None, new: bool, mini: bool = False) -> str:
    """Kinetic: small line ke shabd span me; reveal = kitne dikhen (baaki hidden, layout same), aakhri 'new' pop.
    mini: '|' = accent dot separator jo agle shabd ke saath dikhta hai (ginti me nahi)."""
    toks = small.split()
    out = []
    in_hl = False
    i = -1
    for w in toks:
        if mini and w == "|":
            hid = reveal is not None and (i + 1) >= reveal
            out.append(f'<span class="w sep{" hid" if hid else ""}">&middot;</span>')
            continue
        i += 1
        cls = "w"
        if reveal is not None and i >= reveal:
            cls += " hid"
        elif new and reveal is not None and i == reveal - 1:
            cls += " new"
        # *keyword* kai shabdon pe phaila ho sakta hai: * se highlight on/off, asterisk hatao
        hl_this = in_hl
        if w.startswith("*"):
            w = w[1:]
            hl_this = True
            in_hl = True
        if w.endswith("*") or (w[:-1].endswith("*") if w and w[-1] in ".,!?:;" else False):
            w = w.replace("*", "")
            hl_this = True
            in_hl = False
        txt = html.escape(w)
        if hl_this:
            txt = f'<span class="hl">{txt}</span>'
        out.append(f'<span class="{cls}">{txt}</span>')
    return " ".join(out)


def _doc_html(st: dict) -> str:
    big, small = st.get("big", ""), st.get("small", "")
    reveal = st.get("reveal")
    mini = st.get("look") == "mini"
    out = ""
    if big:
        out += f'<div class="big">{_hl(big)}</div>'
    if small:
        if reveal is None:
            txt = _hl(small)
            if mini:
                txt = txt.replace(" | ", ' <span class="sep">&middot;</span> ')
            out += f'<div class="small">{txt}</div>'
        else:
            out += f'<div class="small">{_doc_words(small, int(reveal), bool(st.get("new")), mini)}</div>'
    return out


BUBBLE_BATCH = 14   # Chrome screenshot ki height limit (~16k px): 14 rows x 900


def render_bubbles(items: list[tuple[str, dict, str, str, str]]) -> list[Image.Image | None]:
    """Comic style. items: [(text, style, kind, v, h)] -> cropped RGBA (tail ke saath)."""
    bdir = CACHE_DIR / "bubbles"
    bdir.mkdir(exist_ok=True)
    results: list[Image.Image | None] = [None] * len(items)
    todo = []
    for i, (txt, style, kind, v, h) in enumerate(items):
        p = bdir / f"{_key(f'b7|{kind}|{v}|{h}|' + txt, style)}.png"
        if p.exists():
            results[i] = Image.open(p).convert("RGBA")
        else:
            todo.append((i, txt, style, kind, v, h, p))
    if not todo:
        return results
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Chrome ya Edge nahi mila: bubbles render nahi ho sakte.")
    rows = []
    for _, t, st, kind, v, h, _ in todo:
        if kind == "doc":   # documentary caption: bada number/time + chhoti supporting line, cyan *keyword*
            look = " mini" if st.get("look") == "mini" else ""
            rows.append(f'<div class="row"><div class="wrap"><div class="doc{look}">{_doc_html(st)}</div></div></div>')
            continue
        italic = "italic" if st.get("italic") else "normal"
        label = ""
        tail = ""
        if kind == "phone":
            label = f'<div class="lab">{html.escape(st.get("label", "📞"))}</div>'
        t_up = bool(st.get("tail_up", v == "bottom"))
        t_h = st.get("tail_h", h)
        if kind in ("speech", "whisper"):
            tail = _tail_svg(t_h, up=t_up)
        if kind == "thought":
            tail = _thought_svg(t_h, up=t_up)
        cls = kind + (" bold" if kind == "caption" and st.get("caption_style") == "bold" else "")
        rows.append(f'<div class="row"><div class="wrap"><div class="b {cls}" style="font-style:{italic}">'
                    f'{label}{html.escape(t)}</div>{tail}</div></div>')
    page = f"""<!doctype html><html><head><meta charset="utf-8"><style>
html,body{{margin:0;background:transparent}}
.row{{width:{W}px;height:{BUBBLE_ROW_H}px;display:flex;align-items:center;justify-content:center}}
.wrap{{position:relative;display:inline-block}}
.b{{font-family:"Segoe UI",{FONT};font-weight:600;color:#111;text-align:center;line-height:1.28;
  background:#fff;border:5px solid #111;box-shadow:0 8px 24px rgba(0,0,0,.35)}}
.speech,.whisper,.thought{{font-size:52px;max-width:700px;padding:52px 74px;border-radius:50%}}
.thought{{font-size:48px;font-style:italic;color:#222}}
.whisper{{border-style:dashed;color:#333}}
.phone{{font-size:50px;max-width:760px;padding:26px 40px;border-radius:30px}}
.phone .lab{{font-size:28px;font-weight:800;letter-spacing:3px;color:#b8860b;margin-bottom:8px;font-style:normal}}
.caption{{font-size:48px;max-width:900px;padding:22px 34px;border-radius:8px;background:#fdf3c8}}
.caption.bold{{background:none;border:none;box-shadow:none;color:#fff;font-weight:800;font-size:60px;
  line-height:1.22;max-width:940px;padding:10px 20px;-webkit-text-stroke:9px #000;paint-order:stroke fill;
  text-shadow:0 6px 22px rgba(0,0,0,.9)}}
.doc{{font-family:"Segoe UI",{FONT};text-align:center;max-width:920px;padding:8px 18px;border:1px solid rgba(0,0,0,.012)}}
.doc .big{{font-size:86px;font-weight:900;color:#fff;line-height:1.08;letter-spacing:1px;-webkit-text-stroke:2px rgba(0,0,0,.55);
  paint-order:stroke fill;text-shadow:0 3px 10px rgba(0,0,0,.95),0 0 30px rgba(0,0,0,.6)}}
.doc .small{{font-size:46px;font-weight:700;color:rgba(255,255,255,.94);line-height:1.25;margin-top:8px;-webkit-text-stroke:1.5px rgba(0,0,0,.55);
  paint-order:stroke fill;text-shadow:0 2px 8px rgba(0,0,0,.95)}}
.doc .hl{{color:#6fe3ff}}
.doc .w{{display:inline-block}}
.doc .w.hid{{visibility:hidden}}
.doc .w.new{{transform:scale(1.14);color:#fff;text-shadow:0 0 18px rgba(111,227,255,.9),0 2px 8px rgba(0,0,0,.95)}}
.doc .w.new .hl{{color:#9cf0ff}}
.doc.mini{{text-align:left;max-width:820px;padding:8px 16px 8px 30px;position:relative}}
.doc.mini:before{{content:"";position:absolute;left:4px;top:12px;bottom:12px;width:8px;border-radius:4px;background:#39d5ff;
  box-shadow:0 0 14px rgba(57,213,255,.5),0 2px 8px rgba(0,0,0,.85)}}
.doc.mini .big{{font-size:54px;font-weight:800;line-height:1.12;letter-spacing:.5px;-webkit-text-stroke:1.8px rgba(0,0,0,.62);
  text-shadow:0 2px 6px rgba(0,0,0,.95),0 0 22px rgba(0,0,0,.7)}}
.doc.mini .small{{font-size:36px;font-weight:700;line-height:1.24;margin-top:6px;letter-spacing:.6px;-webkit-text-stroke:1.4px rgba(0,0,0,.62);
  text-shadow:0 2px 6px rgba(0,0,0,.95),0 0 16px rgba(0,0,0,.65)}}
.doc.mini .hl{{color:#5fe0ff}}
.doc.mini .sep{{color:#5fe0ff}}
.doc.mini .w.new{{transform:scale(1.08);transform-origin:left center}}
.b{{position:relative;z-index:1}}
.tail{{position:absolute;overflow:visible}}
.tail.back{{z-index:0}}
.tail.front{{z-index:2}}
</style></head><body></body></html>"""
    for b0 in range(0, len(todo), BUBBLE_BATCH):
        batch = todo[b0:b0 + BUBBLE_BATCH]
        brows = rows[b0:b0 + BUBBLE_BATCH]
        page_b = page.replace("<body></body>", "<body>" + "".join(brows) + "</body>")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "b.html"
            shot = Path(tmp) / "b.png"
            src.write_text(page_b, encoding="utf-8")
            subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars",
                            "--default-background-color=00000000",
                            f"--window-size={W},{BUBBLE_ROW_H * len(batch)}",
                            f"--screenshot={shot}", src.as_uri()], capture_output=True, timeout=180)
            if not shot.exists():
                raise RuntimeError("Chrome screenshot fail hua (bubbles).")
            sheet = Image.open(shot).convert("RGBA")
        for k, (i, _, _, _, _, _, p) in enumerate(batch):
            row = sheet.crop((0, k * BUBBLE_ROW_H, W, (k + 1) * BUBBLE_ROW_H))
            box = row.getbbox()
            img = row.crop(box) if box else None
            if img is not None:
                img.save(p)
            results[i] = img
    return results


def bubble_xy(img_w: int, img_h: int, v: str, h: str, frame_w: int = W, frame_h: int = 1920) -> tuple[int, int]:
    """Reels UI se bachke: upar watermark (y<290), neeche caption/username (y>1500), daayein buttons."""
    s = frame_w / W
    margin = int(60 * s)
    x = {"left": margin, "center": (frame_w - img_w) // 2, "right": frame_w - img_w - margin}[h]
    if v == "top":
        y = int(310 * s)
    elif v == "mid":
        y = (frame_h - img_h) // 2
    else:
        y = int(1490 * s) - img_h
    return max(0, x), max(0, y)
