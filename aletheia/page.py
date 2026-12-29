"""What one HTML page says about itself."""

from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import urljoin

from .fetch import normalize

UNLABELLED_OK = {"hidden", "submit", "button", "reset", "image"}


class Page(HTMLParser):
    def __init__(self, url: str, html: str):
        super().__init__(convert_charrefs=True)
        self.url, self.base = url, url
        self.title, self.lang, self.description, self.canonical = "", "", None, ""
        self.viewport = self.noindex = False
        self.csp = ""
        self.h1 = 0
        self.links: list[str] = []
        self.assets: list[str] = []
        self.images_without_alt: list[str] = []
        self.fields: list[tuple[str, str]] = []   # (id, name) of form fields without their own label
        self.labels_for: set[str] = set()
        self.ids: set[str] = set()
        self.tags: set[str] = set()
        self.classes: set[str] = set()
        self.styles: list[tuple[str, str]] = []   # ("link", address) or ("text", css), in the order they count
        self.styled: list[tuple[str, str]] = []   # (tag, style attribute) that sets both colours
        self.skips: list[str] = []                # "h2 → h4"
        self.doctype = False
        self._heading = self._style = 0
        self._title = self._label = self._svg = 0
        self.feed(html)
        self.close()

    @property
    def unlabelled(self) -> list[str]:
        return [name for fid, name in self.fields if not fid or fid not in self.labels_for]

    def handle_decl(self, decl):
        self.doctype = self.doctype or decl.lower().startswith("doctype html")

    def link(self, value: str | None) -> str:
        return normalize(urljoin(self.base, (value or "").strip())) if value else ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in reversed(attrs)}   # the first of two equal attributes counts
        if a.get("id"):
            self.ids.add(a["id"])
        self.tags.add(tag)
        self.classes.update(a.get("class", "").split())
        style = a.get("style", "").lower()
        if "background" in style and re.search(r"(^|;)\s*color\s*:", style):
            self.styled.append((tag, a["style"]))
        if re.fullmatch("h[1-6]", tag):
            level = int(tag[1])
            if self._heading and level > self._heading + 1:
                self.skips.append(f"h{self._heading} → h{level}")
            self._heading = level
        for_screens = not re.search(r"print|prefers-|speech", a.get("media", "").lower())
        if tag == "html":
            self.lang = a.get("lang", "").strip()
        elif tag == "base" and a.get("href"):
            self.base = urljoin(self.url, a["href"])
        elif tag == "svg":
            self._svg += 1
        elif tag == "style":
            self._style = 1 if for_screens else 0
            if for_screens:
                self.styles.append(("text", ""))
        elif tag == "title" and not self._svg:
            self._title = 1
        elif tag == "h1":
            self.h1 += 1
        elif tag == "meta":
            name = a.get("name", "").lower()
            if a.get("http-equiv", "").lower() == "content-security-policy":
                self.csp = a.get("content", "").strip()
            if name == "description":
                self.description = a.get("content", "").strip()
            elif name == "viewport":
                self.viewport = True
            elif name in ("robots", "googlebot") and "noindex" in a.get("content", "").lower():
                self.noindex = True
        elif tag == "a":
            self._add(self.links, a.get("href"))
        elif tag == "link":
            rel = a.get("rel", "").lower().split()
            if "canonical" in rel:
                self.canonical = self.link(a.get("href"))
            elif {"stylesheet", "icon", "manifest"} & set(rel):
                self._add(self.assets, a.get("href"))
                if "stylesheet" in rel and "alternate" not in rel and for_screens and self.link(a.get("href")):
                    self.styles.append(("link", self.link(a.get("href"))))
        elif tag == "label":
            self._label += 1
            if a.get("for"):
                self.labels_for.add(a["for"])
        elif tag in ("input", "select", "textarea"):
            named = a.get("aria-label") or a.get("aria-labelledby") or a.get("title")
            if not self._label and not named and a.get("type", "text").lower() not in UNLABELLED_OK:
                self.fields.append((a.get("id", ""), a.get("name") or a.get("id") or tag))
        if tag == "img" and "alt" not in a and a.get("role") != "presentation" and a.get("aria-hidden") != "true":
            self.images_without_alt.append(a.get("src", "")[:200])
        if tag in ("img", "script", "iframe", "source", "video", "audio"):
            self._add(self.assets, a.get("src"))

    def handle_endtag(self, tag):
        if tag == "title":
            self._title = 0
        elif tag == "style":
            self._style = 0
        elif tag == "label":
            self._label = max(0, self._label - 1)
        elif tag == "svg":
            self._svg = max(0, self._svg - 1)

    def handle_data(self, data):
        if self._style:
            self.styles[-1] = ("text", self.styles[-1][1] + data)
        if self._title:
            self.title = (self.title + data)[:1000]

    def _add(self, to: list[str], value):
        if value and value.strip().startswith("#"):
            return
        url = self.link(value)
        if url and url not in to:
            to.append(url)
