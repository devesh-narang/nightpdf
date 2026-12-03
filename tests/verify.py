"""Completeness checks between tests/pdfs/*.pdf and tests/out/<tag>/*_dark.pdf:
page size, page count, selectable text (character multiset), links, outline,
file size ratio.   Usage: python tests/verify.py <tag>"""
import os
import sys
from collections import Counter

import pymupdf

HERE = os.path.dirname(os.path.abspath(__file__))
tag = sys.argv[1] if len(sys.argv) > 1 else "run"
ok_all = True
for fn in sorted(os.listdir(os.path.join(HERE, "pdfs"))):
    if not fn.endswith(".pdf"):
        continue
    a = pymupdf.open(os.path.join(HERE, "pdfs", fn))
    b = pymupdf.open(os.path.join(HERE, "out", tag, fn.replace(".pdf", "_dark.pdf")))
    problems = []
    if len(a) != len(b):
        problems.append("page count %d != %d" % (len(a), len(b)))
    for i in range(min(len(a), len(b))):
        if tuple(a[i].rect) != tuple(b[i].rect):
            problems.append("p%d size differs" % (i + 1))
        ca = Counter("".join(a[i].get_text().split()))
        cb = Counter("".join(b[i].get_text().split()))
        lost, extra = ca - cb, cb - ca
        if lost or extra:
            problems.append("p%d text lost=%s extra=%s" % (i + 1, dict(lost), dict(extra)))
        la, lb = len(a[i].get_links()), len(b[i].get_links())
        if la != lb:
            problems.append("p%d links %d -> %d" % (i + 1, la, lb))
    if len(a.get_toc()) != len(b.get_toc()):
        problems.append("outline %d -> %d" % (len(a.get_toc()), len(b.get_toc())))
    sa = os.path.getsize(os.path.join(HERE, "pdfs", fn))
    sb = os.path.getsize(os.path.join(HERE, "out", tag, fn.replace(".pdf", "_dark.pdf")))
    ratio = sb / sa
    if ratio > 4 and sb > 200_000 and tag != "raster":
        problems.append("size ratio %.1fx" % ratio)
    print("%-22s %s  size x%.2f  text chars %d -> %d" % (fn, "OK " if not problems else "BAD", ratio,
                                                         sum(len(p.get_text().replace(" ", "").replace("\n", "")) for p in a),
                                                         sum(len(p.get_text().replace(" ", "").replace("\n", "")) for p in b)))
    for p in problems:
        print("    -", p)
    ok_all &= not problems
sys.exit(0 if ok_all else 1)
