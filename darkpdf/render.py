"""Stage 2: syntax-highlight code with PyMuPDF; raster fallback pages."""
from __future__ import annotations

import os
import re
import statistics

import numpy as np
import pymupdf

from .code_detect import Region, detect
from .color import hex_to_rgb
from .highlight import detect_language, tokenize
from .themes import Theme

FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fonts")
_NUM_RE = re.compile(r"^([ \t]*)(\d{1,3})[.:)]?(?=[ \t]|$)", re.M)
MONO_ADV = 1233 / 2048          # DejaVu Sans Mono advance, em


class Fonts:
    def __init__(self):
        L = lambda n: pymupdf.Font(fontfile=os.path.join(FONT_DIR, n))
        self.mono, self.mono_i = L("DejaVuSansMono.ttf"), L("DejaVuSansMono-Oblique.ttf")
        self.sans, self.sans_i = L("DejaVuSans.ttf"), L("DejaVuSans-Oblique.ttf")
        self.serif = L("DejaVuSerif.ttf")
        self.sans_b, self.serif_b, self.mono_b = L("DejaVuSans-Bold.ttf"), L("DejaVuSerif-Bold.ttf"), L("DejaVuSansMono-Bold.ttf")

    def chain(self, mono: bool, serif: bool, italic: bool, bold: bool = False):
        if bold and not italic:
            if mono:
                return [self.mono_b, self.sans_b, self.serif_b]
            return ([self.serif_b, self.sans_b, self.mono_b] if serif else [self.sans_b, self.serif_b, self.mono_b])
        if mono:
            return [self.mono_i if italic else self.mono, self.sans_i if italic else self.sans, self.serif]
        if serif:
            return [self.serif, self.sans, self.mono]
        return [self.sans_i if italic else self.sans, self.serif, self.mono]


def _rgb(h):
    return hex_to_rgb(h)


def kinds_for(reg: Region, forced: str, rep=None):
    """Per-char kinds for a region (line numbers + language-aware tokens)."""
    text = reg.text
    stripped = text
    nums = []
    if reg.lineno_end:
        for m in _NUM_RE.finditer(text):
            nums.append((m.start(2), m.end()))
        chars = list(text)
        for s, e in nums:
            for i in range(s, e):
                chars[i] = " "
        stripped = "".join(chars)
    lang = forced if forced != "auto" else detect_language(stripped)
    kinds = tokenize(stripped, lang)
    for s, e in nums:
        for i in range(s, e):
            kinds[i] = "lineno"
    return lang, kinds


def _color_for(kind: str, theme: Theme):
    if kind.startswith("bracket"):
        return _rgb(theme.brackets[int(kind[-1])])
    if kind in ("name",):
        kind = "variable"
    if kind in ("punct",):
        kind = "operator"
    try:
        return _rgb(theme.color(kind))
    except KeyError:
        return _rgb(theme.fg)


class Painter:
    """Collects coloured text runs per page, then writes them."""

    def __init__(self, page, fonts: Fonts, theme: Theme):
        self.page, self.f, self.theme = page, fonts, theme
        self.writers: dict = {}
        self.runs = 0

    def _tw(self, color):
        tw = self.writers.get(color)
        if tw is None:
            tw = self.writers[color] = pymupdf.TextWriter(self.page.rect)
        return tw

    def draw_chars(self, chars, kinds_for_chars, *, mono_adv: float, base_mono: bool):
        """chars: list[Ch]; kinds_for_chars: parallel list of kind strings."""
        i, n = 0, len(chars)
        while i < n:
            c = chars[i]
            if not c.c.strip():
                i += 1
                continue
            k = kinds_for_chars[i]
            italic = k == "comment" and self.theme.comment_italic
            j = i
            while j < n and chars[j].c.strip() and kinds_for_chars[j] == k and abs(chars[j].oy - c.oy) < 0.5 \
                    and (j == i or chars[j].ox - chars[j - 1].x1 < 0.8 * c.size):
                j += 1
            self._token(chars[i:j], k, italic, mono_adv, base_mono)
            i = j

    def _token(self, tok, kind, italic, mono_adv, base_mono):
        color = _color_for(kind, self.theme)
        size = tok[0].size
        use_mono = base_mono and tok[0].mono if base_mono else tok[0].mono
        chain = self.f.chain(base_mono or tok[0].mono, tok[0].serif, italic, tok[0].bold)
        # split into runs that the chosen font can render
        runs, cur, cur_font = [], [], None
        for ch in tok:
            font = next((f for f in chain if f.has_glyph(ord(ch.c[0]))), None)
            if font is None:
                font = chain[0]
            if font is not cur_font and cur:
                runs.append((cur_font, cur))
                cur = []
            cur_font = font
            cur.append(ch)
        if cur:
            runs.append((cur_font, cur))
        tw = self._tw(color)
        for font, chs in runs:
            text = "".join(c.c for c in chs)
            if base_mono and font is chain[0] and mono_adv:
                fs = size * min(1.08, max(0.92, (mono_adv / MONO_ADV) / size))
                fs = min(max(mono_adv / MONO_ADV, size * 0.9), size * 1.1)
                self._anchored(tw, chs, text, font, fs)
            else:
                width = chs[-1].x1 - chs[0].ox
                nat = font.text_length(text, size)
                fs = size
                if nat > 0 and width > 0:
                    fs = size * min(1.08, max(0.72, width / nat))
                tw.append((chs[0].ox, chs[0].oy), text, font=font, fontsize=fs)
                self.runs += 1

    def _anchored(self, tw, chs, text, font, fs):
        """Mono text: place groups so that drift never exceeds ~0.3pt."""
        start = 0
        for k in range(1, len(chs) + 1):
            if k == len(chs) or abs(chs[k].ox - (chs[start].ox + font.text_length(text[start:k], fs))) > 0.3:
                tw.append((chs[start].ox, chs[start].oy), text[start:k], font=font, fontsize=fs)
                self.runs += 1
                start = k

    def flush(self):
        for color, tw in self.writers.items():
            tw.write_text(self.page, color=color)


def _links(page):
    try:
        return page.get_links()
    except Exception:
        return []


def process_page(page, fonts: Fonts, opts, rep):
    theme: Theme = opts.theme
    regions, inlines = detect(page, opts.language)
    if not regions and not inlines:
        return
    links = _links(page)
    before_words = len(page.get_text("words"))

    # 1. remove original glyphs of code (text only; images and vector art untouched)
    n_red = 0
    for reg in regions:
        for l in reg.lines:
            r = pymupdf.Rect(l.x0, l.oy - 0.72 * l.size, l.x1, l.oy + 0.2 * l.size)
            r = pymupdf.Rect(r.x0 + 0.05, r.y0, r.x1 - 0.05, r.y1)
            page.add_redact_annot(r, fill=False)
            n_red += 1
    for ins in inlines:
        c0 = ins.chars[0]
        r = pymupdf.Rect(ins.rect.x0 + 0.1 * c0.size, c0.oy - 0.72 * c0.size, ins.rect.x1 - 0.1 * c0.size, c0.oy + 0.2 * c0.size)
        page.add_redact_annot(r, fill=False)
        n_red += 1
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE, graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    # restore link annotations if redaction dropped any
    have = {tuple(round(v) for v in l["from"]) for l in _links(page)}
    for l in links:
        if tuple(round(v) for v in l["from"]) not in have:
            try:
                page.insert_link(l)
            except Exception:
                pass

    # 2. panels
    shape = page.new_shape()
    for reg in regions:
        p = reg.panel
        rad = min(0.5, 5.0 / max(1.0, min(p.width, p.height)))
        shape.draw_rect(p, radius=rad)
        shape.finish(color=_rgb(theme.code_border), fill=_rgb(theme.code_bg), width=0.6)
    for ins in inlines:
        c = ins.chars[0]
        r = pymupdf.Rect(ins.rect.x0 - 1.4, c.oy - 0.86 * c.size, ins.rect.x1 + 1.4, c.oy + 0.28 * c.size)
        shape.draw_rect(r, radius=min(0.5, 2.5 / max(1.0, min(r.width, r.height))))
        shape.finish(color=None, fill=_rgb(theme.chip_bg), width=0)
    shape.commit(overlay=True)

    # 3. coloured text
    painter = Painter(page, fonts, theme)
    page_lang = None
    for reg in regions:
        lang, kinds = kinds_for(reg, opts.language)
        reg.lang = lang
        page_lang = page_lang or lang
        rep.languages[lang] = rep.languages.get(lang, 0) + 1
        rep.code_blocks += 1
        chars, ks = [], []
        for ch, k in zip(reg.pos, kinds):
            if ch is not None:
                chars.append(ch)
                ks.append(k)
        # per line so tokens never span lines
        by_line: dict = {}
        for ch, k in zip(chars, ks):
            by_line.setdefault(round(ch.oy, 1), []).append((ch, k))
        for items in by_line.values():
            items.sort(key=lambda t: t[0].ox)
            painter.draw_chars([t[0] for t in items], [t[1] for t in items], mono_adv=reg.adv or 0.0,
                               base_mono=reg.mono)
    for ins in inlines:
        lang = page_lang or (opts.language if opts.language != "auto" else "cpp")
        if lang == "pseudocode":
            lang = "cpp"
        kinds = tokenize(ins.text, lang)
        chars = [c for c in ins.pos if c is not None]
        ks = [k for c, k in zip(ins.pos, kinds) if c is not None]
        rep.inline_spans += 1
        advs = [b.ox - a.ox for a, b in zip(chars, chars[1:]) if 0 < b.ox - a.ox < a.size]
        painter.draw_chars(chars, ks, mono_adv=statistics.median(advs) if advs else 0.0, base_mono=True)
    painter.flush()

    after_words = len(page.get_text("words"))
    if after_words < before_words * 0.97 - 1:
        rep.warnings.append("page %d: text count changed %d -> %d" % (page.number + 1, before_words, after_words))


# ----------------------------------------------------------------------------
def rasterize_page(doc, pno, mapper, opts, rep):
    """Fallback: render page, apply the colour transform, replace the page."""
    page = doc[pno]
    rect = page.rect
    words = page.get_text("words")
    links = _links(page)
    pix = page.get_pixmap(dpi=opts.raster_dpi, alpha=False)
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    from .images import classify
    out = mapper.map_image(np.ascontiguousarray(arr))
    from PIL import Image
    import io
    buf = io.BytesIO()
    Image.fromarray(out).save(buf, "JPEG", quality=88, optimize=True)
    new = doc.new_page(pno=pno + 1, width=rect.width, height=rect.height)
    new.insert_image(new.rect, stream=buf.getvalue())
    text_ok = bool(words)
    if text_ok:
        # invisible (render mode 3) text layer in a Unicode font, so search/copy keep working
        new.insert_font(fontname="dvs", fontfile=os.path.join(FONT_DIR, "DejaVuSans.ttf"))
        for w in words:
            x0, y0, x1, y1 = w[:4]
            fs = max(2.0, (y1 - y0) * 0.8)
            try:
                new.insert_text((x0, y1 - 0.2 * (y1 - y0)), w[4], fontsize=fs, fontname="dvs", render_mode=3)
            except Exception:
                pass
    elif opts.ocr:
        try:
            ocr_pdf = pymupdf.open("pdf", pix.pdfocr_tobytes(language="eng"))
            tmp = pymupdf.open()
            tmp.insert_pdf(ocr_pdf)
            new.show_pdf_page(new.rect, tmp, 0)
        except Exception as e:
            rep.warnings.append("OCR unavailable (%s); page %d left without text layer" % (e, pno + 1))
    for l in links:
        try:
            new.insert_link(l)
        except Exception:
            pass
    doc.delete_page(pno)


def stage2(path_in, dst, opts, mapper, rep, raster_pages, progress):
    doc = pymupdf.open(path_in)
    fonts = Fonts()
    n = len(doc)
    rset = set(raster_pages)
    for pno in range(n):
        progress(0.45 + 0.5 * pno / max(1, n), "Highlighting code, page %d / %d" % (pno + 1, n))
        if pno in rset:
            try:
                rasterize_page(doc, pno, mapper, opts, rep)
                rep.warnings.append("page %d rasterised" % (pno + 1))
            except Exception as e:
                rep.warnings.append("page %d raster failed: %r" % (pno + 1, e))
            continue
        if opts.highlight_code:
            try:
                process_page(doc[pno], fonts, opts, rep)
            except Exception as e:
                import traceback
                rep.warnings.append("page %d code highlight skipped: %r %s" % (pno + 1, e, traceback.format_exc(limit=2)))
    try:
        doc.subset_fonts()
    except Exception:
        pass
    doc.save(dst, garbage=3, deflate=True, deflate_fonts=True)
    doc.close()
