"""Syntax-highlighting themes.  `default` is the user's own palette."""
from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Theme:
    name: str
    page_bg: str = "#181818"
    code_bg: str = "#1E1E1E"
    code_border: str = "#2C2C2C"
    chip_bg: str = "#2A2A2A"      # inline-code chip
    fg: str = "#D4D4D4"
    type: str = "#FF79C6"         # int float double char bool void long auto
    keyword: str = "#C586C0"      # if else for while return class new ...
    number: str = "#F1FA8C"
    string: str = "#CE9178"
    comment: str = "#6A9955"
    function: str = "#61AFEF"
    variable: str = "#9CDCFE"
    cls: str = "#4EC9B0"          # user types / classes / STL
    operator: str = "#D4D4D4"
    brackets: tuple = ("#FFD700", "#DA70D6", "#179FFF")
    preproc: str = "#C586C0"
    lineno: str = "#858585"
    assign: str = "#FF79C6"       # pseudocode <- and :=
    pkeyword: str = "#C586C0"     # pseudocode keywords
    algname: str = "#61AFEF"      # MERGE-SORT, PARTITION
    comment_italic: bool = True

    def color(self, kind: str) -> str:
        return {
            "type": self.type, "keyword": self.keyword, "number": self.number,
            "string": self.string, "comment": self.comment, "function": self.function,
            "variable": self.variable, "class": self.cls, "operator": self.operator,
            "preproc": self.preproc, "lineno": self.lineno, "assign": self.assign,
            "pkeyword": self.pkeyword, "algname": self.algname, "plain": self.fg,
        }[kind]


DEFAULT = Theme(name="Custom default (Devesh)")

VSCODE_DARK_PLUS = Theme(
    name="VS Code Dark+", page_bg="#181818", code_bg="#1E1E1E",
    type="#4EC9B0", keyword="#C586C0", number="#B5CEA8", string="#CE9178",
    comment="#6A9955", function="#DCDCAA", variable="#9CDCFE", cls="#4EC9B0",
    operator="#D4D4D4", preproc="#C586C0", lineno="#858585",
    assign="#D4D4D4", pkeyword="#569CD6", algname="#DCDCAA",
)
ONE_DARK_PRO = Theme(
    name="One Dark Pro", page_bg="#21252B", code_bg="#282C34", code_border="#3A3F4B",
    chip_bg="#2C313A", fg="#ABB2BF",
    type="#E5C07B", keyword="#C678DD", number="#D19A66", string="#98C379",
    comment="#5C6370", function="#61AFEF", variable="#E06C75", cls="#E5C07B",
    operator="#56B6C2", brackets=("#E5C07B", "#C678DD", "#61AFEF"),
    preproc="#C678DD", lineno="#4B5263", assign="#56B6C2", pkeyword="#C678DD",
    algname="#61AFEF",
)
DRACULA = Theme(
    name="Dracula", page_bg="#21222C", code_bg="#282A36", code_border="#3B3D4D",
    chip_bg="#303241", fg="#F8F8F2",
    type="#8BE9FD", keyword="#FF79C6", number="#BD93F9", string="#F1FA8C",
    comment="#6272A4", function="#50FA7B", variable="#F8F8F2", cls="#8BE9FD",
    operator="#FF79C6", brackets=("#F1FA8C", "#FF79C6", "#8BE9FD"),
    preproc="#FF79C6", lineno="#6272A4", assign="#FF79C6", pkeyword="#FF79C6",
    algname="#50FA7B",
)
MONOKAI = Theme(
    name="Monokai", page_bg="#1E1F1C", code_bg="#272822", code_border="#3B3C35",
    chip_bg="#31322B", fg="#F8F8F2",
    type="#66D9EF", keyword="#F92672", number="#AE81FF", string="#E6DB74",
    comment="#75715E", function="#A6E22E", variable="#F8F8F2", cls="#A6E22E",
    operator="#F92672", brackets=("#E6DB74", "#F92672", "#66D9EF"),
    preproc="#F92672", lineno="#90908A", assign="#F92672", pkeyword="#F92672",
    algname="#A6E22E",
)
GITHUB_DARK = Theme(
    name="GitHub Dark", page_bg="#0D1117", code_bg="#161B22", code_border="#30363D",
    chip_bg="#21262D", fg="#C9D1D9",
    type="#FFA657", keyword="#FF7B72", number="#79C0FF", string="#A5D6FF",
    comment="#8B949E", function="#D2A8FF", variable="#C9D1D9", cls="#FFA657",
    operator="#FF7B72", brackets=("#E3B341", "#D2A8FF", "#79C0FF"),
    preproc="#FF7B72", lineno="#6E7681", assign="#FF7B72", pkeyword="#FF7B72",
    algname="#D2A8FF",
)

PRESETS = {t.name: t for t in (DEFAULT, VSCODE_DARK_PLUS, ONE_DARK_PRO, DRACULA, MONOKAI, GITHUB_DARK)}
