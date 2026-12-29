"""A small made-up shop with typical mistakes, answered from memory: no network."""

from __future__ import annotations

from .fetch import Response, normalize

SITE = "https://shop.example"
HEAD = '<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width"><title>{t}</title><link rel="stylesheet" href="/shop.css">{d}</head><body>'
D = '<meta name="description" content="{}">'
CSS = ":root{--sun:#f7c948}body{color:#222;background:#fff}.sale{color:#fff;background:var(--sun)}"
PAGES = {
    "/": HEAD.format(t="Olive Corner: olive oil from Ayvalık", d=D.format("Small-batch olive oil, sent the week it is pressed."))
    + '<h1>Olive Corner</h1><a href="/oils">Oils</a><a href="/about">About</a><a href="/contact">Contact</a>'
      '<a class="sale" href="/summer-sale">Summer sale</a><img src="/hero.jpg">',
    "/oils": HEAD.format(t="Our oils", d="") + '<h1>Our oils</h1><a href="/oils/early-harvest">Early harvest</a>'
    '<a href="/">Home</a><img src="http://shop.example/oil.jpg" alt="A bottle of oil"><img src="/label.png">',
    "/oils/early-harvest": HEAD.format(t="Our oils", d=D.format("Bitter, green and peppery.")) + "<h2>Early harvest</h2><h4>Taste</h4>",
    "/about": '<html><head><title>About us</title></head><body><h1>About us</h1><a href="/team">Team</a></body></html>',
    "/contact": HEAD.format(t="Contact", d=D.format("Write to us.")) + '<h1>Contact</h1><form><input name="email"><textarea name="message"></textarea></form>',
}


def get(url: str, method: str = "GET", timeout: float = 10, follow: bool = True) -> Response:
    url = normalize(url)
    if url.startswith("http://shop.example"):
        return Response(url.replace("http:", "https:"), 200, [("content-type", "image/jpeg")], hops=[url])
    path = url.removeprefix(SITE)
    if path in PAGES:
        slow = 2.8 if path == "/oils" else 0.3
        return Response(url, 200, [("content-type", "text/html; charset=utf-8"), ("server", "nginx/1.18.0"),
                                   ("set-cookie", "session=demo; Path=/; HttpOnly"), ("x-content-type-options", "nosniff")],
                        PAGES[path].encode(), seconds=slow)
    if path == "/shop.css":
        return Response(url, 200, [("content-type", "text/css")], CSS.encode())
    if path in ("/hero.jpg", "/label.png"):
        return Response(url, 200, [("content-type", "image/jpeg")])
    return Response(url, 404, [("content-type", "text/html")])


def cert(host: str, port: int = 443, timeout: float = 10) -> float:
    return 12.4
