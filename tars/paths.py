"""Where TARS keeps things.

Defaults ship inside the package (`DATA`). Everything personal lives in the user's own folders
and is never part of the code: settings in `CONFIG_DIR` (~/.config/tars), models, databases and
logs in `TARS_HOME` (~/.local/share/tars). Both follow the XDG variables and can be moved with
`TARS_CONFIG_DIR` and `TARS_HOME`.
"""

import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
DATA = PACKAGE / "data"  # defaults that come with TARS


def _folder(override: str, xdg: str, fallback: str) -> Path:
    if os.environ.get(override):
        return Path(os.environ[override]).expanduser()
    return Path(os.environ.get(xdg) or Path.home() / fallback) / "tars"


CONFIG_DIR = _folder("TARS_CONFIG_DIR", "XDG_CONFIG_HOME", ".config")
TARS_HOME = _folder("TARS_HOME", "XDG_DATA_HOME", ".local/share")
MODELS_DIR = TARS_HOME / "models"
BIN_DIR = TARS_HOME / "opt" / "bin"
