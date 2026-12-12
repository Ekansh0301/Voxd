"""Edit the user's own settings files (~/.config/tars/*.yaml) from the `tars` command.

Only the user's file is touched, never the shipped defaults. Comments at the top of the file are
kept, and the previous version is saved next to it as `<name>.bak`, so a change is easy to undo.
"""

import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from tars.config import read_yaml
from tars.paths import CONFIG_DIR

HEADER = (
    "# Your personal TARS settings, layered over the defaults that ship with TARS.\n"
    "# Nothing here is part of the code or the repository.\n\n"
)


def _leading_comments(text: str) -> str:
    lines = []
    for line in text.splitlines():
        if line.startswith("#") or not line.strip():
            lines.append(line)
        else:
            break
    return "\n".join(lines).strip("\n") + "\n\n" if any(ln.strip() for ln in lines) else ""


def update(name: str, change: Callable[[dict[str, Any]], None], folder: Path | None = None) -> Path:
    """Read `name` from the user's config folder, let `change` edit it in place, write it back."""
    path = (folder or CONFIG_DIR) / name
    if path.is_symlink():  # dotfile managers: edit the real file, keep the link
        path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    data = read_yaml(path)
    old = path.read_text() if path.exists() else ""
    change(data)
    text = (_leading_comments(old) or HEADER) + yaml.safe_dump(
        data, sort_keys=False, allow_unicode=True, width=100, default_flow_style=None
    )
    if old:
        path.with_name(path.name + ".bak").write_text(old)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{name}.")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)
    return path
