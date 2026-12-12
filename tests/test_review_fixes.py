"""Small defects found in review: each one stays fixed."""

import asyncio
from datetime import datetime, timedelta, timezone

from tars import router
from tars.agent.tools import Registry, obj
from tars.privacy import redact
from tars.sites import SiteRegistry
from tars.timeparse import parse_when

NOW = datetime(2026, 1, 1, 8, 0, tzinfo=timezone.utc)


def test_decimal_hours_are_not_glued_together():
    assert parse_when("in 1.5 hours", NOW) == NOW + timedelta(hours=1.5)


def test_absurd_durations_do_not_crash():
    assert parse_when("in 99999999999 days", NOW) is None


def test_pm_with_dots_still_parses():
    assert parse_when("tomorrow at 9 p.m.", NOW) is not None


def test_youtube_with_nothing_to_search_falls_through():
    assert router.match("search youtube for", SiteRegistry()) is None


def test_names_are_redacted_as_words_only():
    out, _ = redact("what is gravity, ask Ravi", {"name": "Ravi"})
    assert "gravity" in out and "Ravi" not in out


def test_non_dict_tool_arguments_do_not_crash():
    reg = Registry()

    async def hello(ctx) -> str:
        return "hi"

    reg.tool("hello", "say hi", obj([]))(hello)
    for bad in (None, [], "text", 5):
        out = asyncio.run(reg.call(None, "hello", bad))  # type: ignore[arg-type]
        assert out.startswith("error")


def test_generic_phrases_are_not_app_names():
    reg = SiteRegistry()
    for phrase in ("start working", "go to sleep", "start the music", "open a new tab",
                   "open my downloads folder"):  # fmt: skip
        assert router.match(phrase, reg) is None, phrase
    assert router.match("open firefox", reg).tool == "open_app"  # type: ignore[union-attr]


def test_polite_generic_phrases_too():
    assert router.match("tars, please start working", SiteRegistry()) is None


def test_a_two_word_slot_trigger_is_not_learned(tmp_path):
    from tars.skills.store import Skills

    sk = Skills(tmp_path / "s.db")
    steps = [
        {"tool": "open_url", "args": {"url": "https://youtube.com"}, "result": "opened"},
        {"tool": "web_read", "args": {}, "result": "page"},
    ]
    sk.learn("open youtube", steps, "Opened.")
    assert sk.match("open youtube and play lofi") is None
