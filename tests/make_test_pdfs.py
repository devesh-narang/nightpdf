"""Generate the test corpus: pseudocode, C++/Java/Python code, diagram, table,
photo, scanned page.  Run:  python tests/make_test_pdfs.py"""
import io
import math
import os
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.colors import Color, HexColor, black, white
from reportlab.lib.pagesizes import letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, "..", "fonts")
OUT = os.path.join(HERE, "pdfs")
os.makedirs(OUT, exist_ok=True)
pdfmetrics.registerFont(TTFont("DVSerif", os.path.join(FONTS, "DejaVuSerif.ttf")))
pdfmetrics.registerFont(TTFont("DVSerif-Bold", os.path.join(FONTS, "DejaVuSerif-Bold.ttf")))
pdfmetrics.registerFont(TTFont("DVSans", os.path.join(FONTS, "DejaVuSans.ttf")))
W, H = letter


def hdr(c, title, sub=None):
    c.setFont("DVSerif-Bold", 17)
    c.drawString(60, H - 70, title)
    if sub:
        c.setFont("DVSerif", 10)
        c.drawString(60, H - 88, sub)


def para(c, x, y, lines, font="DVSerif", size=10.5, lead=15):
    c.setFont(font, size)
    for ln in lines:
        c.drawString(x, y, ln)
        y -= lead
    return y


# ----------------------------------------------------------------- CLRS pseudo
def clrs():
    c = canvas.Canvas(os.path.join(OUT, "clrs_pseudocode.pdf"), pagesize=letter)
    c.setTitle("CLRS style pseudocode")
    c.bookmarkPage("p1"); c.addOutlineEntry("2.3 Designing algorithms", "p1", 0)
    hdr(c, "2.3  Designing algorithms", "Introduction to Algorithms, merge sort")
    y = para(c, 60, H - 120, [
        "The divide-and-conquer approach splits the problem into subproblems. The procedure",
        "MERGE(A, p, q, r) merges two sorted subarrays. Its running time is Θ(n), and the",
        "recurrence T(n) = 2T(n/2) + Θ(n) solves to Θ(n lg n) ≤ ∞.",
    ])
    c.setFillColor(HexColor("#1a0dab")); c.drawString(60, y - 4, "https://example.com/clrs (blue hyperlink)")
    c.linkURL("https://example.com/clrs", (58, y - 8, 290, y + 8), relative=0)
    c.setFillColor(black)

    def alg(y0, title, lines):
        c.setFont("DVSerif-Bold", 11)
        c.drawString(60, y0, title)
        y1 = y0 - 17
        for i, ln in enumerate(lines, 1):
            indent = (len(ln) - len(ln.lstrip(" "))) // 4
            c.setFont("DVSerif", 10); c.setFillColor(HexColor("#555555"))
            c.drawRightString(72, y1, str(i))
            c.setFillColor(black)
            c.drawString(84 + indent * 18, y1, ln.strip())
            y1 -= 15
        return y1 - 10

    y = alg(y - 40, "MERGE-SORT(A, p, r)", [
        "if p < r", "    q ← ⌊(p + r)/2⌋", "    MERGE-SORT(A, p, q)",
        "    MERGE-SORT(A, q + 1, r)", "    MERGE(A, p, q, r)"])
    y = alg(y - 6, "MERGE(A, p, q, r)", [
        "n1 ← q - p + 1", "n2 ← r - q", "let L[1 .. n1 + 1] and R[1 .. n2 + 1] be new arrays",
        "for i ← 1 to n1", "    L[i] ← A[p + i - 1]  ▷ copy left half",
        "for j ← 1 to n2", "    R[j] ← A[q + j]", "L[n1 + 1] ← ∞", "R[n2 + 1] ← ∞",
        "i ← 1", "j ← 1", "for k ← p to r", "    if L[i] ≤ R[j]",
        "        A[k] ← L[i]", "        i ← i + 1", "    else A[k] ← R[j]", "        j ← j + 1"])
    y = alg(y - 6, "PARTITION(A, p, r)", [
        "x := A[r]", "i := p - 1", "while j < r do", "    if A[j] ≤ x then", "        i := i + 1",
        "return i + 1"])
    para(c, 60, y - 10, ["Loop invariant: at the start of each iteration, A[p..i] ≤ x. The text below is normal prose",
                         "that must remain plain (not highlighted) even though it mentions return and while."])
    c.showPage(); c.save()


# ------------------------------------------------------------------- C++ etc.
def code_pdf():
    c = canvas.Canvas(os.path.join(OUT, "cpp_dsa.pdf"), pagesize=letter)
    c.setTitle("C++ DSA notes")
    c.setFont("Helvetica-Bold", 18); c.drawString(60, H - 70, "Linked List: Reverse in place")
    c.setFont("Helvetica", 11)
    c.drawString(60, H - 95, "To reverse a list we walk it once. For an array, use ")
    x = 60 + c.stringWidth("To reverse a list we walk it once. For an array, use ", "Helvetica", 11)
    c.setFont("Courier", 10.5); c.drawString(x, H - 95, "arr[i]")
    x2 = x + c.stringWidth("arr[i]", "Courier", 10.5)
    c.setFont("Helvetica", 11); c.drawString(x2, H - 95, " and swap with arr[n-1-i]; runtime is O(n).")

    def box(y_top, lines, shaded=True, font="Courier", size=9.5, border=True):
        lead = size * 1.25
        h = len(lines) * lead + 14
        if shaded:
            c.setFillColor(HexColor("#f0f0f0")); c.setStrokeColor(HexColor("#bbbbbb"))
            c.rect(55, y_top - h, W - 110, h, fill=1, stroke=1 if border else 0)
        c.setFillColor(black)
        c.setFont(font, size)
        y = y_top - 14
        for ln in lines:
            c.drawString(66, y, ln); y -= lead
        return y_top - h - 18

    y = box(H - 120, [
        "#include <iostream>", "#include <vector>", "using namespace std;", "",
        "struct Node {", "    int data;", "    Node* next;", "    Node(int d) : data(d), next(nullptr) {}", "};", "",
        "Node* reverse(Node* head) {", "    Node *prev = nullptr, *cur = head;",
        "    while (cur != nullptr) {  // walk the list", "        Node* nxt = cur->next;",
        "        cur->next = prev;", "        prev = cur;", "        cur = nxt;", "    }", "    return prev;", "}"])
    c.setFont("Helvetica", 11); c.drawString(60, y, "A second block without shading, with strings, floats and vectors:")
    y = box(y - 8, [
        "vector<int> v = {3, 1, 4, 1, 5};", "map<string, double> score;", 'cout << "sum = " << 3.14 * v[0] << endl;',
        "for (int i = 0; i < (int)v.size(); i++) {", "    if (v[i] % 2 == 0) continue;", "    score[\"x\"] += v[i];", "}"],
        shaded=False)
    c.setFont("Helvetica", 11); c.drawString(60, y, "Java:")
    y = box(y - 6, [
        "public class Main {", "    public static void main(String[] args) {", "        String s = \"hi\";",
        "        for (int i = 0; i < 5; i++) System.out.println(i);", "    }", "}"])
    c.setFont("Helvetica", 11); c.drawString(60, y, "Python:")
    y = box(y - 6, ["def fib(n):", "    if n < 2:", "        return n", "    return fib(n - 1) + fib(n - 2)  # recursive",
                    "", "print([fib(i) for i in range(10)])"])
    c.showPage(); c.save()


# -------------------------------------------------------------------- diagram
def diagram():
    c = canvas.Canvas(os.path.join(OUT, "diagram.pdf"), pagesize=letter)
    c.setTitle("Tree diagram")
    c.setFont("Helvetica-Bold", 17); c.drawString(60, H - 60, "Binary tree and weighted graph")
    nodes = {"A": (300, 640, "#d62728"), "B": (200, 560, "#1f77b4"), "C": (400, 560, "#2ca02c"),
             "D": (140, 480, "#ff7f0e"), "E": (260, 480, "#9467bd"), "F": (340, 480, "#8c564b"),
             "G": (460, 480, "#e377c2")}
    edges = [("A", "B"), ("A", "C"), ("B", "D"), ("B", "E"), ("C", "F"), ("C", "G")]
    c.setLineWidth(1.6); c.setStrokeColor(black)
    for a, b in edges:
        (x1, y1, _), (x2, y2, _) = nodes[a], nodes[b]
        c.line(x1, y1 - 18, x2, y2 + 18)
        ang = math.atan2(y2 + 18 - (y1 - 18), x2 - x1)
        c.setFillColor(black)
        p = c.beginPath(); p.moveTo(x2, y2 + 18)
        p.lineTo(x2 - 9 * math.cos(ang - .4), y2 + 18 - 9 * math.sin(ang - .4))
        p.lineTo(x2 - 9 * math.cos(ang + .4), y2 + 18 - 9 * math.sin(ang + .4)); p.close(); c.drawPath(p, fill=1, stroke=0)
    for k, (x, y, col) in nodes.items():
        c.setFillColor(HexColor(col)); c.setStrokeColor(black); c.circle(x, y, 18, fill=1, stroke=1)
        c.setFillColor(white); c.setFont("Helvetica-Bold", 13); c.drawCentredString(x, y - 4.5, k)
    # pastel nodes with black labels
    for i, (lab, col) in enumerate([("Queue", "#cfe8ff"), ("Stack", "#ffe2b8"), ("Heap", "#d5f5d0"), ("Trie", "#f7d4f0")]):
        x = 80 + i * 130
        c.setFillColor(HexColor(col)); c.setStrokeColor(HexColor("#333333")); c.roundRect(x, 340, 100, 40, 8, fill=1, stroke=1)
        c.setFillColor(black); c.setFont("Helvetica", 12); c.drawCentredString(x + 50, 355, lab)
    # highlight + gradient + bars
    c.setFillColor(HexColor("#fff200")); c.rect(80, 285, 200, 26, fill=1, stroke=0)
    c.setFillColor(black); c.setFont("Helvetica", 12); c.drawString(88, 293, "highlighted: important idea")
    c.linearGradient(320, 280, 520, 312, (HexColor("#ffffff"), HexColor("#d62728")), extend=False)
    c.setFillColor(HexColor("#555555")); c.setFont("Helvetica", 9); c.drawString(320, 268, "gradient: white to red")
    for i, (v, col) in enumerate([(90, "#1f77b4"), (140, "#ff7f0e"), (60, "#2ca02c"), (110, "#d62728")]):
        c.setFillColor(HexColor(col)); c.rect(90 + i * 60, 90, 40, v, fill=1, stroke=0)
    c.setStrokeColor(black); c.line(80, 90, 340, 90); c.line(80, 90, 80, 250)
    c.setFillColor(HexColor("#999999")); c.rect(400, 90, 150, 70, fill=1, stroke=0)
    c.setFillColor(black); c.drawString(410, 120, "mid-gray box")
    c.setFillColor(HexColor("#0000ee")); c.setFont("Helvetica", 11); c.drawString(400, 200, "blue link text")
    c.setFillColor(HexColor("#800000")); c.drawString(400, 180, "dark red text")
    c.showPage(); c.save()


# ---------------------------------------------------------------------- table
def table():
    c = canvas.Canvas(os.path.join(OUT, "table.pdf"), pagesize=letter)
    c.setTitle("Complexity table")
    c.setFont("Helvetica-Bold", 17); c.drawString(60, H - 60, "Sorting algorithm complexity")
    cols = [60, 190, 300, 410, 520]
    rows = [("Algorithm", "Best", "Average", "Worst"), ("Bubble sort", "Ω(n)", "Θ(n²)", "O(n²)"),
            ("Merge sort", "Ω(n lg n)", "Θ(n lg n)", "O(n lg n)"), ("Quick sort", "Ω(n lg n)", "Θ(n lg n)", "O(n²)"),
            ("Heap sort", "Ω(n lg n)", "Θ(n lg n)", "O(n lg n)"), ("Counting sort", "Ω(n+k)", "Θ(n+k)", "O(n+k)")]
    y = H - 110
    for r, row in enumerate(rows):
        if r == 0:
            c.setFillColor(HexColor("#d9d9d9"))
        elif r % 2 == 0:
            c.setFillColor(HexColor("#e8f1fb"))
        else:
            c.setFillColor(white)
        c.rect(cols[0], y - 8, cols[-1] - cols[0], 26, fill=1, stroke=0)
        c.setFillColor(black)
        c.setFont("DVSans" if r else "Helvetica-Bold", 11)
        for x, t in zip(cols, row):
            c.drawString(x + 8, y, t)
        y -= 26
    c.setStrokeColor(black); c.setLineWidth(0.8)
    for i in range(len(rows) + 1):
        c.line(cols[0], H - 118 + 26 - i * 26 - 0, cols[-1], H - 118 + 26 - i * 26 - 0)
    for x in cols:
        c.line(x, H - 118 + 26, x, H - 118 + 26 - len(rows) * 26)
    c.setFont("Helvetica", 11)
    c.drawString(60, y - 30, "Note: all comparisons sorts need Ω(n lg n) in the worst case; ∞ is not a valid key.")
    c.showPage(); c.save()


# ---------------------------------------------------------------------- photo
def make_photo(w=900, h=600, seed=3):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    sky = np.stack([120 + 80 * yy / h, 170 + 60 * yy / h, 235 - 30 * yy / h], -1)
    hills = 0.62 * h + 40 * np.sin(xx / 90.0) + 25 * np.sin(xx / 37.0 + 1)
    img = np.where((yy > hills)[..., None], np.stack([40 + 30 * rng.random((h, w)), 110 + 50 * rng.random((h, w)), 45 + 30 * rng.random((h, w))], -1), sky)
    img += rng.normal(0, 9, img.shape)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))


def make_diagram_png(w=900, h=420):
    im = Image.new("RGB", (w, h), (255, 255, 255))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(os.path.join(FONTS, "DejaVuSans.ttf"), 26)
    boxes = [(40, 150, "Input", (200, 225, 255)), (330, 150, "Process", (255, 230, 190)), (620, 150, "Output", (210, 245, 205))]
    for x, y, t, col in boxes:
        d.rounded_rectangle([x, y, x + 240, y + 100], 16, fill=col, outline=(30, 30, 30), width=3)
        d.text((x + 120, y + 50), t, fill=(0, 0, 0), font=f, anchor="mm")
    for x in (290, 580):
        d.line([x, 200, x + 38, 200], fill=(200, 30, 30), width=5); d.polygon([(x + 48, 200), (x + 32, 188), (x + 32, 212)], fill=(200, 30, 30))
    d.text((450, 60), "screenshot-style raster diagram", fill=(30, 30, 30), font=f, anchor="mm")
    return im


def photo():
    c = canvas.Canvas(os.path.join(OUT, "photo.pdf"), pagesize=letter)
    c.setTitle("Photo and raster diagram")
    c.setFont("Helvetica-Bold", 17); c.drawString(60, H - 60, "Figures: photo vs raster diagram")
    buf = io.BytesIO(); make_photo().save(buf, "JPEG", quality=88); buf.seek(0)
    from reportlab.lib.utils import ImageReader
    c.drawImage(ImageReader(buf), 60, H - 440, width=480, height=320)
    c.setFont("Helvetica", 10); c.drawString(60, H - 455, "Figure 1: a real-photo-like image (must stay untouched).")
    buf2 = io.BytesIO(); make_diagram_png().save(buf2, "PNG"); buf2.seek(0)
    c.drawImage(ImageReader(buf2), 60, H - 700, width=480, height=224)
    c.drawString(60, H - 715, "Figure 2: raster diagram with white background (colour-transformed).")
    c.showPage(); c.save()


# -------------------------------------------------------------------- scanned
def scanned():
    dpi = 150
    w, h = int(8.5 * dpi), int(11 * dpi)
    rng = np.random.default_rng(1)
    paper = np.full((h, w, 3), (233, 230, 222), np.float32) + rng.normal(0, 3, (h, w, 1))
    im = Image.fromarray(np.clip(paper, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(im)
    ft = ImageFont.truetype(os.path.join(FONTS, "DejaVuSerif.ttf"), 34)
    fb = ImageFont.truetype(os.path.join(FONTS, "DejaVuSerif-Bold.ttf"), 44)
    d.text((120, 140), "Scanned lecture page", font=fb, fill=(25, 25, 25))
    y = 240
    for ln in ["Dijkstra's algorithm finds shortest paths in a graph", "with non-negative edge weights. Complexity: O(E log V).",
               "", "1. Initialise dist[s] = 0 and all others to infinity.", "2. Repeatedly extract the closest unvisited vertex.",
               "3. Relax every edge leaving it.", "", "Remember: this page is an image only, no text layer."]:
        d.text((120, y), ln, font=ft, fill=(30, 30, 30)); y += 56
    d.rectangle([120, y + 20, 900, y + 260], outline=(170, 30, 30), width=5)
    d.ellipse([200, y + 80, 300, y + 180], fill=(60, 90, 200), outline=(0, 0, 0), width=3)
    d.ellipse([600, y + 80, 700, y + 180], fill=(60, 160, 80), outline=(0, 0, 0), width=3)
    d.line([300, y + 130, 600, y + 130], fill=(0, 0, 0), width=5)
    im = im.rotate(0.4, resample=Image.BICUBIC, fillcolor=(233, 230, 222))
    buf = io.BytesIO(); im.save(buf, "JPEG", quality=80); buf.seek(0)
    from reportlab.lib.utils import ImageReader
    c = canvas.Canvas(os.path.join(OUT, "scanned.pdf"), pagesize=letter)
    c.drawImage(ImageReader(buf), 0, 0, width=W, height=H)
    c.showPage(); c.save()


if __name__ == "__main__":
    for fn in (clrs, code_pdf, diagram, table, photo, scanned):
        fn()
    print("wrote", sorted(os.listdir(OUT)))
