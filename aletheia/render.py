"""The report as text for a terminal and as one HTML file for a client."""

from __future__ import annotations

from datetime import date
from html import escape

from .audit import AREAS
from .words import AREAS as NAMES
from .words import LEVELS, UI, words

SHOWN = 8
MARK = {"bad": "!!", "warn": "!", "info": "i"}


def clean(text: str) -> str:
    """Text from the site cannot move the cursor or recolour the terminal."""
    return "".join(c if c.isprintable() else "?" for c in text)


def changes(change, lang: str) -> list[tuple[str, str, list[str]]]:
    """(name of the group, its colour, lines), only the groups that hold something."""
    ui = UI[lang]
    moved = {k: [f"{words(f, lang)[0]} ({ui['places'].format(a=a, b=b)})" for f, a, b in getattr(change, k)] for k in ("better", "worse")}
    plain = {k: [words(f, lang)[0] for f in getattr(change, k)] for k in ("fixed", "new", "first", "unseen")}
    groups = plain | moved
    return [(ui[k], colour, groups[k]) for k, colour in (("fixed", "good"), ("better", "good"), ("worse", "warn"), ("new", "bad"), ("first", "warn"), ("unseen", "mute")) if groups[k]]


def since(change, ui) -> str:
    day = change.before.day
    return ui["since"] + (f" ({date.fromisoformat(day):%d.%m.%Y})" if day else "")


def text(report, lang: str = "en", change=None) -> str:
    ui = UI[lang]
    out = [f"{clean(report.url)}  {report.score()}/100",
           f"{report.pages} {ui['pages']}, {report.checked_links} {ui['links']}", ""]
    if report.stopped_early:
        out += [ui["early"], ""]
    if change:
        out.append(f"{since(change, ui)}: {change.before.score()} -> {report.score()}")
        groups = changes(change, lang)
        out += [f"  {name}: {line}" for name, _, lines in groups for line in lines] or [f"  {ui['same']}"]
        out.append("")
    for area in AREAS:
        out.append(f"{NAMES[lang][area]}: {report.score(area)}")
        mine = [f for f in report.findings if f.area == area]
        if not mine:
            out.append(f"  ok  {ui['none']}")
        for f in mine:
            what, do = words(f, lang)
            out.append(f"  {MARK[f.level]:<3} {what} -> {do}")
            out += [f"        {clean(w)}" for w in f.where[:SHOWN]]
            if len(f.where) > SHOWN:
                out.append("        " + ui["more"].format(n=len(f.where) - SHOWN))
        out.append("")
    return "\n".join(out + [ui["outside"]])


CSS = """
:root{color-scheme:light dark;--bg:#fff;--card:#f5f5f5;--ink:#000;--mute:#4a4a4a;--line:#d4d4d4;--bad:#c62828;--warn:#8a5a00;--good:#1b7f3b}
@media(prefers-color-scheme:dark){:root{--bg:#000;--card:#0e0e0e;--ink:#fff;--mute:#b5b5b5;--line:#2e2e2e;--bad:#ff6b6b;--warn:#ffd166;--good:#4ade80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.55 Poppins,system-ui,sans-serif}
main{max-width:60rem;margin:0 auto;padding:2rem 1.25rem}h1{margin:0;font-size:1.7rem}h2{margin:0;font-size:1.15rem}
p{margin:.3rem 0}.mute{color:var(--mute)}a{color:inherit}.top{display:flex;justify-content:space-between;align-items:center;gap:1.5rem;flex-wrap:wrap}
.top>div:first-child{flex:1 1 20rem;min-width:0;overflow-wrap:anywhere}.total{text-align:right}.total b{font-size:3.4rem;line-height:1;display:block}
.areas{display:grid;grid-template-columns:repeat(auto-fit,minmax(10rem,1fr));gap:.7rem;margin:1.5rem 0}
.area,section{border:1px solid var(--line);background:var(--card);border-radius:14px;padding:1rem 1.2rem}
.area{text-decoration:none}.area b{display:block;font-size:1.5rem}section{margin-top:1rem}
.good{color:var(--good)}.warn{color:var(--warn)}.bad{color:var(--bad)}
article{border-top:1px solid var(--line);margin-top:.9rem;padding-top:.9rem}h3{margin:0;font-size:1rem}
.tag{font:600 .7rem ui-monospace,monospace;text-transform:uppercase;border:1px solid;border-radius:99px;padding:.1rem .55rem;margin-left:.4rem;white-space:nowrap}
ul{margin:.5rem 0 0;padding-left:1.1rem;color:var(--mute);font:.82rem/1.5 ui-monospace,monospace;overflow-wrap:anywhere}
.since h3{margin-top:.9rem}.since ul{font:inherit;color:var(--ink);margin-top:.2rem}
@media print{section,.area{break-inside:avoid}}
"""


def grade(score: int) -> str:
    return "good" if score >= 85 else "warn" if score >= 60 else "bad"


def html(report, lang: str = "en", day: date | None = None, change=None) -> str:
    ui = UI[lang]
    day = day or date.today()
    cards = "".join(f'<a class="area" href="#{a}"><b class="{grade(report.score(a))}">{report.score(a)}</b>'
                    f"{escape(NAMES[lang][a])}</a>" for a in AREAS)
    sections = []
    for area in AREAS:
        mine = [f for f in report.findings if f.area == area]
        items = []
        for f in mine:
            what, do = words(f, lang)
            more = f"<li>{escape(ui['more'].format(n=len(f.where) - SHOWN))}</li>" if len(f.where) > SHOWN else ""
            where = "".join(f"<li>{escape(clean(w))}</li>" for w in f.where[:SHOWN])
            items.append(f'<article><h3>{escape(what)} <span class="tag {f.level}">{escape(LEVELS[lang][f.level])}</span></h3>'
                         f"<p><b>{ui['todo']}:</b> {escape(do)}</p>{'<ul>' + where + more + '</ul>' if where else ''}</article>")
        body = "".join(items) or f'<p class="good">✓ {ui["none"]}</p>'
        sections.append(f'<section id="{area}"><h2>{escape(NAMES[lang][area])}</h2>{body}</section>')
    progress = ""
    if change:
        groups = "".join(f'<h3 class="{colour}">{escape(name)}</h3><ul>{"".join(f"<li>{escape(line)}</li>" for line in lines)}</ul>'
                         for name, colour, lines in changes(change, lang)) or f"<p>{ui['same']}</p>"
        a, b = change.before.score(), report.score()
        progress = (f'<section class="since"><h2>{escape(since(change, ui))}: <span class="{grade(a)}">{a}</span> → '
                    f'<span class="{grade(b)}">{b}</span></h2>{groups}</section>')
    early = f"<p>{ui['early']}</p>" if report.stopped_early else ""
    return f"""<!doctype html>
<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{ui['report']}: {escape(clean(report.url))}</title><style>{CSS}</style></head><body><main>
<div class="top"><div><h1>{ui['report']}</h1><p>{escape(clean(report.url))}</p>
<p class="mute">{day.strftime('%d.%m.%Y')} · {report.pages} {ui['pages']} · {report.checked_links} {ui['links']}</p>{early}</div>
<div class="total"><b class="{grade(report.score())}">{report.score()}</b><span class="mute">{ui['score']}</span></div></div>
{progress}<nav class="areas">{cards}</nav>{''.join(sections)}<p class="mute">{ui['outside']} Aletheia</p></main></body></html>"""
