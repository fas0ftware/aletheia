"""Command line: python -m aletheia https://example.com [--html report.html]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, demo, fetch, render
from .audit import audit
from .compare import compare, load


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="aletheia", description="Check a website and say what to fix, in plain words. "
                                "Only read a site you own or were asked to check.")
    p.add_argument("url", nargs="?", help="where to start, e.g. https://example.com")
    p.add_argument("--demo", action="store_true", help="a made-up shop with typical mistakes; no network")
    p.add_argument("--pages", type=int, default=50, help="read at most this many pages (default 50)")
    p.add_argument("--external", action="store_true", help="also try links to other sites")
    p.add_argument("--delay", type=float, default=0.2, help="seconds between requests (default 0.2)")
    p.add_argument("--lang", choices=("en", "tr"), default="en", help="language of the report")
    p.add_argument("--html", type=Path, metavar="FILE", help="write the report as one HTML file")
    p.add_argument("--json", action="store_true", help="print the findings as JSON")
    p.add_argument("--save", type=Path, metavar="FILE", help="keep the findings, to compare with later")
    p.add_argument("--before", type=Path, metavar="FILE", help="a report kept with --save: say what was fixed and what is new")
    p.add_argument("--min-score", type=int, metavar="N", help="exit with 1 below this score (for CI)")
    p.add_argument("--version", action="version", version=f"aletheia {__version__}")
    a = p.parse_args(argv)
    if a.demo == bool(a.url):
        p.error("give one address, or --demo")
    if not 1 <= a.pages <= 2000 or not 0 <= a.delay <= 60:
        p.error("--pages must be 1 to 2000 and --delay 0 to 60")
    start = demo.SITE if a.demo else fetch.normalize(a.url if "://" in a.url else "https://" + a.url)
    if not start:
        p.error("that is not a web address")
    fake = {"get": demo.get, "cert": demo.cert, "delay": 0} if a.demo else {"delay": a.delay}
    try:
        before = load(a.before.read_bytes()) if a.before else None     # before the audit: a wrong file should not cost a minute
        report = audit(start, a.pages, a.external, progress=lambda t: print(render.clean(t), file=sys.stderr), **fake)
        change = compare(before, report) if before else None
        if a.html:
            a.html.write_text(render.html(report, a.lang, change=change), encoding="utf-8")
        if a.save:
            a.save.write_text(json.dumps(report.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    except (ValueError, OSError) as exc:
        print(f"aletheia: {render.clean(str(exc))}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2) if a.json else render.text(report, a.lang, change))
    return 1 if a.min_score is not None and report.score() < a.min_score else 0


if __name__ == "__main__":
    sys.exit(main())
