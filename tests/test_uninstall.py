"""`tars uninstall` takes back only what setup added, and never deletes data on a bare --yes."""

import subprocess

import pytest

from tars import hardware
from tars.setup import steps, uninstall


@pytest.fixture
def ctx(tmp_path, monkeypatch):
    monkeypatch.setattr(uninstall, "TARS_HOME", tmp_path / "tars-home")
    monkeypatch.setattr(uninstall, "CONFIG_DIR", tmp_path / "tars-config")
    monkeypatch.setattr(uninstall, "_key_service_gone", lambda: True)
    monkeypatch.setattr(
        uninstall.shutil, "which", lambda n: "/usr/bin/busctl" if n == "busctl" else None
    )
    ran: list[list[str]] = []

    def fake_run(cmd, **kw):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def fake_read(cmd, **kw):  # the permission store holds TARS's screenshot permission
        return subprocess.CompletedProcess(
            cmd, 0, stdout="({'org.tars.TARS': ['yes']},)", stderr=""
        )

    c = steps.Ctx(hardware.Hardware(), "cpu", hardware.profiles()["cpu"], run=fake_run, read=fake_read,
                  log=lambda s: None, data_home=tmp_path / "data")  # fmt: skip
    c.ran = ran  # type: ignore[attr-defined]
    (tmp_path / "tars-home").mkdir()
    (tmp_path / "tars-config").mkdir()
    (tmp_path / "tars-home" / "remote-desktop.token").write_text("t")
    (tmp_path / "tars-home" / "models.bin").write_text("model")
    (tmp_path / "tars-config" / "sites.yaml").write_text("sites: {}")
    apps = tmp_path / "data" / "applications"
    apps.mkdir(parents=True)
    for name in ("org.tars.TARS.desktop", "firefox-tars.desktop"):
        (apps / name).write_text("[Desktop Entry]")
    return c


def test_dry_run_removes_nothing(ctx, tmp_path):
    assert uninstall.run(dry_run=True, ctx=ctx, out=lambda s: None) == 0
    assert (tmp_path / "data/applications/org.tars.TARS.desktop").exists()
    assert (tmp_path / "tars-home/remote-desktop.token").exists() and ctx.ran == []


def test_it_removes_the_launchers_and_the_approval_but_keeps_your_data(ctx, tmp_path):
    assert uninstall.run(assume_yes=True, ctx=ctx, out=lambda s: None) == 0
    assert not (tmp_path / "data/applications/org.tars.TARS.desktop").exists()
    assert not (tmp_path / "data/applications/firefox-tars.desktop").exists()
    assert not (tmp_path / "tars-home/remote-desktop.token").exists()
    assert (tmp_path / "tars-home/models.bin").exists() and (
        tmp_path / "tars-config/sites.yaml"
    ).exists()


def test_the_screenshot_permission_removed_is_tars_own_and_nobody_elses(ctx):
    uninstall.run(assume_yes=True, ctx=ctx, out=lambda s: None)
    deletes = [c for c in ctx.ran if "DeletePermission" in c]
    assert (
        deletes and deletes[0][-1] == "org.tars.TARS" and "" not in deletes[0]
    )  # never the empty app id


def test_purge_still_asks_even_with_yes_and_deletes_only_on_a_typed_yes(ctx, tmp_path):
    questions = []
    uninstall.run(assume_yes=True, purge=True, ctx=ctx, out=lambda s: None,
                  ask=lambda q, y: questions.append((q, y)) or (y and True))  # fmt: skip
    assert (tmp_path / "tars-home/models.bin").exists()  # --yes alone didn't delete the data
    assert questions[-1][1] is False  # the data question was asked without the blanket yes
    uninstall.run(purge=True, ctx=ctx, out=lambda s: None, ask=lambda q, y: "Remove" in q)
    assert not (tmp_path / "tars-home").exists() and not (tmp_path / "tars-config").exists()


def test_a_failing_step_is_reported_and_the_rest_continue(ctx, monkeypatch, tmp_path):
    monkeypatch.setattr(
        uninstall, "_screenshots_do", lambda c: (_ for _ in ()).throw(RuntimeError("no bus"))
    )
    out: list[str] = []
    code = uninstall.run(assume_yes=True, ctx=ctx, out=out.append)
    assert code == 1 and any("no bus" in line for line in out)
    assert not (tmp_path / "tars-home/remote-desktop.token").exists()  # later steps still ran


def test_purge_refuses_a_folder_that_is_not_a_tars_folder(tmp_path, monkeypatch):
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "important.txt").write_text("x")
    monkeypatch.setattr(uninstall, "TARS_HOME", shared)
    monkeypatch.setattr(uninstall, "CONFIG_DIR", tmp_path / "tars-config")
    logged: list[str] = []
    uninstall._purge_do(type("C", (), {"log": staticmethod(logged.append)})())  # type: ignore[arg-type]
    assert (shared / "important.txt").exists() and "not deleting" in logged[0]
