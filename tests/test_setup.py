"""`tars setup` never touches the real system in tests: downloads use a fake server and commands
are recorded instead of run."""

import hashlib
import subprocess

import httpx
import pytest

from tars import hardware, models, setup
from tars.setup import download, steps, swapconfig

DATA = b"x" * 5000


def server(handler):
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)


def full_server(request: httpx.Request) -> httpx.Response:
    if request.method == "HEAD":
        return httpx.Response(200, headers={"content-length": str(len(DATA))})
    if "range" in request.headers:
        start = int(request.headers["range"].split("=")[1].rstrip("-"))
        return httpx.Response(206, content=DATA[start:])
    return httpx.Response(200, content=DATA)


# ── downloads ───────────────────────────────────────────────────────────────
def test_download_resumes_a_partial_file_and_verifies_it(tmp_path):
    dest = tmp_path / "m.bin"
    (tmp_path / "m.bin.part").write_bytes(DATA[:2000])
    sha = hashlib.sha256(DATA).hexdigest()
    seen = []
    download.fetch(
        "https://x/m.bin",
        dest,
        sha,
        progress=lambda d, t: seen.append((d, t)),
        http=server(full_server),
    )
    assert dest.read_bytes() == DATA and not (tmp_path / "m.bin.part").exists()
    assert seen[-1] == (5000, 5000)


def test_a_corrupt_download_is_deleted_not_kept(tmp_path):
    with pytest.raises(ValueError, match="corrupt"):
        download.fetch("https://x/m.bin", tmp_path / "m.bin", "0" * 64, http=server(full_server))
    assert not (tmp_path / "m.bin").exists() and not (tmp_path / "m.bin.part").exists()


def test_a_finished_file_is_not_fetched_again(tmp_path):
    (tmp_path / "m.bin").write_bytes(DATA)
    calls = []
    download.fetch(
        "https://x/m.bin",
        tmp_path / "m.bin",
        http=server(lambda r: calls.append(r) or httpx.Response(500)),
    )
    assert calls == []


def test_a_server_that_ignores_range_restarts_the_file(tmp_path):
    (tmp_path / "m.bin.part").write_bytes(b"junk")
    download.fetch(
        "https://x/m.bin",
        tmp_path / "m.bin",
        http=server(lambda r: httpx.Response(200, content=DATA)),
    )
    assert (tmp_path / "m.bin").read_bytes() == DATA


def test_release_asset_is_found_by_name_with_its_checksum():
    def api(request):
        assert request.url.path == "/repos/o/r/releases/tags/b1"
        return httpx.Response(200, json={"assets": [
            {"name": "other.zip", "browser_download_url": "https://x/o", "size": 1},
            {"name": "llama-b1-bin-ubuntu-x64.tar.gz", "browser_download_url": "https://x/l", "size": 9, "digest": "sha256:abc"}]})  # fmt: skip

    got = download.release_asset("o/r", "b1", "llama-b1-bin-ubuntu-x64.tar.gz", server(api))
    assert got == {
        "name": "llama-b1-bin-ubuntu-x64.tar.gz",
        "url": "https://x/l",
        "size": 9,
        "sha256": "abc",
    }
    with pytest.raises(LookupError):
        download.release_asset("o/r", "b1", "nope.tar.gz", server(api))


def test_pinned_versions_name_every_backend_and_the_asset_pattern_fits():
    v = download.versions()
    assert set(v["llama_cpp"]["assets"]) == {"cpu", "vulkan", "cuda"}
    assert (
        v["llama_cpp"]["assets"]["cuda"].format(tag="b1")
        == "llama-b1-bin-ubuntu-cuda-12.8-x64.tar.gz"
    )
    assert v["llama_swap"]["asset"].format(number="1") == "llama-swap_1_linux_amd64.tar.gz"


def test_human_sizes():
    assert (
        download.human(1 << 30) == "1.0 GB"
        and download.human(3 << 20) == "3.0 MB"
        and download.human(10) == "10 B"
    )


# ── the server config ───────────────────────────────────────────────────────
def test_reference_profile_config_matches_the_tested_flags():
    text = swapconfig.render(hardware.profiles()["nvidia-4gb"], ["/libs/cudart", "/libs/cublas"])
    for flag in (
        "--no-mmproj-offload",
        "--image-max-tokens 256",
        "-c 10240",
        "-ngl 99",
        "-ub 256",
        "-fa auto -fit off",
        "--jinja",
        "--cache-reuse 256",
        "qwen3.5-4b-mmproj/mmproj-F16.gguf",
    ):
        assert flag in text
    assert "LD_LIBRARY_PATH=/libs/cudart:/libs/cublas" in text and "scout" not in text


def test_cpu_profile_runs_on_the_cpu_without_vision():
    text = swapconfig.render(hardware.profiles()["cpu"])
    assert (
        "--device none" in text and "-ngl 0" in text and "mmproj" not in text and "CUDA" not in text
    )


def test_the_config_is_valid_yaml_for_every_profile():
    import yaml  # type: ignore[import-untyped]

    for name, p in hardware.profiles().items():
        cfg = yaml.safe_load(swapconfig.render(p, ["/l"]))
        assert "${PORT}" in cfg["models"]["brain"]["cmd"], name


# ── steps and the runner ────────────────────────────────────────────────────
@pytest.fixture
def ctx(tmp_path, monkeypatch):
    for mod in (steps, models):
        monkeypatch.setattr(mod, "CONFIG_DIR", tmp_path / "config", raising=False)
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(steps, "CONFIG_DIR", tmp_path / "config")
    monkeypatch.setattr(steps, "BIN_DIR", tmp_path / "bin")
    monkeypatch.setattr(steps, "TARS_HOME", tmp_path / "home")
    ran: list[list[str]] = []

    def fake_run(cmd, **kw):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    # nothing real: no network, and read-only system queries find nothing
    monkeypatch.setattr(
        download,
        "release_asset",
        lambda *a, **k: {"name": "f.tar.gz", "url": "https://x/f", "size": 7 << 20, "sha256": ""},
    )
    monkeypatch.setattr(download, "size_of", lambda url, http=None: 1 << 20)
    monkeypatch.setattr(download, "hf_files", lambda repo, http=None: ["model.bin", "config.json"])
    monkeypatch.setattr(steps.shutil, "which", lambda n: None)
    hw = hardware.Hardware("none", cpu_cores=4)
    c = steps.Ctx(
        hw,
        "cpu",
        hardware.profiles()["cpu"],
        run=fake_run,
        log=lambda s: None,
        data_home=tmp_path / "data",
    )
    c.ran = ran  # type: ignore[attr-defined]
    return c


def test_dry_run_changes_nothing_and_asks_nothing(ctx):
    asked = []
    out: list[str] = []
    code = setup.run(
        dry_run=True, ctx=ctx, ask=lambda q, y: asked.append(q) or True, out=out.append
    )
    assert code == 0 and asked == [] and ctx.ran == [] and "Dry run" in out[-1]
    assert any("download f.tar.gz (7.0 MB)" in line for line in out)  # it says what it would fetch


def test_each_step_asks_and_system_changes_say_so(ctx, monkeypatch):
    monkeypatch.setattr(steps, "build", lambda: [steps.Step("a", "A", "why", lambda c: False, lambda c: ["do a"], lambda c: ctx.ran.append(["a"]), system=True),
                                                   steps.Step("b", "B", "why", lambda c: False, lambda c: ["do b"], lambda c: ctx.ran.append(["b"]))])  # fmt: skip
    monkeypatch.setattr(setup, "build", steps.build)
    questions = []
    setup.run(
        ctx=ctx,
        ask=lambda q, y: questions.append(q) or q.startswith("  This changes"),
        out=lambda s: None,
    )
    assert ctx.ran == [["a"]]  # the user said yes to the system change and no to the other
    assert "This changes your system" in questions[0] and "This changes" not in questions[1]


def test_a_failing_step_is_reported_and_the_rest_still_run(ctx, monkeypatch):
    def boom(c):
        raise RuntimeError("no network")

    monkeypatch.setattr(setup, "build", lambda: [steps.Step("a", "A", "w", lambda c: False, lambda c: [], boom),
                                                   steps.Step("b", "B", "w", lambda c: False, lambda c: [], lambda c: c.ran.append(["b"]))])  # fmt: skip
    out: list[str] = []
    code = setup.run(assume_yes=True, ctx=ctx, out=out.append)
    assert code == 1 and ctx.ran == [["b"]] and any("no network" in line for line in out)
    assert "Some steps failed: a" in out[-2]


def test_optional_steps_are_skipped_with_yes_unless_named(ctx, monkeypatch):
    opt = steps.Step(
        "o", "O", "w", lambda c: False, lambda c: [], lambda c: c.ran.append(["o"]), optional=True
    )
    monkeypatch.setattr(setup, "build", lambda: [opt])
    setup.run(assume_yes=True, ctx=ctx, out=lambda s: None)
    assert ctx.ran == []
    setup.run(assume_yes=True, only=["o"], ctx=ctx, out=lambda s: None)
    assert ctx.ran == [["o"]]


def test_only_limits_the_steps(ctx, monkeypatch):
    monkeypatch.setattr(
        setup,
        "build",
        lambda: [
            steps.Step(n, n, "w", lambda c: False, lambda c: [], lambda c, n=n: c.ran.append([n]))
            for n in "abc"
        ],
    )
    setup.run(assume_yes=True, only=["b"], ctx=ctx, out=lambda s: None)
    assert ctx.ran == [["b"]]


def test_the_model_list_names_only_what_is_missing(ctx, monkeypatch):
    first = steps.model_files(ctx)
    names = [d.name for _, d in first]
    assert (
        "Qwen3.5-2B-Q4_K_M.gguf" in names and "kokoro-v1.0.onnx" in names and "model.bin" in names
    )
    models.llm_path(ctx.profile).parent.mkdir(parents=True)
    models.llm_path(ctx.profile).write_bytes(b"x")
    assert "Qwen3.5-2B-Q4_K_M.gguf" not in [d.name for _, d in steps.model_files(ctx)]


def test_the_server_config_step_never_overwrites_the_users_file(ctx):
    step = next(s for s in steps.build() if s.name == "server-config")
    assert step.done(ctx) is False
    step.do(ctx)
    path = steps.CONFIG_DIR / "llama-swap.yaml"
    assert "--device none" in path.read_text()
    path.write_text("mine")
    assert step.done(ctx) is True  # so the runner skips it, and "mine" stays


def test_launcher_step_writes_the_desktop_entries_and_icon(ctx):
    step = next(s for s in steps.build() if s.name == "launcher")
    step.do(ctx)
    app = (ctx.data_home / "applications" / "org.tars.TARS.desktop").read_text()
    assert "Exec=" in app and "@EXEC@" not in app and "Icon=org.tars.TARS" in app
    assert (ctx.data_home / "icons/hicolor/scalable/apps/org.tars.TARS.svg").exists()
    assert "Firefox (TARS)" in (ctx.data_home / "applications" / "firefox-tars.desktop").read_text()
    assert step.done(ctx)


def test_missing_apt_names_the_packages_for_missing_programs(monkeypatch):
    monkeypatch.setattr(
        steps.shutil, "which", lambda n: None if n in ("bwrap", "npx") else "/usr/bin/" + n
    )
    monkeypatch.setattr(steps, "_have", lambda cmd: True)
    assert steps.missing_apt() == ["bubblewrap", "nodejs", "npm"]


def test_server_and_config_follow_the_profile(ctx, tmp_path):
    bin_dir, cfg = tmp_path / "bin", tmp_path / "config"
    bin_dir.mkdir()
    cfg.mkdir()
    (bin_dir / "llama-server").write_text("x")
    assert steps.server_done(ctx)  # built by hand, no marker: left alone
    (bin_dir / "llama-server.backend").write_text("cuda\n")
    assert not steps.server_done(ctx)  # a CUDA server on a machine now set up as cpu
    (bin_dir / "llama-server.backend").write_text("cpu\n")
    assert steps.server_done(ctx)

    conf = cfg / "llama-swap.yaml"
    conf.write_text("models: {}\n")
    assert steps.swap_config_done(ctx)  # the user's own file
    conf.write_text("# profile: nvidia-4gb\nmodels: {}\n")
    assert not steps.swap_config_done(ctx)
    steps.swap_config_do(ctx)
    assert steps.swap_config_done(ctx) and (cfg / "llama-swap.yaml.bak").exists()


def test_unknown_step_or_profile_is_reported_not_ignored(ctx):
    out: list[str] = []
    assert setup.run(only=["modles"], ctx=ctx, out=out.append) == 2 and "No such step" in out[0]
    out.clear()
    assert setup.run(profile="nope", ctx=ctx, out=out.append) == 2 and "No such profile" in out[0]
