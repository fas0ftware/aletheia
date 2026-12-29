"""Walk a site politely and turn what was seen into findings."""

from __future__ import annotations

import re
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from . import contrast, fetch
from .page import Page

AREAS = ("links", "search", "access", "security", "speed")
CHECKS = 2                                         # raised when kinds of findings are added ...
ADDED = {"contrast": 2, "heading-skip": 2}         # ... so an older report is not blamed for what it never looked at
WEIGHT = {"bad": 15, "warn": 6, "info": 0}


@dataclass
class Finding:
    level: str          # bad, warn, info
    area: str
    code: str           # key into words.py
    where: list = field(default_factory=list)     # addresses, or "address: detail"
    value: str = ""


@dataclass
class Report:
    url: str
    pages: int
    checked_links: int
    seconds: float
    findings: list
    stopped_early: bool = False
    external: bool = False      # were links to other sites tried?
    day: str = ""
    checks: int = CHECKS

    def score(self, area: str | None = None) -> int:
        """100 minus a fixed cost per kind of finding: ten pages with one mistake are one mistake to fix."""
        if area is None:
            return round(sum(self.score(a) for a in AREAS) / len(AREAS))
        return max(0, 100 - sum(WEIGHT[f.level] for f in self.findings if f.area == area))

    def as_dict(self) -> dict:
        return asdict(self) | {"score": self.score(), "areas": {a: self.score(a) for a in AREAS}}


def robots(site: str, get) -> tuple[RobotFileParser, bool, list[str]]:
    r = get(site + "/robots.txt")
    rules = RobotFileParser()
    found = r.status == 200 and not r.is_html
    rules.parse(r.text.splitlines() if found else [])
    return rules, found, rules.site_maps() or []


def audit(start: str, max_pages: int = 50, external: bool = False, delay: float = 0.2, get=fetch.get,
          cert=fetch.certificate_days, sleep=time.sleep, progress=lambda text: None) -> Report:
    began = time.monotonic()
    first = get(start)
    if first.error or not first.status:
        raise ValueError(f"{start}: {first.error or 'no answer'}")
    site = fetch.origin(first.url)
    rules, has_robots, maps = robots(site, get)
    found: dict[tuple, Finding] = {}

    def add(level, area, code, where="", value=""):
        f = found.setdefault((area, code), Finding(level, area, code, [], str(value)))
        if where and where not in f.where:
            f.where.append(where)

    seen = {fetch.normalize(start): first, first.url: first}
    referrers: dict[str, list[str]] = defaultdict(list)
    queue, queued = deque([first.url]), {first.url}
    pages: list[tuple[fetch.Response, Page]] = []
    done: set[str] = set()
    skipped = False
    while queue:
        if len(pages) >= max_pages:
            skipped = True
            break
        url = queue.popleft()
        if url != first.url and not rules.can_fetch(fetch.AGENT, url):
            continue
        r = seen.get(url)
        if r is None:
            sleep(delay)
            r = seen[url] = get(url)
        if r.status != 200 or r.error or not r.is_html or fetch.origin(r.url) != site or r.url in done:
            continue
        done.add(r.url)
        page = Page(r.url, r.text)
        pages.append((r, page))
        progress(f"{len(pages):>3}  {r.url}")
        for link in page.links + page.assets:
            referrers[link].append(r.url)
        for link in page.links:
            if fetch.origin(link) == site and link not in queued:
                queued.add(link)
                queue.append(link)

    # ---------- colours ----------
    sheets: dict[str, list] = {}       # address or text of a style sheet -> its rules

    def rules_of(kind, value):
        if value not in sheets:
            css = value
            if kind == "link":
                if fetch.origin(value) != site or not rules.can_fetch(fetch.AGENT, value):
                    css = ""
                else:
                    if value not in seen:
                        sleep(delay)
                        seen[value] = get(value)
                    css = seen[value].text if seen[value].status == 200 and not seen[value].is_html else ""
            sheets[value] = contrast.rules(css)
        return sheets[value]
    for r, p in pages:
        for line in contrast.hard_to_read(p, [(v if kind == "link" else r.url, rules_of(kind, v)) for kind, v in p.styles]):
            add("warn", "access", "contrast", line)

    # ---------- links ----------
    def probe(link):
        r = get(link, "HEAD")
        if r.status in (403, 405, 501) or r.status == 0 and r.error != "the name does not exist":
            sleep(delay)
            r = get(link)     # some servers refuse HEAD
        return r
    outside = [x for x in referrers if fetch.origin(x) != site and x not in seen] if external else []
    with ThreadPoolExecutor(4) as pool:      # other people's sites, four links at a time
        seen.update(zip(outside, pool.map(probe, outside)))
    checked = 0
    for link, sources in referrers.items():
        same = fetch.origin(link) == site
        if not same and not external or same and not rules.can_fetch(fetch.AGENT, link):
            continue
        r = seen.get(link)
        if r is None:
            sleep(delay)
            r = seen[link] = probe(link)
        checked += 1
        where = f"{link} ← {sources[0]}"
        if r.status in (404, 410) or r.status >= 500 or r.error:
            add("bad" if same else "warn", "links", "broken" if same else "broken-external",
                f"{where} ({r.status or r.error})")
        elif same and len(r.hops) > 1:
            add("info", "links", "redirect-chain", f"{where} ({len(r.hops)})")

    # ---------- every page ----------
    titles, texts = defaultdict(list), defaultdict(list)
    for r, p in pages:
        title = re.sub(r"\s+", " ", p.title).strip()
        if not title:
            add("bad", "search", "title-missing", r.url)
        elif len(title) > 65:
            add("info", "search", "title-long", f"{r.url} ({len(title)})")
        if not p.description:
            add("warn", "search", "description-missing", r.url)
        if not p.noindex:   # pages hidden from search may repeat themselves
            titles[title].append(r.url)
            texts[p.description or ""].append(r.url)
        if p.h1 == 0:
            add("warn", "search", "h1-missing", r.url)
        if p.noindex or "noindex" in r.header("x-robots-tag").lower():
            add("info", "search", "noindex", r.url)
        if not p.lang:
            add("warn", "access", "lang-missing", r.url)
        if not p.viewport:
            add("bad", "access", "viewport-missing", r.url)
        for skip in p.skips:
            add("info", "access", "heading-skip", f"{r.url}: {skip}")
        for src in p.images_without_alt:
            add("warn", "access", "alt-missing", f"{r.url}: {src}")
        for name in p.unlabelled:
            add("warn", "access", "label-missing", f"{r.url}: {name}")
        if r.url.startswith("https:"):
            for asset in p.assets:
                if asset.startswith("http:"):
                    add("bad", "security", "mixed-content", f"{r.url}: {asset}")
        if r.seconds > 2:
            add("warn", "speed", "slow", f"{r.url} ({r.seconds:.1f} s)")
        if len(r.body) > 500_000:
            add("warn", "speed", "heavy", f"{r.url} ({len(r.body) // 1024} KB)")
        if len(r.body) > 5000 and not r.header("content-encoding"):
            add("warn", "speed", "uncompressed", r.url)
    for groups, code in ((titles, "title-same"), (texts, "description-same")):
        for text, urls in groups.items():
            if text and len(urls) > 1:
                for u in urls:
                    add("warn", "search", code, f"{u}: {text[:80]}")

    # ---------- the whole site ----------
    security(first, add, get, cert, pages[0][1].csp if pages else "")
    if not has_robots:
        add("info", "search", "robots-missing")
    if not maps and get(site + "/sitemap.xml").status != 200:
        add("warn", "search", "sitemap-missing")
    lost = get(site + "/aletheia-this-page-does-not-exist")
    if lost.status == 200:
        add("warn", "links", "soft-404")
    order = {"bad": 0, "warn": 1, "info": 2}
    findings = sorted(found.values(), key=lambda f: (order[f.level], AREAS.index(f.area), f.code))
    return Report(first.url, len(pages), checked, time.monotonic() - began, findings, skipped,
                  external, date.today().isoformat())


def security(r, add, get, cert, meta_csp: str = "") -> None:
    u = urlsplit(r.url)
    if u.scheme != "https":
        add("bad", "security", "no-https", r.url)
    else:
        plain = get(f"http://{u.hostname}{u.path or '/'}") if u.port in (None, 443) else None
        if plain is not None and plain.status and not plain.url.startswith("https:"):
            add("bad", "security", "http-stays-open", plain.url)
        if not re.search(r"max-age\s*=\s*\"?[1-9]", r.header("strict-transport-security")):
            add("warn", "security", "hsts-missing")
        days = cert(u.hostname, u.port or 443)
        if days is not None and days < 21:
            add("bad" if days < 7 else "warn", "security", "certificate-ends", value=max(0, int(days)))
    csp = r.header("content-security-policy").lower()
    if not csp and not meta_csp:
        add("warn", "security", "csp-missing")
    # a policy in a meta tag counts, but browsers ignore frame-ancestors there
    if "frame-ancestors" not in csp and not r.header("x-frame-options"):
        add("warn", "security", "framing-allowed")
    if r.header("x-content-type-options").strip().lower() != "nosniff":
        add("warn", "security", "nosniff-missing")
    if not r.header("referrer-policy"):
        add("info", "security", "referrer-policy-missing")
    for key in ("server", "x-powered-by"):
        if re.search(r"\d+\.\d+", r.header(key)):
            add("info", "security", "version-shown", f"{key}: {r.header(key)[:100]}")
    for name, value in r.headers:
        if name != "set-cookie":
            continue
        flags = {part.split("=")[0].strip().lower() for part in value.split(";")[1:]}
        missing = [f for f in ("secure", "httponly", "samesite") if f not in flags]
        if missing:   # the cookie's name only: its value may be a session
            add("warn", "security", "cookie-flags", f"{value.split('=')[0].strip()[:60]}: {', '.join(missing)}")
