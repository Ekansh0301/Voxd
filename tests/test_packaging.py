"""The tars-system .deb and the install script (nothing is installed: the package is only built
and read)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging"))

needs_dpkg = pytest.mark.skipif(not shutil.which("dpkg-deb"), reason="dpkg-deb isn't installed")


@needs_dpkg
def test_the_deb_carries_the_system_parts_and_depends_on_what_tars_runs(tmp_path):
    import build_deb

    deb = build_deb.build(tmp_path, "9.9.9")
    info = subprocess.run(["dpkg-deb", "--field", str(deb)], capture_output=True, text=True).stdout
    assert (
        "Package: tars-system" in info and "Version: 9.9.9" in info and "Architecture: all" in info
    )
    for needed in (
        "bubblewrap",
        "tmux",
        "tesseract-ocr",
        "nodejs",
        "libportaudio2",
        "python3 (>= 3.11)",
    ):
        assert needed in info
    files = subprocess.run(
        ["dpkg-deb", "--contents", str(deb)], capture_output=True, text=True
    ).stdout
    for path in (
        "usr/share/gnome-shell/extensions/tars-windows@tars.local/extension.js",
        "usr/share/applications/org.tars.TARS.desktop",
        "usr/share/icons/hicolor/scalable/apps/org.tars.TARS.svg",
        "usr/share/tars/system/install-pttd.sh",
        "usr/share/tars/system/tars-pttd.py",
        "usr/share/doc/tars-system/copyright",
    ):
        assert path in files, path
    assert "drwxrwx" not in files  # folders are 0755


@needs_dpkg
def test_the_deb_installs_no_models_or_personal_files(tmp_path):
    import build_deb

    files = subprocess.run(
        [
            "dpkg-deb",
            "--contents",
            str(build_deb.build(tmp_path)),
        ],
        capture_output=True,
        text=True,
    ).stdout
    assert ".gguf" not in files and ".onnx" not in files and "/home/" not in files
    assert "Exec=tars" in subprocess.run(
        ["dpkg-deb", "--fsys-tarfile", str(next(tmp_path.glob("*.deb")))], capture_output=True
    ).stdout.decode(errors="replace")


def test_the_key_service_script_has_valid_syntax_and_two_ways_to_find_its_files():
    script = ROOT / "tars/data/system/install-pttd.sh"
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    text = script.read_text()
    assert "TARS_PKG" in text and "TARS_SYS" in text and "TARS_PTTD" in text


def test_the_installer_script_is_valid_and_asks_before_changing_the_system():
    script = ROOT / "install.sh"
    assert subprocess.run(["bash", "-n", str(script)]).returncode == 0
    text = script.read_text()
    assert "sudo" in text and "read -r" in text  # it asks first


# ── the Python TARS installs under (Ubuntu 26.04's default python3 is 3.14, which the voice library
#    doesn't support) ──────────────────────────────────────────────────────────────────────────────
def pick(tmp_path, available):
    """What install.sh's pick_python chooses when only these pythons exist (fake ones that can make venvs)."""
    for name in available:
        exe = tmp_path / name
        exe.write_text("#!/bin/sh\nexit 0\n")
        exe.chmod(0o755)
    out = subprocess.run(
        [shutil.which("bash") or "bash", "-c", f". {ROOT / 'install.sh'}; pick_python"],
        capture_output=True, text=True,
        env={"PATH": str(tmp_path), "TARS_INSTALL_SOURCE_ONLY": "1"},  # only the fake pythons exist
    )  # fmt: skip
    return out.returncode, out.stdout.strip()


def test_the_installer_picks_a_supported_python_in_order(tmp_path):
    assert pick(tmp_path, ["python3.11", "python3.13"]) == (
        0,
        "python3.13",
    )  # 3.12 first, then 3.13, then 3.11
    sub = tmp_path / "b"
    sub.mkdir()
    assert pick(sub, ["python3.11"]) == (0, "python3.11")


def test_the_installer_never_picks_python_3_14_or_the_system_default(tmp_path):
    code, chosen = pick(tmp_path, ["python3", "python3.14"])  # what Ubuntu 26.04 has by default
    assert code != 0 and chosen == ""  # so it installs python3.12 instead of using these


def test_python_3_14_is_refused_up_front_and_in_the_package(tmp_path):
    import tomllib

    meta = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert meta["requires-python"] == ">=3.11,<3.14"
    import build_deb

    assert (
        "python3 (>= 3.11)" in build_deb.DEPENDS
    )  # install.sh chooses (or fetches) the right Python
    assert not any(
        "python3.12" in d for d in build_deb.DEPENDS
    )  # stock 26.04 has no python3.12 package


def test_doctor_explains_python_3_14(monkeypatch):
    from tars import doctor

    for version, status in (((3, 11, 18), "ok"), ((3, 13, 1), "ok"), ((3, 14, 4), "fail")):
        monkeypatch.setattr(doctor.sys, "version_info", version + ("final", 0))
        py = next(c for c in doctor.check_system() if c.name == "Python")
        assert py.status == status
        if status == "fail":
            assert "uv python install 3.12" in py.fix


def provision(tmp_path, stubs):
    """What install.sh's ensure_python prints when only the given fake programs exist."""
    for name, body in stubs.items():
        exe = tmp_path / name
        exe.write_text("#!/bin/sh\n" + body + "\n")
        exe.chmod(0o755)
    out = subprocess.run(
        [shutil.which("bash") or "bash", "-c", f". {ROOT / 'install.sh'}; ensure_python"],
        capture_output=True, text=True,
        env={"PATH": str(tmp_path), "HOME": str(tmp_path), "TARS_INSTALL_SOURCE_ONLY": "1", "YES": "1"},
    )  # fmt: skip
    return out.returncode, out.stdout.strip()


UV = 'case "$*" in "python find 3.12") echo /fake/uv/python3.12;; *) exit 0;; esac'


def test_without_a_supported_python_one_is_fetched_with_uv_and_only_its_path_is_printed(tmp_path):
    # stock Ubuntu 26.04: only python3.14, no python3.11-3.13
    code, chosen = provision(tmp_path, {"python3": "echo 3.14.4", "pipx": "exit 0", "uv": UV})
    assert (code, chosen) == (
        0,
        "/fake/uv/python3.12",
    )  # the log lines go to stderr, not into the answer


def test_a_supported_python_on_the_system_is_used_and_uv_is_not_touched(tmp_path):
    code, chosen = provision(
        tmp_path, {"python3.13": "exit 0", "uv": "echo SHOULD-NOT-RUN; exit 9"}
    )
    assert (code, chosen) == (0, "python3.13")


def test_declining_the_download_stops_cleanly(tmp_path):
    out = subprocess.run(
        [shutil.which("bash") or "bash", "-c", f". {ROOT / 'install.sh'}; ensure_python"],
        capture_output=True, text=True, stdin=subprocess.DEVNULL,
        env={"PATH": str(tmp_path), "HOME": str(tmp_path), "TARS_INSTALL_SOURCE_ONLY": "1"},
    )  # fmt: skip
    assert (
        out.returncode != 0 and out.stdout.strip() == ""
    )  # no terminal to answer, so it doesn't proceed
