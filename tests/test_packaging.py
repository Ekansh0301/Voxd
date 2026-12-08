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
