"""
Site registry and access policy (tars/data/sites.yaml plus your ~/.config/tars/sites.yaml).

Every browser action goes through `SiteRegistry.check(url, action)` so that,
for example, a site you blocked is never opened or read and a practice site
are only ever opened.
"""

import difflib
import ipaddress
import posixpath
import re
import socket
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import unquote, urlparse

from tars.config import layered, merge, read_yaml
from tars.paths import DATA

LEVELS = {"blocked": 0, "open_only": 1, "navigate": 2, "full": 3}
# Minimum access level each browser action needs.
ACTION_LEVEL = {
    "open": "open_only",
    "focus": "open_only",
    "read": "navigate",
    "navigate": "navigate",
    "click": "navigate",
    "scroll": "navigate",
    "type": "full",
    "fill": "full",
    "submit": "full",
}


@dataclass
class Site:
    key: str
    url: str
    access: str
    match: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    category: str = ""
    purpose: str = ""
    web_ai: bool = False
    limits: dict = field(default_factory=dict)
    shortcuts: dict = field(default_factory=dict)  # action -> URL template with {q}
    notes: str = ""


@dataclass
class Decision:
    allowed: bool
    reason: str
    site: Optional[Site] = None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def _phon(text: str) -> str:
    """Rough sound-alike key so STT spellings match: outluk ~ outlook, gitt hub ~ github."""
    s = _norm(text).replace(" ", "")
    for a, b in (("ph", "f"), ("ck", "k"), ("oo", "u"), ("ee", "i"), ("ou", "u"), ("z", "s")):
        s = s.replace(a, b)
    return re.sub(r"(.)\1+", r"\1", s)


def _parse(url: str) -> tuple[str, str, str]:
    """(scheme, host, path) after the tricks that make one address look like another are undone:
    surrounding spaces, backslashes, `//host`, percent-escaped or full-width dots, a trailing dot, case.
    """
    url = url.strip().replace("\\", "/")
    if url.startswith("//"):
        url = "https:" + url
    elif "://" not in url and not re.match(
        r"^(view-source|blob|data|javascript|file|about):", url, re.I
    ):
        url = "https://" + url
    if re.match(r"^(view-source|blob):", url, re.I):  # they wrap another address: judge that one
        url = url.split(":", 1)[1]
    p = urlparse(url)
    host = unquote(p.hostname or "")
    host = unicodedata.normalize("NFKC", host).lower().rstrip(".")
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        pass
    path = posixpath.normpath(unquote(p.path or "/")).lower()
    return p.scheme.lower(), host.removeprefix("www."), path


def _host_path(url: str) -> tuple[str, str]:
    _, host, path = _parse(url)
    return host, path


def _is_local(host: str) -> bool:
    """Loopback, private and link-local hosts, in any spelling (2130706433, 0x7f.1, ::1): TARS's own
    servers (model, avatar socket) and the user's network are not the web."""
    if host in ("localhost", "") or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        if host.isdigit() or host.lower().startswith("0x") or host.count(".") == 3:
            host = socket.inet_ntoa(socket.inet_aton(host))  # 2130706433, 0x7f000001, 127.1
        ip = ipaddress.ip_address(host.strip("[]"))
    except (ValueError, OSError):
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local or ip.is_unspecified


class SiteRegistry:
    def __init__(self, path: Path | None = None):
        """The shipped defaults plus your sites.yaml (or the file `path`, for tests)."""
        data = (
            merge(read_yaml(DATA / "sites.yaml"), read_yaml(path))
            if path
            else layered("sites.yaml")
        )
        self.default_access: str = data.get("default_access", "navigate")
        self.sites: dict[str, Site] = {}
        for key, d in data["sites"].items():
            site = Site(key=key, **d)
            if site.access not in LEVELS:
                raise ValueError(f"{key}: unknown access '{site.access}'")
            if not site.match:
                site.match = [_host_path(site.url)[0]]
            self.sites[key] = site

    def site_for_url(self, url: str) -> Optional[Site]:
        """Most specific rule wins: longest matching host(+path prefix)."""
        host, path = _host_path(url)
        best: tuple[int, Optional[Site]] = (-1, None)
        for site in self.sites.values():
            for rule in site.match:
                r_host, _, r_path = rule.strip().lower().removeprefix("www.").partition("/")
                if host != r_host and not host.endswith("." + r_host):
                    continue
                if r_path:
                    r_path = "/" + r_path.strip("/")
                    if path != r_path and not path.startswith(r_path + "/"):
                        continue
                if len(rule) > best[0]:
                    best = (len(rule), site)
        return best[1]

    def check(self, url: str, action: str) -> Decision:
        need = ACTION_LEVEL.get(action)
        if need is None:
            raise ValueError(f"unknown browser action '{action}'")
        scheme, host, _ = _parse(url)
        site = self.site_for_url(url)
        if scheme not in ("http", "https"):
            return Decision(
                False, f"{scheme or 'that'} addresses aren't websites: not allowed", site
            )
        if _is_local(host) and site is None:
            return Decision(False, f"{host} is on this computer or your network: not allowed", site)
        access = site.access if site else self.default_access
        name = site.key if site else _host_path(url)[0]
        if LEVELS[access] >= LEVELS[need]:
            return Decision(True, f"{name}: {action} allowed ({access})", site)
        if access == "blocked":
            return Decision(False, f"{name} is blocked: TARS never accesses it", site)
        return Decision(False, f"{name} allows only '{access}', not '{action}'", site)

    def resolve(self, spoken: str, cutoff: float = 0.8) -> Optional[Site]:
        """Map a spoken name ("outluk", "cheat sheet") to a site, tolerating STT slips."""
        q = _norm(spoken)
        names, sounds = {}, {}
        for site in self.sites.values():
            for a in [site.key, *site.aliases]:
                names[_norm(a)] = site
                sounds[_phon(a)] = site
        if q in names:
            return names[q]
        if _phon(q) in sounds:
            return sounds[_phon(q)]
        close = difflib.get_close_matches(q, list(names), n=1, cutoff=cutoff)
        return names[close[0]] if close else None
