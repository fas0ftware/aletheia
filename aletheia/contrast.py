"""Text that is hard to read, found in the CSS without a browser.

Without layout nobody can know what lies behind every word, so only sure cases are reported: a rule that sets the text and the
background colour together, for something that is on the page. Rules for hover, dark mode, print or a screen width are left out.
"""

from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass, field

NAMED = {"black": "#000", "white": "#fff", "red": "#f00", "green": "#008000", "blue": "#00f", "yellow": "#ff0", "orange": "#ffa500", "purple": "#800080",
         "gray": "#808080", "grey": "#808080", "silver": "#c0c0c0", "maroon": "#800000", "navy": "#000080", "teal": "#008080", "olive": "#808000",
         "lime": "#0f0", "aqua": "#0ff", "cyan": "#0ff", "fuchsia": "#f0f", "magenta": "#f0f", "pink": "#ffc0cb", "gold": "#ffd700", "tomato": "#ff6347",
         "lightgray": "#d3d3d3", "lightgrey": "#d3d3d3", "darkgray": "#a9a9a9", "darkgrey": "#a9a9a9", "dimgray": "#696969", "dimgrey": "#696969",
         "gainsboro": "#dcdcdc", "whitesmoke": "#f5f5f5", "skyblue": "#87ceeb", "steelblue": "#4682b4", "crimson": "#dc143c", "coral": "#ff7f50"}
STRING = {q: re.compile(rf"[^{q}\\\n]*(?:\\.[^{q}\\\n]*)*{q}", re.S) for q in "\"'"}
HIDDEN = re.compile(r"none|hidden|0(px|r?em|%)?")
MAX_NAME = 80


@dataclass
class Rule:
    """What one selector says in the end, over all style sheets of a page."""
    source: str = ""
    props: dict = field(default_factory=dict)


def without_comments(css: str) -> str:
    out, at = [], 0
    while (start := css.find("/*", at)) >= 0:
        out.append(css[at:start])
        end = css.find("*/", start + 2)
        if end < 0:
            return " ".join(out)
        at = end + 2
    return " ".join([*out, css[at:]])


def rules(css: str) -> list[tuple[str, dict]]:
    """(selector, declarations) of the plain rules. One pass, whatever the file holds."""
    css, out, stack = without_comments(css), [], []     # stack: a dict for a rule, True for a block to look into, False to skip
    at = last = 0
    mark = re.compile(r"[{};\"']")

    def declare(text):
        if stack and isinstance(stack[-1], dict):
            name, colon, value = text.partition(":")
            name = name.strip()
            if colon and name:
                name = name if name.startswith("--") else name.lower()
                stack[-1].pop(name, None)                    # the order matters: background after background-color
                stack[-1][name] = value.split("!")[0].strip()
    while m := mark.search(css, at):
        at = m.end()
        if m[0] in STRING:
            end = STRING[m[0]].match(css, at)
            line = css.find("\n", at)
            at = end.end() if end else line if line >= 0 else len(css)
            continue
        text = css[last:m.start()]
        last = at
        if m[0] == "{":
            head = " ".join(text.split())
            inside = not stack or stack[-1] is True
            if not inside:
                stack.append(False)
            elif head.startswith("@"):
                stack.append(head.lower().startswith(("@layer", "@supports")))
            else:
                stack.append({})
                out.append((head, stack[-1]))
        else:
            declare(text)
            if m[0] == "}" and stack:
                stack.pop()
    return out


def cascade(sheets: list[tuple[str, list]]) -> dict[str, Rule]:
    """Later sheets win. A selector list such as "a, .b" counts for each of its parts."""
    found: dict[str, Rule] = {}
    for source, sheet in sheets:
        for head, props in sheet:
            if "(" in head:
                continue
            for selector in {" ".join(s.split()) for s in head.split(",")}:
                rule = found.setdefault(selector, Rule())
                if {"color", "background", "background-color"} & props.keys():
                    rule.source = source
                for k, v in props.items():
                    rule.props.pop(k, None)
                    rule.props[k] = v
    return found


def resolve(value: str, variables: dict, depth: int = 0) -> str:
    """Put the values of :root in place of var(--name)."""
    value = value.strip()
    m = re.fullmatch(r"var\(\s*(--[\w-]+)\s*(?:,(.*))?\)", value, re.S)
    if not m or depth > 8:
        return value
    return resolve(variables.get(m[1], m[2] or ""), variables, depth + 1)


def colour(text: str) -> tuple[float, float, float] | None:
    """Red, green and blue from 0 to 1; None when see-through or not understood."""
    text = text.strip().lower()
    text = NAMED.get(text, text)
    if m := re.fullmatch(r"#([0-9a-f]{3,8})", text):
        h = m[1]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h)
        if len(h) not in (6, 8) or len(h) == 8 and h[6:] != "ff":
            return None
        return int(h[:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255
    m = re.fullmatch(r"(rgb|hsl)a?\(([^()]{5,80})\)", text)
    parts = re.split(r"[\s,/]+", m[2].strip()) if m else []
    if m is None or len(parts) not in (3, 4) or len(parts) == 4 and parts[3] not in ("1", "1.0", "100%"):
        return None
    try:
        a, b, c = (float(p.removesuffix("deg").removesuffix("%")) for p in parts[:3])
    except ValueError:
        return None
    if m[1] == "hsl":
        r, g, b = colorsys.hls_to_rgb(a / 360 % 1, min(1, max(0, c / 100)), min(1, max(0, b / 100)))
        return r, g, b
    r, g, b = (min(1, max(0, v / (100 if p.endswith("%") else 255))) for v, p in zip((a, b, c), parts))
    return r, g, b


def ratio(a: tuple, b: tuple) -> float:
    """1 to 21, as WCAG 2 defines it."""
    def light(c):
        r, g, b = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def pair(props: dict, variables: dict) -> tuple | None:
    """(text colour, background) when the rule sets both to plain colours."""
    back = None
    for name, value in props.items():                 # in the order they count
        value = resolve(value, variables) if name in ("background", "background-color", "background-image") else ""
        if name == "background":
            back = colour(value)
        elif name == "background-color" and back != "picture":
            back = colour(value)
        elif name == "background-image" and value != "none":
            back = "picture"
    front = colour(resolve(props.get("color", ""), variables))
    if front is None or back is None or back == "picture":
        return None
    if any(HIDDEN.fullmatch(props.get(k, "")) for k in ("display", "visibility", "font-size", "opacity")):
        return None
    return front, back


def needed(props: dict, variables: dict) -> float:
    """4.5 for small text. When the size is not in the rule it may be large, and then 3 is enough."""
    m = re.fullmatch(r"(\d{0,4}\.?\d{1,4})(px|rem|pt)", resolve(props.get("font-size", ""), variables))
    if not m:
        return 3
    size = float(m[1]) * {"px": 1, "rem": 16, "pt": 4 / 3}[m[2]]
    bold = props.get("font-weight", "") in ("bold", "600", "700", "800", "900")
    return 3 if size >= 24 or bold and size >= 18.6 else 4.5


def on_page(selector: str, tags: set, classes: set, ids: set) -> bool:
    if re.search(r"[:\[\\*&%]", selector):            # states and attributes: not sure enough
        return False
    parts = re.findall(r"([.#]?)([\w-]+)", selector)
    return bool(parts) and all(name in (classes if kind == "." else ids) if kind else name.lower() in tags for kind, name in parts)


def show(c: tuple) -> str:
    return "#" + "".join(f"{round(x * 255):02x}" for x in c)


def hard_to_read(page, sheets: list[tuple[str, list]]) -> list[str]:
    """Lines such as "https://a.example/a.css: .button (2.1:1, #ffffff on #aaaaaa)"."""
    found = cascade(sheets)
    variables = {k: v for s in (":root", "html", "body") for k, v in (found[s].props if s in found else {}).items() if k.startswith("--")}
    out = []
    checks = [(r.source, s, r.props) for s, r in found.items() if "color" in r.props and on_page(s, page.tags, page.classes, page.ids)]
    checks += [(page.url, f"<{tag} style>", rules("x{" + style + "}")[0][1]) for tag, style in page.styled]
    for source, name, props in checks:
        colours = pair(props, variables)
        if colours and (r := ratio(*colours)) < needed(props, variables):
            out.append(f"{source}: {name[:MAX_NAME]} ({int(r * 10) / 10}:1, {show(colours[0])} on {show(colours[1])})")
    return out
