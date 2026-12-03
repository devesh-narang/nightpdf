"""Hue-preserving lightness inversion in OKLCH.

The mapper flips perceptual lightness (L) while keeping hue and (mostly)
chroma, so red stays red, blue stays blue.  Mid-tone saturated colours are
kept near their original lightness (they already read fine on a dark
page); near-white becomes the page background, near-black becomes the
soft foreground colour.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


# --------------------------------------------------------------------------
# hex helpers
# --------------------------------------------------------------------------
def hex_to_rgb(h: str) -> tuple[float, float, float]:
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))  # type: ignore


def rgb_to_hex(rgb) -> str:
    return "#%02X%02X%02X" % tuple(int(round(max(0, min(1, c)) * 255)) for c in rgb)


# --------------------------------------------------------------------------
# sRGB <-> OKLab  (vectorised: arrays of shape (...,3))
# --------------------------------------------------------------------------
def _to_linear(c):
    c = np.asarray(c, dtype=np.float64)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _from_linear(c):
    c = np.asarray(c, dtype=np.float64)
    c = np.clip(c, 0.0, None)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * np.power(c, 1 / 2.4) - 0.055)


def srgb_to_oklab(rgb):
    rgb = np.asarray(rgb, dtype=np.float64)
    r, g, b = (_to_linear(rgb[..., i]) for i in range(3))
    l = np.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = np.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = np.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return np.stack([
        0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
        1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
        0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s,
    ], axis=-1)


def _oklab_to_linear(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s,
    )


def oklch_to_srgb(L, C, h):
    """Vectorised OKLCH -> sRGB with chroma-reduction gamut mapping."""
    L = np.asarray(L, dtype=np.float64)
    C = np.asarray(C, dtype=np.float64)
    h = np.asarray(h, dtype=np.float64)
    L, C, h = np.broadcast_arrays(L, C, h)
    ca, sa = np.cos(h), np.sin(h)

    def lin(scale):
        return _oklab_to_linear(L, C * scale * ca, C * scale * sa)

    eps = 1e-4
    r, g, b = lin(1.0)
    bad = (r < -eps) | (r > 1 + eps) | (g < -eps) | (g > 1 + eps) | (b < -eps) | (b > 1 + eps)
    if np.any(bad):
        lo = np.zeros_like(L)
        hi = np.ones_like(L)
        for _ in range(14):
            mid = (lo + hi) / 2
            r2, g2, b2 = lin(mid)
            ok = (r2 >= -eps) & (r2 <= 1 + eps) & (g2 >= -eps) & (g2 <= 1 + eps) & \
                 (b2 >= -eps) & (b2 <= 1 + eps)
            lo = np.where(ok, mid, lo)
            hi = np.where(ok, hi, mid)
        scale = np.where(bad, lo, 1.0)
        r, g, b = lin(scale)
    out = np.stack([_from_linear(np.clip(x, 0, 1)) for x in (r, g, b)], axis=-1)
    return np.clip(out, 0.0, 1.0)


def _smooth(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3 - 2 * t)


# --------------------------------------------------------------------------
# the mapper
# --------------------------------------------------------------------------
@dataclass
class DarkMapper:
    bg: str = "#181818"          # what white becomes
    fg: str = "#D4D4D4"          # what black becomes
    text_floor: float = 0.62     # min lightness for coloured text / strokes
    tint_gamma: float = 0.85     # <1 lifts light-gray shading slightly
    _cache: dict = field(default_factory=dict, repr=False)

    def __post_init__(self):
        self.L_bg = float(srgb_to_oklab(hex_to_rgb(self.bg))[0])
        self.L_fg = float(srgb_to_oklab(hex_to_rgb(self.fg))[0])
        self.bg_rgb255 = tuple(int(round(v * 255)) for v in hex_to_rgb(self.bg))

    # -- vectorised core -------------------------------------------------
    def map_array(self, rgb, role: str = "fill"):
        rgb = np.asarray(rgb, dtype=np.float64)
        lab = srgb_to_oklab(rgb)
        L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
        C = np.hypot(a, b)
        h = np.arctan2(b, a)

        t = np.clip(1.0 - L, 0.0, 1.0) ** self.tint_gamma
        inv = self.L_bg + t * (self.L_fg - self.L_bg)

        # saturated mid-tones keep their lightness (they read fine on dark)
        w = _smooth(0.03, 0.12, C) * _smooth(0.25, 0.45, L) * (1 - _smooth(0.72, 0.84, L))
        Lp = inv * (1 - w) + L * w

        if role in ("text", "stroke"):
            coloured = _smooth(0.04, 0.09, C)
            Lp = np.where(coloured > 0, Lp * (1 - coloured) + np.maximum(Lp, self.text_floor) * coloured, Lp)
        elif role == "image":
            # raster diagrams: we can't tell text from fills, so only lift the
            # mid-tone colours we kept (dark-blue labels), never inverted tints
            coloured = _smooth(0.04, 0.09, C) * w
            Lp = Lp * (1 - coloured) + np.maximum(Lp, self.text_floor - 0.04) * coloured

        # dark tints of pastel fills need a little more chroma to stay visible
        boost = 1.0 + 0.5 * _smooth(0.45, 0.2, Lp) * (1 - w)
        Cp = C * boost
        Cp = np.where(Lp > 0.82, Cp * 0.9, Cp)
        return oklch_to_srgb(Lp, Cp, h)

    # -- scalar convenience with cache -----------------------------------
    def map_color(self, rgb, role: str = "fill"):
        key = (round(rgb[0], 4), round(rgb[1], 4), round(rgb[2], 4), role)
        hit = self._cache.get(key)
        if hit is None:
            out = self.map_array(np.array(key[:3]), role)
            hit = (float(out[0]), float(out[1]), float(out[2]))
            if len(self._cache) > 200_000:
                self._cache.clear()
            self._cache[key] = hit
        return hit

    # -- image pixels (uint8 HxWx3) ---------------------------------------
    def map_image(self, arr: np.ndarray) -> np.ndarray:
        """Map a uint8 RGB image through the colour transform, via a
        unique-colour table so large images stay fast."""
        h, w, _ = arr.shape
        out = np.empty_like(arr)
        step = max(1, 4_000_000 // max(1, w))
        for y in range(0, h, step):
            chunk = arr[y:y + step].astype(np.uint32)
            packed = (chunk[..., 0] << 16) | (chunk[..., 1] << 8) | chunk[..., 2]
            uniq, inv = np.unique(packed.ravel(), return_inverse=True)
            rgb = np.stack([(uniq >> 16) & 255, (uniq >> 8) & 255, uniq & 255], axis=-1) / 255.0
            mapped = np.rint(self.map_array(rgb, "image") * 255).astype(np.uint8)
            out[y:y + step] = mapped[inv].reshape(chunk.shape)
        return out


# -- device colour conversions used by the content-stream rewriter --------
def cmyk_to_rgb(c, m, y, k):
    return ((1 - min(1, c)) * (1 - min(1, k)),
            (1 - min(1, m)) * (1 - min(1, k)),
            (1 - min(1, y)) * (1 - min(1, k)))
