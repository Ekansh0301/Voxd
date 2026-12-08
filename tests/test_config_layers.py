"""Defaults ship with TARS; everything personal is the user's own file layered on top."""

import re
import subprocess
from pathlib import Path

import yaml  # type: ignore[import-untyped]

from tars import paths
from tars.config import layered, load, merge
from tars.sites import SiteRegistry
from tars.tools.apps import AppRegistry

REPO = Path(__file__).resolve().parent.parent


def write(folder: Path, name: str, data: dict) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(yaml.safe_dump(data))
    return folder


def test_merge_is_key_by_key_and_lists_replace():
    base = {"a": {"x": 1, "y": [1, 2]}, "b": 2}
    assert merge(base, {"a": {"y": [3]}, "c": 4}) == {"a": {"x": 1, "y": [3]}, "b": 2, "c": 4}
    assert base["a"]["y"] == [1, 2]  # the defaults are never modified


def test_no_user_file_means_just_the_defaults(tmp_path):
    cfg = load(user=tmp_path / "missing.yaml")
    assert cfg["assistant_name"] == "TARS" and cfg["user_name"] == ""
    assert layered("sites.yaml", user_dir=tmp_path)["sites"].keys() >= {"github", "youtube"}


def test_user_sites_add_override_and_block(tmp_path):
    folder = write(tmp_path, "sites.yaml", {"sites": {
        "wiki": {"url": "https://wiki.example.org/", "access": "full", "aliases": ["wiki"]},
        "github": {"access": "blocked"},  # change one field of a default
    }})  # fmt: skip
    data = layered("sites.yaml", user_dir=folder)["sites"]
    assert data["wiki"]["url"] == "https://wiki.example.org/"
    assert data["github"]["access"] == "blocked" and data["github"]["url"] == "https://github.com/"


def test_a_user_can_block_a_site_for_everything(tmp_path, monkeypatch):
    folder = write(tmp_path, "sites.yaml", {"sites": {
        "intranet": {"url": "https://intranet.example.org/", "access": "blocked"}}})  # fmt: skip
    monkeypatch.setattr("tars.sites.layered", lambda name: layered(name, user_dir=folder))
    reg = SiteRegistry()
    assert all(not reg.check("https://intranet.example.org/x", a).allowed
               for a in ("open", "read", "click", "type"))  # fmt: skip


def test_user_apps_are_added_and_defaults_can_be_disabled(tmp_path, monkeypatch):
    folder = write(tmp_path, "apps.yaml", {"apps": {
        "notes": {"launch": ["notes-app"], "aliases": ["notes", "notebook"], "handles": [".md"]},
        "software-updater": {"disabled": True},
    }})  # fmt: skip
    monkeypatch.setattr("tars.tools.apps.layered", lambda name: layered(name, user_dir=folder))
    apps = AppRegistry()
    assert apps.resolve("notebook").key == "notes"
    assert apps.for_file(Path("a.md")).key == "notes"
    assert "software-updater" not in apps.apps and "firefox" in apps.apps


def test_folders_follow_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("TARS_CONFIG_DIR", str(tmp_path / "c"))
    monkeypatch.setenv("TARS_HOME", str(tmp_path / "h"))
    assert paths._folder("TARS_CONFIG_DIR", "XDG_CONFIG_HOME", ".config") == tmp_path / "c"
    monkeypatch.delenv("TARS_CONFIG_DIR")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "x"))
    assert paths._folder("TARS_CONFIG_DIR", "XDG_CONFIG_HOME", ".config") == tmp_path / "x" / "tars"


def test_shipped_defaults_hold_nothing_personal():
    for name in ("sites.yaml", "apps.yaml", "tars.yaml", "mcp.json"):
        text = (paths.DATA / name).read_text()
        assert not re.search(r"/home/\w+|\.edu|\.ac\.in", text), name
    blocked = [k for k, s in yaml.safe_load((paths.DATA / "sites.yaml").read_text())["sites"].items()
               if s.get("access") == "blocked"]  # fmt: skip
    assert blocked == []  # what to block is each user's own choice


def test_no_machine_paths_in_the_repository():
    """A file path with a real user name in it would identify someone's computer."""
    files = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True).stdout
    found = []
    for name in files.split():
        p = REPO / name
        if p.suffix in {".png", ".svg", ".pyc"} or not p.is_file():
            continue
        try:
            text = p.read_text()
        except UnicodeDecodeError:
            continue
        for m in re.finditer(r"/(?:home|Users)/([\w.-]+)/", text):
            if m.group(1) not in {"u", "user", "you", "name", "me", "username", "ubuntu"}:
                found.append(f"{name}: {m.group(0)}")
    assert not found, found
