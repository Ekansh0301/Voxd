"""The `tars` command: it edits only the user's own files, and says what it did."""

import pytest
import yaml  # type: ignore[import-untyped]

from tars import cli, doctor
from tars.sites import SiteRegistry
from tars.tools.apps import AppRegistry


@pytest.fixture
def home(tmp_path, monkeypatch):
    for mod in ("tars.cli", "tars.userconfig", "tars.config", "tars.tools.apps"):
        monkeypatch.setattr(f"{mod}.CONFIG_DIR", tmp_path)
    return tmp_path


def run(*argv):
    return cli.main(list(argv))


def user_file(home, name):
    return yaml.safe_load((home / name).read_text())


def test_block_a_site_and_it_is_blocked_everywhere(home, capsys):
    assert run("sites", "block", "https://intranet.example.org/portal") == 0
    entry = user_file(home, "sites.yaml")["sites"]["intranet-example-org"]
    assert entry["access"] == "blocked" and entry["match"] == ["intranet.example.org"]
    run("sites", "block", "mail.example.org")  # a second host of the same domain keeps the first
    assert not SiteRegistry().check("https://intranet.example.org/", "read").allowed
    assert not SiteRegistry().check("https://mail.example.org/", "read").allowed
    reg = SiteRegistry()
    assert not reg.check("https://intranet.example.org/x", "open").allowed
    assert "Blocked intranet.example.org" in capsys.readouterr().out


def test_add_allow_and_remove_a_site(home):
    run("sites", "add", "wiki.example.org", "--access", "full", "--as", "wiki")
    assert SiteRegistry().check("https://wiki.example.org/", "type").allowed
    run("sites", "allow", "wiki", "--access", "open_only")
    assert not SiteRegistry().check("https://wiki.example.org/", "read").allowed
    run("sites", "remove", "wiki")
    assert "wiki" not in user_file(home, "sites.yaml")["sites"]


def test_a_shipped_site_can_be_limited_and_the_change_undone(home, capsys):
    run("sites", "allow", "github", "--access", "navigate")
    assert user_file(home, "sites.yaml")["sites"]["github"] == {"access": "navigate"}
    assert not SiteRegistry().check("https://github.com/", "type").allowed
    run("sites", "remove", "github")
    assert "applies again" in capsys.readouterr().out
    assert SiteRegistry().check("https://github.com/", "type").allowed  # the shipped rule is back
    with pytest.raises(SystemExit):
        run("sites", "remove", "github")  # nothing of yours left to remove


def test_add_an_app_with_aliases_and_file_types(home, capsys):
    run("apps", "add", "notes", "--launch", "gnome-text-editor --new-window", "--alias", "notes",
        "--alias", "notebook", "--handles", ".md", ".txt")  # fmt: skip
    apps = AppRegistry()
    assert apps.apps["notes"].launch == ["gnome-text-editor", "--new-window"]
    assert (
        apps.resolve("notebook").key == "notes"
        and apps.for_file(__import__("pathlib").Path("a.md")).key == "notes"
    )


def test_removing_a_shipped_app_hides_it_and_a_user_app_is_deleted(home):
    run("apps", "remove", "software-updater")
    assert user_file(home, "apps.yaml")["apps"]["software-updater"] == {"disabled": True}
    assert "software-updater" not in AppRegistry().apps
    run("apps", "add", "x", "--launch", "xapp")
    run("apps", "remove", "x")
    assert "x" not in user_file(home, "apps.yaml")["apps"]


def test_editing_keeps_a_backup_and_the_header_comment(home):
    (home / "sites.yaml").write_text("# my notes about sites\n\nsites: {}\n")
    run("sites", "add", "a.example.org")
    run("sites", "add", "b.example.org")
    assert (home / "sites.yaml").read_text().startswith("# my notes about sites")
    assert "a.example.org" in (home / "sites.yaml.bak").read_text()


def test_start_options_work_without_the_word_start(monkeypatch):
    seen = []
    monkeypatch.setattr(cli.os, "execv", lambda exe, argv: seen.append(argv))
    run("--no-avatar")
    run()
    assert seen[0][-3:] == ["-m", "tars.voice", "--no-avatar"] and seen[1][-2:] == [
        "-m",
        "tars.voice",
    ]


def test_version_and_help(capsys):
    assert run("version") == 0 and capsys.readouterr().out.startswith("tars ")
    with pytest.raises(SystemExit):
        run("--help")


def test_doctor_runs_and_its_failures_set_the_exit_code(monkeypatch, capsys):
    monkeypatch.setattr(
        doctor,
        "run_all",
        lambda: [
            doctor.Check("System", "x", "ok"),
            doctor.Check("System", "y", "fail", "bad", "do this"),
        ],
    )
    assert run("doctor") == 1
    out = capsys.readouterr().out
    assert "✗ y" in out and "fix: do this" in out
    monkeypatch.setattr(doctor, "run_all", lambda: [doctor.Check("System", "x", "ok")])
    assert run("doctor", "--json") == 0


def test_a_broken_check_does_not_hide_the_others(monkeypatch):
    def boom():
        raise RuntimeError("no")

    monkeypatch.setattr(doctor, "SECTIONS", [boom, lambda: [doctor.Check("A", "fine", "ok")]])
    got = doctor.run_all()
    assert [c.status for c in got] == ["warn", "ok"] and "couldn't run" in got[0].detail


def test_doctor_names_the_exact_command_for_a_missing_program(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda n: None if n == "bwrap" else "/usr/bin/" + n)
    bwrap = next(c for c in doctor.check_programs() if c.name == "bwrap")
    assert bwrap.status == "fail" and bwrap.fix == "sudo apt install bubblewrap"


def test_doctor_checks_that_the_sandbox_really_starts(monkeypatch):
    monkeypatch.setattr(doctor.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(
        doctor, "sh", lambda cmd, timeout=8: (1, "bwrap: setting up uid map: Permission denied")
    )
    box = next(c for c in doctor.check_programs() if c.name == "sandbox")
    assert box.status == "fail" and "user namespaces" in box.fix
    monkeypatch.setattr(doctor, "sh", lambda cmd, timeout=8: (0, ""))
    assert next(c for c in doctor.check_programs() if c.name == "sandbox").status == "ok"


def test_avatar_build_says_what_to_download_when_the_files_are_missing(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.setattr(cli.Path, "home", classmethod(lambda cls: tmp_path))
    with pytest.raises(SystemExit) as e:
        run("avatar", "build")
    assert "download two files yourself" in str(e.value) and "live2d.com" in str(e.value)
    assert run("avatar", "status") == 0 and "built-in orb" in capsys.readouterr().out


def test_unpacking_the_live2d_downloads(tmp_path, monkeypatch):
    import zipfile

    from tars.ui.live2d import build

    monkeypatch.setattr(build, "TARS_HOME", tmp_path / "home")
    monkeypatch.setattr(build, "AVATAR", tmp_path / "home" / "avatar")
    sdk, mao = tmp_path / "CubismSdkForWeb-5-r.9.zip", tmp_path / "mao_en.zip"
    with zipfile.ZipFile(sdk, "w") as z:
        z.writestr("CubismSdkForWeb-5-r.9/Core/live2dcubismcore.min.js", "//")
    with zipfile.ZipFile(mao, "w") as z:
        z.writestr("runtime/mao_pro.model3.json", "{}")
        z.writestr("preview/big.png", "x")
    folder = build.unpack(sdk, mao)
    assert (folder / "Core" / "live2dcubismcore.min.js").exists()
    assert (tmp_path / "home/avatar/models/mao_pro/runtime/mao_pro.model3.json").exists()
    assert not (
        tmp_path / "home/avatar/models/mao_pro/preview"
    ).exists()  # only what the build needs
