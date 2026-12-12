"""App packs load only when their app is there; your own apps and commands need no code."""

import asyncio
from pathlib import Path

import pytest
import yaml  # type: ignore[import-untyped]

from tars import packs
from tars.agent.tools import Context, Registry
from tars.tools import apps as core
from tars.tools import default_registry

PACK_TOOLS = {
    "audacious": {"play_music"},
    "super_productivity": {"list_tasks", "sync_tasks"},
    "termius": {"termius_connect"},
    "vscode": {"vscode_open"},
}


@pytest.fixture(autouse=True)
def fresh_packs(monkeypatch):
    packs.available.cache_clear()
    monkeypatch.setattr(packs, "_mode", "auto")
    monkeypatch.setattr(packs, "settings", lambda: {})
    yield
    packs.available.cache_clear()


def names(mode):
    return set(default_registry(packs=mode).tools)


def test_all_packs_give_every_tool_and_none_give_the_generic_core(monkeypatch):
    monkeypatch.setattr(packs, "first_found", lambda *c: None)  # nothing is installed
    every, bare = names("all"), names("auto")
    for tools in PACK_TOOLS.values():
        assert tools <= every and not tools & bare
    assert {"open_file", "terminal_open", "add_reminder", "read_file", "media_control"} <= bare
    assert len(every) - len(bare) == sum(len(t) for t in PACK_TOOLS.values())


def test_a_pack_loads_when_its_app_is_installed(monkeypatch):
    monkeypatch.setattr(packs, "first_found", lambda *c: c[0] if "audacious" in c else None)
    got = names("auto")
    assert "play_music" in got and "termius_connect" not in got


def test_settings_switch_a_pack_on_or_off(monkeypatch):
    monkeypatch.setattr(packs, "first_found", lambda *c: c[0])  # everything installed
    monkeypatch.setattr(packs, "settings", lambda: {"termius": False})
    assert "termius_connect" not in names("auto") and "play_music" in names("auto")
    monkeypatch.setattr(packs, "first_found", lambda *c: None)
    monkeypatch.setattr(packs, "settings", lambda: {"termius": True})
    assert "termius_connect" in names("auto")  # forced on although not found


def test_the_task_pack_replaces_the_generic_reminder(monkeypatch):
    monkeypatch.setattr(packs, "first_found", lambda *c: None)
    generic = default_registry(packs="auto").tools["add_reminder"].description
    with_pack = default_registry(packs="all").tools["add_reminder"].description
    assert "Super Productivity" in with_pack and "Super Productivity" not in generic


def test_pack_apps_join_the_app_list_only_when_on(monkeypatch):
    monkeypatch.setattr(packs, "first_found", lambda *c: None)
    assert core.AppRegistry(Path("/nonexistent")).resolve("termius") is None
    monkeypatch.setattr(packs, "_mode", "all")
    assert core.AppRegistry(Path("/nonexistent")).resolve("termius").key == "termius"


def test_a_users_own_pack_is_loaded_and_a_broken_one_is_skipped(tmp_path, monkeypatch):
    folder = tmp_path / "packs"
    folder.mkdir()
    (folder / "notes.py").write_text(
        'NAME = "notes"\nBINARIES = []\nAPPS = {"notes": {"launch": ["notes-app"]}}\n'
        "def register(reg):\n    reg.tool('notes_new', 'Make a note.')(lambda ctx: 'made')\n"
    )
    (folder / "broken.py").write_text("raise RuntimeError('oops')\n")
    monkeypatch.setattr(packs, "CONFIG_DIR", tmp_path)
    assert "notes" in [p.name for p in packs.available()]
    assert "notes_new" in names("auto")


def test_user_declared_app_commands_become_one_tool(tmp_path, monkeypatch):
    cfg = tmp_path / "apps.yaml"
    cfg.write_text(yaml.safe_dump({"apps": {"notes": {
        "launch": ["notes-app"], "aliases": ["notebook"],
        "commands": {"new": {"run": ["notes-app", "--new", "{text}"], "ask": False},
                     "wipe": {"run": ["notes-app", "--wipe"]}}}}}))  # fmt: skip
    reg = Registry()
    core.register(reg, core.AppRegistry(cfg))
    tool = reg.tools["app_command"]
    assert "notes: new" in tool.description and "notes: wipe" in tool.description
    ctx = Context(desktop=False, approve=None)
    out = asyncio.run(
        reg.call(ctx, "app_command", {"app": "notebook", "command": "new", "text": "milk"})
    )
    assert out == "ran notes new 'milk' (dry run)"  # declared as not needing a yes
    out = asyncio.run(reg.call(ctx, "app_command", {"app": "notes", "command": "wipe"}))
    assert out.startswith("refused")  # asks by default; nobody approved
    assert asyncio.run(reg.call(ctx, "app_command", {"app": "notes", "command": "x"})).startswith(
        "error"
    )
    bare = Registry()
    core.register(bare, core.AppRegistry(Path("/nonexistent")))
    assert "app_command" not in bare.tools  # no commands declared, no extra tool


@pytest.mark.parametrize("terminal,expected", [
    ("ghostty", ["ghostty", "--working-directory=/w", "-e", "env", "-u", "TMUX", "tmux"]),
    ("gnome-terminal", ["gnome-terminal", "--", "env", "-u", "TMUX", "tmux"]),
    ("konsole", ["konsole", "-e", "env", "-u", "TMUX", "tmux"]),
    ("kitty", ["kitty", "env", "-u", "TMUX", "tmux"]),
    ("wezterm", ["wezterm", "start", "--", "env", "-u", "TMUX", "tmux"]),
])  # fmt: skip
def test_terminal_command_lines(monkeypatch, terminal, expected):
    monkeypatch.setattr(core.shutil, "which", lambda n: "/usr/bin/" + n)
    argv = core.terminal_argv(terminal, Path("/w"), "ls")
    assert argv[: len(expected)] == expected and argv[-1] == "ls; exec $SHELL"


def test_terminal_without_tmux_and_without_a_command(monkeypatch):
    monkeypatch.setattr(core.shutil, "which", lambda n: None)
    assert core.terminal_argv("xterm", Path("/w"), "ls")[:4] == ["xterm", "-e", "sh", "-c"]
    assert core.terminal_argv("ghostty", Path("/w")) == ["ghostty", "--working-directory=/w"]


def test_the_default_terminal_is_chosen_in_order(monkeypatch):
    have = {"gnome-terminal", "xterm", "ghostty", "gsettings"}
    monkeypatch.setattr(core.shutil, "which", lambda n: "/usr/bin/" + n if n in have else None)
    assert core.default_terminal("ghostty") == "ghostty"  # the user's choice first
    monkeypatch.setattr(
        core.subprocess,
        "run",
        lambda *a, **k: type("R", (), {"returncode": 0, "stdout": "'gnome-terminal'\n"})(),
    )
    assert core.default_terminal() == "gnome-terminal"  # then GNOME's default
