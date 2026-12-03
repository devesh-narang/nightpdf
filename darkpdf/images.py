"""Raster image handling: diagram-vs-photo heuristic and in-place transform."""
from __future__ import annotations

import io
import zlib

import numpy as np
import pikepdf
from pikepdf import Name
from PIL import Image

from .color import DarkMapper


def classify(arr: np.ndarray) -> str:
    """Return 'diagram', 'dark' or 'photo' for a uint8 HxWx3 array."""
    h, w, _ = arr.shape
    sy, sx = max(1, h // 220), max(1, w // 220)
    s = arr[::sy, ::sx].astype(np.int16)
    mn, mx = s.min(axis=2), s.max(axis=2)
    white = float(np.mean(mn >= 232))
    dark = float(np.mean(mx <= 60))
    if white >= 0.45:
        return "diagram"
    if dark >= 0.5 and white < 0.1:
        return "dark"
    # palette concentration: diagrams are dominated by a handful of flat colours,
    # photos spread over thousands of shades
    q = ((s[..., 0] >> 3) << 10) | ((s[..., 1] >> 3) << 5) | (s[..., 2] >> 3)
    counts = np.sort(np.bincount(q.ravel(), minlength=32768))[::-1]
    top8 = float(counts[:8].sum() / q.size)
    # soft gradients / sensor noise (small-but-nonzero neighbour differences)
    # are the signature of photographs; diagrams are flat with sharp edges
    d = np.abs(np.diff(s, axis=1)).max(axis=2)
    texture = float(((d >= 3) & (d <= 40)).mean())
    if texture < 0.25 or top8 >= 0.75:
        return "diagram"
    return "photo"


def levels(arr: np.ndarray) -> np.ndarray:
    """Scan clean-up: white-balance the paper to neutral white and pull the ink
    to black, so the dark transform gets a uniform background and crisp text."""
    s = arr[:: max(1, arr.shape[0] // 500), :: max(1, arr.shape[1] // 500)].astype(np.float32)
    hi = np.percentile(s.reshape(-1, 3), 90, axis=0)
    lum = s.mean(axis=2)
    lo = float(min(np.percentile(lum, 0.4), 90))
    if hi.min() < 110 or (hi - lo).min() < 40:
        return arr                          # not a paper-like page, leave alone
    out = (arr.astype(np.float32) - lo) * (255.0 / (hi - lo))
    return np.clip(out, 0, 255).astype(np.uint8)


def _to_pil(xobj):
    try:
        return pikepdf.PdfImage(xobj).as_pil_image()
    except Exception:
        return None


def _flag(xobj, key):
    try:
        return bool(xobj.get(key, False))
    except Exception:
        return False


def _filters(xobj):
    f = xobj.get("/Filter")
    if f is None:
        return []
    if isinstance(f, pikepdf.Name):
        return [str(f)]
    return [str(x) for x in f]


def _write_pil(xobj, img: Image.Image, jpeg: bool, quality=90):
    for k in ("/Decode", "/DecodeParms", "/Mask", "/Intent", "/Matte"):
        if k in xobj:
            del xobj[k]
    xobj["/Width"], xobj["/Height"] = img.width, img.height
    xobj["/BitsPerComponent"] = 8
    if img.mode == "L":
        xobj["/ColorSpace"] = Name.DeviceGray
    else:
        img = img.convert("RGB")
        xobj["/ColorSpace"] = Name.DeviceRGB
    if jpeg:
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=quality, optimize=True)
        xobj.write(buf.getvalue(), filter=Name.DCTDecode)
    else:
        xobj.write(zlib.compress(img.tobytes(), 9), filter=Name.FlateDecode)


def process_image(xobj, mapper: DarkMapper, *, leave_photos=True, dim=0.0,
                  force_diagram=False, scan=False, log=None) -> str:
    """Transform one image XObject in place.  Returns what was done."""
    if _flag(xobj, "/ImageMask"):
        return "mask"                      # painted with the (mapped) fill colour
    cs = xobj.get("/ColorSpace")
    flt = _filters(xobj)
    bpc = int(xobj.get("/BitsPerComponent", 8))

    # Indexed images: just remap the palette, the pixel data stays untouched.
    if isinstance(cs, pikepdf.Array) and len(cs) >= 4 and str(cs[0]) in ("/Indexed", "/I"):
        from .colorspaces import resolve
        spec = resolve(cs, None)
        base, data, hival = spec.palette
        pal = np.array([base.to_rgb([data[i * base.ncomp + j] / 255 for j in range(base.ncomp)])
                        for i in range(hival + 1)])[None]
        kind = classify((pal * 255).astype(np.uint8)) if not (scan or force_diagram) else "diagram"
        mapped = np.rint(mapper.map_array(pal, "fill") * 255).astype(np.uint8)[0]
        if kind == "photo" and leave_photos:
            return "photo-untouched"
        out = bytes(mapped.reshape(-1).tolist())
        xobj["/ColorSpace"] = pikepdf.Array([Name.Indexed, Name.DeviceRGB, hival, pikepdf.String(out)])
        return "indexed-palette"

    # 1-bit gray -> 2-entry indexed palette (keeps CCITT/JBIG2 streams as-is)
    if bpc == 1 and (cs is None or str(cs) in ("/DeviceGray", "/G")) and "/SMask" not in xobj:
        dec = xobj.get("/Decode")
        inv = dec is not None and float(dec[0]) == 1.0
        c0 = mapper.map_color((1.0, 1.0, 1.0) if inv else (0.0, 0.0, 0.0), "fill")
        c1 = mapper.map_color((0.0, 0.0, 0.0) if inv else (1.0, 1.0, 1.0), "fill")
        pal = bytes(int(round(v * 255)) for v in (*c0, *c1))
        if "/Decode" in xobj:
            del xobj["/Decode"]
        xobj["/ColorSpace"] = pikepdf.Array([Name.Indexed, Name.DeviceRGB, 1, pikepdf.String(pal)])
        return "1bit-palette"

    # Decode colour and alpha separately (a soft mask must not be baked in,
    # otherwise transparent areas read as black and the image looks "dark").
    smask = xobj.get("/SMask")
    alpha = None
    if smask is not None:
        del xobj["/SMask"]
        try:
            pil = _to_pil(xobj)
        finally:
            xobj["/SMask"] = smask
        try:
            a = pikepdf.PdfImage(smask).as_pil_image().convert("L")
            alpha = np.asarray(a.resize(pil.size) if pil is not None and a.size != pil.size else a)
        except Exception:
            alpha = None
    else:
        pil = _to_pil(xobj)
    if pil is None:
        if log: log("image skipped (undecodable: %s)" % ",".join(flt))
        return "undecodable"
    gray_src = pil.mode in ("L", "1", "I;16", "LA")
    arr = np.asarray(pil.convert("RGB"))
    if arr.size == 0:
        return "empty"

    if alpha is not None:
        matte = smask.get("/Matte")
        af = alpha.astype(np.float32)[..., None] / 255.0
        if matte is not None:
            m = np.array([float(v) for v in matte][:3], np.float32) * 255
            arr = np.clip((arr.astype(np.float32) - m) / np.maximum(af, 1e-3) + m, 0, 255).astype(np.uint8)
            del smask["/Matte"]
        # classify what a reader actually saw: the image composited over white paper
        seen = (arr.astype(np.float32) * af + 255 * (1 - af)).astype(np.uint8)
        kind = "diagram" if (force_diagram or scan) else classify(seen)
    else:
        kind = "diagram" if (force_diagram or scan) else classify(arr)

    jpeg = "/DCTDecode" in flt or "/JPXDecode" in flt
    if kind == "dark":
        return "dark-untouched"
    if kind == "photo":
        if dim > 0:
            arr = np.clip(arr.astype(np.float32) * (1.0 - dim), 0, 255).astype(np.uint8)
        knocked = alpha is None and knockout_white_border(arr, mapper.bg_rgb255)
        if knocked is not None and knocked is not False:
            _write_pil(xobj, Image.fromarray(knocked), jpeg=jpeg, quality=92)
            return "photo-bg-removed"
        if dim > 0:
            _write_pil(xobj, Image.fromarray(arr), jpeg=True, quality=92)
            return "photo-dimmed"
        if leave_photos:
            return "photo-untouched"
    if scan:
        arr = levels(arr)
    elif alpha is None:
        arr = normalize_paper(arr)
    out = mapper.map_image(arr)
    img = Image.fromarray(out)
    if gray_src:
        img = img.convert("L")
    _write_pil(xobj, img, jpeg=jpeg)
    return "diagram-mapped" if alpha is None else "diagram-alpha-mapped"


def normalize_paper(arr: np.ndarray) -> np.ndarray:
    """Diagrams pasted from old slides often sit on gray "paper" (e.g. #888).
    If one neutral, mid-to-light colour dominates, treat it as white so it
    becomes the page background instead of a muddy gray box."""
    s = arr[:: max(1, arr.shape[0] // 250), :: max(1, arr.shape[1] // 250)]
    q = ((s[..., 0] >> 3).astype(np.int32) << 10) | ((s[..., 1] >> 3).astype(np.int32) << 5) | (s[..., 2] >> 3)
    counts = np.bincount(q.ravel(), minlength=32768)
    top = int(counts.argmax())
    share = counts[top] / q.size
    sel = s[q == top].astype(np.float32)
    bg = sel.mean(axis=0)
    if share < 0.3 or bg.max() - bg.min() > 18 or not (100 <= bg.mean() <= 242):
        return arr
    out = arr.astype(np.float32) * (255.0 / np.maximum(bg, 1.0))
    return np.clip(out, 0, 255).astype(np.uint8)


def knockout_white_border(arr: np.ndarray, bg_rgb):
    """Logos/seals saved as JPEG on white: replace the white area that touches
    the image border with the page colour.  Returns new array or False."""
    h, w, _ = arr.shape
    mn = arr.min(axis=2)
    ring = np.concatenate([mn[:2].ravel(), mn[-2:].ravel(), mn[:, :2].ravel(), mn[:, -2:].ravel()])
    if (ring >= 228).mean() < 0.85 or h * w > 6_000_000:
        return False
    white = mn >= 225
    fill = np.zeros_like(white)
    fill[0, :], fill[-1, :], fill[:, 0], fill[:, -1] = white[0, :], white[-1, :], white[:, 0], white[:, -1]
    for _ in range(h + w):
        grown = fill.copy()
        grown[1:] |= fill[:-1]; grown[:-1] |= fill[1:]
        grown[:, 1:] |= fill[:, :-1]; grown[:, :-1] |= fill[:, 1:]
        grown &= white
        if (grown == fill).all():
            break
        fill = grown
    if fill.mean() < 0.05:
        return False
    # soften the anti-aliased halo one pixel outward
    halo = np.zeros_like(fill)
    halo[1:] |= fill[:-1]; halo[:-1] |= fill[1:]; halo[:, 1:] |= fill[:, :-1]; halo[:, :-1] |= fill[:, 1:]
    halo &= ~fill & (mn >= 170)
    out = arr.copy()
    bg = np.array(bg_rgb, np.uint8)
    out[fill] = bg
    t = ((mn[halo].astype(np.float32) - 170) / 85.0)[:, None]
    out[halo] = (arr[halo] * (1 - t) + bg * t).astype(np.uint8)
    return out
