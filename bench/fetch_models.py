"""Download the models the benchmarks compare (about 6 GB; TARS itself doesn't use them).

    .venv/bin/python -m bench.fetch_models

The models TARS runs are fetched by `tars setup`. These are the candidates that
docs/BENCHMARKS.md measured against them: other language models and quantisations, larger speech
recognition models, and extra voices. Downloads resume and skip what is already there.
"""

from tars import MODELS_DIR, models
from tars.setup import download

LLM = [  # (Hugging Face repo, file)
    ("unsloth/Qwen3-4B-Instruct-2507-GGUF", "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"),
    ("unsloth/Qwen3.5-2B-GGUF", "Qwen3.5-2B-Q4_K_M.gguf"),
    ("unsloth/Qwen3.5-4B-GGUF", "Qwen3.5-4B-IQ4_XS.gguf"),
    ("unsloth/Qwen3.5-0.8B-GGUF", "Qwen3.5-0.8B-Q4_K_M.gguf"),
]
STT = [("Systran/faster-distil-whisper-small.en", "distil-small.en"),
       ("Systran/faster-whisper-medium.en", "medium.en")]  # fmt: skip
PIPER = ["en/en_US/ryan/high/en_US-ryan-high", "en/en_US/lessac/high/en_US-lessac-high"]


def main() -> None:
    for repo, file in LLM:
        print(f"{file}")
        download.fetch(models.hf_url(repo, file), MODELS_DIR / "llm" / file)
    for repo, name in STT:
        print(f"{name}")
        for f in download.hf_files(repo):
            download.fetch(models.hf_url(repo, f), MODELS_DIR / "stt" / name / f)
    print("kokoro-v1.0.int8.onnx")
    download.fetch(
        f"{models.KOKORO}/kokoro-v1.0.int8.onnx", MODELS_DIR / "tts" / "kokoro-v1.0.int8.onnx"
    )
    for stem in PIPER:
        for ext in ("onnx", "onnx.json"):
            name = f"{stem.rsplit('/', 1)[-1]}.{ext}"
            print(name)
            download.fetch(
                models.hf_url("rhasspy/piper-voices", f"{stem}.{ext}"),
                MODELS_DIR / "tts" / "piper" / name,
            )
    print("done")


if __name__ == "__main__":
    main()
