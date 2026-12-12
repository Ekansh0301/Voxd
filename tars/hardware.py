"""What this machine can run: find the GPU, memory and CPU, and choose a profile for it.

Profiles are in tars/data/profiles.yaml (and your own ~/.config/tars/profiles.yaml).
Detection only reads: `nvidia-smi`, `lspci`, /sys and /proc.
"""

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from tars.config import layered, load


@dataclass
class Hardware:
    gpu_vendor: str = "none"  # nvidia | amd | intel | none
    gpu_name: str = ""
    vram_mb: int = 0
    cpu_cores: int = 1
    ram_mb: int = 0
    avx512: bool = False
    gpu_error: str = ""  # a GPU is there but its driver doesn't work (for example after an update)

    def describe(self) -> str:
        gpu = f"{self.gpu_name} ({self.vram_mb} MB)" if self.gpu_vendor != "none" else "no GPU"
        return f"{gpu}, {self.cpu_cores} CPU threads, {self.ram_mb // 1024} GB RAM"


def _run_full(cmd: list[str]) -> tuple[int, str]:
    """(exit code, stdout and stderr); (127, "") when the program isn't installed."""
    if not shutil.which(cmd[0]):
        return 127, ""
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return out.returncode, out.stdout + out.stderr


def _run(cmd: list[str]) -> str:
    code, out = _run_full(cmd)
    return out if code == 0 else ""


def _nvidia() -> tuple[str, int, str] | None:
    """(name, MB, "") from nvidia-smi; (name, 0, why) when the card is there but the driver fails."""
    code, out = _run_full(
        ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]
    )
    if code == 0:
        for line in out.splitlines():  # a warning line before the data must not break parsing
            m = re.fullmatch(r"\s*(.+?),\s*(\d+(?:\.\d+)?)\s*", line)
            if m:
                return m.group(1).strip(), int(float(m.group(2))), ""
    if (
        code != 0 or out.strip()
    ):  # nvidia-smi is missing or failed: say why, and find the card by lspci
        why = (
            "nvidia-smi isn't installed (no NVIDIA driver)"
            if code == 127
            else next((ln.strip() for ln in out.splitlines() if ln.strip()), "nvidia-smi failed")
        )
        for line in _run(["lspci"]).splitlines():
            if re.search(r"VGA|3D", line) and "nvidia" in line.lower():
                return line.split(": ", 1)[-1], 0, why
    return None


def _drm_vram() -> int:
    """The largest dedicated video memory a card reports (AMD and Arc), in MB."""
    best = 0
    for f in Path("/sys/class/drm").glob("card*/device/mem_info_vram_total"):
        try:
            best = max(best, int(f.read_text()) // (1024 * 1024))
        except (OSError, ValueError):
            continue
    return best


def _other_gpu() -> tuple[str, str] | None:
    """(vendor, name) of an AMD or Intel GPU from lspci, if there is one."""
    for line in _run(["lspci"]).splitlines():
        if re.search(r"VGA|3D|Display", line):
            low = line.lower()
            if "amd" in low or "advanced micro" in low or "radeon" in low:
                return "amd", line.split(": ", 1)[-1]
            if "intel" in low:
                return "intel", line.split(": ", 1)[-1]
    return None


def detect() -> Hardware:
    hw = Hardware(cpu_cores=os.cpu_count() or 1)
    try:
        meminfo = Path("/proc/meminfo").read_text()
        hw.ram_mb = int(re.search(r"MemTotal:\s+(\d+)", meminfo).group(1)) // 1024  # type: ignore[union-attr]
        hw.avx512 = "avx512f" in Path("/proc/cpuinfo").read_text()
    except (OSError, AttributeError):
        pass
    if nv := _nvidia():
        hw.gpu_vendor, hw.gpu_name, hw.vram_mb, hw.gpu_error = "nvidia", *nv
    elif other := _other_gpu():
        hw.gpu_vendor, hw.gpu_name, hw.vram_mb = other[0], other[1], _drm_vram()
    return hw


def _matches(rule: dict[str, Any], hw: Hardware) -> bool:
    vendors = rule.get("vendor")
    if vendors and hw.gpu_vendor not in ([vendors] if isinstance(vendors, str) else vendors):
        return False
    return bool(rule.get("min_vram_mb", 0) <= hw.vram_mb < rule.get("max_vram_mb", 1 << 30))


def profiles() -> dict[str, dict[str, Any]]:
    return dict(layered("profiles.yaml")["profiles"])


def current(hw: Hardware | None = None) -> str:
    """The profile in use: `profile:` in tars.yaml if you set one, else what this hardware gets."""
    wanted = str(load().get("profile") or "auto")
    return choose(hw or detect(), "" if wanted == "auto" else wanted)


@lru_cache(maxsize=1)
def active() -> dict[str, Any]:
    """The profile this run uses (found once: it asks nvidia-smi and lspci)."""
    return profiles()[current()]


def llm_context(cfg: dict[str, Any]) -> int:
    """The model's context window in tokens: `llm.context` in your settings, else the profile's."""
    wanted = (cfg.get("llm") or {}).get("context", "auto")
    return int(active()["llm"]["context"] if wanted in ("auto", None, "") else wanted)


def stt_settings(stt: dict[str, Any]) -> dict[str, Any]:
    """Speech-recognition settings with every "auto" replaced by the profile's value."""
    chosen = active()["stt"]
    keys = ("model", "device", "compute_type")
    return {**stt, **{k: chosen[k] for k in keys if stt.get(k, "auto") == "auto"}}


def vision_enabled() -> bool:
    """Whether the profile loads the vision projector (the cpu profile doesn't)."""
    return bool(active()["llm"].get("mmproj"))


def choose(
    hw: Hardware, wanted: str = "", available: dict[str, dict[str, Any]] | None = None
) -> str:
    """The name of the profile for this hardware (or `wanted`, if it exists). The first profile
    in the file that matches wins, and the last one (cpu) matches anything."""
    available = available if available is not None else profiles()
    if wanted:
        if wanted not in available:
            raise ValueError(f"no profile {wanted!r}; there are: {', '.join(available)}")
        return wanted
    return next(name for name, p in available.items() if _matches(p.get("match") or {}, hw))
