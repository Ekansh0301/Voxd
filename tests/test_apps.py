"""A broken entry in the user's apps.yaml is skipped, not fatal."""

from tars.tools.apps import AppRegistry


def test_a_bad_user_entry_does_not_break_the_registry(tmp_path):
    f = tmp_path / "apps.yaml"
    f.write_text(
        "apps:\n  nolaunch:\n    purpose: x\n  odd:\n    launch: [x]\n    alias: [y]\n  good:\n    launch: [good]\n"
    )
    apps = AppRegistry(f).apps
    assert "good" in apps and "nolaunch" not in apps and "odd" not in apps
