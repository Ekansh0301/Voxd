"""Files the Live2D avatar page may load (no Qt here, so it is easy to test)."""

from pathlib import Path

from tars import TARS_HOME

AVATAR = TARS_HOME / "avatar"
ROOTS = {"app": AVATAR / "app", "avatar": AVATAR}
SCHEME = b"tars"


def live2d_built() -> bool:
    return (ROOTS["app"] / "index.html").exists()


def resolve_asset(
    host: str, path: str, roots: dict[str, Path] = ROOTS, base: Path = TARS_HOME
) -> Path | None:
    """File for tars://<host>/<path>, or None if unknown or outside TARS's data dir."""
    root = roots.get(host)
    if root is None:
        return None
    target = (root / path.lstrip("/")).resolve()
    # resolve() follows the model symlink, which also points inside the data dir
    if not target.is_relative_to(base.resolve()) or not target.is_file():
        return None
    return target
