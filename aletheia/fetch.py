"""One polite HTTP client: size and time limits, every redirect recorded, no surprises."""

from __future__ import annotations

import http.client
import socket
import ssl
import time
import zlib
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

MAX_BYTES = 3 * 1024 * 1024
MAX_REDIRECTS = 5
AGENT = "Aletheia/0.3 (website check)"


@dataclass
class Response:
    url: str                       # the final address
    status: int = 0                # 0: no answer
    headers: list = field(default_factory=list)   # (lower-case name, value)
    body: bytes = b""
    error: str = ""
    seconds: float = 0.0
    hops: list = field(default_factory=list)      # addresses that redirected
    truncated: bool = False

    def header(self, name: str) -> str:
        return next((v for k, v in self.headers if k == name), "")

    @property
    def is_html(self) -> bool:
        return self.header("content-type").split(";")[0].strip().lower() in ("text/html", "application/xhtml+xml")

    @property
    def text(self) -> str:
        charset = "utf-8"
        for part in self.header("content-type").split(";")[1:]:
            if part.strip().lower().startswith("charset="):
                charset = part.split("=", 1)[1].strip().strip("\"'")
        try:
            return self.body.decode(charset, "replace")
        except LookupError:
            return self.body.decode("utf-8", "replace")


def normalize(url: str) -> str:
    """Host in lower case, no fragment, no default port, percent-encoded path. '' when it is not a web address."""
    try:
        u = urlsplit(url.strip())
        port = u.port
        host = (u.hostname or "").encode("idna").decode() if ":" not in (u.hostname or "") else f"[{u.hostname}]"
    except (ValueError, UnicodeError):
        return ""
    if u.scheme.lower() not in ("http", "https") or not host or u.username is not None:
        return ""
    if any(c <= " " or c == "\x7f" for c in host):      # http.client refuses to even make a connection
        return ""
    scheme = u.scheme.lower()
    if port and port != {"http": 80, "https": 443}[scheme]:
        host += f":{port}"
    safe = "/%:@!$&'()*+,;=~-._"
    return urlunsplit((scheme, host, quote(u.path, safe=safe) or "/", quote(u.query, safe=safe + "?"), ""))


def origin(url: str) -> str:
    u = urlsplit(url)
    return f"{u.scheme}://{u.netloc}"


def _decode(raw: bytes, encoding: str) -> tuple[bytes, bool]:
    """Unpack at most MAX_BYTES, so a tiny file cannot grow into gigabytes."""
    if encoding not in ("gzip", "deflate"):
        return raw, False
    try:
        d = zlib.decompressobj(31 if encoding == "gzip" else 15)
        out = d.decompress(raw, MAX_BYTES)
        return out, bool(d.unconsumed_tail)
    except zlib.error:
        return b"", False


def _once(url: str, method: str, timeout: float) -> Response:
    u = urlsplit(url)
    start = time.monotonic()
    if u.scheme == "https":
        conn = http.client.HTTPSConnection(u.hostname, u.port, timeout=timeout, context=ssl.create_default_context())
    else:
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=timeout)
    try:
        path = urlunsplit(("", "", u.path or "/", u.query, ""))
        conn.request(method, path, headers={"User-Agent": AGENT, "Accept-Encoding": "gzip", "Accept": "*/*"})
        r = conn.getresponse()
        chunks, size = [], 0
        while method != "HEAD" and size <= MAX_BYTES:
            if time.monotonic() - start > timeout * 3:   # a server that drips bytes for ever
                return Response(url, error="too slow", seconds=time.monotonic() - start)
            chunk = r.read1(65536)
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
        headers = [(k.lower(), v) for k, v in r.getheaders()]
        raw = b"".join(chunks)[:MAX_BYTES]
        body, more = _decode(raw, next((v.lower() for k, v in headers if k == "content-encoding"), ""))
        return Response(url, r.status, headers, body, seconds=time.monotonic() - start,
                        truncated=size > MAX_BYTES or more)
    except ssl.SSLCertVerificationError as exc:
        return Response(url, error=f"certificate: {exc.verify_message}", seconds=time.monotonic() - start)
    except socket.gaierror:
        return Response(url, error="the name does not exist")
    except TimeoutError:
        return Response(url, error="no answer in time", seconds=time.monotonic() - start)
    except (OSError, http.client.HTTPException, ValueError) as exc:
        return Response(url, error=type(exc).__name__, seconds=time.monotonic() - start)
    finally:
        conn.close()


def get(url: str, method: str = "GET", timeout: float = 10.0, follow: bool = True) -> Response:
    hops: list[str] = []
    while True:
        r = _once(url, method, timeout)
        r.hops = hops
        place = r.header("location")
        if not follow or r.status not in (301, 302, 303, 307, 308) or not place:
            return r
        target = normalize(urljoin(url, place))
        if not target:
            r.error = "redirects to something that is not a web address"
            return r
        if len(hops) >= MAX_REDIRECTS or target in hops or target == url:
            r.error = "redirects in a circle"
            return r
        hops = hops + [url]
        url = target


def certificate_days(host: str, port: int = 443, timeout: float = 10.0) -> float | None:
    """Days until the certificate ends; None when it could not be read."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw:
            with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as tls:
                return (ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"]) - time.time()) / 86400
    except (OSError, KeyError, ValueError):
        return None


__all__ = ["AGENT", "MAX_BYTES", "Response", "certificate_days", "get", "normalize", "origin"]
