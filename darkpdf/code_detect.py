"""Find code blocks, pseudocode blocks and inline code spans on a page."""
from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

import pymupdf

MONO_RE = re.compile(
    r"mono|courier|consol|code|cmtt|lmtt|menlo|monaco|typewriter|lucidacon|andale|inconsol|cousine|"
    r"nimbusmon|ocr-?b|prestige|letter\s*gothic|jetbrains|hack|sfmono|iosevka|terminal", re.I)
SERIF_RE = re.compile(r"times|serif|roman|^cm|palatino|georgia|minion|garamond|book|cmr|nimbusrom|libertin|charter", re.I)


@dataclass
class Ch:
    c: str
    ox: float
    oy: float
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    mono: bool
    serif: bool
    bold: bool = False


@dataclass
class Line:
    chars: list
    x0: float
    y0: float
    x1: float
    y1: float
    oy: float
    size: float
    mono_frac: float
    text: str = ""
    pos: list = field(default_factory=list)   # pos[i] -> Ch | None for text[i]
    score: float = 0.0
    code: bool = False
    in_box: bool = False


@dataclass
class Region:
    lines: list
    rect: pymupdf.Rect
    panel: pymupdf.Rect
    text: str = ""
    pos: list = field(default_factory=list)       # per text index -> Ch | None
    lineno_end: list = field(default_factory=list)  # per text line: end col of line number or 0
    lang: str = "auto"
    mono: bool = True
    adv: float = 0.0


@dataclass
class Inline:
    chars: list
    rect: pymupdf.Rect
    text: str
    pos: list


# ----------------------------------------------------------------------------
def extract_lines(page) -> list[Line]:
    raw = page.get_text("rawdict", flags=pymupdf.TEXT_PRESERVE_LIGATURES | pymupdf.TEXT_PRESERVE_WHITESPACE)
    out: list[Line] = []
    for blk in raw["blocks"]:
        if blk.get("type") != 0:
            continue
        for ln in blk["lines"]:
            dx, dy = ln.get("dir", (1, 0))
            if abs(dy) > 0.02 or dx < 0:
                continue
            chars = []
            for sp in ln["spans"]:
                fname = sp.get("font", "")
                mono = bool(MONO_RE.search(fname)) or bool(sp.get("flags", 0) & 8)
                serif = bool(SERIF_RE.search(fname)) or bool(sp.get("flags", 0) & 4)
                bold = bool(sp.get("flags", 0) & 16) or bool(re.search(r"bold|black|heavy|-bd", fname, re.I))
                for ch in sp["chars"]:
                    if ch["c"] == "\x00":
                        continue
                    b = ch["bbox"]
                    chars.append(Ch(ch["c"], ch["origin"][0], ch["origin"][1], b[0], b[1], b[2], b[3],
                                    sp["size"], mono, serif, bold))
            if not any(c.c.strip() for c in chars):
                continue
            nonsp = [c for c in chars if c.c.strip()]
            mono_frac = sum(c.mono for c in nonsp) / len(nonsp)
            out.append(Line(chars, min(c.x0 for c in chars), min(c.y0 for c in chars), max(c.x1 for c in chars),
                            max(c.y1 for c in chars), statistics.median(c.oy for c in chars),
                            statistics.median(c.size for c in chars), mono_frac))
    return _merge_number_columns(out)


def _merge_number_columns(lines: list[Line]) -> list[Line]:
    """Line numbers are sometimes their own line; glue them to the code line
    that shares their baseline."""
    nums = [l for l in lines if re.fullmatch(r"\s*\d{1,3}[.:)]?\s*", "".join(c.c for c in l.chars))]
    if not nums:
        return lines
    rest = [l for l in lines if l not in nums]
    used = set()
    for n in nums:
        best = None
        for l in rest:
            if abs(l.oy - n.oy) < 0.35 * l.size and 0 <= l.x0 - n.x1 < 16 * l.size:
                best = l
                break
        if best is not None:
            best.chars = n.chars + best.chars
            best.x0 = min(best.x0, n.x0)
            best.y0, best.y1 = min(best.y0, n.y0), max(best.y1, n.y1)
            used.add(id(n))
    result = [l for l in lines if id(l) not in used]
    for l in result:
        _rebuild_mono(l)
    return result


def _rebuild_mono(l: Line):
    nonsp = [c for c in l.chars if c.c.strip()]
    l.mono_frac = sum(c.mono for c in nonsp) / max(1, len(nonsp))


# ----------------------------------------------------------------------------
def build_text(chars: list[Ch], mono_adv: float | None = None):
    """Text with synthetic spaces for gaps, and pos[] mapping back to chars."""
    text: list[str] = []
    pos: list = []
    prev = None
    for c in chars:
        if prev is not None:
            sw = mono_adv if (mono_adv and c.mono and prev.mono) else max(0.28 * c.size, 1.0)
            gap = c.ox - prev.x1
            if gap > 0.55 * sw:
                n = int(round(gap / sw))
                text.extend(" " * n)
                pos.extend([None] * n)
        text.append(c.c)
        pos.append(c)
        prev = c
    return "".join(text), pos


def _mono_adv(chars: list[Ch]):
    d = [b.ox - a.ox for a, b in zip(chars, chars[1:]) if a.mono and b.mono and a.c.strip() and b.c.strip() and 0 < b.ox - a.ox < a.size]
    return statistics.median(d) if len(d) >= 2 else None


# ----------------------------------------------------------------------------
_C_PATS = [
    (r";\s*$", 1.5), (r"[{}]\s*$", 1.5), (r"^\s*[{}]+;?\s*$", 2.0), (r"\b(for|while|if|switch)\s*\(", 1.5),
    (r"#\s*(include|define|ifdef|ifndef|pragma|endif)\b", 3.0), (r"\bpublic\s+(static\s+)?(void|class|int)", 3.0),
    (r"\b(int|float|double|char|long|void|bool|auto|string|unsigned)\b[\s*&]+\w+\s*[=;(\[,)]", 2.0),
    (r"\w+\s*\([^)]*\)\s*;", 1.0), (r"(==|!=|<=|>=|\+\+|--|->|::|&&|\|\|)", 1.0), (r"\w+\[[^\]]*\]\s*=", 1.5),
    (r"^\s*(//|/\*|\*/)", 1.0), (r"\breturn\b[^.]*;", 1.5), (r"\b(cout|cin|printf|scanf|System\.out|console\.log)\b", 2.0),
    (r"^\s*def\s+\w+\(.*\)\s*:", 3.0), (r"^\s*(if|elif|else|for|while)\b.*:\s*$", 2.0), (r"^\s*(import|from)\s+\w+", 1.5),
    (r"\bclass\s+\w+", 1.0),
]
_PS_PATS = [
    (r"[←▷]|:=", 3.0),
    (r"^\s*(\d{1,3}\s+)?(for|while|if|else|elseif|repeat|until|return|end|let|procedure|function)\b", 2.0),
    (r"\b(then|do|to|downto|until)\s*$", 1.0),
    (r"^\s*[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\s*\([^)]*\)\s*$", 3.5),
    (r"^\s*[A-Z]{4,}\s*\([^)]*\)\s*$", 3.0),
    (r"^\s*\d{1,3}\s+[A-Z][A-Za-z0-9-]*\s*\([^)]*\)\s*$", 2.5),     # numbered call line: 3  MERGE-SORT(A, p, q)
]
_C_RE = [(re.compile(p, re.M), w) for p, w in _C_PATS]
_PS_RE = [(re.compile(p, re.M), w) for p, w in _PS_PATS]
_LINENO_RE = re.compile(r"^\s*(\d{1,3})[.:)]?\s+\S")


def score_line(l: Line) -> float:
    t = l.text.strip()
    if not t:
        return 0.0
    s = 0.0
    if l.mono_frac >= 0.85 and len(t) >= 2:
        s += 3.0
    cs = sum(w for r, w in _C_RE if r.search(l.text))
    s += min(cs, 4.5)
    ps = sum(w for r, w in _PS_RE if r.search(l.text))
    if ps:
        prose_end = t.endswith((".", ",", "?", "!")) and not re.search(r"[←▷]|:=", t)
        if not prose_end or ps >= 3.0:
            s += min(ps, 4.5)
            if _LINENO_RE.match(l.text):
                s += 1.0
    if l.in_box and s > 0:
        s += 1.0
    return s


def _boxes(page):
    boxes = []
    try:
        dr = page.get_drawings()
    except Exception:
        return boxes
    if len(dr) > 20000:
        return boxes
    pr = page.rect
    for d in dr:
        r = d["rect"]
        if r.width < 80 or r.height < 14 or r.width * r.height > 0.85 * pr.width * pr.height:
            continue
        fill, col = d.get("fill"), d.get("color")
        single_rect = len(d["items"]) == 1 and d["items"][0][0] == "re" or any(it[0] == "re" for it in d["items"][:1])
        if fill is not None and not all(abs(v - fill[0]) < 0.02 for v in fill) or (fill is not None and fill[0] < 0.97) or \
                (fill is None and col is not None and single_rect):
            boxes.append(pymupdf.Rect(r))
    return boxes


def detect(page, forced_lang="auto"):
    lines = extract_lines(page)
    if not lines:
        return [], []
    boxes = _boxes(page)
    for l in lines:
        adv = _mono_adv(l.chars) if l.mono_frac > 0.5 else None
        l.text, l.pos = build_text(l.chars, adv)
        cx, cy = (l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2
        l.in_box = any(b.x0 - 2 <= l.x0 and l.x1 <= b.x1 + 2 and b.y0 - 2 <= l.y0 and l.y1 <= b.y1 + 2 for b in boxes)
        l.score = score_line(l)
        l.code = l.score >= 3.0

    # fill small gaps: numbered lines / brace-only lines between code lines
    for i in range(1, len(lines) - 1):
        l = lines[i]
        if not l.code and l.score >= 1.0 and lines[i - 1].code and lines[i + 1].code:
            l.code = True
        elif not l.code and _LINENO_RE.match(l.text) and lines[i - 1].code and lines[i + 1].code:
            l.code = True

    # numbered lines hugging a code line belong to the same listing (forward + backward)
    def _hug(a, b):
        return (_LINENO_RE.match(b.text) and not b.text.strip().endswith((".", ",", "?", "!"))
                and 0 < b.oy - a.oy < 2.2 * max(a.size, b.size) and abs(a.size - b.size) < 1.5)
    for i in range(1, len(lines)):
        if lines[i - 1].code and not lines[i].code and _hug(lines[i - 1], lines[i]):
            lines[i].code = True
    for i in range(len(lines) - 2, -1, -1):
        if lines[i + 1].code and not lines[i].code and _hug(lines[i], lines[i + 1]) is not None and \
                _LINENO_RE.match(lines[i].text) and not lines[i].text.strip().endswith((".", ",", "?", "!")) and \
                0 < lines[i + 1].oy - lines[i].oy < 2.2 * lines[i].size:
            lines[i].code = True

    code_lines = [l for l in lines if l.code]
    regions = _group(code_lines, lines, boxes, forced_lang)
    in_region = {id(l) for r in regions for l in r.lines}
    inlines = _inline_spans([l for l in lines if id(l) not in in_region])
    return regions, inlines


def _group(code_lines, all_lines, boxes, forced_lang):
    code_lines = sorted(code_lines, key=lambda l: (round(l.oy, 1), l.x0))
    groups: list[list[Line]] = []
    for l in sorted(code_lines, key=lambda l: (l.x0 // 250, l.oy)):
        placed = False
        for g in groups:
            last = g[-1]
            gap = l.oy - last.oy
            if 0.2 < gap < 3.4 * max(l.size, last.size) and l.x0 < max(x.x1 for x in g) and l.x1 > min(x.x0 for x in g) \
                    and abs(l.size - last.size) < 2.5 and abs(l.mono_frac - last.mono_frac) < 0.6:
                g.append(l)
                placed = True
                break
        if not placed:
            groups.append([l])
    regions = []
    for g in groups:
        g.sort(key=lambda l: l.oy)
        rect = pymupdf.Rect(min(l.x0 for l in g), min(l.y0 for l in g), max(l.x1 for l in g), max(l.y1 for l in g))
        # a single lonely proportional-font line is rarely code unless strongly scored
        if len(g) == 1 and g[0].mono_frac < 0.85 and g[0].score < 3.5:
            continue
        panel = None
        for b in sorted(boxes, key=lambda b: b.width * b.height):
            if b.x0 - 3 <= rect.x0 and rect.x1 <= b.x1 + 3 and b.y0 - 3 <= rect.y0 and rect.y1 <= b.y1 + 3:
                # only adopt the box if every text line inside it is code
                inside = [l for l in all_lines if b.x0 - 1 <= l.x0 and l.x1 <= b.x1 + 1 and b.y0 - 1 <= l.y0 and l.y1 <= b.y1 + 1]
                if all(l.code for l in inside):
                    panel = pymupdf.Rect(b)
                break
        if panel is not None:
            panel = pymupdf.Rect(panel.x0 - 0.75, panel.y0 - 0.75, panel.x1 + 0.75, panel.y1 + 0.75)
        if panel is None:
            sz = statistics.median(l.size for l in g)
            padx, pady = 0.7 * sz, 0.45 * sz
            panel = pymupdf.Rect(rect.x0 - padx, rect.y0 - pady, rect.x1 + padx, rect.y1 + pady)
            # never swallow text that is not part of the region
            gid = {id(l) for l in g}
            for l in all_lines:
                if id(l) not in gid and panel.intersects(pymupdf.Rect(l.x0, l.y0 + 0.2 * l.size, l.x1, l.y1 - 0.2 * l.size)):
                    panel = pymupdf.Rect(rect.x0 - 0.2 * sz, rect.y0 - 0.1 * sz, rect.x1 + 0.2 * sz, rect.y1 + 0.1 * sz)
                    break
        reg = Region(g, rect, panel)
        _finish(reg, forced_lang)
        regions.append(reg)
    return regions


def _finish(reg: Region, forced_lang: str):
    """Assemble the multi-line text; strip line-number columns."""
    lines = reg.lines
    lead = statistics.median([b.oy - a.oy for a, b in zip(lines, lines[1:])] or [lines[0].size * 1.2])
    text_parts, pos_all, lineno_len = [], [], []
    prev = None
    nmono = sum(1 for l in lines if l.mono_frac >= 0.5)
    reg.mono = nmono >= len(lines) / 2
    advs = [a for a in (_mono_adv(l.chars) for l in lines) if a]
    reg.adv = statistics.median(advs) if advs else 0.0
    for l in lines:
        if prev is not None:
            blanks = int(round((l.oy - prev.oy) / max(lead, 1.0))) - 1
            for _ in range(max(0, min(blanks, 6))):
                text_parts.append("\n")
                pos_all.append(None)
                lineno_len.append(0)
        text_parts.append(l.text)
        pos_all.extend(l.pos)
        text_parts.append("\n")
        pos_all.append(None)
        lineno_len.append(0)
        prev = l
    reg.text = "".join(text_parts)
    reg.pos = pos_all
    # line numbers: leading integers on at least half of the non-empty lines
    nz = [l for l in lines if l.text.strip()]
    nnum = sum(1 for l in nz if _LINENO_RE.match(l.text) or re.fullmatch(r"\s*\d{1,3}\s*", l.text))
    reg.lineno_end = []
    if nz and nnum >= max(2, 0.5 * len(nz)) or (len(nz) == 1 and nnum == 1 and False):
        reg.lineno_end = [True]
    reg.lang = forced_lang if forced_lang != "auto" else None  # filled by caller


def _inline_spans(lines):
    """Mono runs embedded in prose lines (mono_frac < 0.85)."""
    out = []
    for l in lines:
        if l.mono_frac >= 0.85 or l.mono_frac == 0:
            continue
        run: list[Ch] = []
        runs = []
        for c in l.chars:
            if c.mono:
                run.append(c)
            elif run and not c.c.strip() and False:
                run.append(c)
            else:
                if run:
                    runs.append(run)
                run = []
        if run:
            runs.append(run)
        for r in runs:
            nonsp = [c for c in r if c.c.strip()]
            if not nonsp:
                continue
            while r and not r[-1].c.strip():
                r.pop()
            while r and not r[0].c.strip():
                r.pop(0)
            rect = pymupdf.Rect(min(c.x0 for c in r), min(c.y0 for c in r), max(c.x1 for c in r), max(c.y1 for c in r))
            adv = _mono_adv(r)
            text, pos = build_text(r, adv)
            out.append(Inline(r, rect, text, pos))
    return out
