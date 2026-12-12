"""
Apps, for any Ubuntu desktop: open an app by name or alias with its launch flags, open a file in
the right app, open a terminal in a folder (your default one), set a reminder, and run the named
commands you declared for an app. Tools for specific apps (music, tasks, SSH...) are packs in
tars/packs/ and load only when the app is installed.

Apps come from three layers: tars/data/apps.yaml, the packs that are on, and your own
~/.config/tars/apps.yaml. An app you add there needs only a launch command:

    apps:
      notes:
        launch: [gnome-text-editor]
        aliases: [notes, text editor]
        handles: [.md, .txt]
        commands:                          # optional: things you can ask for by name
          new-note: {run: [gnome-text-editor, --new-window], ask: false}
          open-in: {run: [gnome-text-editor, "{text}"]}
"""

import asyncio
import difflib
import logging
import shlex
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from tars.agent.policy import check_read, classify_command, resolve
from tars.agent.tools import Context, Denied, Registry, Tier, obj
from tars.config import merge, read_yaml
from tars.paths import CONFIG_DIR, DATA
from tars.timeparse import parse_when
from tars.tools.files import missing

log = logging.getLogger(__name__)


@dataclass
class App:
    key: str
    launch: list[str]
    aliases: list[str] = field(default_factory=list)
    purpose: str = ""
    access: str = "full"
    handles: list[str] = field(default_factory=list)
    playlists: dict[str, list[str]] = field(default_factory=dict)  # music apps: playlist -> names
    commands: dict[str, dict] = field(default_factory=dict)  # named commands you declared
    notes: str = ""
    disabled: bool = False


class AppRegistry:
    def __init__(self, path: Path | None = None):
        """Shipped apps, the packs that are on, then yours (`path` replaces yours, for tests).
        `{data}` in a launch command is the folder of TARS's own helper files."""
        from tars import packs

        merged = read_yaml(DATA / "apps.yaml")
        for pack in packs.active():
            merged = merge(merged, {"apps": pack.apps})
        merged = merge(merged, read_yaml(path or CONFIG_DIR / "apps.yaml"))
        self.apps: dict[str, App] = {}
        for k, v in (merged.get("apps") or {}).items():
            if not isinstance(v, dict) or v.get("disabled"):
                continue
            try:
                launch = [str(a).replace("{data}", str(DATA)) for a in v["launch"]]
                self.apps[k] = App(key=k, **{**v, "launch": launch})
            except (KeyError, TypeError) as e:  # one bad entry mustn't break every app tool
                log.warning("apps.yaml: skipping %r (%s)", k, e)

    def resolve(self, name: str) -> App | None:
        q = name.lower().strip()
        names = {a.lower(): app for app in self.apps.values() for a in [app.key, *app.aliases]}
        if q in names:
            return names[q]
        close = difflib.get_close_matches(q, list(names), n=1, cutoff=0.8)
        return names[close[0]] if close else None

    def for_file(self, path: Path) -> App | None:
        return next((a for a in self.apps.values() if path.suffix.lower() in a.handles), None)

    def summary(self) -> str:
        return "; ".join(f"{a.key}: {a.purpose}" for a in self.apps.values())


def _spawn(ctx: Context, argv: list[str], what: str, cwd: Path | None = None) -> None:
    ctx.actions.append(what)
    if ctx.desktop:
        subprocess.Popen(
            argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            cwd=cwd,
        )  # fmt: skip


def launch(ctx: Context, app: App | None, extra: list[str] | None = None) -> str:
    if app is None:
        raise Denied("that app is turned off or not set up (tars apps list)")
    if app.access == "blocked":
        raise Denied(f"{app.key} is blocked for TARS")
    _spawn(ctx, app.launch + (extra or []), f"launch {app.key} {' '.join(extra or [])}".strip())
    return f"opened {app.key}"


def schedule_alarm(at: datetime, title: str) -> bool:
    """A transient systemd user timer that pops a notification at `at`. It outlives
    TARS (not a reboot) and shows in `systemctl --user list-timers` as tars-reminder-*."""
    unit = f"tars-reminder-{int(at.timestamp())}-{abs(hash(title)) % 10000}"
    r = subprocess.run(
        ["systemd-run", "--user", "--collect", f"--unit={unit}", f"--description=TARS reminder: {title}",
         f"--on-calendar={at.astimezone():%Y-%m-%d %H:%M:%S}", "--timer-property=AccuracySec=1s",
         "notify-send", "--urgency=critical", "--app-name=TARS", "--icon=alarm-symbolic", "--", "Reminder", title],
        capture_output=True, text=True, timeout=10,
    )  # fmt: skip
    return r.returncode == 0


# ── terminals ───────────────────────────────────────────────────────────────
# How each terminal is told to run a command (the rest of its argv): the folder is set by cwd.
TERMINAL_RUN = {
    "ghostty": ["-e"], "gnome-terminal": ["--"], "kgx": ["-e"], "ptyxis": ["--"],
    "konsole": ["-e"], "xfce4-terminal": ["-x"], "alacritty": ["-e"], "kitty": [],
    "wezterm": ["start", "--"], "tilix": ["-e"], "terminator": ["-x"], "xterm": ["-e"],
    "x-terminal-emulator": ["-e"],
}  # fmt: skip
TERMINAL_PREFERENCE = ["ghostty", "ptyxis", "kgx", "gnome-terminal", "konsole", "xfce4-terminal",
                       "kitty", "alacritty", "wezterm", "tilix", "terminator", "xterm"]  # fmt: skip


def default_terminal(preferred: str = "") -> str | None:
    """The terminal to open: `terminal:` in your tars.yaml, then GNOME's default terminal, then
    x-terminal-emulator, then the first well-known one that is installed."""
    from tars.config import load

    chosen = preferred or str(load().get("terminal") or "")
    if chosen and shutil.which(chosen):
        return chosen
    gs = subprocess.run(
        ["gsettings", "get", "org.gnome.desktop.default-applications.terminal", "exec"],
        capture_output=True, text=True,
    ) if shutil.which("gsettings") else None  # fmt: skip
    if gs and gs.returncode == 0 and (name := gs.stdout.strip().strip("'")) and shutil.which(name):
        return name
    return next((t for t in ["x-terminal-emulator", *TERMINAL_PREFERENCE] if shutil.which(t)), None)


def terminal_argv(terminal: str, folder: Path, command: str = "") -> list[str]:
    """argv that opens `terminal` in `folder`, running `command` (in tmux when it is installed, so
    the output can be read afterwards) and then keeping the shell open."""
    name = Path(terminal).name
    argv = [terminal, f"--working-directory={folder}"] if name == "ghostty" else [terminal]
    if not command:
        return argv
    shell = (["env", "-u", "TMUX", "tmux", "new-session", "-c", str(folder), f"{command}; exec $SHELL"]
             if shutil.which("tmux") else ["sh", "-c", f"{command}; exec $SHELL"])  # fmt: skip
    return argv + TERMINAL_RUN.get(name, ["-e"]) + shell


def register(reg: Registry, apps: AppRegistry):
    def open_file(ctx: Context, path: str, app: str = "") -> str:
        p = resolve(path, ctx.home)
        check_read(p, ctx.home)
        if not p.exists():
            return missing(p, ctx)
        target = apps.resolve(app) if app else apps.for_file(p)
        if app and target is None:
            return f"error: unknown app {app!r}"
        if target is not None:
            return launch(ctx, target, [str(p)]) + f" with {p.name}"
        _spawn(ctx, ["gio", "open", str(p)], f"open {p}")
        return f"opened {p.name} with its default app"

    async def terminal_open(ctx: Context, folder: str = "~", command: str = "") -> str:
        d = resolve(folder, ctx.home)
        if not d.is_dir():
            return f"error: {folder} is not a folder"
        terminal = default_terminal()
        if terminal is None:
            return "error: no terminal program found; install one (for example gnome-terminal)"
        if command:
            tier, reason = classify_command(command, ctx.home)  # same rules as run_command
            if tier >= Tier.T2:
                await ctx.require(tier, f"run `{command}` in a terminal ({reason})")
        _spawn(ctx, terminal_argv(terminal, d, command), f"terminal {d} {command}".strip(), cwd=d)
        return f"opened a terminal in {d}" + (f" running {command}" if command else "")

    async def add_reminder(ctx: Context, title: str, when: str = "", notes: str = "") -> str:
        at = parse_when(when) if when else None
        if at is None:
            return ("error: say when, e.g. 'tomorrow at 9 am' or 'in 30 minutes'" if not when else
                    f"error: couldn't understand the time {when!r}; say e.g. 'tomorrow at 9 am'")  # fmt: skip
        ctx.actions.append(f"reminder {title!r} {at.isoformat()}")
        spoken = f"{at:%a %d %b, %I:%M %p}"
        if not ctx.desktop:
            return f"reminder {title!r} at {spoken} (dry run)"
        if not schedule_alarm(at, title):
            return "error: couldn't set the alarm (systemd user timers aren't available)"
        return f"reminder set: {title!r} at {spoken} (a desktop alarm; it doesn't survive a reboot)"

    def list_apps(ctx: Context) -> str:
        return apps.summary()

    path = {"type": "string", "description": "path; relative paths start in the home folder"}
    reg.tool("open_file", "Open a file in the right app (a PDF in your PDF viewer) or in a named app.",
             obj(["path"], path=path, app={"type": "string"}), tier=Tier.T1, speak="Opening")(open_file)  # fmt: skip
    reg.tool("terminal_open", "Open a terminal in a folder, optionally running a command.",
             obj([], folder=path, command={"type": "string"}), tier=Tier.T1)(terminal_open)  # fmt: skip
    reg.tool("add_reminder", "Set a reminder: a desktop alarm at the time the user says "
             "('tomorrow at 9 am', 'in 30 minutes').",
             obj(["title", "when"], title={"type": "string"}, when={"type": "string"},
                 notes={"type": "string"}), tier=Tier.T1)(add_reminder)  # fmt: skip
    reg.tool("list_apps", "The user's apps and what each is for.")(list_apps)

    commands = {(a.key, c): spec for a in apps.apps.values() for c, spec in a.commands.items()}
    if commands:  # only when the user declared some: it adds a tool to every prompt

        async def app_command(ctx: Context, app: str, command: str, text: str = "") -> str:
            found = apps.resolve(app)
            spec = commands.get((found.key, command)) if found else None
            if spec is None:
                known = ", ".join(f"{a}: {c}" for a, c in commands)
                return f"error: no command {command!r} for {app!r}; there is: {known}"
            assert found is not None  # spec exists only for a found app
            if any(str(part).startswith("{text}") for part in spec["run"]) and text.startswith("-"):
                return "error: text can't start with '-' (it would be read as an option)"
            argv = [str(part).replace("{text}", text) for part in spec["run"]]
            what = f"{found.key} {command}" + (f" {text!r}" if text else "")
            if spec.get("ask", True):
                await ctx.require(Tier.T2, f"run {shlex.join(argv)} ({what})")
            ctx.actions.append(what)
            if not ctx.desktop:
                return f"ran {what} (dry run)"
            proc = await asyncio.create_subprocess_exec(
                *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
                start_new_session=True,
            )  # fmt: skip
            try:
                out, _ = await asyncio.wait_for(proc.communicate(), 30)
            except TimeoutError:
                return f"started {what}; it is still running"  # GUI apps stay open
            return f"exit code {proc.returncode}\n{out.decode(errors='replace').strip()[:1500]}"

        listing = "; ".join(f"{a}: {c}" for a, c in commands)
        reg.tool("app_command", f"Run a named command of one of the user's apps. Available: {listing}.",
                 obj(["app", "command"], app={"type": "string"}, command={"type": "string"},
                     text={"type": "string"}), tier=Tier.T1)(app_command)  # fmt: skip
