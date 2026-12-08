"""The built-in avatar renders every state (offscreen: nothing is shown on any screen)."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
widgets = pytest.importorskip("PyQt6.QtWidgets")

from tars.ui import orb  # noqa: E402


@pytest.fixture(scope="module")
def app():
    try:
        return widgets.QApplication.instance() or widgets.QApplication([])
    except Exception as e:  # Qt's system libraries missing on this machine
        pytest.skip(f"Qt can't start here: {e}")


def pixels(widget):
    img = widget.grab().toImage()
    return {
        img.pixelColor(x, y).getRgb()
        for x in range(0, img.width(), 7)
        for y in range(0, img.height(), 7)
    }


def test_every_state_draws_something_and_states_look_different(app):
    seen = {}
    for state in orb.COLORS:
        o = orb.OrbWidget(320, 200)
        o.set_state(state)
        got = pixels(o)
        assert any(p[3] > 0 for p in got), state  # not an empty image
        seen[state] = got
    assert seen["listening"] != seen["thinking"] != seen["error"]


def test_the_orb_follows_the_voice_only_while_speaking(app):
    o = orb.OrbWidget()
    o.set_state("idle")
    o.set_mouth(0.9)
    assert o.mouth == 0.0  # silent states ignore stray levels
    o.set_state("speaking")
    o.set_mouth(0.9)
    assert o.mouth == 0.9
    o.set_state("idle")
    assert o.mouth == 0.0
    o.set_state("nonsense")
    assert o.state == "idle"


def test_live2d_counts_as_built_only_with_its_page(tmp_path, monkeypatch):
    from tars.ui import assets

    monkeypatch.setitem(assets.ROOTS, "app", tmp_path / "app")
    assert not assets.live2d_built()
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "index.html").write_text("<html>")
    assert assets.live2d_built()
