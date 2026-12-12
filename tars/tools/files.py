"""Files in your home folder: list, read, find, create, move, and trash (reversible)."""

import os
import shutil
import subprocess
import time
from pathlib import Path

from tars.agent.policy import SECRETS, _is_secret, check_read, check_write, resolve
from tars.agent.tools import Context, Denied, Registry, Tier, obj

SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "__pycache__", ".cache", "snap", ".local"}
MAX_READ = 2300  # the agent loop keeps 2500 characters of any tool result
RANGE_LINES = 40  # lines shown for a range without an end


def _rel(p: Path, ctx: Context) -> str:
    try:
        return "~/" + p.relative_to(ctx.home).as_posix()
    except ValueError:
        return str(p)


def missing(p: Path, ctx: Context) -> str:
    """'does not exist' plus where a file of that name actually is, so a model
    that dropped a folder from the path can retry. Hidden folders are skipped."""
    found: list[str] = []
    seen = 0
    for root, dirs, files in os.walk(ctx.home):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        if len(Path(root).relative_to(ctx.home).parts) >= 5:
            dirs[:] = []
        seen += len(files) + len(dirs)
        if p.name in files or p.name in dirs:
            found.append(_rel(Path(root) / p.name, ctx))
        if len(found) >= 3 or seen > 50_000:
            break
    hint = f" Did you mean {' or '.join(found)}?" if found else ""
    return f"error: {_rel(p, ctx)} does not exist.{hint}"


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {unit}"
        n /= 1024  # type: ignore[assignment]
    return f"{n:.1f} TB"


def list_dir(ctx: Context, path: str = "~", show_hidden: bool = False) -> str:
    p = resolve(path, ctx.home)
    check_read(p, ctx.home)
    if not p.is_dir():
        return f"error: {_rel(p, ctx)} is not a folder"
    entries = sorted(p.iterdir(), key=lambda e: (not e.is_dir(), e.name.lower()))
    if not show_hidden:
        entries = [e for e in entries if not e.name.startswith(".")]
    lines = []
    for e in entries[:80]:
        if e.is_dir():
            lines.append(f"{e.name}/")
        else:
            try:
                st = e.stat()
            except OSError:  # a dangling link
                lines.append(f"{e.name}  (broken link)")
                continue
            when = time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime))
            lines.append(f"{e.name}  {_size(st.st_size)}  {when}")
    more = f"\n… and {len(entries) - 80} more" if len(entries) > 80 else ""
    return f"{_rel(p, ctx)} ({len(entries)} items):\n" + ("\n".join(lines) or "(empty)") + more


def read_file(ctx: Context, path: str, start_line: int = 0, end_line: int = 0) -> str:
    """Whole file (as much as fits), or numbered lines start_line..end_line."""
    p = resolve(path, ctx.home)
    check_read(p, ctx.home)
    if not p.exists():
        return missing(p, ctx)
    if not p.is_file():
        return f"error: {_rel(p, ctx)} is not a file"
    with p.open("rb") as fh:
        data = fh.read(4_000_000)  # never the whole of a huge file
    if b"\x00" in data[:2048]:
        return f"{_rel(p, ctx)} is a binary file ({_size(p.stat().st_size)})"
    lines = data.decode("utf-8", errors="replace").splitlines()
    total = len(lines)  # stated outright: small models miscount newlines
    if start_line or end_line:
        first = max(1, int(start_line or 1))
        if first > total:
            return f"error: {_rel(p, ctx)} has only {total} lines"
        if not end_line and start_line:  # "line 34": show it with some context
            first = max(1, first - 3)
        last = min(total, int(end_line) if end_line else first + RANGE_LINES - 1)
        shown = first - 1
        out: list[str] = []
        for n in range(first, last + 1):
            row = f"{n:>4}| {lines[n - 1]}"
            if sum(len(r) + 1 for r in out) + len(row) > MAX_READ:
                break
            out.append(row)
            shown = n
        return (f"{_rel(p, ctx)}, lines {first}-{shown} of {total}:\n" + "\n".join(out))  # fmt: skip
    out = []
    size = shown = 0
    for line in lines:
        if size + len(line) + 1 > MAX_READ:
            break
        out.append(line)
        size += len(line) + 1
        shown += 1
    if shown < total:
        more = f"; showing lines 1-{shown}; read_file start_line/end_line shows a particular part"
    else:
        more = ""
    return "\n".join(out) + f"\n[{total} lines{more}]"


def find_files(ctx: Context, pattern: str, under: str = "~", limit: int = 30) -> str:
    """Case-insensitive glob on file names, e.g. '*.pdf' or '*report*'."""
    root = resolve(under, ctx.home)
    check_read(root, ctx.home)
    pat, hits, deadline = pattern.lower().strip() or "*", [], time.monotonic() + 5
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if Path(name.lower()).match(pat):
                hits.append(Path(dirpath) / name)
        if len(hits) >= limit or time.monotonic() > deadline:
            break

    def mtime(h: Path) -> float:
        try:
            return h.stat().st_mtime
        except OSError:  # gone since it was listed
            return 0.0

    hits.sort(key=mtime, reverse=True)
    if not hits:
        return f"no files matching {pattern} under {_rel(root, ctx)}"
    return "\n".join(_rel(h, ctx) for h in hits[:limit])


async def write_file(ctx: Context, path: str, content: str, overwrite: bool = False) -> str:
    p = resolve(path, ctx.home)
    check_write(p, ctx.home)
    if p.exists():
        if not overwrite:
            return f"error: {_rel(p, ctx)} already exists (set overwrite to replace it)"
        await ctx.require(Tier.T2, f"overwrite {_rel(p, ctx)}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return f"wrote {_rel(p, ctx)} ({len(content)} characters)"


def make_dir(ctx: Context, path: str) -> str:
    p = resolve(path, ctx.home)
    check_write(p, ctx.home)
    p.mkdir(parents=True, exist_ok=True)
    return f"folder ready: {_rel(p, ctx)}"


def _target(src: Path, dst: Path, destination: str) -> Path:
    """Where src ends up. A destination that is (or looks like) a folder keeps src's name:
    an existing directory, a trailing slash, or a missing path without an extension when
    src has one ("move s0.png to Pictures/screens" must not rename it to "screens")."""
    looks_like_dir = destination.endswith("/") or (
        not dst.exists() and not dst.suffix and src.is_file() and bool(src.suffix)
    )
    return dst / src.name if dst.is_dir() or looks_like_dir else dst


async def move_path(ctx: Context, source: str, destination: str) -> str:
    src, dst = resolve(source, ctx.home), resolve(destination, ctx.home)
    check_write(src, ctx.home)
    check_write(dst, ctx.home)
    if not src.exists():
        return missing(src, ctx)
    dst = _target(src, dst, destination)
    if dst.exists():
        await ctx.require(Tier.T2, f"replace {_rel(dst, ctx)} with {_rel(src, ctx)}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dst))
    return f"moved {_rel(src, ctx)} -> {_rel(dst, ctx)}"


SECRET_DIRS = {s for s in SECRETS if "/" not in s}  # .ssh, .gnupg... wherever they sit


async def copy_path(ctx: Context, source: str, destination: str) -> str:
    src, dst = resolve(source, ctx.home), resolve(destination, ctx.home)
    check_read(src, ctx.home)
    check_write(dst, ctx.home)
    if not src.exists():
        return missing(src, ctx)
    dst = _target(src, dst, destination)
    if dst.exists():
        await ctx.require(Tier.T2, f"replace {_rel(dst, ctx)} with a copy of {_rel(src, ctx)}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_dir():
        if dst.resolve().is_relative_to(src.resolve()):
            raise Denied("can't copy a folder into itself")

        def skip_secrets(folder: str, names: list[str]) -> list[str]:
            return [n for n in names if n in SECRET_DIRS or _is_secret(Path(folder) / n, ctx.home)]

        shutil.copytree(src, dst, dirs_exist_ok=True, ignore=skip_secrets)
    else:
        shutil.copy2(src, dst)  # exact bytes and timestamps
    return f"copied {_rel(src, ctx)} -> {_rel(dst, ctx)}"


async def trash_path(ctx: Context, path: str) -> str:
    p = resolve(path, ctx.home)
    check_write(p, ctx.home)
    if not p.exists():
        return missing(p, ctx)
    if p.resolve() == ctx.home.resolve():
        raise Denied("refusing to trash the whole home folder")
    what = (
        f"folder {_rel(p, ctx)} ({sum(1 for _ in p.rglob('*'))} items)"
        if p.is_dir()
        else _rel(p, ctx)
    )
    await ctx.require(Tier.T2, f"move {what} to the Trash")
    if ctx.desktop and shutil.which("gio"):
        subprocess.run(["gio", "trash", str(p)], check=True, timeout=30)
    else:  # evals: a local trash folder keeps it reversible
        trash = ctx.home / ".trash-tars"
        trash.mkdir(exist_ok=True)
        shutil.move(str(p), str(trash / p.name))
    return f"moved {what} to the Trash (restorable)"


def register(reg: Registry):
    path = {"type": "string", "description": "path; relative paths start in the home folder"}
    reg.tool("list_dir", "List a folder's contents with sizes and dates.",
             obj([], path=path, show_hidden={"type": "boolean"}))(list_dir)  # fmt: skip
    reg.tool("read_file", "Read a text file, or numbered lines of it (start_line/end_line, e.g. 'line 34').",
             obj(["path"], path=path, start_line={"type": "integer"}, end_line={"type": "integer"}))(read_file)  # fmt: skip
    reg.tool("find_files", "Find files by name pattern (e.g. '*.pdf', '*invoice*'), newest first.",
             obj(["pattern"], pattern={"type": "string"}, under=path), speak="Searching")(find_files)  # fmt: skip
    reg.tool("write_file", "Create a text file (overwriting needs overwrite=true and approval).",
             obj(["path", "content"], path=path, content={"type": "string"},
                 overwrite={"type": "boolean"}), tier=Tier.T1)(write_file)  # fmt: skip
    reg.tool("make_dir", "Create a folder.", obj(["path"], path=path), tier=Tier.T1)(make_dir)
    dest = {"type": "string", "description": "a folder (the name is kept) or a new full path"}
    reg.tool("move_path", "Move or rename a file or folder (one item per call).",
             obj(["source", "destination"], source=path, destination=dest), tier=Tier.T1)(move_path)  # fmt: skip
    reg.tool("copy_path", "Copy a file or folder exactly (use this for backups, never read+write).",
             obj(["source", "destination"], source=path, destination=dest), tier=Tier.T1)(copy_path)  # fmt: skip
    reg.tool("trash_path", "Move a file or folder to the Trash (restorable; asks first).",
             obj(["path"], path=path), tier=Tier.T1)(trash_path)  # fmt: skip
