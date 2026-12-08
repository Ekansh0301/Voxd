"""`tars doctor`: check everything TARS needs and say, for each problem, the one command that fixes it.

It only reads: no installs, no permission changes, nothing is started. Every check is a small
function returning a Check, so a failing one can't hide the rest.
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from tars import BIN_DIR, CONFIG_DIR, TARS_HOME, hardware, models
from tars.config import layered

SUPPORTED_UBUNTU = ("24.04", "26.04")
GNOME_RANGE = range(46, 51)  # the window extension declares these Shell versions
# command -> the apt package that provides it, and what TARS uses it for
TOOLS = {
    "bwrap": ("bubblewrap", "runs shell commands in a sandbox"),
    "tmux": ("tmux", "lets TARS read terminal output"),
    "tesseract": ("tesseract-ocr", "reads text on apps that expose nothing"),
    "pdftotext": ("poppler-utils", "indexes your PDFs"),
    "wpctl": ("wireplumber", "volume control"),
    "notify-send": ("libnotify-bin", "notifications and reminders"),
    "gio": ("libglib2.0-bin", "moves files to the Trash and opens files"),
    "patch": ("patch", "applies multi-file code fixes"),
    "npx": ("nodejs npm", "runs the Firefox driver"),
    "systemd-run": ("systemd", "reminder alarms"),
}
PYTHON_PACKAGES = {
    "faster_whisper": "speech recognition", "kokoro_onnx": "the voice", "sounddevice": "audio",
    "jeepney": "talking to the desktop", "websockets": "the avatar window", "PIL": "screenshots",
    "httpx": "the model server", "yaml": "settings",
}  # fmt: skip


@dataclass
class Check:
    section: str
    name: str
    status: str  # ok | warn | fail | info
    detail: str = ""
    fix: str = ""


def sh(cmd: list[str], timeout: float = 8) -> tuple[int, str]:
    """(exit code, stdout and stderr); (127, "") if the program isn't installed."""
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)
    return out.returncode, (out.stdout + out.stderr).strip()


def os_release() -> dict[str, str]:
    try:
        lines = Path("/etc/os-release").read_text().splitlines()
    except OSError:
        return {}
    return {k: v.strip('"') for k, _, v in (ln.partition("=") for ln in lines) if k}


# ── system ──────────────────────────────────────────────────────────────────
def check_system() -> list[Check]:
    out = []
    rel = os_release()
    name, version = rel.get("NAME", "unknown"), rel.get("VERSION_ID", "")
    if rel.get("ID") == "ubuntu" and version in SUPPORTED_UBUNTU:
        out.append(Check("System", "Ubuntu", "ok", f"{version} (supported)"))
    else:
        out.append(
            Check(
                "System",
                "Ubuntu",
                "warn",
                f"{name} {version}: TARS is tested on Ubuntu "
                f"{' and '.join(SUPPORTED_UBUNTU)}; it may work, but isn't supported",
            )
        )
    session = os.environ.get("XDG_SESSION_TYPE", "")
    if session == "wayland":
        out.append(Check("System", "Session", "ok", "Wayland"))
    elif session == "x11":
        out.append(
            Check("System", "Session", "warn", "X11 (best effort; Wayland is the tested one)")
        )
    else:
        out.append(
            Check(
                "System",
                "Session",
                "warn",
                "no graphical session found (run tars from your desktop)",
            )
        )
    code, text = sh(["gnome-shell", "--version"])
    match = re.search(r"(\d+)", text)
    if code != 0 or not match:
        out.append(
            Check(
                "System",
                "GNOME Shell",
                "fail",
                "not found: TARS needs the GNOME desktop for window control",
                "sudo apt install ubuntu-desktop",
            )
        )
    elif int(match.group(1)) in GNOME_RANGE:
        out.append(Check("System", "GNOME Shell", "ok", text))
    else:
        out.append(
            Check(
                "System",
                "GNOME Shell",
                "warn",
                f"{text}: the window extension is built for "
                f"GNOME {GNOME_RANGE.start}-{GNOME_RANGE.stop - 1}",
            )
        )
    ok = (3, 11) <= sys.version_info[:2] < (3, 14)
    out.append(
        Check(
            "System",
            "Python",
            "ok" if ok else "fail",
            sys.version.split()[0],
            (
                ""
                if ok
                else "TARS runs on Python 3.11 to 3.13 (the voice library doesn't install on 3.14, which stock "
                "Ubuntu 26.04 has): run install.sh again, or: pipx install uv && uv python install 3.12 && "
                'pipx reinstall --python "$(uv python find 3.12)" tars-agent'
            ),
        )
    )
    return out


# ── hardware ────────────────────────────────────────────────────────────────
def check_hardware() -> list[Check]:
    hw = hardware.detect()
    out = []
    if hw.gpu_error:
        mismatch = "mismatch" in hw.gpu_error
        out.append(
            Check(
                "Hardware",
                "GPU",
                "fail",
                f"{hw.gpu_name}: {hw.gpu_error}",
                (
                    "reboot (a driver update is waiting to load)"
                    if mismatch
                    else "reinstall the NVIDIA driver: sudo ubuntu-drivers install"
                ),
            )
        )
    else:
        out.append(
            Check("Hardware", "GPU", "ok" if hw.gpu_vendor != "none" else "info", hw.describe())
        )
    profile = hardware.current(hw)
    p = hardware.profiles()[profile]
    note = (
        "measured" if p.get("measured") else "estimated, not measured on this kind of hardware yet"
    )
    out.append(
        Check(
            "Hardware",
            "Profile",
            "ok" if p.get("measured") else "info",
            f"{profile}: {p.get('description', '')} ({note})",
        )
    )
    for supply in Path("/sys/class/power_supply").glob("*"):
        try:
            if (supply / "type").read_text().strip() == "Mains" and (
                supply / "online"
            ).read_text().strip() == "0":
                out.append(
                    Check(
                        "Hardware",
                        "Power",
                        "warn",
                        "on battery: GPUs run much slower unplugged",
                        "plug in for agent work",
                    )
                )
        except OSError:
            continue
    return out


# ── programs and Python packages ────────────────────────────────────────────
def check_programs() -> list[Check]:
    out = []
    for cmd, (package, why) in TOOLS.items():
        if shutil.which(cmd):
            out.append(Check("Programs", cmd, "ok", why))
        else:
            out.append(
                Check("Programs", cmd, "fail", f"missing: {why}", f"sudo apt install {package}")
            )
    if shutil.which("bwrap"):
        code, text = sh(["bwrap", "--ro-bind", "/", "/", "--unshare-pid", "true"])
        if code == 0:
            out.append(Check("Programs", "sandbox", "ok", "bubblewrap can start a sandbox"))
        else:
            out.append(
                Check(
                    "Programs",
                    "sandbox",
                    "fail",
                    f"bubblewrap can't start a sandbox: {text[:120]}",
                    "Ubuntu limits user namespaces: sudo apt install --reinstall bubblewrap (it carries "
                    "the AppArmor profile), or see docs/TROUBLESHOOTING.md",
                )
            )
    for mod, why in PYTHON_PACKAGES.items():
        found = importlib.util.find_spec(mod) is not None
        out.append(
            Check(
                "Python packages",
                mod,
                "ok" if found else "fail",
                why,
                "" if found else "pipx reinstall tars-agent",
            )
        )
    qt = next((q for q in ("PySide6", "PyQt6") if importlib.util.find_spec(q)), None)
    out.append(
        Check(
            "Python packages",
            "Qt",
            "ok" if qt else "warn",
            qt or "none: the avatar window won't start",
            "" if qt else "pip install PySide6",
        )
    )
    return out


# ── models and servers ──────────────────────────────────────────────────────
def check_models() -> list[Check]:
    out = []
    profile = hardware.profiles()[hardware.current()]
    wanted = [(models.llm_path(profile), "language model")]
    if projector := models.mmproj_path(profile):
        wanted.append((projector, "screen vision"))
    wanted += [(models.stt_dir(profile), "speech recognition"),
               (models.MODELS_DIR / "tts" / "kokoro-v1.0.onnx", "voice")]  # fmt: skip
    for path, what in wanted:
        here = path.exists()
        out.append(
            Check(
                "Models",
                what,
                "ok" if here else "fail",
                str(path.relative_to(TARS_HOME)),
                "" if here else "tars setup",
            )
        )
    for exe in ("llama-server", "llama-swap"):
        here = (BIN_DIR / exe).exists() or shutil.which(exe) is not None
        out.append(
            Check(
                "Models",
                exe,
                "ok" if here else "fail",
                "the model server program",
                "" if here else "tars setup",
            )
        )
    cfg = CONFIG_DIR / "llama-swap.yaml"
    out.append(
        Check(
            "Models",
            "server config",
            "ok" if cfg.exists() else "fail",
            str(cfg),
            "" if cfg.exists() else "tars setup",
        )
    )
    if profile["backend"] == "cuda":
        from tars import cuda

        missing = cuda.missing_libs()
        out.append(
            Check(
                "Models",
                "CUDA libraries",
                "ok" if not missing else "fail",
                "from the Python environment" if not missing else f"missing {', '.join(missing)}",
                "" if not missing else "tars setup",
            )
        )
    return out


# ── desktop integration ─────────────────────────────────────────────────────
def check_desktop() -> list[Check]:
    out = []
    sock = Path("/run/tars-pttd.sock")
    out.append(
        Check(
            "Desktop",
            "push-to-talk key",
            "ok" if sock.exists() else "warn",
            (
                "the Right Ctrl service is running"
                if sock.exists()
                else "the Right Ctrl service isn't installed"
            ),
            (
                ""
                if sock.exists()
                else "sudo apt install ./tars-system_*.deb   (or: tars setup); without it, tars --ptt stdin uses Enter"
            ),
        )
    )
    code, text = sh(["gnome-extensions", "info", "tars-windows@tars.local"])
    state = re.search(r"State:\s*(\w+)", text)
    if code == 0 and state and state.group(1).upper() in ("ACTIVE", "ENABLED"):
        out.append(Check("Desktop", "window extension", "ok", "active"))
    elif code == 0 and state:
        out.append(
            Check(
                "Desktop",
                "window extension",
                "warn",
                f"installed but {state.group(1).lower()}",
                "log out and back in once, then: gnome-extensions enable tars-windows@tars.local",
            )
        )
    else:
        out.append(
            Check(
                "Desktop",
                "window extension",
                "warn",
                "not installed: TARS can't focus windows",
                "tars setup",
            )
        )
    code, text = sh(["gsettings", "get", "org.gnome.desktop.interface", "toolkit-accessibility"])
    out.append(
        Check(
            "Desktop",
            "accessibility",
            "ok" if text == "true" else "warn",
            "on" if text == "true" else "off: apps won't expose their buttons and text",
            (
                ""
                if text == "true"
                else "gsettings set org.gnome.desktop.interface toolkit-accessibility true"
            ),
        )
    )
    from tars.perception.keyboard import TOKEN_FILE

    out.append(
        Check(
            "Desktop",
            "keyboard and mouse",
            "ok" if TOKEN_FILE.exists() else "warn",
            "approved" if TOKEN_FILE.exists() else "not approved yet (GNOME asks once)",
            "" if TOKEN_FILE.exists() else "python -m tars.perception.keyboard",
        )
    )
    _, perms = sh(["busctl", "--user", "call", "org.freedesktop.impl.portal.PermissionStore",
                   "/org/freedesktop/impl/portal/PermissionStore",
                   "org.freedesktop.impl.portal.PermissionStore", "Lookup", "ss", "screenshot", "screenshot"])  # fmt: skip
    granted = "org.tars.TARS" in perms
    out.append(
        Check(
            "Desktop",
            "screenshots",
            "ok" if granted else "warn",
            (
                "allowed for TARS only"
                if granted
                else "not allowed yet (needed for apps that hide their contents)"
            ),
            "" if granted else "tars setup   (grants it for TARS only)",
        )
    )
    firefox = shutil.which("firefox") or Path("/snap/bin/firefox").exists()
    out.append(
        Check(
            "Desktop",
            "Firefox",
            "ok" if firefox else "warn",
            "found" if firefox else "not found: the web tools need it",
            "" if firefox else "sudo snap install firefox",
        )
    )
    return out


# ── your settings ───────────────────────────────────────────────────────────
def check_config() -> list[Check]:
    from tars import packs
    from tars.sites import SiteRegistry

    out = [Check("Your settings", "config folder", "info", str(CONFIG_DIR))]
    try:
        sites = SiteRegistry()
        blocked = [s.key for s in sites.sites.values() if s.access == "blocked"]
        out.append(
            Check(
                "Your settings",
                "sites",
                "ok",
                f"{len(sites.sites)} known, {len(blocked)} blocked"
                + (f" ({', '.join(blocked)})" if blocked else ""),
            )
        )
    except Exception as e:  # a typo in the user's own file
        out.append(
            Check(
                "Your settings",
                "sites",
                "fail",
                f"sites.yaml: {e}",
                f"fix or delete {CONFIG_DIR / 'sites.yaml'}",
            )
        )
    on = [p.name for p in packs.active()]
    out.append(
        Check("Your settings", "app packs", "ok", ", ".join(on) or "none (no supported apps found)")
    )
    profile = CONFIG_DIR / "profile.yaml"
    out.append(
        Check(
            "Your settings",
            "profile",
            "ok" if profile.exists() else "info",
            (
                "found"
                if profile.exists()
                else "none (optional: your details for forms; see docs/SETUP.md)"
            ),
        )
    )
    layered("tars.yaml")  # raises if the user's tars.yaml is broken
    return out


# ── audio ───────────────────────────────────────────────────────────────────
def check_audio() -> list[Check]:
    out = []
    try:
        import sounddevice as sd

        default_in, default_out = sd.default.device
        devices = sd.query_devices()
        ok_in = (
            default_in is not None
            and default_in >= 0
            and devices[default_in]["max_input_channels"] > 0
        )
        ok_out = (
            default_out is not None
            and default_out >= 0
            and devices[default_out]["max_output_channels"] > 0
        )
        out.append(
            Check(
                "Audio",
                "microphone",
                "ok" if ok_in else "fail",
                devices[default_in]["name"] if ok_in else "no input device",
                "" if ok_in else "connect a microphone, then check Settings → Sound",
            )
        )
        out.append(
            Check(
                "Audio",
                "speakers",
                "ok" if ok_out else "fail",
                devices[default_out]["name"] if ok_out else "no output device",
                "" if ok_out else "check Settings → Sound",
            )
        )
    except Exception as e:
        out.append(
            Check(
                "Audio",
                "devices",
                "fail",
                f"{type(e).__name__}: {e}",
                "sudo apt install libportaudio2",
            )
        )
    code, text = sh(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"])
    m = re.search(r"([\d.]+)", text)
    if code == 0 and m and float(m.group(1)) >= 0.95:
        out.append(
            Check(
                "Audio",
                "microphone level",
                "warn",
                "at 100%: most laptop microphones clip, which garbles speech recognition",
                "wpctl set-volume @DEFAULT_AUDIO_SOURCE@ 45%",
            )
        )
    return out


SECTIONS: list[Callable[[], list[Check]]] = [
    check_system, check_hardware, check_programs, check_models, check_desktop, check_config, check_audio,
]  # fmt: skip


def run_all() -> list[Check]:
    results: list[Check] = []
    for section in SECTIONS:
        try:
            results += section()
        except Exception as e:  # one broken check must not hide the others
            results.append(
                Check(
                    section.__name__.removeprefix("check_").title(),
                    "check",
                    "warn",
                    f"couldn't run: {type(e).__name__}: {e}",
                )
            )
    return results


MARK = {"ok": "✓", "warn": "!", "fail": "✗", "info": "·"}


def render(checks: list[Check]) -> str:
    lines: list[str] = []
    section = ""
    for c in checks:
        if c.section != section:
            section = c.section
            lines += ["", section]
        lines.append(f"  {MARK[c.status]} {c.name:<22} {c.detail}")
        if c.fix and c.status != "ok":
            lines.append(f"      fix: {c.fix}")
    bad = sum(c.status == "fail" for c in checks)
    warn = sum(c.status == "warn" for c in checks)
    lines += [
        "",
        (
            "Everything TARS needs is in place."
            if not (bad or warn)
            else f"{bad} problem(s) and {warn} thing(s) to look at; each says how to fix it."
        ),
    ]
    return "\n".join(lines).lstrip("\n")


def as_dicts(checks: list[Check]) -> list[dict]:
    return [asdict(c) for c in checks]
