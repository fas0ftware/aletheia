import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from aletheia import __main__ as cli
from aletheia import audit as audit_module
from aletheia import compare, demo, fetch, render, words
from aletheia.audit import audit
from aletheia.fetch import Response, normalize
from aletheia.page import Page


def run(pages, headers=(), start="https://a.example/", **kw):
    """Audit a site made of {path or address: html, status or Response}."""
    asked = []

    def get(url, method="GET", timeout=10, follow=True):
        asked.append((method, url))
        v = pages.get(url, pages.get(url.removeprefix("https://a.example"), 404))
        if isinstance(v, Response):
            return v
        if isinstance(v, int):
            return Response(url, v)
        return Response(url, 200, [("content-type", "text/html"), *headers], v.encode())
    kw = {"delay": 0, "cert": lambda h, p: 90} | kw
    return audit(start, get=get, **kw), asked


def codes(report):
    return {f.code for f in report.findings}


GOOD = ('<!doctype html><html lang="en"><head><title>{0}</title><meta name="viewport" content="w">'
        '<meta name="description" content="About {0}"></head><body><h1>{0}</h1>{1}</body></html>')
SAFE = [("strict-transport-security", "max-age=31536000"), ("content-security-policy", "default-src 'self'; frame-ancestors 'self'"),
        ("x-content-type-options", "nosniff"), ("referrer-policy", "no-referrer")]


def test_a_clean_site_gets_full_marks():
    r, _ = run({"/": GOOD.format("Home", '<a href="/b">b</a>'), "/b": GOOD.format("B", ""),
                "/robots.txt": Response("x", 200, [("content-type", "text/plain")], b"User-agent: *\n"),
                "/sitemap.xml": Response("x", 200), "http://a.example/": Response("https://a.example/", 200)}, SAFE)
    assert (codes(r), r.score(), r.pages) == (set(), 100, 2)


def test_demo_finds_every_planted_mistake():
    r = audit(demo.SITE, get=demo.get, cert=demo.cert, delay=0)
    assert codes(r) >= {"broken", "title-same", "description-missing", "h1-missing", "lang-missing", "viewport-missing",
                        "alt-missing", "label-missing", "mixed-content", "slow", "cookie-flags", "certificate-ends", "version-shown"}
    broken = next(f for f in r.findings if f.code == "broken")
    assert any("summer-sale" in w and "404" in w for w in broken.where)
    assert "session=demo" not in json.dumps(r.as_dict()), "cookie values are never repeated"


def test_policy_in_the_page_and_the_right_http_address():
    page = GOOD.format("H", "").replace("<title>", '<meta http-equiv="Content-Security-Policy" content="default-src \'self\'"><title>', 1)
    r, asked = run({"https://a.example/shop/": page, "http://a.example/shop/": Response("https://a.example/shop/", 200)}, start="https://a.example/shop/")
    assert not codes(r) & {"csp-missing", "http-stays-open"} and "framing-allowed" in codes(r)
    assert ("GET", "http://a.example/shop/") in asked


def test_robots_and_the_page_limit_are_respected():
    links = "".join(f'<a href="/p{i}">x</a>' for i in range(9)) + '<a href="/private/x">x</a><a href="https://b.example/">out</a>'
    site = {"/": GOOD.format("H", links), "/robots.txt": Response("x", 200, [("content-type", "text/plain")], b"User-agent: *\nDisallow: /private/")}
    site |= {f"/p{i}": GOOD.format(f"P{i}", "") for i in range(9)}
    r, asked = run(site, max_pages=4)
    assert r.pages == 4 and r.stopped_early
    urls = [u for _, u in asked]
    assert not any("/private/" in u or "b.example" in u for u in urls)
    r, asked = run(site | {"https://b.example/": 500}, external=True)
    assert "broken-external" in codes(r) and not any("/private/" in u for _, u in asked)


def test_head_refused_is_not_a_broken_link():
    calls = []

    def get(url, method="GET", timeout=10, follow=True):
        calls.append(method)
        if url.endswith("/f.png"):
            return Response(url, 405 if method == "HEAD" else 200)
        return Response(url, 200 if url.endswith("e/") else 404, [("content-type", "text/html")], GOOD.format("H", '<img alt="" src="/f.png">').encode())
    assert "broken" not in codes(audit("https://a.example/", get=get, cert=lambda *a: None, delay=0))
    assert "HEAD" in calls


@pytest.mark.parametrize("raw,want", [
    ("HTTPS://Example.COM:443/a b#x", "https://example.com/a%20b"), ("http://x.example:8080", "http://x.example:8080/"),
    ("https://çay.example/ç?q=ş", "https://xn--ay-3ia.example/%C3%A7?q=%C5%9F"), ("https://e.example/%C3%A7", "https://e.example/%C3%A7"),
    ("mailto:a@b.c", ""), ("javascript:alert(1)", ""), ("file:///etc/passwd", ""), ("https://u:p@e.example/", ""),
    ("http://[::1", ""), ("http://e.example:99999/", ""), ("", ""),
    ("http://a b.example/", ""), ("http://a\x7fb.example/", "")])
def test_normalize(raw, want):
    assert normalize(raw) == want


def test_a_link_with_a_broken_host_does_not_stop_the_audit():
    def get(url, method="GET", timeout=10.0):
        if url == "https://a.example/":
            return Response(url, 200, [("content-type", "text/html")], GOOD.format("H", '<a href="http://a b.example/">x</a>').encode())
        return fetch.get(url, method, timeout) if "a b" in url else Response(url, 404)
    assert audit("https://a.example/", external=True, get=get, cert=lambda *a: None, delay=0).pages == 1


def test_page_reading():
    p = Page("https://a.example/dir/", '<base href="/other/"><svg><title>icon</title></svg><title>Real &amp; true</title>'
             '<a href="x">1</a><a href="#top">2</a><a href="mailto:a@b">3</a><img src="i.png" alt=""><label>N <input name="n"></label>'
             '<label for="q">Q</label><input id="q"><input type="hidden" name="h"><select name="bad"></select>')
    assert p.title == "Real & true" and p.links == ["https://a.example/other/x"]
    assert p.images_without_alt == [] and p.unlabelled == ["bad"]


def test_every_finding_has_words_in_both_languages():
    import re
    from pathlib import Path
    source = Path(audit_module.__file__).read_text()
    used = set(re.findall(r'"([a-z0-9]+(?:-[a-z0-9]+)+)"', source)) & set(words.TEXT) | {"broken", "slow", "heavy", "noindex", "uncompressed"}
    assert used == set(words.TEXT)
    assert all(len(t) == 4 and all(t) for t in words.TEXT.values())


def test_reports_escape_the_site():
    x = "<script>alert(1)</script>\x1b[31m"
    f = audit_module.Finding("bad", "links", "broken", [x] * 1 + [f"u{i}" for i in range(20)])
    r = audit_module.Report("https://a.example/" + x, 1, 1, 0.1, [f])
    page = render.html(r, "tr")
    assert "<script" not in page and "\x1b" not in page and "ve 13 tane daha" in page
    assert "\x1b" not in render.text(r)


def test_command_line(tmp_path, capsys):
    out = tmp_path / "r.html"
    assert cli.main(["--demo", "--lang", "tr", "--html", str(out), "--min-score", "95"]) == 1
    assert "hemen düzelt" in out.read_text()
    capsys.readouterr()
    assert cli.main(["--demo", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["pages"] == 5
    for bad in ([], ["ftp://x"], ["--demo", "x.example"], ["x.example", "--pages", "0"]):
        with pytest.raises(SystemExit):
            cli.main(bad)


@pytest.fixture
def server():
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body, status, extra = b"<title>ok</title>", 200, []
            if self.path == "/gz":
                body, extra = gzip.compress(b"hello" * 100), [("Content-Encoding", "gzip")]
            elif self.path == "/bomb":
                body, extra = gzip.compress(b"0" * (fetch.MAX_BYTES * 4)), [("Content-Encoding", "gzip")]
            elif self.path == "/loop":
                status, extra = 302, [("Location", "/loop2")]
            elif self.path == "/loop2":
                status, extra = 302, [("Location", "/loop")]
            elif self.path == "/file":
                status, extra = 302, [("Location", "file:///etc/passwd")]
            elif self.path == "/go":
                status, extra = 301, [("Location", "/gz")]
            self.send_response(status)
            for k, v in [("Content-Type", "text/html"), ("Content-Length", str(len(body))), *extra]:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)
    s = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, args=(0.05,), daemon=True).start()
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()
    s.server_close()


def test_real_requests(server):
    assert fetch.get(server + "/gz").body == b"hello" * 100
    r = fetch.get(server + "/go")
    assert r.url.endswith("/gz") and len(r.hops) == 1
    bomb = fetch.get(server + "/bomb")
    assert len(bomb.body) == fetch.MAX_BYTES and bomb.truncated
    assert "circle" in fetch.get(server + "/loop").error
    assert "not a web address" in fetch.get(server + "/file").error
    assert fetch.get("http://127.0.0.1:1/").error
    report = audit(server + "/", delay=0)
    assert "no-https" in codes(report) and "soft-404" in codes(report)


def test_what_changed_since_the_last_report():
    old, _ = run({"/": '<html><head><title>H</title></head><body><a href="/b">b</a><a href="/gone">x</a><img src="/i"><a href="https://o.example/x">o</a></body></html>',
                  "/b": '<html><body><img src="/i"></body></html>', "/i": Response("x", 200), "https://o.example/x": 404}, external=True)
    assert {"broken", "broken-external", "title-missing", "alt-missing", "h1-missing"} <= codes(old)
    before = compare.load(json.dumps(old.as_dict()).encode())
    assert before == old and before.day
    fresh = {"/": GOOD.format("H", '<a href="/b">b</a>'), "/b": GOOD.format("B", '<img src="/i"><input name="q">'), "/i": Response("x", 200)}
    now, _ = run(fresh)
    c = compare.compare(before, now)
    assert {"broken", "title-missing", "h1-missing"} <= {f.code for f in c.fixed}
    assert [f.code for f in c.unseen] == ["broken-external"], "not tried this time is not fixed"
    assert [(f.code, a, b) for f, a, b in c.better] == [("alt-missing", 2, 1)] and [f.code for f in c.new] == ["label-missing"]
    for lang in ("en", "tr"):
        page, ui = render.html(now, lang, change=c), words.UI[lang]
        assert all(ui[k] in page and ui[k] in render.text(now, lang, c) for k in ("since", "fixed", "better", "new", "unseen"))
    assert compare.compare(now, now).fixed == [] and words.UI["en"]["same"] in render.text(now, "en", compare.compare(now, now))
    fewer, _ = run(fresh, max_pages=1)
    assert "alt-missing" in {f.code for f in compare.compare(before, fewer).unseen}
    with pytest.raises(ValueError, match="another site"):
        compare.compare(before, audit(demo.SITE, get=demo.get, cert=demo.cert, delay=0))


@pytest.mark.parametrize("raw", [b"", b"[]", b"{}", b"null", b"\xff\xfe", b'{"findings": [1]}', b"[" * 100_000])
def test_a_wrong_earlier_report_is_refused(raw):
    with pytest.raises(ValueError, match="not a file written"):
        compare.load(raw)


def test_an_edited_earlier_report_cannot_reach_the_page():
    d = audit(demo.SITE, get=demo.get, cert=demo.cert, delay=0).as_dict()
    for change in ({"day": "<script>"}, {"findings": [d["findings"][0] | {"code": "<script>"}]}, {"findings": [d["findings"][0] | {"where": "x"}]}, {"url": 5}):
        with pytest.raises(ValueError):
            compare.load(json.dumps(d | change).encode())


def test_save_and_before_on_the_command_line(tmp_path, capsys):
    f, page = tmp_path / "a.json", tmp_path / "a.html"
    assert cli.main(["--demo", "--save", str(f)]) == 0
    assert cli.main(["--demo", "--before", str(f), "--html", str(page)]) == 0
    assert "Nothing changed." in capsys.readouterr().out and "Since the last report" in page.read_text()
    f.write_text("{}")
    assert cli.main(["--demo", "--before", str(f)]) == 2
