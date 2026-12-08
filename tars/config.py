"""Settings: the defaults that ship with TARS, overlaid with the user's own files.

    tars/data/tars.yaml   (defaults)   +   ~/.config/tars/tars.yaml   (yours)

Dictionaries merge key by key; a list or a single value in your file replaces the default.
`sites.yaml`, `apps.yaml` and `mcp.json` follow the same rule, so you add a site or an app by
writing only that entry in your own file, and never edit the defaults.
"""

from pathlib import Path
from typing import Any

import yaml  # type: ignore[import-untyped]

from tars.paths import CONFIG_DIR, DATA

DEFAULT = DATA / "tars.yaml"
USER = CONFIG_DIR / "tars.yaml"


def merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


_merge = merge  # the old name


def read_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text()) if path.exists() else None
    if data is not None and not isinstance(data, dict):
        raise ValueError(f"{path} must hold a mapping at the top level")
    return data or {}


def layered(name: str, default_dir: Path = DATA, user_dir: Path | None = None) -> dict[str, Any]:
    """`name` from the defaults, overlaid with the same file in the user's config folder."""
    return merge(read_yaml(default_dir / name), read_yaml((user_dir or CONFIG_DIR) / name))


def load(default: Path = DEFAULT, user: Path = USER) -> dict[str, Any]:
    return merge(read_yaml(default), read_yaml(user))
