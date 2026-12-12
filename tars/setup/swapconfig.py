"""The model-server (llama-swap) config for a hardware profile.

llama-swap gives TARS one OpenAI-style endpoint and starts llama.cpp's server for the language
model. Written to ~/.config/tars/llama-swap.yaml by `tars setup`; never overwritten once it exists.
"""

import shlex
from pathlib import Path
from typing import Any

from tars import models
from tars.paths import BIN_DIR


def render(profile: dict[str, Any], cuda_libs: list[str] | None = None, bin_dir: Path = BIN_DIR,
           threads: int = 6) -> str:  # fmt: skip
    llm = profile["llm"]
    args = [
        "${bin} --host 127.0.0.1 --port ${PORT}",
        f"-m {shlex.quote(str(models.llm_path(profile)))}",
    ]
    if projector := models.mmproj_path(profile):
        args.append(
            f"--mmproj {shlex.quote(str(projector))}"
            + ("" if llm.get("mmproj_on_gpu") else " --no-mmproj-offload")
        )
        args.append("--image-max-tokens 256")
    args.append(
        f"-c {llm['context']} -ngl {llm['gpu_layers']} -np 1 -ub {llm['ubatch']} -fa auto -fit off"
    )
    if profile["backend"] == "cpu":
        args.append(f"--device none -t {threads}")
    args.append("--jinja --no-webui --metrics --cache-reuse 256")
    env = []
    if profile["backend"] == "cuda":
        env.append(
            "CUDA_CACHE_MAXSIZE=4294967296"
        )  # keep the JIT-compiled GPU code across restarts
        if cuda_libs:
            env.append("LD_LIBRARY_PATH=" + ":".join(cuda_libs))
    lines = [
        "# llama-swap config for TARS, written by `tars setup` from the hardware profile.",
        "# Edit freely: setup never overwrites this file.",
        "",
        "healthCheckTimeout: 180",
        "logLevel: info",
        "startPort: 8101",
        "",
        "macros:",
        f'  bin: "{bin_dir / "llama-server"}"',
        "",
        "models:",
        "  brain:",
        "    cmd: >",
        *[f"      {a}" for a in args],
    ]
    if env:
        lines += ["    env:", *[f'      - "{e}"' for e in env]]
    lines += ["    ttl: 0", ""]
    return "\n".join(lines)
