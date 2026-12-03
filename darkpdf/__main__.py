"""CLI:  python -m darkpdf input.pdf [more.pdf ...] [options]"""
import argparse
import os
import sys

from . import Options, PasswordRequired, convert
from .themes import PRESETS


def main(argv=None):
    ap = argparse.ArgumentParser(prog="darkpdf", description="Convert PDFs to dark mode with syntax-highlighted code.")
    ap.add_argument("inputs", nargs="+")
    ap.add_argument("-o", "--outdir", help="output folder (default: next to each input)")
    ap.add_argument("--theme", default="Custom default (Devesh)", choices=list(PRESETS))
    ap.add_argument("--bg", help="page background, e.g. #1E1E1E")
    ap.add_argument("--fg", help="text colour, e.g. #D4D4D4")
    ap.add_argument("--no-code", action="store_true", help="skip code highlighting")
    ap.add_argument("--lang", default="auto", choices=["auto", "c", "cpp", "java", "python", "javascript", "pseudocode"])
    ap.add_argument("--no-photo-protect", action="store_true", help="transform photos too")
    ap.add_argument("--dim-photos", type=float, default=0.0, help="0..0.5")
    ap.add_argument("--pages", help="page range like 3-17")
    ap.add_argument("--password", default="")
    ap.add_argument("--raster", action="store_true", help="rasterise every page (fallback)")
    ap.add_argument("--dpi", type=int, default=200)
    ap.add_argument("--ocr", action="store_true")
    a = ap.parse_args(argv)

    pr = None
    if a.pages:
        lo, _, hi = a.pages.partition("-")
        pr = (int(lo), int(hi or lo))
    opts = Options(theme=PRESETS[a.theme], page_bg=a.bg, fg=a.fg, highlight_code=not a.no_code, language=a.lang,
                   leave_photos=not a.no_photo_protect, dim_photos=a.dim_photos, page_range=pr, password=a.password,
                   force_raster=a.raster, raster_dpi=a.dpi, ocr=a.ocr)
    rc = 0
    for path in a.inputs:
        out = os.path.join(a.outdir or os.path.dirname(os.path.abspath(path)),
                           os.path.splitext(os.path.basename(path))[0] + "_dark.pdf")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        last = [-1]

        def cb(f, msg):
            pct = int(f * 100)
            if pct != last[0] and sys.stderr.isatty():
                last[0] = pct
                print("\r%s: %3d%% %s" % (os.path.basename(path), pct, msg[:40].ljust(40)), end="", file=sys.stderr)

        try:
            rep = convert(path, out, opts, cb)
        except PasswordRequired:
            print("\n%s: password required (use --password)" % path, file=sys.stderr)
            rc = 1
            continue
        print("\n%s -> %s  (%d pages, %d code blocks, %d inline, %.1fx size)" % (
            path, out, rep.pages, rep.code_blocks, rep.inline_spans, rep.output_bytes / max(1, rep.input_bytes)))
        for w in rep.warnings:
            print("  warning:", w)
    return rc


if __name__ == "__main__":
    sys.exit(main())
