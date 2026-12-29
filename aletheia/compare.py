"""What changed since an earlier report: what was fixed, what got better, what is new."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, fields
from datetime import date
from urllib.parse import urlsplit

from .audit import ADDED, AREAS, WEIGHT, Finding, Report
from .words import TEXT

MAX_BYTES = 50_000_000


@dataclass
class Change:
    before: Report
    fixed: list = field(default_factory=list)      # findings of the old report
    better: list = field(default_factory=list)     # (finding now, places before, places now)
    worse: list = field(default_factory=list)
    new: list = field(default_factory=list)
    first: list = field(default_factory=list)      # the old report did not look for this yet
    unseen: list = field(default_factory=list)     # gone, but this time nobody looked there


def load(raw: bytes) -> Report:
    """A report saved with --save or --json. The file may have been edited or be something else entirely."""
    try:
        d = json.loads(raw) if len(raw) <= MAX_BYTES else None
        findings = [Finding(**{f.name: x[f.name] for f in fields(Finding)}) for x in d["findings"]]
        report = Report(d["url"], d["pages"], d["checked_links"], d["seconds"], findings, d["stopped_early"],
                        d.get("external", False), d.get("day", ""), d.get("checks", 1))
        good = (isinstance(report.url, str) and isinstance(report.pages, int) and isinstance(report.day, str) and isinstance(report.checks, int)
                and all(f.code in TEXT and f.area in AREAS and f.level in WEIGHT and isinstance(f.value, str)
                        and isinstance(f.where, list) and all(isinstance(w, str) for w in f.where) for f in findings))
        if report.day:
            date.fromisoformat(report.day)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        good = False
    if not good:
        raise ValueError("the earlier report is not a file written by aletheia --save")
    return report


def compare(before: Report, now: Report) -> Change:
    if urlsplit(before.url).hostname != urlsplit(now.url).hostname:
        raise ValueError(f"the earlier report is about another site ({urlsplit(before.url).hostname})")
    old, change = {f.code: f for f in before.findings}, Change(before)
    current = {f.code for f in now.findings}
    for f in now.findings:
        if f.code not in old:
            (change.first if ADDED.get(f.code, 1) > before.checks else change.new).append(f)
        elif len(f.where) != len(old[f.code].where):
            a, b = len(old[f.code].where), len(f.where)
            (change.better if b < a else change.worse).append((f, a, b))
    for f in before.findings:
        if f.code not in current:
            looked = now.external if f.code == "broken-external" else now.pages >= before.pages or not f.where
            (change.fixed if looked else change.unseen).append(f)
    return change
