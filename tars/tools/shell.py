"""
Shell commands, always inside a bubblewrap sandbox.

  read-only (T0): / mounted read-only, home read-only, no network
  approved  (T2): home writable, network on (installs, git pull, builds)
Either way secret folders are hidden (empty tmpfs) and nothing can gain root:
the sandbox sets no_new_privs, so sudo and setuid binaries cannot elevate.
"""

import asyncio
import contextlib
import os
import shlex
import shutil
from pathlib import Path

from tars.agent.policy import SECRETS, classify_command
from tars.agent.tools import Context, Registry, Tier, obj

MAX_OUTPUT = 3500


def sandbox_argv(cmd: str, home: Path, writable: bool) -> list[str]:
    argv = [
        "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
        "--tmpfs", "/tmp", "--die-with-parent", "--new-session",
        "--unshare-pid", "--unshare-ipc", "--unshare-uts",
    ]  # fmt: skip
    # Mount home explicitly (after the empty /tmp, in case home lives under /tmp).
    argv += ["--bind" if writable else "--ro-bind", str(home), str(home)]
    argv += ["--setenv", "HOME", str(home)]  # "~" = the home TARS works in (a temp one in evals)
    if not writable:
        argv += [
            "--unshare-net",
            "--tmpfs",
            f"/run/user/{os.getuid()}",
        ]  # no session bus for T0 commands
    if not writable:  # tools that write caches (mypy, ruff, pylint) use the sandbox's /tmp
        for var, val in (("XDG_CACHE_HOME", "/tmp/.cache"), ("MYPY_CACHE_DIR", "/tmp/.mypy_cache"),
                         ("RUFF_CACHE_DIR", "/tmp/.ruff_cache"), ("PYLINTHOME", "/tmp/.pylint"),
                         ("PYTHONDONTWRITEBYTECODE", "1")):  # fmt: skip
            argv += ["--setenv", var, val]
    for s in SECRETS:  # defence in depth: hide secrets even from read-only commands
        p = home / s
        if p.is_dir():
            argv += ["--tmpfs", str(p)]
        elif p.exists():
            argv += ["--ro-bind", "/dev/null", str(p)]
    return argv + ["--chdir", str(home), "/bin/sh", "-c", cmd]


GUI_APPS = {"firefox", "code", "okular", "audacious", "ghostty", "termius-app", "superproductivity",
            "nautilus", "gnome-text-editor", "gedit", "gnome-calculator", "evince", "vlc",
            "libreoffice", "thunderbird", "chromium", "google-chrome", "update-manager",
            "gnome-control-center", "xdg-open", "gio", "gtk-launch", "eog", "loupe", "totem"}  # fmt: skip


def gui_launch(command: str) -> str | None:
    """The GUI program a command would start, if any (they can't run in the sandbox)."""
    try:
        words = shlex.split(command)
    except ValueError:
        return None
    for w in words:
        if "=" in w.split("/")[0] or w in ("nohup", "setsid", "env", "exec", "command"):
            continue  # VAR=x, wrappers
        name = w.rsplit("/", 1)[-1]
        return name if name in GUI_APPS else None
    return None


async def run_command(ctx: Context, command: str, timeout: int = 30) -> str:
    if app := gui_launch(command):
        return (f"error: {app} is a desktop app and can't start from the sandbox; use open_app"
                " (or open_url for web pages, open_file for files) instead")  # fmt: skip
    tier, reason = classify_command(command, ctx.home)  # raises Denied for never-allowed
    if tier >= Tier.T2:
        await ctx.require(tier, f"run `{command}` ({reason})")
    if not shutil.which("bwrap"):
        return "error: bubblewrap (bwrap) is not installed, so commands cannot run safely"
    proc = await asyncio.create_subprocess_exec(
        *sandbox_argv(command, ctx.home, writable=tier >= Tier.T2),
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )  # fmt: skip
    try:
        out, flooded = await asyncio.wait_for(_collect(proc), timeout=min(timeout, 300))
    except asyncio.CancelledError:  # stopped by the user: don't leave it running
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        raise
    except TimeoutError:
        proc.kill()
        return f"error: timed out after {timeout}s"
    text = out.decode("utf-8", errors="replace").strip()
    if flooded:
        text += "\n… (output stopped: the command printed far too much)"
    if len(text) > MAX_OUTPUT:
        text = text[:MAX_OUTPUT] + f"\n… ({len(text) - MAX_OUTPUT} more characters)"
    return f"exit code {proc.returncode}\n{text or '(no output)'}"


FLOOD = 2_000_000  # bytes: `cat /dev/zero` must not fill the voice service's memory


async def _collect(proc) -> tuple[bytes, bool]:
    """The command's output, stopping (and killing it) once it prints more than FLOOD bytes."""
    buf = bytearray()
    assert proc.stdout
    while chunk := await proc.stdout.read(65536):
        buf += chunk
        if len(buf) > FLOOD:
            proc.kill()
            with contextlib.suppress(
                TimeoutError
            ):  # discard what is still queued so the pipe can close
                async with asyncio.timeout(3):
                    while await proc.stdout.read(65536):
                        pass
                    await proc.wait()
            return bytes(buf[:FLOOD]), True
    await proc.wait()
    return bytes(buf), False


def register(reg: Registry):
    reg.tool(
        "run_command",
        "Run a bash command in a sandbox. Read-only commands run immediately; anything that "
        "changes files or the system asks the user first. sudo is never available.",
        obj(["command"], command={"type": "string"},
            timeout={"type": "integer", "description": "seconds, default 30"}),
        speak="Running that",
    )(run_command)  # fmt: skip
