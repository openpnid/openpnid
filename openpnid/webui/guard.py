"""Request checks of the dashboard (0.15.98): which Host and Origin a request may come with, the size of a request body,
and the headers every response carries.

The dashboard is a local program: by default it listens on 127.0.0.1 and has no login. A web page open in the same
browser must not be able to change a project by sending a form to http://127.0.0.1:8015, nor read it by pointing a name of
its own at 127.0.0.1 (DNS rebinding). So:

* every request must name the dashboard in its ``Host`` header: ``127.0.0.1:<port>``, ``localhost:<port>``,
  ``[::1]:<port>``, the address it listens on, the computer's own names and addresses when it serves the network, or a
  host declared with ``openpnid web --allowed-host NAME`` (repeatable) or the key ``allowed_hosts`` of the user's
  config.json — for a reverse proxy with HTTPS;
* a request that changes something (every POST) must not come from another site: when the browser sends ``Origin`` it must
  be the dashboard's own; without ``Origin``, the same for ``Referer`` when there is one;
* a request body is at most ``MAX_BODY`` bytes and must say its length (``Content-Length``).

A refused request is answered 403 / 411 / 413 and nothing is read, written or recorded.
"""

from __future__ import annotations

import socket
from urllib.parse import urlsplit

from .. import project as prj

MAX_BODY = 64 * 1024 * 1024          # 64 MB: far more than any import of the dashboard
LOOPBACK = ("127.0.0.1", "localhost", "::1")

# Sent with every response. The dashboard never shows its own pages in a frame (frame-ancestors 'none').
HEADERS = (
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "same-origin"),
    ("X-Frame-Options", "DENY"),
    ("Content-Security-Policy", "frame-ancestors 'none'"),
)


def is_loopback(host: str) -> bool:
    return host in LOOPBACK or host.startswith("127.")


def _split(hostport: str) -> tuple[str, str]:
    """'Example.org:8015' -> ('example.org', '8015'); '[::1]:8015' -> ('::1', '8015'); 'name' -> ('name', '')."""
    hp = (hostport or "").strip().lower()
    if hp.startswith("["):
        host, _sep, rest = hp[1:].partition("]")
        return host, rest[1:] if rest.startswith(":") else ""
    if hp.count(":") > 1:                    # a bare IPv6 address
        return hp, ""
    host, _sep, port = hp.partition(":")
    return host, port


def configured_hosts() -> list[str]:
    """The hosts declared in the user's config.json (key allowed_hosts: a list of names, with or without :port)."""
    val = prj.user_config().get("allowed_hosts") or []
    if isinstance(val, str):
        val = [val]
    return [str(v).strip() for v in val if str(v).strip()]


def machine_names(bind: str) -> set[str]:
    """The names and addresses a browser on the network may use for this computer — only when the dashboard serves the
    network (bound to 0.0.0.0 / :: or to one address of the computer)."""
    out: set[str] = set()
    if is_loopback(bind):
        return out
    if bind not in ("0.0.0.0", "::", ""):
        out.add(bind.lower())
    try:
        name = socket.gethostname()
        out.update({name.lower(), name.lower() + ".local", socket.getfqdn().lower()})
        for info in socket.getaddrinfo(name, None):
            out.add(str(info[4][0]).lower())
    except OSError:
        pass
    return {x for x in out if x}


class Policy:
    """Which Host headers this dashboard accepts. `extra`: declared hosts ('name' = any port, 'name:port' = that port)."""

    def __init__(self, bind: str = "127.0.0.1", extra=()):
        self.bind = bind
        self.names = machine_names(bind)
        self.extra: list[tuple[str, str]] = [_split(x) for x in (*extra, *configured_hosts())]

    def host_ok(self, host_header: str | None, port: int) -> bool:
        host, hport = _split(host_header or "")
        if not host:
            return False
        if host in LOOPBACK or host in self.names:
            return hport in (str(port), "")
        for name, p in self.extra:
            if host == name and (not p or p == hport or (not hport and p in ("80", "443"))):
                return True
        return False


    def same_origin(self, headers, host_header: str | None, port: int) -> bool:
        """Origin (else Referer) absent, or naming the host the request was sent to, or one of the dashboard's own hosts
        (a reverse proxy may rewrite Host). 'Origin: null' is refused."""
        origin = headers.get("Origin")
        if origin is not None:
            if origin.strip().lower() == "null":
                return False
            return self._own(_netloc(origin), host_header, port)
        ref = headers.get("Referer")
        if ref:
            return self._own(_netloc(ref), host_header, port)
        return True

    def _own(self, loc: str, host_header: str | None, port: int) -> bool:
        return loc == _norm(host_header) or self.host_ok(loc, port)


def _norm(hostport: str | None) -> str:
    host, port = _split(hostport or "")
    return f"{host}:{port}" if port else host


def _netloc(url: str) -> str:
    try:
        parts = urlsplit(url.strip())
    except ValueError:
        return "?"
    loc = (parts.netloc or "").lower().rpartition("@")[2]
    host, port = _split(loc)
    default = {"http": "80", "https": "443"}.get(parts.scheme.lower())
    if port == default:
        port = ""
    return f"{host}:{port}" if port else host


def body_status(headers) -> int:
    """For a POST: 0 = the body may be read; else the status to answer: 411 no Content-Length, 400 not a number, 413 too large."""
    raw = headers.get("Content-Length")
    if raw is None:
        return 411
    try:
        n = int(raw)
    except ValueError:
        return 400
    if n < 0:
        return 400
    return 413 if n > MAX_BODY else 0
