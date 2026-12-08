"""App packs: the tools for one specific app, loaded only when that app is installed.

A pack is a module with:

    NAME = "audacious"                  # the key under `packs:` in tars.yaml
    BINARIES = ["audacious"]            # how to tell it is installed (a name on PATH or a full path)
    APPS = {"audacious": {...}}         # optional: how to open it, in the format of apps.yaml
    def register(reg): ...              # registers its tools

TARS ships packs for a few common apps (`tars/packs/`). Write your own for any other app and put
it in ~/.config/tars/packs/ (see docs/APPS.md). `packs:` in tars.yaml switches one on or off:

    packs:
      termius: false        # never load it
      audacious: true       # load it even if TARS can't find the app
      (anything else: "auto", load it when the app is installed)
"""

import importlib
import importlib.util
import logging
import shutil
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import ModuleType
from typing import Any

from tars.agent.tools import Registry
from tars.paths import CONFIG_DIR

log = logging.getLogger("tars.packs")
BUILTIN = ["audacious", "super_productivity", "termius", "vscode"]
_mode = "auto"  # process-wide: "auto" (installed apps) or "all" (docs and evals)


def set_mode(mode: str) -> None:
    global _mode
    _mode = mode


def first_found(*candidates: str) -> str | None:
    """The first of these names or paths that exists (`which` for names)."""
    for c in candidates:
        if shutil.which(c) or ("/" in c and Path(c).exists()):
            return c
    return None


@dataclass
class Pack:
    module: ModuleType

    @property
    def name(self) -> str:
        return str(self.module.NAME)

    @property
    def apps(self) -> dict[str, dict[str, Any]]:
        return dict(getattr(self.module, "APPS", {}))

    def installed(self) -> bool:
        binaries = getattr(self.module, "BINARIES", [])
        return not binaries or first_found(*binaries) is not None

    def enabled(self, setting: Any = "auto") -> bool:
        if setting in (True, False):
            return bool(setting)
        return self.installed()


def _load_file(path: Path) -> ModuleType | None:
    spec = importlib.util.spec_from_file_location(f"tars_user_pack_{path.stem}", path)
    if spec is None or spec.loader is None:
        return None
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as e:  # one broken pack must not stop TARS
        log.warning(f"pack {path.name} failed to load: {type(e).__name__}: {e}")
        return None
    return module if hasattr(module, "NAME") and hasattr(module, "register") else None


@lru_cache(maxsize=1)
def available() -> list[Pack]:
    """Built-in packs, then the user's (a user pack with the same NAME replaces the built-in)."""
    found = {}
    for name in BUILTIN:
        pack = Pack(importlib.import_module(f"tars.packs.{name}"))
        found[pack.name] = pack
    for path in sorted((CONFIG_DIR / "packs").glob("*.py")):
        if (module := _load_file(path)) is not None:
            pack = Pack(module)
            found[pack.name] = pack
    return list(found.values())


def settings() -> dict[str, Any]:
    from tars.config import load

    return dict(load().get("packs") or {})


def active(mode: str | None = None) -> list[Pack]:
    """The packs to load: those switched on, or installed ("auto"). mode "all" ignores
    installation (docs and evals use it so they look the same on every machine)."""
    chosen = settings()
    if (mode or _mode) == "all":
        return [p for p in available() if chosen.get(p.name, "auto") is not False]
    return [p for p in available() if p.enabled(chosen.get(p.name, "auto"))]


def register_all(reg: Registry, mode: str | None = None) -> list[str]:
    names = []
    for pack in active(mode):
        pack.module.register(reg)
        names.append(pack.name)
    return names
