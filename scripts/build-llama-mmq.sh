#!/usr/bin/env bash
# Optional: build llama.cpp yourself for NVIDIA GTX 16-series cards (1650, 1660...), which are Turing
# *without* tensor cores. llama.cpp's ready-made CUDA build takes the tensor-core path there and reads
# prompts about 3x slower (measured: ~150 vs ~450 tokens/s on a GTX 1650). Forcing the older MMQ
# kernels fixes that. Other NVIDIA cards don't need this: `tars setup` downloads a ready-made build.
#
# Needs the CUDA 12 toolkit (nvcc), cmake and git. CUDA 13 can no longer build for these cards.
# At run time TARS uses the CUDA 12 libraries from its own Python environment.
#
#   bash scripts/build-llama-mmq.sh        # then re-run `tars setup --only server-config`
set -euo pipefail
OPT="${TARS_HOME:-$HOME/.local/share/tars}/opt"
BIN="$OPT/bin"
mkdir -p "$BIN"
[[ -d "$OPT/llama.cpp/.git" ]] || git clone --depth 1 https://github.com/ggml-org/llama.cpp "$OPT/llama.cpp"
BUILD="$OPT/llama.cpp/build-mmq"
CUDACXX=$(ls -d /usr/local/cuda-12*/bin/nvcc 2>/dev/null | sort -V | tail -1 || true)
[[ -n "$CUDACXX" ]] || { echo "this build needs the CUDA 12 toolkit (nvcc)" >&2; exit 1; }
export CUDACXX
cmake -S "$OPT/llama.cpp" -B "$BUILD" \
    -DGGML_CUDA=ON "-DCMAKE_CUDA_ARCHITECTURES=61-virtual;80-virtual" -DGGML_CUDA_FORCE_MMQ=ON \
    -DCMAKE_BUILD_TYPE=Release -DLLAMA_CURL=OFF -DLLAMA_BUILD_TESTS=OFF
cmake --build "$BUILD" --config Release -j "$(nproc)" --target llama-server llama-bench llama-cli
for b in llama-server llama-bench llama-cli; do ln -sf "$BUILD/bin/$b" "$BIN/$b"; done
"$BIN/llama-server" --version 2>&1 | head -2
