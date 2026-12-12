"""The steps of `tars setup`. Each says what it will do and why, can tell whether it is already
done, and does one thing. Steps that change the system say so, and ask first."""

import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from tars import BIN_DIR, CONFIG_DIR, TARS_HOME, doctor, hardware, models
from tars.paths import DATA, PACKAGE
from tars.setup import download, swapconfig

APT_EXTRAS = {  # needed by the Python packages, not by a command TARS runs
    "libportaudio2": "audio input and output",
    "libxcb-cursor0": "the avatar window",
    "libxkbcommon-x11-0": "the avatar window",
}
DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
EXTENSION = "tars-windows@tars.local"


@dataclass
class Ctx:
    """What the steps work with. Tests replace `run` and `fetch` so nothing real happens."""

    hw: hardware.Hardware
    profile_name: str
    profile: dict[str, Any]
    run: Callable[..., subprocess.CompletedProcess] = field(
        default=lambda *a, **k: subprocess.run(*a, **k)
    )
    read: Callable[..., subprocess.CompletedProcess] = field(
        default=lambda *a, **k: subprocess.run(*a, **k)
    )
    log: Callable[[str], None] = print
    data_home: Path = DATA_HOME

    def sh(self, cmd: list[str], **kw: Any) -> subprocess.CompletedProcess:
        """Run a command that changes something."""
        return self.run(cmd, text=True, **kw)

    def query(self, cmd: list[str]) -> str:
        """Run a command that only reads (to find out whether a step is done); its output."""
        if not shutil.which(cmd[0]):
            return ""
        try:
            return str(self.read(cmd, text=True, capture_output=True, timeout=10).stdout or "")
        except (OSError, subprocess.SubprocessError):
            return ""


@dataclass
class Step:
    name: str
    title: str
    why: str
    done: Callable[[Ctx], bool]
    plan: Callable[[Ctx], list[str]]
    do: Callable[[Ctx], None]
    system: bool = False  # changes the system outside TARS's own folders
    optional: bool = False
    applies: Callable[[Ctx], bool] = lambda c: True


def _have(cmd: list[str]) -> bool:
    return (
        subprocess.run(cmd, capture_output=True).returncode == 0 if shutil.which(cmd[0]) else False
    )


# ── system packages ─────────────────────────────────────────────────────────
def missing_apt() -> list[str]:
    wanted = {
        pkg
        for cmd, (pkg, _) in doctor.TOOLS.items()
        if not shutil.which(cmd)
        for pkg in pkg.split()
    }
    for pkg in APT_EXTRAS:
        if not _have(["dpkg", "-s", pkg]):
            wanted.add(pkg)
    return sorted(wanted)


def apt_do(ctx: Ctx) -> None:
    ctx.sh(["sudo", "apt-get", "install", "-y", *missing_apt()], check=True)


# ── CUDA libraries for the GPU profiles ─────────────────────────────────────
def cuda_done(ctx: Ctx) -> bool:
    from tars import cuda

    return not cuda.missing_libs()


def cuda_do(ctx: Ctx) -> None:
    ctx.sh(
        [sys.executable, "-m", "pip", "install", "--no-deps", *download.versions()["cuda_wheels"]],
        check=True,
    )


# ── llama.cpp and llama-swap ────────────────────────────────────────────────
def _llama_asset(ctx: Ctx) -> dict[str, Any]:
    v = download.versions()["llama_cpp"]
    return download.release_asset(
        v["repo"], v["tag"], v["assets"][ctx.profile["backend"]].format(tag=v["tag"])
    )


def _extract(archive: Path, into: Path) -> None:
    into.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(into)
    else:
        with tarfile.open(archive) as t:
            t.extractall(into, filter="data")


def server_do(ctx: Ctx) -> None:
    a = _llama_asset(ctx)
    tag = download.versions()["llama_cpp"]["tag"]
    archive = download.fetch(a["url"], TARS_HOME / "opt" / "downloads" / a["name"], a["sha256"],
                             progress=_bar(a["name"]))  # fmt: skip
    target = TARS_HOME / "opt" / f"llama.cpp-{tag}"
    _extract(archive, target)
    exe = next(target.rglob("llama-server"))  # the folder inside the archive varies
    exe.chmod(0o755)
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    link = BIN_DIR / "llama-server"
    link.unlink(missing_ok=True)
    link.symlink_to(exe)
    (BIN_DIR / "llama-server.backend").write_text(ctx.profile["backend"] + "\n")


def server_done(ctx: Ctx) -> bool:
    """Installed, and for this profile's backend. No marker (a server built by hand, like the
    GTX 16xx build) counts as done: it is never replaced behind the user's back."""
    if not (BIN_DIR / "llama-server").exists():
        return False
    marker = BIN_DIR / "llama-server.backend"
    return not marker.exists() or marker.read_text().strip() == ctx.profile["backend"]


def swap_do(ctx: Ctx) -> None:
    v = download.versions()["llama_swap"]
    a = download.release_asset(v["repo"], v["tag"], v["asset"].format(number=v["tag"].lstrip("v")))
    archive = download.fetch(a["url"], TARS_HOME / "opt" / "downloads" / a["name"], a["sha256"],
                             progress=_bar(a["name"]))  # fmt: skip
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as t:
        member = next(m for m in t.getmembers() if Path(m.name).name == "llama-swap")
        member.name = "llama-swap"
        t.extract(member, BIN_DIR, filter="data")
    (BIN_DIR / "llama-swap").chmod(0o755)


# ── models ──────────────────────────────────────────────────────────────────
def model_files(ctx: Ctx) -> list[tuple[str, Path]]:
    """(url, destination) of every model file the profile needs that isn't there yet."""
    p, wanted = ctx.profile, []
    wanted.append((models.hf_url(p["llm"]["repo"], p["llm"]["file"]), models.llm_path(p)))
    if projector := models.mmproj_path(p):
        wanted.append((models.hf_url(p["llm"]["repo"], p["llm"]["mmproj"]), projector))
    for name, url in models.tts_files().items():
        wanted.append((url, models.MODELS_DIR / "tts" / name))
    stt = models.stt_dir(p)
    if any(not (stt / f).exists() for f in ("model.bin", "tokenizer.json", "config.json")):
        for f in download.hf_files(models.stt_repo(p)):
            wanted.append((models.hf_url(models.stt_repo(p), f), stt / f))
    return [(u, d) for u, d in wanted if not d.exists()]


def models_do(ctx: Ctx) -> None:
    for url, dest in model_files(ctx):
        download.fetch(url, dest, progress=_bar(dest.name))


# ── server config ───────────────────────────────────────────────────────────
def swap_config_do(ctx: Ctx) -> None:
    from tars import cuda

    libs = [str(d) for d in cuda.LIB_DIRS[:1] + cuda.LIB_DIRS[1:2] if d.exists()]
    path = CONFIG_DIR / "llama-swap.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():  # written for another profile: keep the old file beside the new one
        path.with_name(path.name + ".bak").write_text(path.read_text())
    path.write_text(f"{PROFILE_MARK}{ctx.profile_name}\n" + swapconfig.render(ctx.profile, libs))


PROFILE_MARK = "# profile: "


def swap_config_done(ctx: Ctx) -> bool:
    """Written, and for this profile. A file without the mark (the user's own) is left alone."""
    path = CONFIG_DIR / "llama-swap.yaml"
    if not path.exists():
        return False
    first = path.read_text().split("\n", 1)[0]
    return (
        not first.startswith(PROFILE_MARK) or first[len(PROFILE_MARK) :].strip() == ctx.profile_name
    )


# ── desktop integration ─────────────────────────────────────────────────────
def pttd_done(ctx: Ctx) -> bool:
    return Path("/run/tars-pttd.sock").exists() or _have(
        ["systemctl", "is-active", "--quiet", "tars-pttd.socket"]
    )


SYSTEM_DEB = Path("/usr/share/tars/system")  # where the tars-system .deb puts the key-service files


def pttd_do(ctx: Ctx) -> None:
    if (SYSTEM_DEB / "install-pttd.sh").exists():
        env = [f"TARS_SYS={SYSTEM_DEB}", f"TARS_PTTD={SYSTEM_DEB / 'tars-pttd.py'}"]
        script = SYSTEM_DEB / "install-pttd.sh"
    else:
        env, script = [f"TARS_PKG={PACKAGE}"], DATA / "system" / "install-pttd.sh"
    ctx.sh(["sudo", "env", *env, "bash", str(script)], check=True)


def _extension_dirs(ctx: Ctx) -> list[Path]:
    return [
        ctx.data_home / "gnome-shell/extensions" / EXTENSION,
        Path("/usr/share/gnome-shell/extensions") / EXTENSION,
    ]


def extension_do(ctx: Ctx) -> None:
    dest = _extension_dirs(ctx)[0]
    shutil.copytree(DATA / "gnome-extension" / EXTENSION, dest, dirs_exist_ok=True)
    ctx.sh(["gnome-extensions", "enable", EXTENSION])


def _icon(ctx: Ctx) -> Path:
    return ctx.data_home / "icons/hicolor/scalable/apps/org.tars.TARS.svg"


def _entry(ctx: Ctx, name: str) -> Path:
    return ctx.data_home / "applications" / name


def launcher_do(ctx: Ctx) -> None:
    exe = shutil.which("tars") or f"{sys.executable} -m tars"
    template = (DATA / "system" / "org.tars.TARS.desktop.in").read_text()
    _entry(ctx, "org.tars.TARS.desktop").parent.mkdir(parents=True, exist_ok=True)
    _entry(ctx, "org.tars.TARS.desktop").write_text(template.replace("@EXEC@", exe))
    _icon(ctx).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(PACKAGE / "ui" / "icon.svg", _icon(ctx))
    _entry(ctx, "firefox-tars.desktop").write_text(
        "[Desktop Entry]\nType=Application\nName=Firefox (TARS)\n"
        f"Comment=Firefox with remote control on, for TARS\nExec={DATA / 'firefox-tars.sh'} %u\nIcon=firefox\n"
        "Categories=Network;WebBrowser;\n"
    )
    ctx.sh(["update-desktop-database", str(_entry(ctx, "").parent)])


def accessibility_do(ctx: Ctx) -> None:
    ctx.sh(
        ["gsettings", "set", "org.gnome.desktop.interface", "toolkit-accessibility", "true"],
        check=True,
    )


def screenshots_done(ctx: Ctx) -> bool:
    return "org.tars.TARS" in ctx.query(["busctl", "--user", "call", "org.freedesktop.impl.portal.PermissionStore",
                "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore",
                "Lookup", "ss", "screenshot", "screenshot"])  # fmt: skip


def screenshots_do(ctx: Ctx) -> None:
    ctx.sh(["busctl", "--user", "call", "org.freedesktop.impl.portal.PermissionStore",
            "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore",
            "SetPermission", "sbssas", "screenshot", "true", "screenshot", "org.tars.TARS", "1", "yes"], check=True)  # fmt: skip


def keyboard_do(ctx: Ctx) -> None:
    ctx.sh([sys.executable, "-m", "tars.perception.keyboard"], check=True)


def vscode_done(ctx: Ctx) -> bool:
    return "tars.tars-bridge" in ctx.query(["code", "--list-extensions"])


def vscode_do(ctx: Ctx) -> None:
    import json
    import tempfile

    src = DATA / "vscode-extension"
    pkg = json.loads((src / "package.json").read_text())
    manifest = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">'
        f'<Metadata><Identity Language="en-US" Id="{pkg["name"]}" Version="{pkg["version"]}" Publisher="{pkg["publisher"]}"/>'
        f'<DisplayName>{pkg["displayName"]}</DisplayName><Description xml:space="preserve">{pkg["description"]}</Description>'
        f'<Categories>Other</Categories><Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="{pkg["engines"]["vscode"]}"/>'
        '</Properties></Metadata><Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>'
        '<Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/>'
        "</Assets></PackageManifest>"
    )
    types = ('<?xml version="1.0" encoding="utf-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension=".json" ContentType="application/json"/><Default Extension=".js" ContentType="application/javascript"/>'
             '<Default Extension=".vsixmanifest" ContentType="text/xml"/></Types>')  # fmt: skip
    with tempfile.TemporaryDirectory() as tmp:
        vsix = Path(tmp) / "tars-bridge.vsix"
        with zipfile.ZipFile(vsix, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("[Content_Types].xml", types)
            z.writestr("extension.vsixmanifest", manifest)
            for f in ("package.json", "extension.js"):
                z.write(src / f, f"extension/{f}")
        ctx.sh(["code", "--install-extension", str(vsix), "--force"], check=True)


def _bar(name: str) -> download.Progress:
    last = [-1]

    def show(done: int, total: int) -> None:
        pct = int(done * 100 / total) if total else 0
        if pct != last[0] and pct % 5 == 0:
            last[0] = pct
            print(f"\r    {name}: {pct}% of {download.human(total)}", end="", flush=True)
            if pct >= 100:
                print()

    return show


def _gpu(ctx: Ctx) -> bool:
    return bool(ctx.profile["backend"] == "cuda")


def build() -> list[Step]:
    p = Path
    return [
        Step("apt", "System packages", "programs TARS uses (sandbox, OCR, audio, terminal reading)",
             lambda c: not missing_apt(), lambda c: [f"sudo apt-get install -y {' '.join(missing_apt())}"],
             apt_do, system=True),  # fmt: skip
        Step("gpu-libs", "CUDA libraries", "GPU speech recognition and the model server (kept inside TARS's Python environment)",
             cuda_done, lambda c: ["pip install " + " ".join(download.versions()["cuda_wheels"])], cuda_do, applies=_gpu),
        Step("server", "Language-model server (llama.cpp)", "runs the model that thinks",
             server_done,
             lambda c: [f"download {(a := _llama_asset(c))['name']} ({download.human(a['size'])}) from github.com/{download.versions()['llama_cpp']['repo']}",
                        f"unpack into {TARS_HOME / 'opt'}"], server_do),  # fmt: skip
        Step("swap", "Model switcher (llama-swap)", "one local address for the model server",
             lambda c: (BIN_DIR / "llama-swap").exists(),
             lambda c: [f"download llama-swap {download.versions()['llama_swap']['tag']} from github.com/{download.versions()['llama_swap']['repo']}"],
             swap_do),  # fmt: skip
        Step("models", "Models", "the language model, speech recognition and the voice",
             lambda c: not model_files(c),
             lambda c: [f"download {u.rsplit('/', 1)[-1]} ({download.human(download.size_of(u))})" for u, _ in model_files(c)],
             models_do),  # fmt: skip
        Step("server-config", "Model server settings", f"for the {{profile}} profile, in {CONFIG_DIR / 'llama-swap.yaml'}",
             swap_config_done, lambda c: [f"write {CONFIG_DIR / 'llama-swap.yaml'}"],
             swap_config_do),  # fmt: skip
        Step("key-service", "Push-to-talk key (Right Ctrl)", "a small sandboxed system service that reports only that one key",
             pttd_done, lambda c: ["sudo: install the tars-pttd service (read tars/voice/pttd.py first; remove with: sudo systemctl disable --now tars-pttd.socket)"],
             pttd_do, system=True),  # fmt: skip
        Step("extension", "Window extension (GNOME)", "lets TARS list windows and focus one, nothing else",
             lambda c: any(d.exists() for d in _extension_dirs(c)),
             lambda c: [f"copy the extension to {_extension_dirs(c)[0]} and enable it (log out and in once afterwards)"],
             extension_do, system=True),  # fmt: skip
        Step("launcher", "App launcher", "TARS and Firefox (TARS) in the application grid",
             lambda c: _entry(c, "org.tars.TARS.desktop").exists() or Path("/usr/share/applications/org.tars.TARS.desktop").exists(),
             lambda c: [f"write {_entry(c, 'org.tars.TARS.desktop')} and {_entry(c, 'firefox-tars.desktop')}"], launcher_do),
        Step("accessibility", "Accessibility", "apps only expose their buttons and text to TARS when this is on (a GNOME setting)",
             lambda c: c.query(["gsettings", "get", "org.gnome.desktop.interface", "toolkit-accessibility"]).strip() == "true",
             lambda c: ["gsettings set org.gnome.desktop.interface toolkit-accessibility true"], accessibility_do, system=True),
        Step("screenshots", "Screenshot permission", "lets TARS look at the screen; granted to TARS only, no other app",
             screenshots_done, lambda c: ["store the screenshot permission for org.tars.TARS in GNOME's permission store"],
             screenshots_do, system=True),  # fmt: skip
        Step("keyboard", "Keyboard and mouse permission", "GNOME asks once whether TARS may type and click for you",
             lambda c: p(TARS_HOME / "remote-desktop.token").exists(), lambda c: ["a GNOME dialog appears: choose Allow"],
             keyboard_do, system=True),  # fmt: skip
        Step("vscode", "VS Code bridge (optional)", "lets TARS read the open file and its errors, read-only",
             vscode_done, lambda c: ["install the TARS bridge extension into VS Code"], vscode_do,
             optional=True, applies=lambda c: shutil.which("code") is not None),  # fmt: skip
    ]
