"""Watermark detection and removal at the content-stream level.

A watermark is found by what it *is* in the PDF, not by pixels:
  * text drawn semi-transparent (ExtGState /ca < 0.6) or rotated, repeated on many pages
  * marked content  /Artifact <</Subtype /Watermark>>  (Acrobat, Word, many tools)
  * optional-content layers (OCGs) named like "watermark"
  * images drawn semi-transparent on many pages
Repeated header/footer lines are offered too, but never pre-selected.
Only the matching drawing operators are dropped, so body text that the
watermark overlaps is untouched (unlike redaction, which cuts by area).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import pikepdf
from pikepdf import Name

TEXT_SHOW = {"Tj", "TJ", "'", '"'}
_PROTECT = re.compile(r"©|\(c\)|copyright|all rights reserved|licen[cs]e", re.I)


@dataclass
class Candidate:
    id: str
    kind: str            # text | image | artifact | layer | header
    label: str
    pages: list = field(default_factory=list)
    auto: bool = True    # pre-selected in the UI

    def as_dict(self):
        return {"id": self.id, "kind": self.kind, "label": self.label, "pages": len(self.pages),
                "auto": self.auto}


# ----------------------------------------------------------------------------
# font decoding (only needs to be good enough to recognise repeated strings)
# ----------------------------------------------------------------------------
_HEX = re.compile(r"<([0-9A-Fa-f]+)>")


def _parse_tounicode(data: str):
    m, nbytes = {}, 1
    cs = re.search(r"begincodespacerange\s*<([0-9A-Fa-f]+)>", data)
    if cs:
        nbytes = max(1, len(cs.group(1)) // 2)
    for blk in re.findall(r"beginbfchar(.*?)endbfchar", data, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]*)>", blk):
            m[int(src, 16)] = _u16(dst)
    for blk in re.findall(r"beginbfrange(.*?)endbfrange", data, re.S):
        for lo, hi, rest in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*(\[[^\]]*\]|<[0-9A-Fa-f]*>)", blk):
            lo, hi = int(lo, 16), int(hi, 16)
            if rest.startswith("["):
                for i, d in enumerate(_HEX.findall(rest)):
                    m[lo + i] = _u16(d)
            else:
                base = rest[1:-1]
                if not base:
                    continue
                v = int(base, 16)
                for i in range(min(hi - lo + 1, 65536)):
                    m[lo + i] = _u16("%0*X" % (len(base), v + i))
    return m, nbytes


def _u16(h):
    try:
        return bytes.fromhex(h).decode("utf-16-be", "ignore")
    except ValueError:
        return ""


class FontDecoder:
    def __init__(self):
        self.cache = {}

    def get(self, font):
        key = getattr(font, "objgen", None) or id(font)
        d = self.cache.get(key)
        if d is None:
            d = self.cache[key] = self._build(font)
        return d

    @staticmethod
    def _build(font):
        try:
            tu = font.get("/ToUnicode")
            if isinstance(tu, pikepdf.Stream):
                m, n = _parse_tounicode(tu.read_bytes().decode("latin-1"))
                if m:
                    return lambda b: "".join(m.get(int.from_bytes(b[i:i + n], "big"), "") for i in range(0, len(b), n))
            if str(font.get("/Subtype")) == "/Type0":
                return lambda b: b.hex()
        except Exception:
            pass
        return lambda b: b.decode("latin-1", "ignore")


def _show_text(op, operands, dec):
    if op == "TJ":
        parts = []
        for x in operands[0]:
            if isinstance(x, pikepdf.String):
                parts.append(dec(bytes(x)))
            elif float(x) < -200:
                parts.append(" ")
        return "".join(parts)
    s = operands[-1]
    return dec(bytes(s)) if isinstance(s, pikepdf.String) else ""


def _norm(t: str) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"\d+", "#", t)


# ----------------------------------------------------------------------------
# the walker: yields "units" (BT..ET text blocks, images, marked sections)
# ----------------------------------------------------------------------------
class _Walker:
    def __init__(self):
        self.fonts = FontDecoder()

    def units(self, instrs, res, sink, page_no):
        alpha = 1.0
        rot_ctm = False
        stack = []
        font_dec = lambda b: b.decode("latin-1", "ignore")
        in_bt, bt_text, bt_rot, bt_alpha, bt_size = False, [], False, 1.0, 0.0
        tm_rot = False
        size = 0.0
        for idx, it in enumerate(instrs):
            if isinstance(it, pikepdf.ContentStreamInlineImage):
                continue
            op = str(it.operator)
            ops = it.operands
            if op == "q":
                stack.append((alpha, rot_ctm))
            elif op == "Q":
                if stack:
                    alpha, rot_ctm = stack.pop()
            elif op == "cm" and len(ops) == 6:
                if abs(float(ops[1])) > 1e-3 or abs(float(ops[2])) > 1e-3:
                    rot_ctm = True
            elif op == "gs":
                try:
                    g = res["/ExtGState"][ops[0]]
                    if "/ca" in g:
                        alpha = float(g["/ca"])
                except Exception:
                    pass
            elif op == "BT":
                in_bt, bt_text, bt_start = True, [], idx
                tm_rot, bt_alpha, bt_size = False, alpha, 0.0
            elif op == "Tm" and len(ops) == 6:
                tm_rot = abs(float(ops[1])) > 1e-3 or abs(float(ops[2])) > 1e-3
                size = max(size, abs(float(ops[0])))
            elif op == "Tf":
                try:
                    font_dec = self.fonts.get(res["/Font"][ops[0]])
                except Exception:
                    font_dec = lambda b: b.decode("latin-1", "ignore")
                bt_size = max(bt_size, float(ops[1]))
            elif op in TEXT_SHOW:
                t = _show_text(op, ops, font_dec)
                bt_text.append(t)
                bt_alpha = min(bt_alpha, alpha)
                sink("show", _norm(t), {"alpha": alpha, "rot": tm_rot or rot_ctm, "size": bt_size}, page_no)
            elif op == "ET" and in_bt:
                in_bt = False
                sink("block", _norm("".join(bt_text)), {"alpha": bt_alpha, "rot": tm_rot or rot_ctm,
                                                        "size": bt_size}, page_no)
            elif op == "BDC" and len(ops) >= 2:
                tag, props = str(ops[0]), ops[1]
                if tag == "/Artifact" and isinstance(props, pikepdf.Dictionary) and \
                        str(props.get("/Subtype", "")) == "/Watermark":
                    sink("artifact", "marked:watermark", {}, page_no)
                if tag == "/OC":
                    name = self._ocg_name(props, res)
                    if name and re.search(r"water\s*mark|draft|confidential", name, re.I):
                        sink("layer", "layer:" + name, {}, page_no)
            elif op == "Do":
                try:
                    xo = res["/XObject"][ops[0]]
                except Exception:
                    continue
                if str(xo.get("/Subtype")) == "/Image" and alpha < 0.6:
                    sink("image", "image:%d_%d" % xo.objgen, {"alpha": alpha}, page_no)
                elif str(xo.get("/Subtype")) == "/Form":
                    try:
                        sub = list(pikepdf.parse_content_stream(xo))
                        self.units(sub, xo.get("/Resources", res), sink, page_no)
                    except Exception:
                        pass

    @staticmethod
    def _ocg_name(props, res):
        try:
            if isinstance(props, pikepdf.Name):
                props = res["/Properties"][props]
            return str(props.get("/Name", ""))
        except Exception:
            return ""


def _page_res(page):
    node = page.obj
    while node is not None:
        if "/Resources" in node:
            return node["/Resources"]
        node = node.get("/Parent")
    return pikepdf.Dictionary()


# ----------------------------------------------------------------------------
def scan(pdf: pikepdf.Pdf, max_pages: int = 400) -> list[Candidate]:
    n = len(pdf.pages)
    stats: dict = {}

    def sink(kind, key, attrs, page_no):
        if not key or key in ("#",):
            return
        s = stats.setdefault((kind, key), {"pages": set(), "alpha": 1.0, "rot": False, "size": 0.0})
        s["pages"].add(page_no)
        s["alpha"] = min(s["alpha"], attrs.get("alpha", 1.0))
        s["rot"] = s["rot"] or attrs.get("rot", False)
        s["size"] = max(s["size"], attrs.get("size", 0.0))

    w = _Walker()
    step = max(1, n // max_pages)
    sampled = list(range(0, n, step))
    for i in sampled:
        page = pdf.pages[i]
        try:
            w.units(list(pikepdf.parse_content_stream(page)), _page_res(page), sink, i)
        except Exception:
            continue
    m = len(sampled)
    need = 1 if m <= 2 else max(2, int(0.2 * m))
    out: list[Candidate] = []
    seen_labels = set()
    for (kind, key), s in sorted(stats.items(), key=lambda kv: -len(kv[1]["pages"])):
        pages = sorted(s["pages"])
        if kind in ("artifact", "layer"):
            out.append(Candidate(kind + ":" + key, kind, "Marked watermark objects" if kind == "artifact"
                                 else "Layer “%s”" % key.split(":", 1)[1], pages, True))
            continue
        if kind == "image":
            if len(pages) >= need:
                out.append(Candidate(key, "image", "Semi-transparent image (%d%% opacity)" % round(s["alpha"] * 100),
                                     pages, True))
            continue
        if kind not in ("block", "show") or len(key) < 4 or _PROTECT.search(key) or not re.search(r"[A-Za-z]{2}", key):
            continue
        if kind == "show" and len(key) < 8:      # single words inside body text are never stamps
            continue
        if key in seen_labels:
            continue
        stamp = s["alpha"] < 0.6 or s["rot"] or s["size"] >= 36
        if stamp and len(pages) >= need:
            out.append(Candidate("text:" + key, "text", key, pages, True))
            seen_labels.add(key)
        elif not stamp and m >= 3 and len(pages) >= max(3, int(0.5 * m)) and len(key) <= 80:
            out.append(Candidate("text:" + key, "header", key, pages, False))
            seen_labels.add(key)
    return out


# ----------------------------------------------------------------------------
def remove(pdf: pikepdf.Pdf, ids, progress=None) -> int:
    """Drop the drawing operators of the selected candidates. Returns count."""
    ids = set(ids)
    texts = {i[5:] for i in ids if i.startswith("text:")}
    images = {i for i in ids if i.startswith("image:")}
    want_artifact = any(i.startswith("artifact:") for i in ids)
    layers = {i.split("layer:", 2)[-1] for i in ids if i.startswith("layer:")}
    fonts = FontDecoder()
    done_forms = set()
    removed = [0]

    def rewrite(instrs, res):
        out = []
        font_dec = lambda b: b.decode("latin-1", "ignore")
        bt_buf = None          # buffered BT..ET block
        skip_depth = 0         # inside a marked section we drop
        mc_stack = []
        for it in instrs:
            if isinstance(it, pikepdf.ContentStreamInlineImage):
                (bt_buf if bt_buf is not None else out).append(it) if not skip_depth else None
                continue
            op = str(it.operator)
            ops = it.operands
            if op in ("BDC", "BMC"):
                drop = False
                if op == "BDC" and len(ops) >= 2:
                    tag, props = str(ops[0]), ops[1]
                    if want_artifact and tag == "/Artifact" and isinstance(props, pikepdf.Dictionary) and \
                            str(props.get("/Subtype", "")) == "/Watermark":
                        drop = True
                    if layers and tag == "/OC" and _Walker._ocg_name(props, res) in layers:
                        drop = True
                mc_stack.append(drop)
                if drop:
                    skip_depth += 1
                    removed[0] += 1
                    continue
            elif op == "EMC":
                drop = mc_stack.pop() if mc_stack else False
                if drop:
                    skip_depth -= 1
                    continue
            if skip_depth:
                if op in ("q", "Q"):       # keep the graphics stack balanced
                    out.append(it)
                continue
            if op == "Tf":
                try:
                    font_dec = fonts.get(res["/Font"][ops[0]])
                except Exception:
                    font_dec = lambda b: b.decode("latin-1", "ignore")
            if op == "BT":
                bt_buf = [it]
                continue
            if bt_buf is not None:
                if op in TEXT_SHOW and texts and _norm(_show_text(op, ops, font_dec)) in texts:
                    removed[0] += 1
                    bt_buf.append(("dropped", _norm(_show_text(op, ops, font_dec))))
                    continue
                bt_buf.append(it)
                if op == "ET":
                    shown = [x for x in bt_buf if not isinstance(x, tuple)]
                    # also catch watermarks split into per-glyph shows inside one block
                    block_text = _norm("".join(
                        x[1] if isinstance(x, tuple) else
                        (_show_text(str(x.operator), x.operands, font_dec) if not isinstance(x, pikepdf.ContentStreamInlineImage)
                         and str(x.operator) in TEXT_SHOW else "") for x in bt_buf))
                    if texts and block_text in texts:
                        shown = [x for x in shown if isinstance(x, pikepdf.ContentStreamInlineImage)
                                 or str(x.operator) not in TEXT_SHOW]
                        removed[0] += 1
                    out.extend(shown)
                    bt_buf = None
                continue
            if op == "Do":
                try:
                    xo = res["/XObject"][ops[0]]
                    if str(xo.get("/Subtype")) == "/Image" and ("image:%d_%d" % xo.objgen) in images:
                        removed[0] += 1
                        continue
                    if str(xo.get("/Subtype")) == "/Form" and xo.objgen not in done_forms:
                        done_forms.add(xo.objgen)
                        sub = rewrite(list(pikepdf.parse_content_stream(xo)), xo.get("/Resources", res))
                        xo.write(pikepdf.unparse_content_stream(sub))
                except Exception:
                    pass
            out.append(it)
        if bt_buf:
            out.extend(x for x in bt_buf if not isinstance(x, tuple))
        return out

    n = len(pdf.pages)
    for i, page in enumerate(pdf.pages):
        if progress:
            progress(i / max(1, n), "Removing watermark, page %d / %d" % (i + 1, n))
        try:
            instrs = list(pikepdf.parse_content_stream(page))
            new = rewrite(instrs, _page_res(page))
            page.obj["/Contents"] = pdf.make_stream(pikepdf.unparse_content_stream(new))
        except Exception:
            continue
    # hide watermark layers entirely as well
    if layers and "/OCProperties" in pdf.Root:
        try:
            ocp = pdf.Root["/OCProperties"]
            off = [g for g in ocp.get("/OCGs", []) if str(g.get("/Name", "")) in layers]
            d = ocp["/D"]
            d["/OFF"] = pikepdf.Array(list(d.get("/OFF", [])) + off)
        except Exception:
            pass
    return removed[0]
