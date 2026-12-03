"""Conversion pipeline.

Stage 1 (pikepdf): rewrite colours in every page / form / pattern, transform
raster diagrams, draw the page background.  Stage 2 (PyMuPDF): detect code,
remove its glyphs and redraw it syntax-highlighted.  Optional raster
fallback for pages that cannot be rewritten.
"""
from __future__ import annotations

import io
import os
import tempfile
from dataclasses import dataclass, field
from typing import Callable, Optional

import pikepdf

from .color import DarkMapper
from .content import Rewriter
from .themes import DEFAULT, PRESETS, Theme


class PasswordRequired(Exception):
    pass


@dataclass
class Options:
    theme: Theme = DEFAULT
    page_bg: Optional[str] = None      # None -> theme.page_bg
    fg: Optional[str] = None           # None -> theme.fg
    highlight_code: bool = True
    language: str = "auto"             # auto|c|cpp|java|python|javascript|pseudocode
    leave_photos: bool = True
    dim_photos: float = 0.0            # 0..0.5, only applies to untouched photos
    page_range: Optional[tuple] = None  # (first, last) 1-based inclusive, or None
    password: str = ""
    force_raster: bool = False         # rasterise every page (fallback mode)
    raster_dpi: int = 200
    ocr: bool = False                  # needs Tesseract; only for the raster path
    chunk: int = 50
    watermarks: object = None          # None | "auto" | list of candidate ids from watermark.scan()

    @property
    def bg(self): return self.page_bg or self.theme.page_bg
    @property
    def text(self): return self.fg or self.theme.fg


@dataclass
class Report:
    pages: int = 0
    code_blocks: int = 0
    inline_spans: int = 0
    languages: dict = field(default_factory=dict)
    images: dict = field(default_factory=dict)
    raster_pages: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    input_bytes: int = 0
    output_bytes: int = 0


def open_pdf(src, password="") -> pikepdf.Pdf:
    try:
        return pikepdf.open(src, password=password)
    except pikepdf.PasswordError:
        raise PasswordRequired("This PDF is password-protected.") from None


def is_encrypted(src) -> bool:
    try:
        with pikepdf.open(src):
            return False
    except pikepdf.PasswordError:
        return True


def convert(src, dst, opts: Options = Options(), progress: Callable[[float, str], None] = None) -> Report:
    """Convert `src` (path or bytes) to a dark PDF at `dst` (path)."""
    progress = progress or (lambda f, m: None)
    rep = Report()
    if isinstance(src, (bytes, bytearray)):
        rep.input_bytes = len(src)
        src = io.BytesIO(src)
    else:
        rep.input_bytes = os.path.getsize(src)

    pdf = open_pdf(src, opts.password)
    n_all = len(pdf.pages)
    first, last = (1, n_all) if not opts.page_range else (max(1, opts.page_range[0]), min(n_all, opts.page_range[1]))
    if (first, last) != (1, n_all):
        for i in range(n_all - 1, -1, -1):
            if not (first - 1 <= i <= last - 1):
                del pdf.pages[i]
        rep.warnings.append("Page range %d-%d: output contains only those pages." % (first, last))
    rep.pages = len(pdf.pages)

    if opts.watermarks:
        from . import watermark as wm
        ids = opts.watermarks
        if ids == "auto":
            ids = [c.id for c in wm.scan(pdf) if c.auto]
        if ids:
            n = wm.remove(pdf, ids)
            rep.warnings.append("Removed %d watermark object(s)." % n)

    mapper = DarkMapper(bg=opts.bg, fg=opts.text)
    rw = Rewriter(pdf, mapper, leave_photos=opts.leave_photos, dim_photos=opts.dim_photos,
                  log=lambda s: rep.warnings.append(s))
    failed = []
    for i, page in enumerate(pdf.pages):
        progress(0.45 * i / max(1, rep.pages), "Recolouring page %d / %d" % (i + 1, rep.pages))
        if opts.force_raster:
            failed.append(i)
            continue
        try:
            rw.rewrite_page(page, opts.bg, opts.text)
        except Exception as e:
            rep.warnings.append("page %d: colour rewrite failed (%r) -> raster fallback" % (i + 1, e))
            failed.append(i)
    rep.images = rw.stats["images"]
    rep.raster_pages = list(failed)

    tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    tmp.close()
    try:
        pdf.save(tmp.name, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
        pdf.close()
        need_stage2 = opts.highlight_code or failed
        if need_stage2:
            from .render import stage2
            stage2(tmp.name, dst, opts, mapper, rep, failed, progress)
        else:
            _final_save(tmp.name, dst)
    finally:
        try:
            os.unlink(tmp.name)
        except OSError:
            pass
    rep.output_bytes = os.path.getsize(dst)
    progress(1.0, "Done")
    return rep


def _final_save(path_in, path_out):
    with pikepdf.open(path_in) as p:
        p.save(path_out, compress_streams=True, object_stream_mode=pikepdf.ObjectStreamMode.generate)
