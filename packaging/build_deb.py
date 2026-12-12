#!/usr/bin/env python3
"""Build `tars-system`: the system part of a TARS install, as one .deb.

    python3 packaging/build_deb.py [output-folder]

It carries what has to live outside a user's home: apt dependencies (so `sudo apt install
./tars-system_*.deb` brings every program TARS uses in one go), the GNOME window extension, the
desktop entry and icon, and the push-to-talk service files (`tars setup` enables them, after
showing what they do). The Python program itself is installed with pipx (see the README).
Models, llama.cpp and the Live2D files are never inside a package.
"""

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tars import __version__  # noqa: E402

DEPENDS = [
    "python3 (>= 3.11)", "python3-venv", "pipx", "bubblewrap", "tmux", "tesseract-ocr", "poppler-utils", "wireplumber",
    "libnotify-bin", "libglib2.0-bin", "patch", "nodejs", "npm", "libportaudio2", "libxcb-cursor0",
    "libxkbcommon-x11-0",
]  # fmt: skip
HOMEPAGE = "https://github.com/Ekansh0301/tars"
EXTENSION = "tars-windows@tars.local"


def control(version: str) -> str:
    return f"""Package: tars-system
Version: {version}
Section: utils
Priority: optional
Architecture: all
Depends: {", ".join(DEPENDS)}
Recommends: gnome-shell
Maintainer: TARS contributors <noreply@users.noreply.github.com>
Homepage: {HOMEPAGE}
Description: System integration for the TARS voice assistant
 Installs what TARS needs outside your home folder: the programs it uses
 (sandbox, OCR, audio, terminal reading), a GNOME Shell extension that lists and
 focuses windows, the application launcher, and the files for the push-to-talk
 key service (enabled by `tars setup` after it shows what it does).
 .
 The assistant itself is a Python program: pipx install tars-agent, then run
 `tars setup`.
"""


POSTINST = """#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
    echo "tars-system installed. Next, as your own user:"
    echo "  pipx install tars-agent     (or the .whl from the release)"
    echo "  tars setup"
fi
exit 0
"""


PRERM = """#!/bin/sh
set -e
# take the push-to-talk service back out with the package (`tars setup` is what installed it)
case "$1" in
    remove | purge) /usr/share/tars/system/install-pttd.sh --uninstall || true ;;
esac
exit 0
"""


def put(src: Path | str, dest: Path, mode: int = 0o644) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(src, Path):
        shutil.copy(src, dest)
    else:
        dest.write_text(src)
    dest.chmod(mode)


def stage(root: Path, version: str) -> None:
    data = ROOT / "tars" / "data"
    share = root / "usr/share"
    put(control(version), root / "DEBIAN/control")
    put(POSTINST, root / "DEBIAN/postinst", 0o755)
    put(PRERM, root / "DEBIAN/prerm", 0o755)
    system = share / "tars/system"
    put(data / "system/install-pttd.sh", system / "install-pttd.sh", 0o755)
    for unit in ("tars-pttd.service.in", "tars-pttd.socket.in"):
        put(data / "system" / unit, system / unit)
    put(ROOT / "tars/voice/pttd.py", system / "tars-pttd.py", 0o755)
    for f in (data / "gnome-extension" / EXTENSION).iterdir():
        put(f, share / "gnome-shell/extensions" / EXTENSION / f.name)
    desktop = (data / "system/org.tars.TARS.desktop.in").read_text().replace("@EXEC@", "tars")
    put(desktop, share / "applications/org.tars.TARS.desktop")
    put(ROOT / "tars/ui/icon.svg", share / "icons/hicolor/scalable/apps/org.tars.TARS.svg")
    put("TARS is licensed under the GNU General Public License, version 3 or later.\n"
        "The full text is in /usr/share/common-licenses/GPL-3, and in the project's LICENSE file.\n"
        f"Project: {HOMEPAGE}\n", share / "doc/tars-system/copyright")  # fmt: skip


def build(out_dir: Path, version: str = __version__) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp) / "tars-system"
        stage(root, version)
        for d in [root, *root.rglob("*")]:
            if d.is_dir():
                d.chmod(0o755)  # Debian policy; the temporary folder inherits the user's umask
        deb = out_dir / f"tars-system_{version}_all.deb"
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", str(root), str(deb)],
                       check=True, capture_output=True)  # fmt: skip
    return deb


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"))
