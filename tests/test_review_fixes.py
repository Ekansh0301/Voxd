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


def test_redaction_leaks_no_digits_and_mangles_nothing():
    out, _ = redact("ids 1234567 and 12345678, card 4111 1111 1111 1111")
    assert out == "ids [NUMBER1] and [NUMBER2], card [CARD1]"
    out, m = redact("mail a@b.in, literal [EMAIL1] stays")
    assert m["[EMAIL2]"] == "a@b.in" and "[EMAIL1] stays" in out
    out, _ = redact("Ravi\u00a0Kumar wrote", {"name": "Ravi Kumar"})
    assert "Ravi" not in out


def test_form_labels_about_someone_else_are_not_filled():
    from tars.tools.forms import match_field

    prof = {"name": "A B", "phone": "1", "email": "e@x.in"}
    for label in ("Father's name", "Parent phone", "Company name", "Username"):
        assert match_field(label, prof) is None, label
    assert match_field("Email ID *", prof) == "email"


def test_plus_and_comma_keys_can_be_pressed():
    from tars.perception.keyboard import parse_combo

    assert parse_combo("ctrl++") == parse_combo("ctrl+plus")
    assert len(parse_combo("ctrl+,")) == 2 and len(parse_combo("ctrl+KP_Enter")) == 2


def test_file_tools_survive_odd_files(tmp_path):
    import os
    from types import SimpleNamespace

    from tars.tools import files

    os.symlink(tmp_path / "gone", tmp_path / "dangling")
    (tmp_path / "a.txt").write_text("x")
    ctx = SimpleNamespace(home=tmp_path)
    assert "broken link" in files.list_dir(ctx, "~")  # type: ignore[arg-type]
    assert "a.txt" in files.find_files(ctx, "", "~")  # type: ignore[arg-type]


def test_code_blocks_are_not_read_aloud():
    from tars.voice.chunker import SpeechChunker, clean_for_speech

    c = SpeechChunker()
    spoken = []
    for part in ["Here is code: ```py\nprint(1)\nx=2\n", "``` done. Next one."]:
        spoken += c.feed(part)
    spoken += c.flush()
    text = " ".join(clean_for_speech(x) for x in spoken)
    assert "print" not in text and "done" in text


def test_two_equally_close_windows_are_not_guessed():
    from tars.perception.windows import Window, find

    def win(app):
        return Window(1, "", app, app, 1, False, False, 0, 0, 100, 100, 0)

    assert find("terminall", [win("terminal-a"), win("terminal-b")]) is None


def test_unnamed_button_in_a_chat_window_asks(monkeypatch):
    from types import SimpleNamespace

    from tars.tools import screen

    monkeypatch.setattr(screen, "_last_window", "Slack: general")
    icon = SimpleNamespace(name="", role="push button")
    assert screen._unnamed_send_button(icon)
    monkeypatch.setattr(screen, "_last_window", "Calculator: Calculator")
    assert not screen._unnamed_send_button(icon)


def test_release_lookup_is_made_once(monkeypatch):
    from tars.setup import download

    calls = []

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"assets": [{"name": "a.tgz", "browser_download_url": "u", "size": 1}]}

    class C:
        def get(self, url, headers=None):
            calls.append(url)
            return R()

    monkeypatch.setattr(download, "client", lambda: C())
    monkeypatch.setattr(download, "_RELEASES", {})
    download.release_asset("o/r", "v1", "a.tgz")
    download.release_asset("o/r", "v1", "a.tgz")
    assert len(calls) == 1
