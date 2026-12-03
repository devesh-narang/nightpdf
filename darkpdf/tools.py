"""The everyday PDF toolbox: Word, images, merge, split, compress, rotate,
protect/unlock, text.  Every function takes paths and an optional
progress(fraction, message) callback and returns the output path."""
from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile

import pikepdf
import pymupdf

_noop = lambda f, m: None


def soffice_path():
    for p in (os.environ.get("SOFFICE"), shutil.which("soffice"), shutil.which("libreoffice"),
              r"C:\Program Files\LibreOffice\program\soffice.exe", "/usr/bin/soffice",
              "/Applications/LibreOffice.app/Contents/MacOS/soffice"):
        if p and os.path.exists(p):
            return p
    return None


def parse_ranges(spec: str, n: int):
    """'1-3, 5, 8-' -> [[0,1,2],[4],[7..n-1]]  (1-based, inclusive)."""
    groups = []
    for part in re.split(r"[;,]", spec or ""):
        part = part.strip()
        if not part:
            continue
        m = re.fullmatch(r"(\d*)\s*-\s*(\d*)", part)
        if m:
            a = int(m.group(1) or 1)
            b = int(m.group(2) or n)
        elif part.isdigit():
            a = b = int(part)
        else:
            raise ValueError("Bad page range: %r" % part)
        a, b = max(1, a), min(n, b)
        if a <= b:
            groups.append(list(range(a - 1, b)))
    return groups


def _open(path, password=""):
    d = pymupdf.open(path)
    if d.needs_pass and not d.authenticate(password):
        raise PermissionError("Wrong or missing password")
    return d


# ----------------------------------------------------------------------------
def pdf_to_docx(src, dst, password="", progress=_noop):
    from pdf2docx import Converter
    progress(0.05, "Analysing layout")
    cv = Converter(src, password=password or None)
    try:
        cv.convert(dst, multi_processing=False)
    finally:
        cv.close()
    return dst


def office_to_pdf(src, dst, progress=_noop):
    exe = soffice_path()
    if not exe:
        raise RuntimeError("Office conversion needs LibreOffice on the server.")
    progress(0.1, "Converting with LibreOffice")
    with tempfile.TemporaryDirectory() as td:
        profile = "file:///" + os.path.join(td, "profile").replace("\\", "/").lstrip("/")
        subprocess.run([exe, "-env:UserInstallation=" + profile, "--headless", "--convert-to", "pdf",
                        "--outdir", td, src], check=True, timeout=300,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        out = [f for f in os.listdir(td) if f.lower().endswith(".pdf")]
        if not out:
            raise RuntimeError("LibreOffice produced no PDF")
        shutil.move(os.path.join(td, out[0]), dst)
    return dst


def pdf_to_images(src, dst_zip, fmt="png", dpi=150, password="", progress=_noop):
    d = _open(src, password)
    stem = os.path.splitext(os.path.basename(dst_zip))[0].replace("_images", "")
    with zipfile.ZipFile(dst_zip, "w", zipfile.ZIP_STORED) as z:
        for i, page in enumerate(d):
            progress(i / len(d), "Rendering page %d / %d" % (i + 1, len(d)))
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            data = pix.tobytes("png") if fmt == "png" else pix.tobytes("jpg", jpg_quality=88)
            z.writestr("%s_page%03d.%s" % (stem, i + 1, "png" if fmt == "png" else "jpg"), data)
    return dst_zip


def images_to_pdf(srcs, dst, page="fit", progress=_noop):
    out = pymupdf.open()
    a4 = pymupdf.paper_rect("a4")
    for i, s in enumerate(srcs):
        progress(i / len(srcs), "Adding image %d / %d" % (i + 1, len(srcs)))
        img = pymupdf.open(s)
        r = img[0].rect
        if page == "a4":
            pg = out.new_page(width=a4.width, height=a4.height)
            m = 28
            box = pymupdf.Rect(m, m, a4.width - m, a4.height - m)
            pg.insert_image(box, filename=s, keep_proportion=True)
        else:
            pg = out.new_page(width=r.width, height=r.height)
            pg.insert_image(pg.rect, filename=s)
    out.save(dst, garbage=3, deflate=True)
    return dst


def merge(srcs, dst, progress=_noop):
    out = pymupdf.open()
    for i, s in enumerate(srcs):
        progress(i / len(srcs), "Merging file %d / %d" % (i + 1, len(srcs)))
        with pymupdf.open(s) as d:
            out.insert_pdf(d)
    out.save(dst, garbage=3, deflate=True)
    return dst


def split(src, dst_zip, ranges="", password="", progress=_noop):
    d = _open(src, password)
    groups = parse_ranges(ranges, len(d)) if ranges.strip() else [[i] for i in range(len(d))]
    stem = os.path.splitext(os.path.basename(dst_zip))[0].replace("_split", "")
    with zipfile.ZipFile(dst_zip, "w", zipfile.ZIP_DEFLATED) as z:
        for k, g in enumerate(groups):
            progress(k / len(groups), "Writing part %d / %d" % (k + 1, len(groups)))
            part = pymupdf.open()
            part.insert_pdf(d, from_page=g[0], to_page=g[-1])
            name = "%s_p%d.pdf" % (stem, g[0] + 1) if len(g) == 1 else "%s_p%d-%d.pdf" % (stem, g[0] + 1, g[-1] + 1)
            z.writestr(name, part.tobytes(garbage=3, deflate=True))
    return dst_zip


def compress(src, dst, level="medium", password="", progress=_noop):
    target = {"low": (220, 160, 85), "medium": (150, 110, 70), "high": (110, 72, 55)}[level]
    d = _open(src, password)
    progress(0.1, "Recompressing images")
    try:
        d.rewrite_images(dpi_threshold=target[0], dpi_target=target[1], quality=target[2], lossy=True, lossless=True)
    except Exception:
        pass
    progress(0.7, "Optimising structure")
    try:
        d.subset_fonts()
    except Exception:
        pass
    buf = d.tobytes(garbage=4, deflate=True, deflate_images=True, deflate_fonts=True, clean=True)
    with pikepdf.open(io.BytesIO(buf)) as p:
        p.remove_unreferenced_resources()
        p.save(dst, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate,
               recompress_flate=True)
    if os.path.getsize(dst) >= os.path.getsize(src):
        shutil.copyfile(src, dst)          # never hand back a bigger file
    return dst


def rotate(src, dst, angle=90, pages="", password="", progress=_noop):
    d = _open(src, password)
    sel = sum(parse_ranges(pages, len(d)), []) if pages.strip() else range(len(d))
    for i in sel:
        d[i].set_rotation((d[i].rotation + int(angle)) % 360)
    d.save(dst, garbage=3, deflate=True)
    return dst


def protect(src, dst, password, progress=_noop):
    if not password:
        raise ValueError("Choose a password")
    with pikepdf.open(src) as p:
        p.save(dst, encryption=pikepdf.Encryption(user=password, owner=password + "-owner", R=6))
    return dst


def unlock(src, dst, password, progress=_noop):
    try:
        with pikepdf.open(src, password=password) as p:
            p.save(dst)
    except pikepdf.PasswordError:
        raise PermissionError("Wrong password") from None
    return dst


def pdf_to_text(src, dst, password="", progress=_noop):
    d = _open(src, password)
    with open(dst, "w", encoding="utf-8") as f:
        for i, page in enumerate(d):
            progress(i / len(d), "Extracting page %d / %d" % (i + 1, len(d)))
            f.write("\n\n===== Page %d =====\n\n" % (i + 1))
            f.write(page.get_text("text", sort=True))
    return dst


def remove_watermark(src, dst, ids="auto", password="", progress=_noop):
    from . import watermark as wm
    with pikepdf.open(src, password=password) as p:
        if ids == "auto":
            ids = [c.id for c in wm.scan(p) if c.auto]
        wm.remove(p, ids, progress)
        p.save(dst, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
    return dst
