"""Sign / dial textures for the highway set (`highway.py`): HTML rendered with headless Chrome -> PNG.

    python sims/explain/data/make_highway_tex.py        # writes .cache/blender/tex/highway/*.png

Everything is drawn here (no photos of real signs). The brand name on the hoarding, number plate and dials comes
from CLIPSMITH_BRAND in .env (default "ClipSmith").
"""
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
from studio.config import find_chrome  # noqa: E402

OUT = ROOT / ".cache" / "blender" / "tex" / "highway"
BRAND = os.environ.get("CLIPSMITH_BRAND", "ClipSmith")
INITIALS = (''.join(c for c in BRAND if c.isupper())[:2] or BRAND[:2]).upper()
CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{background:transparent;overflow:hidden}
body{font-family:'Bahnschrift','Arial Narrow',Arial,sans-serif;font-weight:700}
.hi{font-family:'Nirmala UI','Mangal',sans-serif;font-weight:700}
"""


def shot(name, w, h, body, opaque=True):
    chrome = find_chrome()
    page = f"<!doctype html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body style='width:{w}px;height:{h}px'>{body}</body></html>"
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "o.html"
        png = Path(tmp) / "o.png"
        src.write_text(page, encoding="utf-8")
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--default-background-color=00000000",
                        f"--window-size={w},{h}", f"--screenshot={png}", src.as_uri()], capture_output=True, timeout=180)
        im = Image.open(png).convert("RGBA")
    if opaque:
        im = im.convert("RGB")
    im.save(OUT / f"{name}.png")
    print("  ", name, im.size)


def green(w, h, rows, arrow="&#8593;"):
    r = "".join(
        f"<div style='display:flex;align-items:center;justify-content:space-between;padding:0 {w * 0.05:.0f}px;height:{(h - 60) / len(rows):.0f}px'>"
        f"<div><div class='hi' style='font-size:{h * 0.16:.0f}px;line-height:1.05'>{hi}</div>"
        f"<div style='font-size:{h * 0.13:.0f}px;letter-spacing:3px;line-height:1.05'>{en}</div></div>"
        f"<div style='font-size:{h * 0.26:.0f}px'>{km}<span style='font-size:{h * 0.10:.0f}px'> km</span></div>"
        f"<div style='font-size:{h * 0.30:.0f}px;line-height:1'>{arrow}</div></div>"
        for hi, en, km in rows)
    return (f"<div style='width:{w}px;height:{h}px;background:#0a6a3c;padding:14px'><div style='width:100%;height:100%;border:10px solid #f4f4f0;"
            f"border-radius:34px;color:#f4f4f0;display:flex;flex-direction:column;justify-content:center'>{r}</div></div>")


def ring(txt, sub, d=300):
    return (f"<div style='display:flex;flex-direction:column;align-items:center;margin:14px 0'>"
            f"<div style='width:{d}px;height:{d}px;border-radius:50%;border:{d * 0.12:.0f}px solid #d2161c;background:#fff;color:#111;display:flex;"
            f"align-items:center;justify-content:center;font-size:{d * 0.42:.0f}px'>{txt}</div>"
            f"<div style='font-size:{d * 0.17:.0f}px;color:#111;letter-spacing:4px;margin-top:6px'>{sub}</div></div>")


def dial_svg(size, vmax, step_major, step_minor, label, unit, zones=(), brand=None, a0=-225.0, a1=45.0):
    """Gol dial: a0..a1 deg (0 = +x, ghadi ki ulti disha) me 0..vmax. Sui alag mesh hai (Blender me)."""
    c = size / 2
    R = size * 0.46
    p = [f"<svg xmlns='http://www.w3.org/2000/svg' width='{size}' height='{size}'>",
         f"<circle cx='{c}' cy='{c}' r='{size * 0.495}' fill='#0b0c0e'/>",
         f"<circle cx='{c}' cy='{c}' r='{R * 1.04}' fill='none' stroke='#2a2d33' stroke-width='{size * 0.012}'/>"]

    def pt(v, r):
        a = math.radians(225.0 - 270.0 * v / vmax)          # 0 = neeche-baayein (7:30), ghadi ki disha me, vmax = neeche-daayein
        return c + r * math.cos(a), c - r * math.sin(a)
    for z0, z1, col in zones:
        x0, y0 = pt(z0, R * 0.985)
        x1, y1 = pt(z1, R * 0.985)
        big = 1 if abs(z1 - z0) / vmax * abs(a1 - a0) > 180 else 0
        p.append(f"<path d='M{x0:.1f} {y0:.1f} A{R * 0.985:.1f} {R * 0.985:.1f} 0 {big} 1 {x1:.1f} {y1:.1f}' fill='none' stroke='{col}' stroke-width='{size * 0.022}'/>")
    v = 0
    while v <= vmax + 1e-6:
        major = abs(v / step_major - round(v / step_major)) < 1e-6
        r0 = R * (0.84 if major else 0.90)
        xa, ya = pt(v, r0)
        xb, yb = pt(v, R * 0.965)
        p.append(f"<line x1='{xa:.1f}' y1='{ya:.1f}' x2='{xb:.1f}' y2='{yb:.1f}' stroke='#f2f2f2' stroke-width='{size * (0.011 if major else 0.005):.1f}'/>")
        if major:
            xt, yt = pt(v, R * 0.70)
            p.append(f"<text x='{xt:.1f}' y='{yt + size * 0.028:.1f}' fill='#f2f2f2' font-family='Bahnschrift,Arial' font-weight='700' "
                     f"font-size='{size * 0.078:.0f}' text-anchor='middle'>{int(v)}</text>")
        v += step_minor
    p.append(f"<text x='{c}' y='{c + size * 0.20:.1f}' fill='#9fd8ff' font-family='Bahnschrift,Arial' font-weight='700' font-size='{size * 0.060:.0f}' "
             f"text-anchor='middle' letter-spacing='3'>{unit}</text>")
    if label:
        p.append(f"<text x='{c}' y='{c - size * 0.14:.1f}' fill='#c8c8c8' font-family='Bahnschrift,Arial' font-weight='600' font-size='{size * 0.045:.0f}' "
                 f"text-anchor='middle' letter-spacing='2'>{label}</text>")
    if brand:
        p.append(f"<text x='{c}' y='{c + size * 0.31:.1f}' fill='#ffffff' font-family='Bahnschrift,Arial' font-weight='700' font-size='{size * 0.050:.0f}' "
                 f"text-anchor='middle'>{brand}</text>")
    p.append("</svg>")
    return "".join(p)


def signs():
    # 1-2: overhead gantry ke hare board
    shot("gantry_a", 2048, 900, green(2048, 900, [("आगरा", "AGRA", 118), ("मथुरा", "MATHURA", 62)]))
    shot("gantry_b", 1536, 900, green(1536, 900, [("निकास", "EXIT", 2)], arrow="&#8598;"))
    # 3: raftaar ki seema
    shot("speed", 900, 1500, "<div style='width:900px;height:1500px;background:#f3f3ef;border:16px solid #111;border-radius:40px;display:flex;flex-direction:column;"
         "align-items:center;justify-content:center'><div class='hi' style='font-size:92px;color:#111'>गति सीमा</div>"
         "<div style='font-size:70px;color:#111;letter-spacing:6px;margin-bottom:10px'>SPEED LIMIT</div>"
         + ring("120", "CAR") + ring("100", "BUS") + ring("80", "TRUCK") + "</div>")
    # 4: tyre ki hawa wala salah-board
    shot("tyre_board", 1800, 1000, "<div style='width:1800px;height:1000px;background:#f6c400;border:22px solid #111;border-radius:36px;display:flex;flex-direction:column;"
         "align-items:center;justify-content:center;color:#111'><div class='hi' style='font-size:210px;line-height:1.15'>टायर की हवा जाँचें</div>"
         "<div style='font-size:132px;letter-spacing:5px;margin-top:26px'>CHECK TYRE PRESSURE</div></div>")
    # 5: hoarding (your brand)
    shot("hoarding", 2400, 1200, "<div style='width:2400px;height:1200px;background:linear-gradient(120deg,#071a3a 0%,#0c2c66 55%,#0f4fa0 100%);display:flex;align-items:center;"
         f"padding:0 110px;color:#fff'><div style='width:640px;height:640px;border-radius:50%;border:14px solid #ffffff22;background:#0f4fa0;display:flex;align-items:center;justify-content:center;font-size:300px'>{INITIALS}</div>"
         f"<div style='margin-left:90px'><div style='font-size:262px;line-height:1;letter-spacing:-3px'>{BRAND}</div>"
         "<div style='font-size:70px;color:#5fd0ff;letter-spacing:10px;margin-top:38px;white-space:nowrap'>3D EXPLAINED</div></div></div>")
    # 6: km ka patthar
    shot("km", 512, 640, "<div style='width:512px;height:640px;background:#f1efe6'><div class='hi' style='height:250px;background:#f2c200;border-radius:256px 256px 0 0;"
         "display:flex;align-items:flex-end;justify-content:center;font-size:120px;color:#111;padding-bottom:14px'>आगरा</div>"
         "<div style='font-size:230px;color:#111;text-align:center;line-height:1.1'>118</div><div style='font-size:74px;color:#111;text-align:center'>km</div></div>")
    # 7: SOS dabba
    shot("sos", 512, 768, "<div style='width:512px;height:768px;background:#f26a10;border:14px solid #fff;display:flex;flex-direction:column;align-items:center;justify-content:center;"
         "color:#fff'><div style='font-size:230px;line-height:1'>SOS</div><div class='hi' style='font-size:74px;margin-top:12px'>आपातकालीन</div>"
         "<div style='font-size:66px;letter-spacing:4px'>EMERGENCY</div></div>")
    # 8: hawa bharne ki jagah
    shot("air", 1400, 800, "<div style='width:1400px;height:800px;background:#0b55a8;border:18px solid #fff;border-radius:30px;display:flex;flex-direction:column;align-items:center;"
         "justify-content:center;color:#fff'><div style='font-size:250px;line-height:1;letter-spacing:8px'>FREE AIR</div>"
         "<div class='hi' style='font-size:190px;line-height:1.25'>टायर की हवा</div></div>")
    # 9: number plate (brand name, not a real registration)
    shot("plate", 1040, 240, "<div style='width:1040px;height:240px;background:#f5f5f0;border:10px solid #111;border-radius:22px;display:flex;align-items:center;justify-content:center;"
         f"font-size:160px;color:#111;letter-spacing:10px'>{BRAND.upper()[:10]}</div>")
    # 10-11: dial
    shot("speedo", 1024, 1024, dial_svg(1024, 220, 20, 10, "", "km/h", zones=((120, 220, "#c0181c"),), brand=BRAND), opaque=False)
    shot("gauge", 1024, 1024, dial_svg(1024, 60, 10, 2, "TYRE PRESSURE", "PSI", zones=((0, 26, "#c0181c"), (30, 36, "#18a850")), brand=BRAND), opaque=False)
    # 12: overbridge ke khambe ki peeli-kaali patti
    shot("hazard", 512, 1024, "<div style='width:512px;height:1024px;background:repeating-linear-gradient(135deg,#f2c200 0 90px,#111 90px 180px)'></div>")
    # 13: dhaabe / doosre hoarding (saade, bina kisi asli brand ke)
    shot("hoarding2", 2400, 1200, "<div style='width:2400px;height:1200px;background:#f4f1e6;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#b3261e'>"
         "<div class='hi' style='font-size:300px;line-height:1.1'>सीट बेल्ट लगाएँ</div><div style='font-size:150px;color:#111;letter-spacing:8px;margin-top:30px'>"
         "WEAR YOUR SEAT BELT</div></div>")



if __name__ == "__main__":
    signs()
    print("->", OUT)
