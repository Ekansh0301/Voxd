# Licences

TARS is free software under the **GNU General Public License, version 3 or (at your option) any
later version** ([LICENSE](../LICENSE)). You may use, study, change and share it; if you share a
changed version, you share its source under the same licence.

GPL-3.0 is the licence that fits TARS's dependencies. Three of them are GPL themselves (PyQt6, the
`phonemizer` package and the eSpeak NG library behind the Kokoro voice; the Piper fallback voice is
GPL too), and a program that uses GPL libraries has to be GPL as a whole. Everything else TARS uses is
under permissive licences that are compatible with it.

## Python packages (installed by `pip` / `pipx`, not copied into this repository)

| Package | Used for | Licence |
|---|---|---|
| PyQt6 | the avatar window | GPL-3.0-only |
| PyQt6-WebEngine (optional, `tars-agent[avatar]`) | the Live2D avatar page | GPL-3.0-only |
| piper-tts | the fallback voice | GPL-3.0-or-later |
| phonemizer | text to phonemes for Kokoro | GPL-3.0-or-later |
| espeakng-loader | loads the eSpeak NG library (GPL-3.0) | GPL-3.0 (the bundled eSpeak NG) |
| kokoro-onnx | the voice | MIT |
| faster-whisper, ctranslate2 | speech recognition | MIT |
| onnxruntime | runs the voice model | MIT |
| numpy | arrays | BSD-3-Clause |
| httpx, websockets | talking to the model server and the avatar | BSD-3-Clause |
| soundfile | audio files | BSD-3-Clause (libsndfile: LGPL) |
| sounddevice | microphone and speaker | MIT |
| PyYAML | settings | MIT |
| jeepney | talking to the desktop over D-Bus | MIT |
| Pillow | screenshots and image crops | MIT-CMU |

`tests/test_licenses.py` fails if a dependency appears whose licence isn't on a short list of
GPL-compatible ones, so a new package can't slip in unreviewed.

## Programs and models downloaded by `tars setup` (never part of this repository)

| What | Licence (as published by its authors; check before you redistribute) |
|---|---|
| llama.cpp, llama-swap | MIT |
| Qwen3.5 language models (Alibaba Qwen) | Apache-2.0 |
| Whisper models (OpenAI; converted by Systran for faster-whisper) | MIT |
| Kokoro-82M voice model | Apache-2.0 |
| Piper voices | each voice has its own terms; see the voice's model card |
| `@mozilla/firefox-devtools-mcp` (run with `npx` for the Firefox tools) | MPL-2.0 |
| NVIDIA CUDA runtime libraries (from NVIDIA's wheels, GPU profiles only) | NVIDIA's licence; they are installed from NVIDIA, not shipped here |

## Not distributed

**Live2D.** The Cubism SDK for Web and the Mao sample model are Live2D's, under their own terms, which
you accept when you download them yourself (`tars avatar build` tells you where). None of their files
are in this repository or in a TARS download. Without them TARS uses its built-in orb.

## Using TARS's code

If you build on TARS, the GPL applies to your version too. For a plugin of your own (a pack in
`~/.config/tars/packs/`), nothing is shared unless you decide to share it.
