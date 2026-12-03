"""Language detection and tokenisation -> per-character semantic kinds."""
from __future__ import annotations

import re

from pygments.lexers import CLexer, CppLexer, JavaLexer, JavascriptLexer, PythonLexer
from pygments.token import Token

LANGS = ["c", "cpp", "java", "python", "javascript", "pseudocode"]

_PAIRS = {"(": ")", "[": "]", "{": "}"}
_CLOSE = {v: k for k, v in _PAIRS.items()}

STL = {
    "vector", "map", "set", "unordered_map", "unordered_set", "multimap", "multiset", "string", "pair",
    "list", "queue", "deque", "stack", "priority_queue", "array", "tuple", "optional", "shared_ptr",
    "unique_ptr", "weak_ptr", "iterator", "size_t", "ssize_t", "ostream", "istream", "bitset", "function",
    "std", "uint8_t", "uint16_t", "uint32_t", "uint64_t", "int8_t", "int16_t", "int32_t", "int64_t",
    "string_view", "FILE",
}
_TYPEISH_KW = {"true", "false", "nullptr", "NULL", "None", "True", "False", "null", "undefined", "this", "self"}

# ----------------------------------------------------------------------------
# detection
# ----------------------------------------------------------------------------
_PATTERNS = {
    "python": [r"^\s*def\s+\w+\s*\(.*\)\s*:", r"^\s*(elif|except|finally)\b", r"^\s*import\s+\w+", r"^\s*from\s+\w+\s+import",
               r"\bprint\(", r"\bself\b", r":\s*$", r"\brange\(", r"\blen\(", r"^\s*#(?!include|define)", r"\bTrue\b|\bFalse\b|\bNone\b",
               r"\bin\s+range\b", r"\bdef\b"],
    "java": [r"\bpublic\s+(static\s+)?(final\s+)?(void|class|int|String)", r"System\.out", r"\bString\[\]", r"\b(extends|implements)\b",
             r"@Override", r"\bnew\s+\w+<.*>\(", r"\bimport\s+java", r"\bprivate\s+\w+", r"\bArrayList<|HashMap<|\bScanner\b", r"\bfinal\b"],
    "cpp": [r"#\s*include\s*<(iostream|vector|map|set|algorithm|bits|string|queue|stack|cmath|unordered)", r"\bstd::", r"\bcout\b|\bcin\b",
            r"\busing\s+namespace\b", r"\bvector\s*<", r"\b(map|set|unordered_map|pair|queue|stack)\s*<", r"::", r"\btemplate\s*<",
            r"\bnullptr\b", r"\bclass\s+\w+\s*[{:]", r"\bauto\b", r"->", r"\bendl\b", r"\bbool\b", r"\bstring\b"],
    "c": [r"#\s*include\s*<(stdio|stdlib|string|math)\.h>", r"\bprintf\s*\(", r"\bscanf\s*\(", r"\bmalloc\s*\(", r"\bfree\s*\(",
          r"\bint\s+main\s*\(", r"\bstruct\s+\w+\s*\{", r"\btypedef\b", r"\bNULL\b", r"->"],
    "javascript": [r"\bfunction\b", r"=>", r"\bconst\s+\w+", r"\blet\s+\w+", r"\bconsole\.log\b", r"\bvar\s+\w+", r"===", r"\brequire\(",
                   r"\bdocument\.", r"\bnull\b|\bundefined\b"],
    "pseudocode": [r"[←▷⇐]", r":=", r"\bthen\s*$", r"\bdo\s*$", r"\brepeat\b", r"\buntil\b", r"\bend\s+(if|for|while|procedure|function)\b",
                   r"\bfor\s+\w+\s*(←|:=|=).*\b(to|downto)\b", r"\bprocedure\b", r"^\s*(\d+\s+)?(if|else|elseif)\b[^{;]*$",
                   r"^\s*\d+\s+(for|while|if|return|else)\b", r"^[A-Z][A-Z0-9]*(-[A-Z0-9]+)+\s*\(", r"\b(and|or|not)\b"],
}


def detect_language(text: str) -> str:
    sc = {k: 0.0 for k in _PATTERNS}
    for lang, pats in _PATTERNS.items():
        for p in pats:
            n = len(re.findall(p, text, re.M))
            if n:
                sc[lang] += min(n, 3) * (2.5 if lang in ("cpp", "java") and "::" in p else 1.0)
    braces = text.count("{") + text.count("}")
    semis = text.count(";")
    if "←" in text or "▷" in text:
        sc["pseudocode"] += 6
    if re.search(r"^[A-Z][A-Z0-9]*(-[A-Z0-9]+)+\s*\(", text, re.M):
        sc["pseudocode"] += 3
    if braces + semis >= 3:
        sc["pseudocode"] *= 0.4
        sc["python"] *= 0.3
        sc["cpp"] += 0.5          # brace languages default towards C++
    if braces + semis == 0 and sc["python"] > 0:
        sc["python"] += 1
    best = max(sc, key=lambda k: sc[k])
    if sc[best] <= 0:
        return "cpp" if braces + semis else "pseudocode"
    if best == "c" and sc["cpp"] >= sc["c"] and sc["cpp"] > 0:
        best = "cpp"
    return best


# ----------------------------------------------------------------------------
# pygments-based
# ----------------------------------------------------------------------------
_LEXERS = {"c": CLexer, "cpp": CppLexer, "java": JavaLexer, "python": PythonLexer, "javascript": JavascriptLexer}


def _kind_of(tt) -> str:
    if tt in Token.Comment.Preproc or tt in Token.Comment.PreprocFile:
        return "preproc"
    if tt in Token.Comment:
        return "comment"
    if tt in Token.Keyword.Type:
        return "type"
    if tt in Token.Keyword.Constant:
        return "type"
    if tt in Token.Keyword:
        return "keyword"
    if tt in Token.Name.Builtin.Pseudo:
        return "variable"
    if tt in Token.Name.Builtin:
        return "function"
    if tt in Token.Name.Function or tt in Token.Name.Function.Magic:
        return "function"
    if tt in Token.Name.Class or tt in Token.Name.Namespace or tt in Token.Name.Decorator or tt in Token.Name.Exception:
        return "class"
    if tt in Token.Name:
        return "name"
    if tt in Token.Literal.Number:
        return "number"
    if tt in Token.Literal.String:
        return "string"
    if tt in Token.Operator:
        return "operator"
    if tt in Token.Punctuation:
        return "punct"
    return "plain"


def _tokens_pygments(text: str, lang: str):
    lx = _LEXERS[lang](stripnl=False, ensurenl=False, stripall=False)
    return [(i, i + len(v), _kind_of(tt)) for i, tt, v in lx.get_tokens_unprocessed(text) if v]


# ----------------------------------------------------------------------------
# pseudocode lexer (hand-written)
# ----------------------------------------------------------------------------
_PKW = {"for", "to", "downto", "do", "if", "then", "else", "elseif", "while", "repeat", "until", "return", "procedure",
        "function", "end", "begin", "and", "or", "not", "in", "each", "of", "call", "error", "print", "break", "continue",
        "let", "be", "new", "goto", "output", "input", "swap", "exit", "true", "false", "nil", "null", "yield", "foreach",
        "otherwise", "case", "switch", "default", "step", "is", "with", "from", "by", "set", "while", "else"}
_PTYPES = {"int", "integer", "float", "double", "char", "bool", "boolean", "void", "long", "string"}
_PSEUDO_RE = re.compile(r"""
  (?P<comment>▷[^\n]*|//[^\n]*|/\*.*?\*/)
 |(?P<string>"[^"\n]*")
 |(?P<assign>←|:=|<-)
 |(?P<algname>\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+(?=\s*\()|\b[A-Z]{3,}(?=\s*\())
 |(?P<number>\b\d+(?:\.\d+)?\b|∞)
 |(?P<word>[A-Za-z_][A-Za-z_0-9]*['′]?)
 |(?P<bracket>[()\[\]{}])
 |(?P<op>[<>=!+\-*/%^&|~≤≥≠≈∧∨¬→⇐⌊⌋⌈⌉ΘΩ∈∉∪∩⊆.,:;×÷·])
 |(?P<other>\S)
""", re.X | re.S)


def _tokens_pseudo(text: str):
    toks = []
    for m in _PSEUDO_RE.finditer(text):
        k = m.lastgroup
        s, e = m.span()
        if k == "word":
            w = m.group().rstrip("'′").lower()
            nxt = text[e:e + 40].lstrip(" ")
            if w in _PKW:
                k = "pkeyword"
            elif w in _PTYPES:
                k = "type"
            elif nxt.startswith("("):
                k = "function"
            else:
                k = "name"
        elif k == "op":
            k = "operator"
        elif k == "other":
            k = "operator"
        elif k == "bracket":
            k = "punct"
        toks.append((s, e, k))
    return toks


# ----------------------------------------------------------------------------
# post-processing and public entry point
# ----------------------------------------------------------------------------
_DECL_RE = re.compile(r"[ \t]*[*&]*[ \t]*[A-Za-z_]")


def tokenize(text: str, lang: str):
    """Return a list of per-character kind strings, len == len(text).

    Kinds: type keyword number string comment function variable class
    operator preproc lineno assign pkeyword algname plain bracket0/1/2
    """
    toks = _tokens_pseudo(text) if lang == "pseudocode" else _tokens_pygments(text, lang if lang in _LEXERS else "cpp")
    kinds = ["plain"] * len(text)

    def nxt_nonspace(pos):
        j = pos
        while j < len(text) and text[j] in " \t":
            j += 1
        return text[j] if j < len(text) else ""

    prev_word = ""
    prev_kind = ""
    depth = 0
    stack: list[int] = []
    for idx, (s, e, k) in enumerate(toks):
        w = text[s:e]
        final = k
        if k == "name":
            final = "variable"
            after = nxt_nonspace(e)
            if prev_kind == "operator" and prev_word in (".", "->") and after != "(":
                final = "variable"
            elif after == "(":
                final = "function"
            elif w in STL or w in ("std",):
                final = "class"
            elif prev_word in ("class", "struct", "enum", "new", "typename", "interface", "extends", "implements", "union", "namespace") and \
                    lang != "pseudocode":
                final = "class"
            elif w[:1].isupper() and any(c.islower() for c in w) and lang != "pseudocode":
                final = "class"
            elif lang in ("c", "cpp", "java") and _DECL_RE.match(text, e) and not (prev_kind == "operator" and prev_word in (".", "->")):
                tail = text[e:e + 24]
                m = re.match(r"[ \t]*[*&]*[ \t]*([A-Za-z_]\w*)", tail)
                if m and m.group(1) not in ("and", "or", "not", "if", "else", "for", "while", "return", "in", "is"):
                    final = "class"
            elif lang == "pseudocode":
                final = "variable"
        elif k == "type" and w in _TYPEISH_KW and lang != "pseudocode":
            final = "type"
        elif k == "punct":
            if w in _PAIRS:
                stack.append(depth % 3)
                final = "bracket%d" % (depth % 3)
                depth += 1
            elif w in _CLOSE:
                d = stack.pop() if stack else 0
                depth = max(0, depth - 1)
                final = "bracket%d" % d
            else:
                final = "operator"
        for i in range(s, e):
            kinds[i] = final
        if k not in ("comment",) and w.strip():
            prev_word, prev_kind = w, k
    return kinds
