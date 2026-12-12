"""A redirect from an allowed page to a blocked one is not followed."""

import asyncio

import httpx

from tars.tools import research


def _serve(monkeypatch, seen):
    def handler(request):
        seen.append(str(request.url))
        if request.url.host == "good.example.org":
            return httpx.Response(302, headers={"location": "https://blocked.example.edu/x"})
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<p>secret</p>")

    monkeypatch.setattr(
        research.httpx, "AsyncHTTPTransport", lambda **kw: httpx.MockTransport(handler)
    )


def test_blocked_redirect_target_is_never_fetched(monkeypatch):
    seen: list[str] = []
    _serve(monkeypatch, seen)
    out = asyncio.run(
        research._fetch_text("https://good.example.org/", lambda u: "blocked" not in u)
    )
    assert out == "" and seen == ["https://good.example.org/"]


def test_allowed_redirect_is_followed(monkeypatch):
    seen: list[str] = []
    _serve(monkeypatch, seen)
    out = asyncio.run(research._fetch_text("https://good.example.org/", lambda u: True))
    assert out == "secret" and len(seen) == 2
