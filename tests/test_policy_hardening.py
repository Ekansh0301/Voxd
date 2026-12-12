"""Deleters can't hide behind wrappers, and a path-named program isn't judged by its basename."""

from pathlib import Path

import pytest

from tars.agent.policy import classify_command
from tars.agent.tools import Denied, Tier

HOME = Path("/home/u")


@pytest.mark.parametrize(
    "cmd",
    [
        "rm x",
        "/bin/rm x",
        "xargs rm",
        "ls | xargs -n1 rm",
        "timeout 5 rm x",
        "sh -c 'rm x'",
        "bash -lc 'ls; rm x'",
        "find . -exec rm {} ;",
        "find . -name a -execdir rm {} +",
        "nohup rm x",
        "env FOO=1 rm x",
    ],
)
def test_deleters_are_refused_however_wrapped(cmd):
    with pytest.raises(Denied):
        classify_command(cmd, HOME)


@pytest.mark.parametrize("cmd", ["./ls", "/tmp/x/git status", "./python3 -V"])
def test_path_named_programs_need_approval(cmd):
    assert classify_command(cmd, HOME)[0] == Tier.T2


@pytest.mark.parametrize("cmd", ["ls -la", "grep -r rm .", "git status", "echo rm"])
def test_plain_reads_are_still_free(cmd):
    assert classify_command(cmd, HOME)[0] == Tier.T0


from tars.agent.policy import is_plain_enter, is_send_combo  # noqa: E402


@pytest.mark.parametrize(
    "combo",
    ["ctrl+enter", "Ctrl+Return", "control+NumpadEnter", "ctrl+shift+enter", "shift+ctrl+enter",
     "alt+enter", "Cmd+Enter", "meta+KP_Enter"],  # fmt: skip
)
def test_send_combos(combo):
    assert is_send_combo(combo)


@pytest.mark.parametrize("combo", ["enter", "shift+enter", "ctrl+a", "ctrl++", "ctrl+,"])
def test_not_send_combos(combo):
    assert not is_send_combo(combo)


def test_plain_enter():
    assert is_plain_enter("Return") and not is_plain_enter("ctrl+enter")


def test_hidden_config_files_are_not_writable(tmp_path):
    from tars.agent.policy import check_write

    for name in (".bash_profile", ".gitconfig", ".zshenv", ".ssh/config", ".config/x"):
        with pytest.raises(Denied):
            check_write(tmp_path / name, tmp_path)
    check_write(tmp_path / "notes.txt", tmp_path)


def test_snap_firefox_profile_is_secret(tmp_path):
    from tars.agent.policy import check_read

    with pytest.raises(Denied):
        check_read(tmp_path / "snap/firefox/common/.mozilla/firefox/p/logins.json", tmp_path)


def test_copy_never_carries_secrets_or_recurses(tmp_path):
    import asyncio

    from tars.tools import files

    (tmp_path / "proj/.ssh").mkdir(parents=True)
    (tmp_path / "proj/.ssh/id_rsa").write_text("k")
    (tmp_path / "proj/a.txt").write_text("a")

    class Ctx:
        home = tmp_path

    asyncio.run(files.copy_path(Ctx(), "proj", "bk"))  # type: ignore[arg-type]
    assert (tmp_path / "bk/a.txt").exists() and not (tmp_path / "bk/.ssh").exists()
    with pytest.raises(Denied):
        asyncio.run(files.copy_path(Ctx(), "proj", "proj/inner"))  # type: ignore[arg-type]


def test_a_flood_of_output_is_cut_off():
    import asyncio

    from tars.tools import shell

    async def go():
        p = await asyncio.create_subprocess_exec(
            "yes", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        return await shell._collect(p)

    out, flooded = asyncio.run(go())
    assert flooded and len(out) <= shell.FLOOD


def test_a_tool_given_by_its_full_path_from_PATH_is_still_read_only(tmp_path, monkeypatch):
    fake = tmp_path / "bin" / "ruff"
    fake.parent.mkdir()
    fake.write_text("#!/bin/sh\n")
    fake.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}:/usr/bin")
    assert classify_command(f"{fake} check .", HOME)[0] == Tier.T0
    other = tmp_path / "elsewhere" / "ruff"  # not what PATH would run
    other.parent.mkdir()
    other.write_text("#!/bin/sh\n")
    assert classify_command(f"{other} check .", HOME)[0] == Tier.T2
