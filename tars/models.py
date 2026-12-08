"""Where each model of a profile lives on disk, and what it is called on Hugging Face.

One place, so `tars setup` (which downloads), `tars doctor` (which checks) and the server config
(which loads them) always agree.
"""

from pathlib import Path
from typing import Any

from tars.paths import MODELS_DIR

KOKORO_TAG = "model-files-v1.0"
KOKORO = f"https://github.com/thewh1teagle/kokoro-onnx/releases/download/{KOKORO_TAG}"
PIPER_VOICE = ("rhasspy/piper-voices", "en/en_US/lessac/medium/en_US-lessac-medium")


def llm_path(profile: dict[str, Any]) -> Path:
    return Path(MODELS_DIR / "llm" / profile["llm"]["file"])


def mmproj_path(profile: dict[str, Any]) -> Path | None:
    """The vision projector: next to the model, in a folder named after it."""
    name = profile["llm"].get("mmproj")
    if not name:
        return None
    base = profile["llm"]["file"].split("-Q")[0].lower()  # Qwen3.5-4B-Q4_K_M.gguf -> qwen3.5-4b
    return Path(MODELS_DIR / "llm" / f"{base}-mmproj" / name)


def stt_dir(profile: dict[str, Any]) -> Path:
    return Path(MODELS_DIR / "stt" / profile["stt"]["model"])


def stt_repo(profile: dict[str, Any]) -> str:
    return f"Systran/faster-whisper-{profile['stt']['model']}"


def tts_files() -> dict[str, str]:
    """file name -> download URL, for the Kokoro voice."""
    return {
        "kokoro-v1.0.onnx": f"{KOKORO}/kokoro-v1.0.onnx",
        "voices-v1.0.bin": f"{KOKORO}/voices-v1.0.bin",
    }


def hf_url(repo: str, file: str) -> str:
    return f"https://huggingface.co/{repo}/resolve/main/{file}"
