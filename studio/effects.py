"""Photo ko zinda karne wale effects: grain, flicker, handheld shake/drift, vignette, Ken Burns crop.

Sab numpy pe, per-frame. Intensity 0..1 (story.defaults.fx ya segment.fx se).
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image


class FxState:
    """Ek build ke liye pre-computed noise, taaki har frame pe naya random na banana pade."""

    def __init__(self, w: int, h: int, seed: int = 7, n_grain: int = 6):
        self.w, self.h = w, h
        rng = np.random.default_rng(seed)
        # grain tiles (int16, -1..1 scaled baad me)
        self.grain = [rng.normal(0.0, 1.0, (h, w, 1)).astype(np.float32) for _ in range(n_grain)]
        self.rng = rng
        # vignette mask 0..1 (kinaron pe 1)
        yy, xx = np.mgrid[0:h, 0:w]
        cx, cy = w / 2, h / 2
        r = np.sqrt(((xx - cx) / cx) ** 2 + ((yy - cy) / cy) ** 2) / math.sqrt(2)
        self.vignette = np.clip(r, 0, 1).astype(np.float32) ** 2
        self.vignette = self.vignette[..., None]
        # smooth shake path: kuch sine waves ka jod (deterministic)
        self.phases = rng.uniform(0, 2 * math.pi, 6)

    def shake_offset(self, t: float, amount: float) -> tuple[float, float]:
        """Handheld jaisa dheema drift + halka kampan, pixels me."""
        if amount <= 0:
            return 0.0, 0.0
        p = self.phases
        dx = (math.sin(t * 0.9 + p[0]) * 0.6 + math.sin(t * 2.3 + p[1]) * 0.3 + math.sin(t * 7.1 + p[2]) * 0.1)
        dy = (math.sin(t * 1.1 + p[3]) * 0.6 + math.sin(t * 2.9 + p[4]) * 0.3 + math.sin(t * 6.3 + p[5]) * 0.1)
        scale = 14.0 * amount  # max ~14px at amount 1
        return dx * scale, dy * scale

    def drift(self, t: float) -> tuple[float, float]:
        """2.5D parallax ke liye dheemi camera hilchal, -1..1 (x, y)."""
        p = self.phases
        ox = math.sin(t * 0.55 + p[0]) * 0.8 + math.sin(t * 1.3 + p[1]) * 0.2
        oy = math.sin(t * 0.45 + p[3]) * 0.5 + math.sin(t * 1.1 + p[4]) * 0.15
        return ox, oy

    def flicker_gain(self, t: float, amount: float, frame_idx: int) -> float:
        if amount <= 0:
            return 1.0
        slow = math.sin(t * 3.7) * 0.5 + math.sin(t * 11.3) * 0.3
        fast = float(self.rng.normal(0, 0.35)) if frame_idx % 2 == 0 else 0.0
        return 1.0 + (slow * 0.06 + fast * 0.05) * amount

    def apply(self, frame: Image.Image, t: float, frame_idx: int, fx: dict) -> Image.Image:
        grain = float(fx.get("grain", 0))
        flicker = float(fx.get("flicker", 0))
        vig = float(fx.get("vignette", 0))
        if grain <= 0 and flicker <= 0 and vig <= 0:
            return frame
        a = np.asarray(frame, dtype=np.float32)
        if flicker > 0:
            a *= self.flicker_gain(t, flicker, frame_idx)
        if vig > 0:
            a *= 1.0 - self.vignette * (0.75 * vig)
        if grain > 0:
            g = self.grain[frame_idx % len(self.grain)]
            # grain ko thoda shift karo taaki pattern na dikhe
            sh = (frame_idx * 37) % self.w
            g = np.roll(g, sh, axis=1)
            a += g * (18.0 * grain)
        return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8), "RGB")


def parallax_warp(frame: Image.Image, depth_small: np.ndarray, ox: float, oy: float, amp: float) -> Image.Image:
    """2.5D: depth ke hisaab se mesh warp. Paas wale hisse zyada hilte hain, door wale kam.
    depth_small: (gy+1, gx+1) float 0..1 (bada = paas). amp: max shift px. ox/oy: -1..1 drift."""
    w, h = frame.size
    gy1, gx1 = depth_small.shape
    gx, gy = gx1 - 1, gy1 - 1
    d = (depth_small - float(depth_small.mean())) * amp
    sx = d * ox
    sy = d * oy
    tw, th = w / gx, h / gy
    mesh = []
    for j in range(gy):
        y0, y1 = int(round(j * th)), int(round((j + 1) * th))
        for i in range(gx):
            x0, x1 = int(round(i * tw)), int(round((i + 1) * tw))
            # PIL MESH: dest bbox <- source quad (NW, SW, SE, NE); source = dest - shift
            quad = (x0 - sx[j, i], y0 - sy[j, i],
                    x0 - sx[j + 1, i], y1 - sy[j + 1, i],
                    x1 - sx[j + 1, i + 1], y1 - sy[j + 1, i + 1],
                    x1 - sx[j, i + 1], y0 - sy[j, i + 1])
            mesh.append(((x0, y0, x1, y1), quad))
    return frame.transform((w, h), Image.MESH, mesh, Image.BILINEAR)


def ken_burns_box(src_w: int, src_h: int, out_w: int, out_h: int, z: float,
                  focus: tuple[float, float], dx: float = 0.0, dy: float = 0.0) -> tuple[float, float, float, float]:
    """Zoom z (1 = poora frame) aur focus point se crop box nikaalo (source pixels me)."""
    cw, ch = src_w / z, src_h / z
    fx, fy = focus
    cx = min(max(fx * src_w + dx, cw / 2), src_w - cw / 2)
    cy = min(max(fy * src_h + dy, ch / 2), src_h - ch / 2)
    return cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2


def ease(p: float) -> float:
    """Smooth zoom (ease in-out) taaki robotic na lage."""
    return p * p * (3 - 2 * p)
