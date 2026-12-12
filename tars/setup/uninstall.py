"""`tars uninstall`: take back what `tars setup` added, asking before each step.

    tars uninstall --dry-run     show what would be removed
    tars uninstall               remove the integrations (key service, extension, launcher, permissions)
    tars uninstall --purge       also delete your models, databases, logs and settings

It never touches your accessibility setting (it can't know what it was before), the programs `apt`
installed (remove those with `sudo apt remove tars-system`), or the program itself
(`pipx uninstall tars-agent`).
"""

import shutil
from collections.abc import Callable
from pathlib import Path

from tars import CONFIG_DIR, TARS_HOME
from tars.paths import DATA, PACKAGE
from tars.setup import _ask
from tars.setup.steps import (
    EXTENSION,
    SYSTEM_DEB,
    Ctx,
    Step,
    _entry,
    _extension_dirs,
    _have,
    _icon,
)

LOOKUP = [
    "busctl", "--user", "call", "org.freedesktop.impl.portal.PermissionStore",
    "/org/freedesktop/impl/portal/PermissionStore", "org.freedesktop.impl.portal.PermissionStore",
]  # fmt: skip


def _key_service_do(ctx: Ctx) -> None:
    packaged = SYSTEM_DEB / "install-pttd.sh"
    script = packaged if packaged.exists() else DATA / "system" / "install-pttd.sh"
    ctx.sh(["sudo", "env", f"TARS_PKG={PACKAGE}", "bash", str(script), "--uninstall"], check=True)


def _extension_do(ctx: Ctx) -> None:
    ctx.sh(["gnome-extensions", "disable", EXTENSION])
    mine = _extension_dirs(ctx)[0]
    if mine.exists():
        shutil.rmtree(mine)


def _launcher_do(ctx: Ctx) -> None:
    for name in ("org.tars.TARS.desktop", "firefox-tars.desktop"):
        _entry(ctx, name).unlink(missing_ok=True)
    _icon(ctx).unlink(missing_ok=True)


def _screenshots_do(ctx: Ctx) -> None:
    ctx.sh([*LOOKUP, "DeletePermission", "sss", "screenshot", "screenshot", "org.tars.TARS"])


def _keyboard_do(ctx: Ctx) -> None:
    (TARS_HOME / "remote-desktop.token").unlink(missing_ok=True)


def _vscode_do(ctx: Ctx) -> None:
    ctx.sh(["code", "--uninstall-extension", "tars.tars-bridge"])


def _purge_do(ctx: Ctx) -> None:
    for folder in (TARS_HOME, CONFIG_DIR):
        real = folder.resolve()
        if (
            real in (Path("/"), Path.home().resolve(), *Path.home().resolve().parents)
            or "tars" not in real.name.lower()
        ):
            ctx.log(
                f"  not deleting {folder}: it doesn't look like a TARS folder (TARS_HOME / TARS_CONFIG_DIR overridden?)"
            )
            continue
        if folder.exists():
            shutil.rmtree(folder)


def _key_service_gone() -> bool:
    return not (
        Path("/run/tars-pttd.sock").exists()
        or _have(["systemctl", "is-active", "--quiet", "tars-pttd.socket"])
    )


def build(purge: bool = False) -> list[Step]:
    steps = [
        Step("key-service", "Push-to-talk key service", "stops and removes tars-pttd",
             lambda c: _key_service_gone(), lambda c: ["sudo: disable tars-pttd and remove its files"],
             _key_service_do, system=True),  # fmt: skip
        Step("extension", "Window extension", "disables it and removes your copy (one from the .deb stays until `apt remove`)",
             lambda c: not _extension_dirs(c)[0].exists(), lambda c: [f"remove {_extension_dirs(c)[0]}"],
             _extension_do, system=True),  # fmt: skip
        Step("launcher", "App launchers", "removes TARS and Firefox (TARS) from the application grid",
             lambda c: not _entry(c, "org.tars.TARS.desktop").exists() and not _entry(c, "firefox-tars.desktop").exists(),
             lambda c: [f"remove {_entry(c, 'org.tars.TARS.desktop')} and {_entry(c, 'firefox-tars.desktop')}"],
             _launcher_do),  # fmt: skip
        Step("screenshots", "Screenshot permission", "removes it for org.tars.TARS only; no other app's is touched",
             lambda c: "org.tars.TARS" not in c.query([*LOOKUP, "Lookup", "ss", "screenshot", "screenshot"]),
             lambda c: ["delete the screenshot permission stored for org.tars.TARS"], _screenshots_do, system=True),  # fmt: skip
        Step("keyboard", "Keyboard and mouse approval", "forgets the approval, so GNOME asks again next time",
             lambda c: not (TARS_HOME / "remote-desktop.token").exists(),
             lambda c: [f"delete {TARS_HOME / 'remote-desktop.token'}"], _keyboard_do),  # fmt: skip
        Step("vscode", "VS Code bridge", "removes the extension",
             lambda c: "tars.tars-bridge" not in c.query(["code", "--list-extensions"]),
             lambda c: ["code --uninstall-extension tars.tars-bridge"], _vscode_do, optional=True,
             applies=lambda c: shutil.which("code") is not None),  # fmt: skip
    ]
    if purge:
        steps.append(
            Step("data", "Your data", "deletes the models, databases, logs and your settings (cannot be undone)",
                 lambda c: not TARS_HOME.exists() and not CONFIG_DIR.exists(),
                 lambda c: [f"delete {TARS_HOME} and {CONFIG_DIR}"], _purge_do, system=True)  # fmt: skip
        )
    return steps


def run(assume_yes: bool = False, dry_run: bool = False, purge: bool = False, ctx: Ctx | None = None,
        ask: Callable[[str, bool], bool] = _ask, out: Callable[[str], None] = print) -> int:  # fmt: skip
    if ctx is None:
        from tars import hardware

        hw = hardware.detect()
        name = hardware.current(hw)
        ctx = Ctx(hw, name, hardware.profiles()[name], log=out)
    failed: list[str] = []
    for step in build(purge):
        if not step.applies(ctx):
            continue
        out(f"\n{step.title}: {step.why}")
        if step.done(ctx):
            out("  ✓ nothing to remove")
            continue
        for line in step.plan(ctx):
            out(f"  - {line}")
        if dry_run:
            continue
        if step.optional and assume_yes:
            out("  (skipped with --yes: it is optional)")
            continue
        # your data is never deleted without a typed yes, even with --yes
        if not ask("  Remove it?", assume_yes and step.name != "data"):
            out("  kept")
            continue
        try:
            step.do(ctx)
            out("  ✓ removed")
        except Exception as e:
            out(f"  ✗ failed: {type(e).__name__}: {e}")
            failed.append(step.name)
    if dry_run:
        out("\nDry run: nothing was changed.")
        return 0
    out("\n" + ("Some steps failed: " + ", ".join(failed) if failed else "Done."))
    out("To finish: pipx uninstall tars-agent; sudo apt remove tars-system (if you installed it).")
    return 1 if failed else 0
