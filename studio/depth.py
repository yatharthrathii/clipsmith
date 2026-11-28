"""Depth map (gehraai) nikalna: Depth Anything V2 small (ONNX, CPU) -> 0..1 PNG (safed = paas).

Model ek baar download hota hai (.cache/models/, ~100MB). onnxruntime na ho to pseudo-depth fallback
(vanishing-point gradient) jo corridor jaisi images pe thik-thak chalta hai.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from .config import CACHE_DIR

MODEL_URL = "https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model.onnx"
MODEL_PATH = CACHE_DIR / "models" / "depth_anything_v2_small.onnx"
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def ensure_model(progress=print) -> Path | None:
    if MODEL_PATH.exists() and MODEL_PATH.stat().st_size > 10_000_000:
        return MODEL_PATH
    try:
        import requests
        MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
        progress(f"[depth] model download: {MODEL_URL}")
        with requests.get(MODEL_URL, stream=True, timeout=120) as r:
            r.raise_for_status()
            tmp = MODEL_PATH.with_suffix(".part")
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
            tmp.rename(MODEL_PATH)
        progress(f"[depth] model ok ({MODEL_PATH.stat().st_size // 1_000_000} MB)")
        return MODEL_PATH
    except Exception as e:  # noqa: BLE001
        progress(f"[depth] model download fail: {e}")
        return None


def _pseudo_depth(w: int, h: int, vp: tuple[float, float] = (0.5, 0.45)) -> np.ndarray:
    """Fallback: vanishing point door, kinare paas."""
    yy, xx = np.mgrid[0:h, 0:w]
    dx = (xx / w - vp[0]) / 0.5
    dy = (yy / h - vp[1]) / 0.5
    r = np.sqrt(dx * dx + dy * dy)
    d = np.clip(r / r.max(), 0, 1) ** 0.8
    return d.astype(np.float32)


def estimate(image: Path, out: Path | None = None, progress=print, size: int = 518) -> Path:
    """image -> depth PNG (16-bit, 0 = door, 65535 = paas). Returns path."""
    out = out or CACHE_DIR / "depth" / (image.stem + "_depth.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists() and out.stat().st_mtime >= image.stat().st_mtime:
        return out
    im = Image.open(image).convert("RGB")
    W, H = im.size
    depth = None
    model = ensure_model(progress)
    if model:
        try:
            import onnxruntime as ort
            sess = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
            # aspect rakh ke resize, dono taraf 14 ka multiple
            if W >= H:
                nw, nh = size, max(14, round(size * H / W / 14) * 14)
            else:
                nh, nw = size, max(14, round(size * W / H / 14) * 14)
            x = np.asarray(im.resize((nw, nh), Image.BICUBIC), dtype=np.float32) / 255.0
            x = ((x - MEAN) / STD).transpose(2, 0, 1)[None]
            name = sess.get_inputs()[0].name
            pred = sess.run(None, {name: x})[0]
            d = np.squeeze(pred).astype(np.float32)
            d = (d - d.min()) / max(1e-6, d.max() - d.min())          # inverse depth: bada = paas
            depth = np.asarray(Image.fromarray(d).resize((W, H), Image.BICUBIC), dtype=np.float32)
            progress(f"[depth] {image.name}: Depth Anything v2 ok")
        except Exception as e:  # noqa: BLE001
            progress(f"[depth] onnx fail ({e}), pseudo-depth use kar raha hoon")
    if depth is None:
        depth = _pseudo_depth(W, H)
    # halka blur taaki displacement me jagged edges kam hon
    dimg = Image.fromarray((np.clip(depth, 0, 1) * 65535).astype(np.uint16))
    dimg.save(out)
    return out
