from pathlib import Path

from tars.tools import system


def test_the_mains_supply_is_found_whatever_it_is_called(tmp_path, monkeypatch):
    for name, kind, online in (("BAT0", "Battery", None), ("ACAD", "Mains", "1")):
        d = tmp_path / name
        d.mkdir()
        (d / "type").write_text(kind + "\n")
        if online:
            (d / "online").write_text(online + "\n")
    real = Path

    monkeypatch.setattr(
        system, "Path", lambda p: real(str(p).replace("/sys/class/power_supply", str(tmp_path)))
    )
    assert system.on_ac() is True
    (tmp_path / "ACAD" / "online").write_text("0\n")
    assert system.on_ac() is False


def test_no_mains_entry_means_unknown(tmp_path, monkeypatch):
    real = Path
    monkeypatch.setattr(
        system, "Path", lambda p: real(str(p).replace("/sys/class/power_supply", str(tmp_path)))
    )
    assert system.on_ac() is None
