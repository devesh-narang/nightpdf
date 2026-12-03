"""Render before/after PNG side-by-sides.
Usage: python tests/render_compare.py <before.pdf> <after.pdf> <out.png> [page] [dpi]"""
import sys

import pymupdf
from PIL import Image


def render(path, page=0, dpi=100):
    with pymupdf.open(path) as d:
        pix = d[page].get_pixmap(dpi=dpi, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def compare(before, after, out, page=0, dpi=100):
    a, b = render(before, page, dpi), render(after, page, dpi)
    im = Image.new("RGB", (a.width + b.width + 12, max(a.height, b.height)), (90, 90, 90))
    im.paste(a, (0, 0)); im.paste(b, (a.width + 12, 0))
    im.save(out)
    return out


if __name__ == "__main__":
    compare(sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]) if len(sys.argv) > 4 else 0,
            int(sys.argv[5]) if len(sys.argv) > 5 else 100)
