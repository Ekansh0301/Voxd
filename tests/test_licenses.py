"""Every dependency must carry a licence that is compatible with TARS's GPL-3.0-or-later."""

import importlib.metadata as md
import re
from pathlib import Path

import pytest

OK = re.compile(
    r"\b(MIT|BSD|Apache|PSF|Python Software|HPND|MIT-CMU|ISC|0BSD|Zlib|MPL|LGPL|GPL-3|GPLv3|GPL v3|GNU GENERAL PUBLIC)",
    re.I,
)
# packages whose metadata carries no licence text: checked by hand, and recorded in docs/THIRD_PARTY.md
BY_HAND = {
    "kokoro-onnx": "MIT",
    "espeakng-loader": "GPL-3.0 (bundles eSpeak NG)",
    "ctranslate2": "MIT",
}


def declared() -> list[str]:
    text = (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text()
    block = re.search(r"^dependencies = \[(.*?)^\]", text, re.S | re.M).group(1)  # type: ignore[union-attr]
    extras = re.search(r"^avatar = \[(.*?)\]", text, re.S | re.M).group(1)  # type: ignore[union-attr]
    return [re.split(r"[=<>~\[ ]", n)[0] for n in re.findall(r'"([^"]+)"', block + extras)]


def licence_of(name: str) -> str:
    meta = md.metadata(name)
    text = " ".join((meta.get_all("License-Expression") or []) + (meta.get_all("License") or []))
    text += " " + " ".join(c for c in (meta.get_all("Classifier") or []) if c.startswith("License"))
    return text.strip() or BY_HAND.get(name, "")


@pytest.mark.parametrize("name", declared())
def test_dependency_licence_is_compatible(name):
    try:
        found = licence_of(name)
    except md.PackageNotFoundError:
        pytest.skip(f"{name} isn't installed here")
    assert (
        found
    ), f"{name} declares no licence: check it and add it to BY_HAND and docs/THIRD_PARTY.md"
    assert OK.search(
        found
    ), f"{name}: {found!r} isn't on the compatible list; review it before adding"


def test_the_project_itself_is_gpl_and_says_so():
    root = Path(__file__).resolve().parent.parent
    assert "GNU GENERAL PUBLIC LICENSE" in (root / "LICENSE").read_text()[:200]
    assert 'license = "GPL-3.0-or-later"' in (root / "pyproject.toml").read_text()
