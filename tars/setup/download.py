"""Downloads for `tars setup`: resumable, verified, and honest about what is being fetched."""

import hashlib
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from tars.config import layered

TIMEOUT = httpx.Timeout(60, connect=15)
Progress = Callable[[int, int], None]


def client() -> httpx.Client:
    """IPv4 only when TARS_FORCE_IPV4 is set: some networks have a broken IPv6 that hangs."""
    transport = (
        httpx.HTTPTransport(local_address="0.0.0.0", retries=2)
        if os.environ.get("TARS_FORCE_IPV4")
        else None
    )
    return httpx.Client(timeout=TIMEOUT, follow_redirects=True, transport=transport,
                        headers={"User-Agent": "tars-setup"})  # fmt: skip


def versions() -> dict[str, Any]:
    return layered("versions.yaml")


def size_of(url: str, http: httpx.Client | None = None) -> int:
    """Bytes a URL will download (0 if the server doesn't say)."""
    try:
        r = (http or client()).head(url)
        return int(r.headers.get("content-length", 0))
    except (httpx.HTTPError, ValueError):
        return 0


def human(n: int) -> str:
    for unit, size in (("GB", 1 << 30), ("MB", 1 << 20), ("KB", 1 << 10)):
        if n >= size:
            return f"{n / size:.1f} {unit}"
    return f"{n} B"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def fetch(url: str, dest: Path, expected_sha256: str = "", progress: Progress | None = None,
          http: httpx.Client | None = None) -> Path:  # fmt: skip
    """Download `url` to `dest`, continuing a partial `.part` file. A wrong checksum deletes the
    download and raises, so a corrupt file is never left looking finished."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (not expected_sha256 or sha256(dest) == expected_sha256):
        return dest
    part = dest.with_name(dest.name + ".part")
    http = http or client()
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    with http.stream("GET", url, headers=headers) as r:
        if r.status_code == 416:  # the .part file already holds everything
            r.read()
        else:
            r.raise_for_status()
            if have and r.status_code != 206:  # the server ignored Range: start again
                have = 0
            total = have + int(r.headers.get("content-length", 0))
            with part.open("ab" if have else "wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
                    have += len(chunk)
                    if progress:
                        progress(have, total)
    if expected_sha256 and sha256(part) != expected_sha256:
        part.unlink()
        raise ValueError(f"{dest.name}: the download is corrupt (checksum differs); try again")
    part.replace(dest)
    return dest


_RELEASES: dict[tuple[str, str], list[dict[str, Any]]] = {}


def release_asset(
    repo: str, tag: str, pattern: str, http: httpx.Client | None = None
) -> dict[str, Any]:
    """{name, url, size, sha256} of the release file whose name is `pattern` (an exact name or a
    regex) in GitHub release `tag` of `repo`."""
    assets = _RELEASES.get((repo, tag)) if http is None else None
    if assets is None:  # one lookup per release per run: plan and do share it (60 requests an hour)
        headers = (
            {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}"}
            if os.environ.get("GITHUB_TOKEN")
            else {}
        )
        r = (http or client()).get(
            f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers=headers
        )
        r.raise_for_status()
        assets = r.json().get("assets", [])
        if http is None:
            _RELEASES[(repo, tag)] = assets
    for a in assets:
        if a["name"] == pattern or re.fullmatch(pattern, a["name"]):
            digest = str(a.get("digest") or "")
            return {"name": a["name"], "url": a["browser_download_url"], "size": int(a.get("size", 0)),
                    "sha256": digest.removeprefix("sha256:") if digest.startswith("sha256:") else ""}  # fmt: skip
    raise LookupError(f"{repo} {tag} has no file {pattern!r}")


def hf_files(repo: str, http: httpx.Client | None = None) -> list[str]:
    """The files in a (small) Hugging Face model repository, without the README."""
    r = (http or client()).get(f"https://huggingface.co/api/models/{repo}/tree/main")
    r.raise_for_status()
    return [f["path"] for f in r.json()
            if f["type"] == "file" and not f["path"].startswith(".") and not f["path"].endswith(".md")]  # fmt: skip
