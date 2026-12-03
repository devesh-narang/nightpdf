"""Convert every test PDF and render before/after PNGs.
Usage: python tests/run_all.py [--no-code] [--raster] [tag]"""
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from darkpdf import Options, convert  # noqa: E402
from render_compare import compare  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
args = [a for a in sys.argv[1:] if not a.startswith("--")]
tag = args[0] if args else "run"
opts = Options(highlight_code="--no-code" not in sys.argv, force_raster="--raster" in sys.argv)
out_dir = os.path.join(HERE, "out", tag)
os.makedirs(out_dir, exist_ok=True)
pdfs = os.path.join(HERE, "pdfs")
for fn in sorted(os.listdir(pdfs)):
    if not fn.endswith(".pdf"):
        continue
    src = os.path.join(pdfs, fn)
    dst = os.path.join(out_dir, fn.replace(".pdf", "_dark.pdf"))
    t = time.time()
    rep = convert(src, dst, opts)
    png = compare(src, dst, os.path.join(out_dir, fn.replace(".pdf", ".png")))
    print("%-22s %5.1fs  %7d -> %7d bytes  code=%d inline=%d langs=%s imgs=%s raster=%s warn=%s" % (
        fn, time.time() - t, rep.input_bytes, rep.output_bytes, rep.code_blocks, rep.inline_spans,
        rep.languages, rep.images, rep.raster_pages, rep.warnings[:2]))
