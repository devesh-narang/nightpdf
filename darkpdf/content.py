"""Content-stream colour rewriting with pikepdf.

Every colour operator is *dropped* and its value tracked in a graphics-state
stack; the mapped colour is emitted lazily right before each painting
operator (so we know whether it is text, a fill or a stroke).  A page-sized
background rectangle is drawn underneath everything.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import pikepdf
from pikepdf import Array, Dictionary, Name, Operator, Stream

from . import colorspaces as cspace
from .color import DarkMapper, hex_to_rgb
from .images import process_image

I = pikepdf.ContentStreamInstruction
OP = Operator

FILL_OPS = {"f", "F", "f*", "B", "B*", "b", "b*"}
STROKE_OPS = {"S", "s", "B", "B*", "b", "b*"}
TEXT_SHOW = {"Tj", "TJ", "'", '"'}
SKIP_ANNOT = {"/Link", "/Highlight", "/Underline", "/Squiggly", "/StrikeOut", "/Popup"}


@dataclass
class GState:
    fill: object = (0.0, 0.0, 0.0)       # (r,g,b) | ("pat", instrs) | None (= inherit)
    stroke: object = (0.0, 0.0, 0.0)
    fill_cs: object = cspace.GRAY
    stroke_cs: object = cspace.GRAY
    e_fill: object = "?"                 # what is currently emitted into the output
    e_stroke: object = "?"
    tr: int = 0

    def copy(self):
        return GState(self.fill, self.stroke, self.fill_cs, self.stroke_cs,
                      self.e_fill, self.e_stroke, self.tr)


class Rewriter:
    def __init__(self, pdf: pikepdf.Pdf, mapper: DarkMapper, *, leave_photos=True,
                 dim_photos=0.0, log=None):
        self.pdf, self.m = pdf, mapper
        self.leave_photos, self.dim = leave_photos, dim_photos
        self.log = log or (lambda s: None)
        self.done: set = set()          # objgen of already-processed forms/images/patterns/shadings
        self.scan_mode = False
        self.stats = {"images": {}, "forms": 0, "failed_pages": []}

    # ------------------------------------------------------------------ utils
    @staticmethod
    def _key(obj):
        try:
            return obj.objgen
        except Exception:
            return id(obj)

    def _once(self, obj) -> bool:
        k = self._key(obj)
        if k == (0, 0):
            return True
        if k in self.done:
            return False
        self.done.add(k)
        return True

    def _rgb(self, c):
        return tuple(c)

    # ------------------------------------------------------------- page level
    @staticmethod
    def page_resources(page):
        node = page.obj
        while node is not None:
            if "/Resources" in node:
                return node["/Resources"]
            node = node.get("/Parent")
        return Dictionary()

    def rewrite_page(self, page: pikepdf.Page, bg_hex: str, fg_hex: str):
        res = self.page_resources(page)
        instrs = list(pikepdf.parse_content_stream(page)) if "/Contents" in page.obj else []
        self.scan_mode = self._looks_scanned(instrs)
        out = self.rewrite_instructions(instrs, res, inherit=False)

        mb = [float(v) for v in page.mediabox]
        bgc = hex_to_rgb(bg_hex)
        pre = [
            I([], OP("q")),
            I(list(bgc), OP("rg")),
            I([mb[0] - 2, mb[1] - 2, mb[2] - mb[0] + 4, mb[3] - mb[1] + 4], OP("re")),
            I([], OP("f")),
            I([], OP("Q")),
        ]
        data = pikepdf.unparse_content_stream(pre + out)
        page.obj["/Contents"] = self.pdf.make_stream(data)

        # widget (form field) appearance streams
        for annot in page.obj.get("/Annots", []) or []:
            try:
                if str(annot.get("/Subtype")) in SKIP_ANNOT:
                    continue
                ap = annot.get("/AP")
                if ap is None or "/N" not in ap:
                    continue
                n = ap["/N"]
                if isinstance(n, Stream):
                    self.rewrite_form(n, res)
            except Exception:
                pass

    def _looks_scanned(self, instrs) -> bool:
        text = img = 0
        tr = 0
        for it in instrs:
            if isinstance(it, pikepdf.ContentStreamInlineImage):
                img += 1
                continue
            op = str(it.operator)
            if op == "Tr":
                tr = int(it.operands[0])
            elif op in TEXT_SHOW and tr != 3:
                text += 1
            elif op == "Do":
                img += 1
        return text == 0 and img >= 1

    # -------------------------------------------------------------- forms etc.
    def rewrite_form(self, form: Stream, parent_res):
        if not self._once(form):
            return
        if str(form.get("/Subtype")) == "/Image":
            return
        res = form.get("/Resources", parent_res)
        try:
            instrs = list(pikepdf.parse_content_stream(form))
            out = self.rewrite_instructions(instrs, res, inherit=True)
            form.write(pikepdf.unparse_content_stream(out))
            self.stats["forms"] += 1
        except Exception as e:
            self.log("form skipped: %r" % (e,))

    def rewrite_pattern(self, pat, parent_res):
        if not self._once(pat):
            return
        try:
            ptype = int(pat.get("/PatternType", 1))
            if ptype == 1 and isinstance(pat, Stream):
                if int(pat.get("/PaintType", 1)) == 1:
                    res = pat.get("/Resources", parent_res)
                    out = self.rewrite_instructions(list(pikepdf.parse_content_stream(pat)), res, inherit=False)
                    pat.write(pikepdf.unparse_content_stream(out))
            elif ptype == 2:
                self.rewrite_shading(pat.get("/Shading"))
        except Exception as e:
            self.log("pattern skipped: %r" % (e,))

    # --------------------------------------------------------------- shadings
    def rewrite_shading(self, sh):
        if sh is None or not self._once(sh):
            return
        try:
            st = int(sh["/ShadingType"])
            fn = sh.get("/Function")
            if fn is None or st not in (1, 2, 3):
                return
            cs = cspace.resolve(sh["/ColorSpace"], Dictionary())
            if cs.kind in ("pattern", "indexed"):
                return
            self._map_function(fn, cs)
            sh["/ColorSpace"] = Name.DeviceRGB
        except Exception as e:
            self.log("shading skipped: %r" % (e,))

    def _map_function(self, fn, cs):
        """Rewrite a type 2/3 function's colours to RGB in place."""
        if isinstance(fn, Array):
            raise ValueError("array of functions")
        ft = int(fn["/FunctionType"])
        if ft == 3:
            for sub in fn["/Functions"]:
                self._map_function(sub, cs)
            fn["/Range"] = Array([0, 1, 0, 1, 0, 1])
        elif ft == 2:
            for key in ("/C0", "/C1"):
                comps = [float(v) for v in fn.get(key, [0.0] if key == "/C0" else [1.0])]
                rgb = self.m.map_color(cs.to_rgb(comps), "fill")
                fn[key] = Array([float(v) for v in rgb])
            fn["/Range"] = Array([0, 1, 0, 1, 0, 1])
        else:
            raise ValueError("unsupported shading function %d" % ft)

    # --------------------------------------------------------------- images
    def do_image(self, xobj):
        if not self._once(xobj):
            return
        try:
            what = process_image(xobj, self.m, leave_photos=self.leave_photos, dim=self.dim,
                                 scan=self.scan_mode, log=self.log)
        except Exception as e:
            what = "error"
            self.log("image error: %r" % (e,))
        self.stats["images"][what] = self.stats["images"].get(what, 0) + 1

    # --------------------------------------------------------- the main loop
    def rewrite_instructions(self, instrs, res, inherit: bool):
        out: list = []
        gs = GState()
        if inherit:
            gs.fill = gs.stroke = None
        stack: list[GState] = []
        m = self.m

        def emit_fill(role):
            if gs.fill is None:
                return
            if isinstance(gs.fill, tuple) and gs.fill and gs.fill[0] == "pat":
                if gs.e_fill is not gs.fill:
                    out.extend(gs.fill[1])
                    gs.e_fill = gs.fill
                return
            col = m.map_color(gs.fill, role)
            if gs.e_fill != col:
                out.append(I(list(col), OP("rg")))
                gs.e_fill = col

        def emit_stroke(role):
            if gs.stroke is None:
                return
            if isinstance(gs.stroke, tuple) and gs.stroke and gs.stroke[0] == "pat":
                if gs.e_stroke is not gs.stroke:
                    out.extend(gs.stroke[1])
                    gs.e_stroke = gs.stroke
                return
            col = m.map_color(gs.stroke, role)
            if gs.e_stroke != col:
                out.append(I(list(col), OP("RG")))
                gs.e_stroke = col

        def set_color(is_fill, cs, comps):
            rgb = cs.to_rgb(comps)
            if is_fill:
                gs.fill, gs.fill_cs = rgb, cs
            else:
                gs.stroke, gs.stroke_cs = rgb, cs

        for it in instrs:
            if isinstance(it, pikepdf.ContentStreamInlineImage):
                emit_fill("fill")
                out.append(it)
                continue
            operands, operator = it.operands, it.operator
            op = str(operator)

            # ---- graphics state -------------------------------------------
            if op == "q":
                stack.append(gs.copy())
                out.append(it)
            elif op == "Q":
                if stack:
                    gs = stack.pop()
                out.append(it)

            # ---- colour operators: swallow, track ---------------------------
            elif op in ("g", "G"):
                set_color(op == "g", cspace.GRAY, [float(operands[0])])
            elif op in ("rg", "RG"):
                set_color(op == "rg", cspace.RGB, [float(v) for v in operands])
            elif op in ("k", "K"):
                set_color(op == "k", cspace.CMYK, [float(v) for v in operands])
            elif op in ("cs", "CS"):
                cs = cspace.resolve(operands[0], res)
                if cs.kind == "pattern":
                    if op == "cs":
                        gs.fill_cs, gs.fill = cs, None
                    else:
                        gs.stroke_cs, gs.stroke = cs, None
                else:
                    set_color(op == "cs", cs, cs.initial)
            elif op in ("sc", "scn", "SC", "SCN"):
                is_fill = op in ("sc", "scn")
                cs = gs.fill_cs if is_fill else gs.stroke_cs
                if cs.kind == "pattern":
                    name = operands[-1] if operands and isinstance(operands[-1], pikepdf.Name) else None
                    if name is not None:
                        try:
                            pat = res["/Pattern"][name]
                            self.rewrite_pattern(pat, res)
                        except Exception:
                            pass
                        cs_name = I([Name.Pattern], OP("cs" if is_fill else "CS"))
                        if cs.base is not None:
                            # uncoloured pattern: its colour comes from the base space; remap it
                            # and select it through a [/Pattern /DeviceRGB] colour space
                            comps = [float(v) for v in operands[:-1]]
                            mapped = m.map_color(cs.base.to_rgb(comps), "fill")
                            self._ensure_pattern_cs(res)
                            ops = [I([Name("/PDFDarkPCS")], OP("cs" if is_fill else "CS")),
                                   I([float(v) for v in mapped] + [name], OP("scn" if is_fill else "SCN"))]
                        else:
                            ops = [cs_name, I([name], OP("scn" if is_fill else "SCN"))]
                        if is_fill:
                            gs.fill = ("pat", ops)
                        else:
                            gs.stroke = ("pat", ops)
                else:
                    comps = [float(v) for v in operands if not isinstance(v, pikepdf.Name)]
                    if len(comps) < cs.ncomp:
                        comps += [0.0] * (cs.ncomp - len(comps))
                    set_color(is_fill, cs, comps)

            # ---- text state ----------------------------------------------------
            elif op == "Tr":
                gs.tr = int(operands[0])
                out.append(it)
            elif op in TEXT_SHOW:
                if gs.tr in (0, 2, 4, 6):
                    emit_fill("text")
                if gs.tr in (1, 2, 5, 6):
                    emit_stroke("text")
                out.append(it)

            # ---- path painting ----------------------------------------------------
            elif op in FILL_OPS or op in STROKE_OPS:
                if op in FILL_OPS:
                    emit_fill("fill")
                if op in STROKE_OPS:
                    emit_stroke("stroke")
                out.append(it)

            # ---- shading ----------------------------------------------------
            elif op == "sh":
                try:
                    self.rewrite_shading(res["/Shading"][operands[0]])
                except Exception:
                    pass
                out.append(it)

            # ---- XObjects ----------------------------------------------------
            elif op == "Do":
                try:
                    xo = res["/XObject"][operands[0]]
                    sub = str(xo.get("/Subtype"))
                except Exception:
                    xo, sub = None, ""
                if sub == "/Form":
                    emit_fill("fill")
                    emit_stroke("stroke")
                    self.rewrite_form(xo, res)
                elif sub == "/Image":
                    if bool(xo.get("/ImageMask", False)):
                        emit_fill("fill")
                    self.do_image(xo)
                out.append(it)
            else:
                out.append(it)
        return out

    def _ensure_pattern_cs(self, res):
        try:
            if "/ColorSpace" not in res:
                res["/ColorSpace"] = Dictionary()
            if "/PDFDarkPCS" not in res["/ColorSpace"]:
                res["/ColorSpace"]["/PDFDarkPCS"] = Array([Name.Pattern, Name.DeviceRGB])
        except Exception:
            pass
