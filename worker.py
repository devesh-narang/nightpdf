"""Work that runs inside the process pool (PyMuPDF is not thread-safe, and a
separate process also keeps a runaway PDF from taking the web server down)."""
from __future__ import annotations

import base64
import json
import os
import shutil
import tempfile
import time
import zipfile

import pikepdf
import pymupdf

from darkpdf import Options, convert
from darkpdf import tools, watermark
from darkpdf.themes import PRESETS

pymupdf.TOOLS.mupdf_display_errors(False)


def _writer(path):
    last = [0.0]

    def cb(frac, msg):
        now = time.time()
        if now - last[0] < 0.2 and frac < 1:
            return
        last[0] = now
        tmp = path + ".tmp"
        # Progress is best-effort: on Windows the rename fails while the server
        # is reading the file, so retry briefly and otherwise skip this update.
        for _ in range(5):
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump({"progress": round(float(frac), 4), "message": msg}, f)
                os.replace(tmp, path)
                return
            except OSError:
                time.sleep(0.02)
    return cb


def inspect(path):
    info = {"pages": 0, "encrypted": False}
    try:
        with pymupdf.open(path) as d:
            info["encrypted"] = bool(d.needs_pass)
            info["pages"] = 0 if d.needs_pass else len(d)
    except Exception as e:
        info["error"] = str(e)
    return info


def check_password(path, pw):
    with pymupdf.open(path) as d:
        if d.needs_pass and not d.authenticate(pw or ""):
            return {"ok": False}
        return {"ok": True, "pages": len(d)}


def _decrypted(path, pw, workdir):
    """Return a path to an unencrypted copy if needed."""
    try:
        with pikepdf.open(path) as p:
            return path
    except pikepdf.PasswordError:
        pass
    out = os.path.join(workdir, "dec_" + os.path.basename(path))
    try:
        with pikepdf.open(path, password=pw or "") as p:
            p.save(out)
    except pikepdf.PasswordError:
        raise PermissionError("Wrong or missing password for one of the files") from None
    return out


def dark_options(o: dict) -> Options:
    theme = PRESETS.get(o.get("theme"), next(iter(PRESETS.values())))
    pr = None
    if o.get("pages"):
        rng = tools.parse_ranges(o["pages"], 10 ** 6)
        if rng:
            pr = (rng[0][0] + 1, rng[-1][-1] + 1)
    wm = o.get("watermarks")
    return Options(theme=theme, page_bg=o.get("bg") or None, fg=o.get("fg") or None,
                   highlight_code=bool(o.get("highlight", True)), language=o.get("language", "auto"),
                   leave_photos=bool(o.get("leave_photos", True)), dim_photos=float(o.get("dim", 0)) / 100.0,
                   page_range=pr, force_raster=bool(o.get("raster", False)), raster_dpi=int(o.get("dpi", 200)),
                   watermarks=wm if wm else None)


def _png(d, i, dpi):
    pg = d[i]
    zoom = dpi / 72
    # keep previews light: cap the long side at ~1400 px
    zoom = min(zoom, 1400 / max(pg.rect.width, pg.rect.height))
    return base64.b64encode(pg.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")).decode()


def preview(path, page, tool, options, password=""):
    with tempfile.TemporaryDirectory() as td:
        src = _decrypted(path, password, td)
        with pymupdf.open(src) as d:
            n = len(d)
            page = max(0, min(page, n - 1))
            before = _png(d, page, 110)
        out = os.path.join(td, "out.pdf")
        if tool == "watermark":
            with pikepdf.open(src) as p:
                del p.pages[page + 1:]
                del p.pages[:page]
                ids = options.get("ids", "auto")
                if ids == "auto":
                    ids = [c.id for c in watermark.scan(pikepdf.open(src)) if c.auto]
                watermark.remove(p, ids)
                p.save(out)
            report = {}
        else:
            o = dark_options(options)
            o.page_range = (page + 1, page + 1)
            rep = convert(src, out, o)
            report = {"code_blocks": rep.code_blocks, "inline": rep.inline_spans, "languages": rep.languages,
                      "images": rep.images}
        with pymupdf.open(out) as d:
            after = _png(d, 0, 110)
    return {"before": before, "after": after, "pages": n, "page": page, "report": report}


def scan_watermarks(path, password=""):
    with tempfile.TemporaryDirectory() as td:
        src = _decrypted(path, password, td)
        with pikepdf.open(src) as p:
            return [c.as_dict() for c in watermark.scan(p)]


# ----------------------------------------------------------------------------
def _stem(name):
    s = os.path.splitext(os.path.basename(name))[0]
    return "".join(c if c.isalnum() or c in " -_.()" else "_" for c in s).strip() or "file"


def run_job(job_dir, tool, inputs, options):
    """inputs: list of (path, original_name, password). Returns result dict."""
    prog = _writer(os.path.join(job_dir, "progress.json"))
    work = os.path.join(job_dir, "work")
    os.makedirs(work, exist_ok=True)
    n = len(inputs)
    outs = []
    report = {}

    def sub(i):
        return lambda f, m: prog((i + max(0.0, min(1.0, f))) / n, m if n == 1 else "File %d/%d: %s" % (i + 1, n, m))

    try:
        if tool in ("merge", "img2pdf"):
            paths = [p if tool == "img2pdf" else _decrypted(p, pw, work) for p, _, pw in inputs]
            name = ("merged.pdf" if tool == "merge" else _stem(inputs[0][1]) + ".pdf")
            out = os.path.join(job_dir, name)
            if tool == "merge":
                tools.merge(paths, out, progress=prog)
            else:
                tools.images_to_pdf(paths, out, page=options.get("page", "fit"), progress=prog)
            outs.append(out)
        else:
            for i, (path, oname, pw) in enumerate(inputs):
                cb = sub(i)
                st = _stem(oname)
                if tool == "office2pdf":
                    out = tools.office_to_pdf(path, os.path.join(job_dir, st + ".pdf"), progress=cb)
                elif tool == "unlock":
                    out = tools.unlock(path, os.path.join(job_dir, st + "_unlocked.pdf"), pw or options.get("password", ""))
                else:
                    src = _decrypted(path, pw, work)
                    if tool == "dark":
                        out = os.path.join(job_dir, st + "_dark.pdf")
                        rep = convert(src, out, dark_options(options), cb)
                        report[oname] = {"pages": rep.pages, "code_blocks": rep.code_blocks, "inline": rep.inline_spans,
                                         "languages": rep.languages, "warnings": rep.warnings[:8]}
                    elif tool == "watermark":
                        out = tools.remove_watermark(src, os.path.join(job_dir, st + "_clean.pdf"),
                                                     options.get("ids", "auto") if n == 1 else "auto", progress=cb)
                    elif tool == "pdf2word":
                        out = tools.pdf_to_docx(src, os.path.join(job_dir, st + ".docx"), progress=cb)
                    elif tool == "pdf2img":
                        fmt = "jpg" if options.get("format") == "jpg" else "png"
                        out = tools.pdf_to_images(src, os.path.join(job_dir, st + "_images.zip"), fmt,
                                                  int(options.get("dpi", 150)), progress=cb)
                    elif tool == "split":
                        out = tools.split(src, os.path.join(job_dir, st + "_split.zip"), options.get("ranges", ""), progress=cb)
                    elif tool == "compress":
                        out = tools.compress(src, os.path.join(job_dir, st + "_compressed.pdf"),
                                             options.get("level", "medium"), progress=cb)
                        report[oname] = {"before": os.path.getsize(path), "after": os.path.getsize(out)}
                    elif tool == "rotate":
                        out = tools.rotate(src, os.path.join(job_dir, st + "_rotated.pdf"),
                                           int(options.get("angle", 90)), options.get("pages", ""), progress=cb)
                    elif tool == "protect":
                        out = tools.protect(src, os.path.join(job_dir, st + "_protected.pdf"), options.get("new_password", ""))
                    elif tool == "pdf2text":
                        out = tools.pdf_to_text(src, os.path.join(job_dir, st + ".txt"), progress=cb)
                    else:
                        raise ValueError("Unknown tool")
                outs.append(out)
        if len(outs) == 1:
            final = outs[0]
        else:
            final = os.path.join(job_dir, {"dark": "dark_pdfs", "watermark": "clean_pdfs"}.get(tool, tool + "_results") + ".zip")
            with zipfile.ZipFile(final, "w", zipfile.ZIP_DEFLATED) as z:
                for o in outs:
                    z.write(o, os.path.basename(o))
        shutil.rmtree(work, ignore_errors=True)
        prog(1.0, "Done")
        return {"path": final, "name": os.path.basename(final), "size": os.path.getsize(final), "report": report}
    except Exception as e:
        shutil.rmtree(work, ignore_errors=True)
        raise RuntimeError(str(e) or e.__class__.__name__) from None
