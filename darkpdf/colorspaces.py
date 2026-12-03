"""PDF colour-space resolution: anything -> sRGB tuple."""
from __future__ import annotations

import math

import pikepdf
from pikepdf import Name

from .color import cmyk_to_rgb


# ----------------------------------------------------------------------------
# PDF functions (types 0, 2, 3, 4) — enough for tint transforms and shadings
# ----------------------------------------------------------------------------
def _num(x):
    return float(x)


def eval_function(fn, inputs):
    ft = int(fn.get("/FunctionType"))
    dom = [float(v) for v in fn.get("/Domain", [0, 1])]
    x = [min(max(v, dom[2 * i]), dom[2 * i + 1]) for i, v in enumerate(inputs)]
    rng = fn.get("/Range")
    out = None
    if ft == 2:
        c0 = [float(v) for v in fn.get("/C0", [0.0])]
        c1 = [float(v) for v in fn.get("/C1", [1.0])]
        n = float(fn.get("/N", 1))
        t = x[0] ** n if x[0] > 0 or n == int(n) else 0.0
        out = [a + t * (b - a) for a, b in zip(c0, c1)]
    elif ft == 3:
        fns = list(fn["/Functions"])
        bounds = [float(v) for v in fn.get("/Bounds", [])]
        enc = [float(v) for v in fn["/Encode"]]
        d0, d1 = dom[0], dom[1]
        edges = [d0] + bounds + [d1]
        k = 0
        for i in range(len(fns)):
            if x[0] >= edges[i]:
                k = i
        lo, hi = edges[k], edges[k + 1]
        e0, e1 = enc[2 * k], enc[2 * k + 1]
        t = e0 if hi == lo else e0 + (x[0] - lo) * (e1 - e0) / (hi - lo)
        out = eval_function(fns[k], [t])
    elif ft == 0:
        size = [int(v) for v in fn["/Size"]]
        m, n = len(size), len(rng) // 2
        bps = int(fn["/BitsPerSample"])
        data = bytes(fn.read_bytes())
        enc = [float(v) for v in fn.get("/Encode", sum(([0, s - 1] for s in size), []))]
        dec = [float(v) for v in fn.get("/Decode", rng)]
        idx = []
        for i in range(m):
            e = enc[2 * i] + (x[i] - dom[2 * i]) * (enc[2 * i + 1] - enc[2 * i]) / ((dom[2 * i + 1] - dom[2 * i]) or 1)
            idx.append(int(round(min(max(e, 0), size[i] - 1))))
        flat, stride = 0, 1
        for i in range(m):
            flat += idx[i] * stride
            stride *= size[i]
        maxv = (1 << bps) - 1
        res = []
        for j in range(n):
            pos = (flat * n + j) * bps
            if bps == 8:
                v = data[pos // 8]
            elif bps == 16:
                v = (data[pos // 8] << 8) | data[pos // 8 + 1]
            else:
                v = (data[pos // 8] >> (8 - bps - pos % 8)) & maxv
            res.append(dec[2 * j] + v * (dec[2 * j + 1] - dec[2 * j]) / maxv)
        out = res
    elif ft == 4:
        out = _run_ps(bytes(fn.read_bytes()).decode("latin-1"), x)
    else:
        raise ValueError("function type %s" % ft)
    if rng is not None:
        r = [float(v) for v in rng]
        out = [min(max(v, r[2 * i]), r[2 * i + 1]) for i, v in enumerate(out)]
    return out


def _run_ps(src, stack):
    toks = src.replace("{", " { ").replace("}", " } ").split()
    pos = 0

    def parse_block(i):
        block = []
        while i < len(toks):
            t = toks[i]
            if t == "{":
                sub, i = parse_block(i + 1)
                block.append(sub)
                continue
            if t == "}":
                return block, i + 1
            block.append(t)
            i += 1
        return block, i

    prog, _ = parse_block(1)
    st = list(stack)

    def run(block):
        i = 0
        while i < len(block):
            t = block[i]
            if isinstance(t, list):
                nxt = block[i + 1] if i + 1 < len(block) else None
                if nxt == "if":
                    if st.pop():
                        run(t)
                    i += 2
                    continue
                if isinstance(nxt, list) and i + 2 < len(block) and block[i + 2] == "ifelse":
                    (run(t) if st.pop() else run(nxt))
                    i += 3
                    continue
                i += 1
                continue
            i += 1
            try:
                st.append(float(t))
                continue
            except ValueError:
                pass
            if t == "add": b, a = st.pop(), st.pop(); st.append(a + b)
            elif t == "sub": b, a = st.pop(), st.pop(); st.append(a - b)
            elif t == "mul": b, a = st.pop(), st.pop(); st.append(a * b)
            elif t == "div": b, a = st.pop(), st.pop(); st.append(a / b if b else 0.0)
            elif t == "idiv": b, a = st.pop(), st.pop(); st.append(float(int(a) // int(b)) if b else 0.0)
            elif t == "mod": b, a = st.pop(), st.pop(); st.append(float(int(a) % int(b)) if b else 0.0)
            elif t == "neg": st.append(-st.pop())
            elif t == "abs": st.append(abs(st.pop()))
            elif t == "sqrt": st.append(math.sqrt(max(st.pop(), 0)))
            elif t == "sin": st.append(math.sin(math.radians(st.pop())))
            elif t == "cos": st.append(math.cos(math.radians(st.pop())))
            elif t == "exp": b, a = st.pop(), st.pop(); st.append(a ** b)
            elif t == "ln": st.append(math.log(max(st.pop(), 1e-12)))
            elif t == "log": st.append(math.log10(max(st.pop(), 1e-12)))
            elif t == "cvi" or t == "truncate": st.append(float(int(st.pop())))
            elif t == "cvr": pass
            elif t == "floor": st.append(math.floor(st.pop()))
            elif t == "ceiling": st.append(math.ceil(st.pop()))
            elif t == "round": st.append(math.floor(st.pop() + 0.5))
            elif t == "dup": st.append(st[-1])
            elif t == "pop": st.pop()
            elif t == "exch": st[-1], st[-2] = st[-2], st[-1]
            elif t == "copy":
                n = int(st.pop()); st.extend(st[-n:] if n else [])
            elif t == "index":
                n = int(st.pop()); st.append(st[-1 - n])
            elif t == "roll":
                j, n = int(st.pop()), int(st.pop())
                if n > 0:
                    j %= n
                    seg = st[-n:]
                    st[-n:] = seg[-j:] + seg[:-j] if j else seg
            elif t == "eq": b, a = st.pop(), st.pop(); st.append(a == b)
            elif t == "ne": b, a = st.pop(), st.pop(); st.append(a != b)
            elif t == "gt": b, a = st.pop(), st.pop(); st.append(a > b)
            elif t == "ge": b, a = st.pop(), st.pop(); st.append(a >= b)
            elif t == "lt": b, a = st.pop(), st.pop(); st.append(a < b)
            elif t == "le": b, a = st.pop(), st.pop(); st.append(a <= b)
            elif t == "and": b, a = st.pop(), st.pop(); st.append(bool(a) and bool(b))
            elif t == "or": b, a = st.pop(), st.pop(); st.append(bool(a) or bool(b))
            elif t == "not": st.append(not st.pop())
            elif t == "true": st.append(True)
            elif t == "false": st.append(False)
            else:
                raise ValueError("ps op " + t)

    run(prog)
    return [float(v) for v in st]


# ----------------------------------------------------------------------------
class ColorSpace:
    """Resolved colour space: ncomp + to_rgb(list[float]) -> (r,g,b)."""

    def __init__(self, kind, ncomp, to_rgb, initial, base=None):
        self.kind, self.ncomp, self.to_rgb, self.initial, self.base = kind, ncomp, to_rgb, initial, base


def _gray(c): g = min(max(c[0], 0), 1); return (g, g, g)
def _rgb(c): return tuple(min(max(v, 0), 1) for v in c[:3])
def _cmyk(c): return cmyk_to_rgb(*c[:4])


GRAY = ColorSpace("gray", 1, _gray, [0.0])
RGB = ColorSpace("rgb", 3, _rgb, [0.0, 0.0, 0.0])
CMYK = ColorSpace("cmyk", 4, _cmyk, [0.0, 0.0, 0.0, 1.0])
PATTERN = ColorSpace("pattern", 0, None, [])


def _lab_to_rgb(wp):
    xw, yw, zw = [float(v) for v in wp]

    def f(c):
        L, a, b = c[:3]
        fy = (L + 16) / 116
        fx, fz = fy + a / 500, fy - b / 200
        g = lambda t: t ** 3 if t > 6 / 29 else 3 * (6 / 29) ** 2 * (t - 4 / 29)
        X, Y, Z = xw * g(fx), yw * g(fy), zw * g(fz)
        # Bradford-adapted D50 XYZ -> linear sRGB
        r = 3.1338561 * X - 1.6168667 * Y - 0.4906146 * Z
        gg = -0.9787684 * X + 1.9161415 * Y + 0.0334540 * Z
        b2 = 0.0719453 * X - 0.2289914 * Y + 1.4052427 * Z
        enc = lambda v: 12.92 * v if v <= 0.0031308 else 1.055 * max(v, 0) ** (1 / 2.4) - 0.055
        return tuple(min(max(enc(v), 0), 1) for v in (r, gg, b2))
    return f


def resolve(obj, resources, _depth=0) -> ColorSpace:
    """Resolve a colour-space name/array to a ColorSpace."""
    if _depth > 6:
        return GRAY
    if isinstance(obj, pikepdf.Name):
        n = str(obj)[1:]
        if n in ("DeviceGray", "G", "CalGray"): return GRAY
        if n in ("DeviceRGB", "RGB", "CalRGB"): return RGB
        if n in ("DeviceCMYK", "CMYK"): return CMYK
        if n == "Pattern": return PATTERN
        try:
            sub = resources["/ColorSpace"][obj]
        except Exception:
            return GRAY
        return resolve(sub, resources, _depth + 1)
    if isinstance(obj, pikepdf.Array) and len(obj) > 0:
        kind = str(obj[0])[1:]
        if kind == "ICCBased":
            n = int(obj[1].get("/N", 3))
            return {1: GRAY, 3: RGB, 4: CMYK}.get(n, RGB)
        if kind in ("DeviceGray", "CalGray", "G"): return GRAY
        if kind in ("DeviceRGB", "CalRGB", "RGB"): return RGB
        if kind in ("DeviceCMYK", "CMYK"): return CMYK
        if kind == "Lab":
            wp = obj[1].get("/WhitePoint", [0.9642, 1.0, 0.8249])
            return ColorSpace("lab", 3, _lab_to_rgb(wp), [0.0, 0.0, 0.0])
        if kind == "Pattern":
            base = resolve(obj[1], resources, _depth + 1) if len(obj) > 1 else None
            return ColorSpace("pattern", 0, None, [], base)
        if kind in ("Indexed", "I"):
            base = resolve(obj[1], resources, _depth + 1)
            hival = int(obj[2])
            lookup = obj[3]
            data = bytes(lookup.read_bytes()) if isinstance(lookup, pikepdf.Stream) else bytes(lookup)
            nb = base.ncomp

            def to_rgb(c, base=base, data=data, nb=nb, hival=hival):
                i = min(max(int(round(c[0])), 0), hival)
                comps = [data[i * nb + j] / 255.0 for j in range(nb)]
                if base.kind == "lab":
                    comps = [comps[0] * 100, comps[1] * 255 - 128, comps[2] * 255 - 128]
                return base.to_rgb(comps)
            cs = ColorSpace("indexed", 1, to_rgb, [0.0], base)
            cs.palette = (base, data, hival)
            return cs
        if kind in ("Separation", "DeviceN"):
            alt = resolve(obj[2], resources, _depth + 1)
            tint = obj[3]
            names = [str(obj[1])] if kind == "Separation" else [str(n) for n in obj[1]]
            n = len(names)

            def to_rgb(c, alt=alt, tint=tint, names=names, kind=kind):
                if kind == "Separation" and names[0] == "/None":
                    return (1, 1, 1)
                try:
                    return alt.to_rgb(eval_function(tint, list(c)))
                except Exception:
                    g = 1 - min(max(c[0], 0), 1)
                    return (g, g, g)
            return ColorSpace("sep", n, to_rgb, [1.0] * n)
    return GRAY
