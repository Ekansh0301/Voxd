"""The `tars` command.

tars                    start TARS (same as `tars start`)
tars setup              install what is missing: models, server, services, permissions
tars uninstall          take back what setup added
tars doctor             check everything and print the fix for each problem
tars apps list|add|remove      what TARS can open and drive, and your own apps
tars sites list|add|block|allow|remove   which websites TARS may use, and how far
tars avatar status|build   the optional Live2D character
tars version
"""

import argparse
import importlib
import importlib.util
import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

from tars import __version__
from tars.config import read_yaml
from tars.paths import CONFIG_DIR, DATA
from tars.userconfig import update

ACCESS = ["full", "navigate", "open_only", "blocked"]


def _out(text: str = "") -> None:
    print(text)


# ── start ───────────────────────────────────────────────────────────────────
def cmd_start(args: argparse.Namespace) -> int:
    """Run the voice assistant. It re-launches itself with the GPU libraries on the path."""
    os.execv(sys.executable, [sys.executable, "-m", "tars.voice", *args.rest])
    return 0  # not reached


# ── doctor ──────────────────────────────────────────────────────────────────
def cmd_doctor(args: argparse.Namespace) -> int:
    import json

    from tars import doctor

    checks = doctor.run_all()
    _out(json.dumps(doctor.as_dicts(checks), indent=2) if args.json else doctor.render(checks))
    return 1 if any(c.status == "fail" for c in checks) else 0


# ── apps ────────────────────────────────────────────────────────────────────
def cmd_apps(args: argparse.Namespace) -> int:
    from tars import packs
    from tars.tools.apps import AppRegistry

    if args.action == "list":
        user = read_yaml(CONFIG_DIR / "apps.yaml").get("apps", {})
        _out("Packs (tools for one app each):")
        chosen = packs.settings()
        for p in packs.available():
            state = "on" if p.enabled(chosen.get(p.name, "auto")) else "off"
            why = (
                "set in your tars.yaml"
                if p.name in chosen
                else ("app installed" if state == "on" else "app not found")
            )
            _out(f"  {p.name:<20} {state:<4} ({why})")
        _out("\nApps TARS can open:")
        for a in AppRegistry().apps.values():
            exe = a.launch[0]
            found = shutil.which(exe) or Path(exe).exists()
            where = "yours" if a.key in user else "shipped"
            _out(
                f"  {a.key:<20} {'found' if found else 'NOT FOUND':<10} {where:<8} {', '.join(a.aliases[:3])}"
            )
        return 0
    if args.action == "add":
        if not args.name or not args.launch:
            sys.exit(
                "tars apps add NAME --launch 'command --flags' [--alias word ...] [--handles .md ...]"
            )
        import shlex

        entry = {"launch": shlex.split(args.launch), "aliases": args.alias or [args.name]}
        if args.handles:
            entry["handles"] = args.handles
        if args.purpose:
            entry["purpose"] = args.purpose
        path = update("apps.yaml", lambda d: d.setdefault("apps", {}).__setitem__(args.name, entry))
        exe = entry["launch"][0]
        _out(f"Added {args.name} to {path}")
        if not (shutil.which(exe) or Path(exe).exists()):
            _out(f"Note: {exe!r} was not found on this computer; check the command.")
        return 0
    if args.action == "remove":
        user = read_yaml(CONFIG_DIR / "apps.yaml").get("apps", {})
        shipped = args.name in AppRegistry().apps and args.name not in user

        def change(d: dict) -> None:
            apps = d.setdefault("apps", {})
            if shipped:
                apps[args.name] = {"disabled": True}  # hide a shipped app without editing it
            else:
                apps.pop(args.name, None)

        update("apps.yaml", change)
        _out(f"{'Hid' if shipped else 'Removed'} {args.name}.")
        return 0
    return 2


# ── sites ───────────────────────────────────────────────────────────────────
def _host(value: str) -> str:
    return (
        urlparse(value if "://" in value else "https://" + value).hostname or value
    ).removeprefix("www.")


def cmd_sites(args: argparse.Namespace) -> int:
    from tars.sites import SiteRegistry

    if args.action == "list":
        reg = SiteRegistry()
        user = read_yaml(CONFIG_DIR / "sites.yaml").get("sites", {})
        for s in sorted(reg.sites.values(), key=lambda s: (s.access != "blocked", s.key)):
            _out(
                f"  {s.key:<16} {s.access:<10} {'yours' if s.key in user else 'shipped':<8} {', '.join(s.match[:2])}"
            )
        _out(f"\nOther sites: {reg.default_access}")
        return 0
    name = args.name or ""
    if not name:
        sys.exit(f"tars sites {args.action} NAME_OR_ADDRESS")
    if args.action in ("add", "block"):
        host = _host(name)
        key = args.as_name or host.removeprefix("www.").replace(
            ".", "-"
        )  # whole host: ims.x.edu != courses.x.edu
        access = "blocked" if args.action == "block" else args.access
        entry = {"url": name if "://" in name else f"https://{host}/", "match": [host],
                 "aliases": args.alias or [host.removeprefix("www.").split(".")[0]], "access": access}  # fmt: skip
        path = update("sites.yaml", lambda d: d.setdefault("sites", {}).__setitem__(key, entry))
        _out(
            f"{'Blocked' if access == 'blocked' else 'Added'} {host} as {key!r} ({access}) in {path}"
        )
        return 0
    reg = SiteRegistry()
    site = reg.resolve(name) or reg.site_for_url(name)
    if site is None:
        sys.exit(f"no site called {name!r}; `tars sites list` shows them")
    if args.action == "allow":
        update(
            "sites.yaml",
            lambda d: d.setdefault("sites", {}).setdefault(site.key, {}).update(access=args.access),
        )
        _out(f"{site.key} is now {args.access}.")
    else:  # remove
        user = read_yaml(CONFIG_DIR / "sites.yaml").get("sites", {})
        shipped = site.key in read_yaml(DATA / "sites.yaml").get("sites", {})
        if site.key not in user:
            sys.exit(
                f"{site.key!r} ships with TARS; limit it with `tars sites allow {site.key} --access open_only`"
            )
        update("sites.yaml", lambda d: d.get("sites", {}).pop(site.key, None))
        _out(
            f"Removed your changes to {site.key}; TARS's own {site.key} applies again."
            if shipped
            else f"Removed {site.key} from your sites."
        )
    return 0


# ── avatar ──────────────────────────────────────────────────────────────────
def cmd_avatar(args: argparse.Namespace) -> int:
    from tars.ui import assets

    if args.action == "status":
        has_web = importlib.util.find_spec("PyQt6.QtWebEngineWidgets") is not None
        _out(
            "Live2D avatar: "
            + ("built" if assets.live2d_built() else "not built")
            + "; web engine: "
            + ("installed" if has_web else "not installed")
            + "\nWithout it TARS shows its built-in orb."
        )
        return 0
    downloads = Path.home() / "Downloads"
    sdks = sorted(downloads.glob("CubismSdkForWeb-5-r.*.zip"), key=lambda p: p.stat().st_mtime)
    sdk = Path(args.sdk) if args.sdk else (sdks[-1] if sdks else None)
    model = Path(args.model) if args.model else downloads / "mao_en.zip"
    if not sdk or not sdk.exists() or not model.exists():
        sys.exit("Live2D's licence means you download two files yourself and accept their terms:\n"
                 "  the Cubism SDK for Web: https://www.live2d.com/en/sdk/download/web/\n"
                 "  the Mao sample model:   https://www.live2d.com/en/learn/sample/\n"
                 "Put both zips in ~/Downloads (or pass --sdk and --model), then run this again. "
                 "See docs/AVATAR.md.")  # fmt: skip
    if importlib.util.find_spec("PyQt6.QtWebEngineWidgets") is None:
        sys.exit("The avatar window needs the web engine: pipx inject tars-agent PyQt6-WebEngine "
                 "(or pip install 'tars-agent[avatar]'), then run this again.")  # fmt: skip
    from tars.ui.live2d import build

    os.environ["TARS_CUBISM_SDK"] = str(build.unpack(sdk, model))
    importlib.reload(build)  # it reads the SDK folder when imported
    build.main()
    return 0


# ── setup / version ─────────────────────────────────────────────────────────
def cmd_setup(args: argparse.Namespace) -> int:
    from tars.setup import run

    return run(profile=args.profile, assume_yes=args.yes, dry_run=args.dry_run, only=args.only)


def cmd_uninstall(args: argparse.Namespace) -> int:
    from tars.setup import uninstall

    return uninstall.run(assume_yes=args.yes, dry_run=args.dry_run, purge=args.purge)


def cmd_version(_args: argparse.Namespace) -> int:
    _out(f"tars {__version__}")
    return 0


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="tars", description="A local voice assistant that operates your Ubuntu desktop."
    )
    ap.add_argument("--version", action="version", version=f"tars {__version__}")
    sub = ap.add_subparsers(dest="command")

    p = sub.add_parser("start", help="start TARS (the default)")
    p.add_argument(
        "rest", nargs=argparse.REMAINDER, help="--no-avatar, --ptt stdin, --save-audio, -v"
    )
    p.set_defaults(run=cmd_start)

    p = sub.add_parser("doctor", help="check what TARS needs and say how to fix it")
    p.add_argument("--json", action="store_true")
    p.set_defaults(run=cmd_doctor)

    p = sub.add_parser("setup", help="install what is missing (models, model server, services)")
    p.add_argument(
        "--profile", default="", help="hardware profile: auto, nvidia-4gb, nvidia-8gb, vulkan, cpu"
    )
    p.add_argument("--yes", action="store_true", help="don't ask before each step")
    p.add_argument("--dry-run", action="store_true", help="show what would be done, change nothing")
    p.add_argument(
        "--only", nargs="*", default=[], help="run only these steps (see --dry-run for names)"
    )
    p.set_defaults(run=cmd_setup)

    p = sub.add_parser("uninstall", help="take back what setup added (asks before each step)")
    p.add_argument(
        "--yes", action="store_true", help="don't ask (your data is never deleted this way)"
    )
    p.add_argument(
        "--dry-run", action="store_true", help="show what would be removed, change nothing"
    )
    p.add_argument(
        "--purge", action="store_true", help="also delete your models, databases and settings"
    )
    p.set_defaults(run=cmd_uninstall)

    p = sub.add_parser("apps", help="list, add or remove apps")
    p.add_argument("action", choices=["list", "add", "remove"])
    p.add_argument("name", nargs="?")
    p.add_argument("--launch", help='the command, e.g. "gnome-text-editor --new-window"')
    p.add_argument("--alias", action="append", help="a name you say for it (repeatable)")
    p.add_argument("--handles", nargs="*", help="file types it opens, e.g. .md .txt")
    p.add_argument("--purpose", help="one line about what it is for")
    p.set_defaults(run=cmd_apps)

    p = sub.add_parser("sites", help="list, add, block or allow websites")
    p.add_argument("action", choices=["list", "add", "block", "allow", "remove"])
    p.add_argument("name", nargs="?", help="a site name or address")
    p.add_argument("--access", choices=ACCESS, default="navigate")
    p.add_argument("--alias", action="append")
    p.add_argument("--as", dest="as_name", help="the short name for a new site")
    p.set_defaults(run=cmd_sites)

    p = sub.add_parser(
        "avatar", help="the Live2D character (optional; the built-in orb is the default)"
    )
    p.add_argument("action", choices=["status", "build"])
    p.add_argument("--sdk", help="the Cubism SDK for Web zip (default: the newest in ~/Downloads)")
    p.add_argument("--model", help="the Mao sample zip (default: ~/Downloads/mao_en.zip)")
    p.set_defaults(run=cmd_avatar)

    p = sub.add_parser("version", help="print the version")
    p.set_defaults(run=cmd_version)
    return ap


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # `tars --no-avatar`, `tars --ptt stdin`: the old way of passing start options
    if not argv or (argv[0].startswith("-") and argv[0] not in ("-h", "--help", "--version")):
        argv = ["start", *argv]
    if argv[0] == "start":  # its options belong to the voice service, not to this parser
        return cmd_start(argparse.Namespace(rest=argv[1:]))
    args = parser().parse_args(argv)
    if not getattr(args, "run", None):
        parser().print_help()
        return 0
    return int(args.run(args) or 0)
