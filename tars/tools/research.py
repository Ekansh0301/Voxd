"""
Research in a hidden browser: web_search (DuckDuckGo) and read_page, in a headless
Firefox with its own empty profile, so the user's Firefox (TARS) is never touched.

The headless Firefox is started by Mozilla's firefox-devtools-mcp on first use and
quit after a few idle minutes. Snap Firefox has a private /tmp, so the driver's
temporary profile goes under ~/snap/firefox/common instead.
"""

import asyncio
import json
import os
import re
import shutil
from collections.abc import Callable
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlparse

import httpx

from tars.agent.tools import Context, Denied, Registry, obj
from tars.mcp.client import MCPServer
from tars.paths import TARS_HOME


def _temp_dir() -> Path:
    """Where the hidden Firefox keeps its temporary profile. Snap Firefox has a private /tmp it
    can't share with its driver, so with the snap the folder must be inside ~/snap/firefox."""
    exe = shutil.which("firefox")
    if exe and os.path.realpath(exe).startswith("/snap/") or Path("/snap/firefox/current").exists():
        return Path.home() / "snap/firefox/common/tars-tmp"
    return TARS_HOME / "tmp"


TMP = _temp_dir()
IDLE_SECONDS = 300
TEXT_JS = "() => ((document.querySelector('main, article') || document.body).innerText || '').slice(0, 8000)"
RESULTS_JS = """() => [...document.querySelectorAll('.result')].slice(0, 8).map(r => ({
  title: r.querySelector('.result__a')?.innerText || '',
  href: r.querySelector('.result__a')?.href || '',
  snippet: r.querySelector('.result__snippet')?.innerText || ''}))"""

_server: MCPServer | None = None
_idle: asyncio.TimerHandle | None = None
_lock = asyncio.Lock()


async def _browser() -> MCPServer:
    global _server
    async with _lock:
        if _server is None or _server.proc is None or _server.proc.returncode is not None:
            TMP.mkdir(parents=True, exist_ok=True)
            TMP.chmod(0o700)
            _server = MCPServer(
                "firefox-bg", "npx",
                ["-y", "@mozilla/firefox-devtools-mcp@0.10.4", "--headless", "--toolPreset", "basic"],
                {"GECKODRIVER_CACHE_DIR": str(TARS_HOME / "opt/geckodriver"), "TMPDIR": str(TMP)},
            )  # fmt: skip
            await _server.start()
    _touch()
    return _server


def _touch() -> None:
    """(Re)start the idle timer that quits the hidden browser."""
    global _idle
    if _idle:
        _idle.cancel()
    loop = asyncio.get_running_loop()
    _idle = loop.call_later(IDLE_SECONDS, lambda: loop.create_task(shutdown()))


async def shutdown() -> None:
    """Quit the headless Firefox (the driver won't on its own) and the driver."""
    global _server
    server, _server = _server, None
    if server is None:
        return
    try:
        await server.call_tool("close_firefox_session", {}, timeout=10)
    except Exception:
        pass
    await server.close()


def _json(out: str):
    m = re.search(r"```json\s*(.*?)\s*```", out, re.S)
    try:
        return json.loads(m.group(1) if m else out)
    except json.JSONDecodeError:
        return None


def _real_url(href: str) -> str:
    """DuckDuckGo links go through /l/?uddg=<real url>."""
    q = parse_qs(urlparse(href).query)
    return q["uddg"][0] if "uddg" in q else href


async def _goto(url: str) -> None:
    s = await _browser()
    out = await s.call_tool("navigate_page", {"url": url}, timeout=45)
    if out.lstrip().lower().startswith("error") and "no page" in out.lower():
        out = await s.call_tool("new_page", {"url": url}, timeout=45)
    if out.lstrip().lower().startswith("error"):
        raise ConnectionError(out[:200])


RESULT_RE = re.compile(
    r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
    re.S,
)


async def _search_http(url: str) -> list[dict]:
    try:
        transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0", retries=1)
        headers = {
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:157.0) Gecko/20100101 Firefox/157.0"
        }
        async with httpx.AsyncClient(transport=transport, timeout=10, headers=headers) as c:
            page = (await c.get(url)).text
    except httpx.HTTPError:
        return []
    clean = lambda h: re.sub(r"<[^>]+>", "", unescape(h)).strip()  # noqa: E731
    return [
        {"href": unescape(h), "title": clean(t), "snippet": clean(sn)}
        for h, t, sn in RESULT_RE.findall(page)
    ][:8]


async def web_search(ctx: Context, query: str) -> str:
    if not ctx.desktop:
        return ("1. Interstellar Wiki: TARS: https://interstellarfilm.fandom.com/wiki/TARS\n"
                "   TARS is a former U.S. Marine Corps tactical robot... (dry run)")  # fmt: skip
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    results = await _search_http(url)  # no browser needed for DuckDuckGo's plain page
    if not results:
        await _goto(url)
        results = (
            _json(await (await _browser()).call_tool("evaluate_script", {"function": RESULTS_JS}))
            or []
        )
    lines = []
    for i, r in enumerate(results, 1):
        url = _real_url(r.get("href", ""))
        if not url or not ctx.sites.check(url, "read").allowed:
            continue  # a site the user blocked
        lines.append(
            f"{i}. {r.get('title', '').strip()}: {url}\n   {r.get('snippet', '').strip()[:220]}"
        )
    return "\n".join(lines) or f"no results for {query!r}"


_PAGE_LOCK = asyncio.Lock()


async def read_page(ctx: Context, url: str) -> str:
    if not re.match(r"^https?://", url):
        url = "https://" + url
    decision = ctx.sites.check(url, "read")
    if not decision.allowed:
        raise Denied(decision.reason)
    if not ctx.desktop:
        return f"{url}\n(page text, dry run)"
    async with _PAGE_LOCK:  # one hidden tab: parallel reads would load each other's pages
        return await _read_loaded(ctx, url)


async def _read_loaded(ctx: Context, url: str) -> str:
    await _goto(url)
    s = await _browser()
    text, prev = "", None
    for _ in range(6):  # wait for script-built pages to settle
        here = str(_json(await s.call_tool("evaluate_script", {"function": "() => location.href"})))
        if here and not ctx.sites.check(here, "read").allowed:  # a redirect led somewhere blocked
            return f"{url}\n(redirected to a page TARS may not read)"
        text = str(_json(await s.call_tool("evaluate_script", {"function": TEXT_JS})) or "")
        if text and text == prev:
            break
        prev = text
        await asyncio.sleep(1.0)
    return f"{url}\n{text.strip()[:6000] or '(no readable text)'}"


def _best_passages(text: str, question: str, keep: int = 3, limit: int = 700) -> str:
    """The paragraphs of a page that share the most words with the question."""
    want = {w for w in re.findall(r"\w+", question.lower()) if len(w) > 3}
    paras = [p.strip() for p in re.split(r"\n\s*\n|\n(?=[A-Z])", text) if len(p.strip()) > 60]
    scored = sorted(paras, key=lambda p: -len(want & set(re.findall(r"\w+", p.lower()))))
    out, size = [], 0
    for para in scored[:keep]:
        out.append(para[:limit])
        size += len(out[-1])
    return "\n".join(out)


class _Text(HTMLParser):
    """Visible text of an HTML page (scripts, styles, navigation dropped)."""

    SKIP = {"script", "style", "noscript", "nav", "header", "footer", "svg", "form"}

    def __init__(self):
        super().__init__()
        self.out: list[str] = []
        self.depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.depth += 1
        elif tag in ("p", "br", "li", "h1", "h2", "h3", "h4", "tr", "div"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.out.append(data)


async def _fetch_text(url: str, allowed: Callable[[str], bool] = lambda u: True) -> str:
    """A page's text over plain HTTP (no browser): fast, fine for most articles.
    IPv4 only: IPv6 is broken on some networks here."""
    transport = httpx.AsyncHTTPTransport(local_address="0.0.0.0", retries=1)
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:157.0) Gecko/20100101 Firefox/157.0"
    }
    async with httpx.AsyncClient(transport=transport, timeout=10, headers=headers) as c:
        for _ in range(5):  # redirects are followed by hand: each hop must be allowed too
            r = await c.get(url)
            if not r.is_redirect:
                break
            url = str(r.url.join(r.headers.get("location", "")))
            if not allowed(url):
                return ""
        else:
            return ""
    if r.status_code >= 400 or "html" not in r.headers.get("content-type", ""):
        return ""
    parser = _Text()
    parser.feed(r.text[:2_000_000])
    return re.sub(r"\n\s*\n\s*", "\n\n", "".join(parser.out)).strip()


async def deep_research(ctx: Context, question: str, sources: int = 3) -> str:
    if not ctx.desktop:
        return f"[1] Example source: https://example.com\n(passages about {question!r}, dry run)\nCite sources as [1], [2]."
    found = await web_search(ctx, question)
    links = re.findall(r"^\d+\. (.*?): (https?://\S+)", found, re.M)[: max(1, min(sources, 5))]
    if not links:
        return found

    async def one(i: int, title: str, url: str) -> str:
        if not ctx.sites.check(url, "read").allowed:
            return ""
        try:
            text = await _fetch_text(url, lambda u: ctx.sites.check(u, "read").allowed)
            if len(text) < 500:  # built by scripts: read it in the hidden browser
                text = (await read_page(ctx, url)).split("\n", 1)[-1]
        except Exception as e:  # a page that won't load shouldn't sink the rest
            return f"[{i}] {title}: {url}\n(couldn't read it: {type(e).__name__})"
        return f"[{i}] {title}: {url}\n{_best_passages(text, question)}"

    notes = [
        n for n in await asyncio.gather(*(one(i, t, u) for i, (t, u) in enumerate(links, 1))) if n
    ]
    return (
        "\n\n".join(notes) + "\n\nAnswer from these, citing them as [1], [2]; say if they disagree."
    )


def register(reg: Registry):
    reg.tool(
        "web_search",
        "Search the web (DuckDuckGo) in a hidden browser; returns titles, links and snippets. "
        "For research and questions needing current information. Doesn't touch the user's Firefox.",
        obj(["query"], query={"type": "string"}),
        speak="Searching",
    )(web_search)
    reg.tool(
        "deep_research",
        "Research a question properly: search, read the top few pages, and return the relevant "
        "passages with numbered sources to cite. For questions needing several sources.",
        obj(["question"], question={"type": "string"}, sources={"type": "integer", "description": "pages to read, 1-5"}),
        speak="Researching",
    )(deep_research)  # fmt: skip
    reg.tool(
        "read_page",
        "Read a web page's text in the hidden browser (e.g. a web_search result).",
        obj(["url"], url={"type": "string"}),
        speak="Reading",
    )(read_page)
