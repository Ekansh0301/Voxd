import pytest

from tars import hardware
from tars.hardware import Hardware, choose, detect, profiles


@pytest.mark.parametrize("hw,expected", [
    (Hardware("nvidia", "GTX 1650", 4096), "nvidia-4gb"),
    (Hardware("nvidia", "RTX 3060", 12288), "nvidia-8gb"),
    (Hardware("nvidia", "GT 1030", 2048), "cpu"),  # too small to help
    (Hardware("amd", "Radeon", 8192), "vulkan"),
    (Hardware("intel", "UHD Graphics", 0), "cpu"),  # an integrated GPU shares system memory
    (Hardware(), "cpu"),
])  # fmt: skip
def test_the_profile_follows_the_hardware(hw, expected):
    assert choose(hw) == expected


def test_a_profile_can_be_chosen_by_name_and_unknown_names_say_what_exists():
    assert choose(Hardware(), "nvidia-4gb") == "nvidia-4gb"
    with pytest.raises(ValueError, match="cpu"):
        choose(Hardware(), "nope")


def test_every_profile_has_what_setup_and_the_server_need():
    for name, p in profiles().items():
        assert {"backend", "llm", "stt", "match"} <= p.keys(), name
        assert {"repo", "file", "context", "gpu_layers", "ubatch"} <= p["llm"].keys(), name
        assert p["stt"]["device"] in ("cuda", "cpu"), name
        assert p["backend"] in ("cuda", "vulkan", "cpu"), name
    assert profiles()["nvidia-4gb"]["llm"]["context"] == 10240  # the measured reference profile


def test_detect_reads_without_a_gpu_or_tools(monkeypatch):
    monkeypatch.setattr(hardware, "_run", lambda cmd: "")
    monkeypatch.setattr(hardware, "_run_full", lambda cmd: (127, ""))
    hw = detect()
    assert hw.gpu_vendor == "none" and hw.cpu_cores >= 1


def test_detect_parses_nvidia_smi(monkeypatch):
    monkeypatch.setattr(hardware, "_run_full", lambda cmd: (0, "NVIDIA GeForce GTX 1650, 4096\n"))
    hw = detect()
    assert (hw.gpu_vendor, hw.gpu_name, hw.vram_mb) == ("nvidia", "NVIDIA GeForce GTX 1650", 4096)
    assert hw.gpu_error == ""


def test_a_broken_nvidia_driver_is_reported_not_hidden(monkeypatch):
    def fake(cmd):
        if cmd[0] == "nvidia-smi":
            return 18, "Failed to initialize NVML: Driver/library version mismatch\n"
        return (
            0,
            "01:00.0 VGA compatible controller: NVIDIA Corporation TU117M [GeForce GTX 1650]\n",
        )

    monkeypatch.setattr(hardware, "_run_full", fake)
    monkeypatch.setattr(hardware, "_run", lambda cmd: fake(cmd)[1])
    hw = detect()
    assert hw.gpu_vendor == "nvidia" and "GTX 1650" in hw.gpu_name and hw.vram_mb == 0
    assert "version mismatch" in hw.gpu_error and choose(hw) == "cpu"  # nothing to run on yet


@pytest.fixture
def as_profile(monkeypatch):
    def use(name):
        hardware.active.cache_clear()
        monkeypatch.setattr(hardware, "current", lambda hw=None: name)
        return profiles()[name]

    yield use
    hardware.active.cache_clear()


def test_the_running_assistant_takes_its_settings_from_the_profile(as_profile):
    ref = as_profile("nvidia-4gb")
    stt = hardware.stt_settings(
        {"model": "auto", "device": "auto", "compute_type": "auto", "threads": 6}
    )
    assert (stt["model"], stt["device"], stt["compute_type"]) == (
        "small.en",
        "cuda",
        "int8_float16",
    )
    assert stt["threads"] == 6  # other settings pass through
    assert hardware.llm_context({"llm": {"context": "auto"}}) == ref["llm"]["context"] == 10240
    assert hardware.vision_enabled() is True


def test_your_own_settings_beat_the_profile(as_profile):
    as_profile("nvidia-4gb")
    stt = hardware.stt_settings({"model": "medium.en", "device": "cpu", "compute_type": "auto"})
    assert (stt["model"], stt["device"], stt["compute_type"]) == (
        "medium.en",
        "cpu",
        "int8_float16",
    )
    assert hardware.llm_context({"llm": {"context": 8192}}) == 8192


def test_the_cpu_profile_turns_vision_off_with_a_clear_message(as_profile):
    import asyncio

    from tars.tools.vision import ask_image

    as_profile("cpu")
    assert (
        hardware.vision_enabled() is False
        and hardware.stt_settings({"device": "auto"})["device"] == "cpu"
    )
    with pytest.raises(ValueError, match="screen vision is off"):
        asyncio.run(ask_image(b"png", "what is this?"))
