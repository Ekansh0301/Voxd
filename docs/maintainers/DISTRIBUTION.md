# Making TARS installable on any Ubuntu

Plan written 2026-12-09; built the same day (see Status). Nothing here changes how TARS works on the maintainer's laptop: every
step keeps that setup running exactly as it is, and the personal parts move into the user's own
config folder instead of disappearing.

## Status (2026-12-09)

All eight stages are implemented and tested. Decisions taken: GPL-3.0-or-later; wheel (`tars-agent`) plus
the `tars-system` .deb; Ubuntu 24.04 and 26.04; repository renamed `tars`.

| # | Stage | State |
|---|---|---|
| 1 | Config layering | done: `tars/data` defaults + `~/.config/tars` overlay; nothing personal in the repo (tested) |
| 2 | App packs, generic fallbacks | done: `tars/packs`, `apps.yaml` commands, default terminal |
| 3 | `tars` command | done: `setup`, `uninstall`, `doctor`, `apps`, `sites`, `avatar` |
| 4 | Hardware profiles, binaries | done: `profiles.yaml`, pinned llama.cpp and llama-swap downloads; only `nvidia-4gb` is *measured* |
| 5 | Desktop integration | done in code (GNOME 46-50, snap or deb Firefox, any power-supply name, Python 3.11-3.13 in CI); **GNOME 46-49 and non-NVIDIA GPUs are untested on real hardware** |
| 6 | Licence and Qt | done: GPL-3.0-or-later, `docs/THIRD_PARTY.md`, a licence test; PyQt6 stays (GPL) |
| 7 | `.deb` and release CI | done: `packaging/build_deb.py`, `install.sh`, CI install tests, tag-triggered release |
| 8 | Project hygiene | done: README, docs, CONTRIBUTING, SECURITY, CHANGELOG, templates; personal notes in git-ignored `CLAUDE.local.md` |

The sections below are the original plan and reasoning.

## Goal

Someone with an Ubuntu laptop installs TARS, runs one setup command, and gets the agent: voice,
files, shell, screen reading, keyboard and mouse, the browser, research, memory, routines. Apps they
have beyond that (a music player, a task manager, an SSH client) are added by them with a few
documented commands. Their own sites, school or work blocks, name and profile stay on their machine.

Not goals for the first release: other distributions, KDE, macOS or Windows, AMD NPUs, cloud hosting.

## What is specific to one machine today

| Area | Where it sits now | What a stranger would hit |
|---|---|---|
| Personal sites | `config/sites.yaml`: the maintainer's blocked, practice and mail sites | Someone else's blocklist ships to everyone; theirs can't be added without editing the repo |
| Personal apps | `config/apps.yaml` and `tars/tools/apps.py`: Termius, Super Productivity, Ghostty, Okular | Tools for apps they don't have are in every prompt (68 tools, ~6,100 tokens of a 10,240 context) |
| Config lookup | `config.py`, `sites.py`, `apps.py`, `mcp/manager.py` read `<repo>/config/` | Breaks as soon as TARS is installed anywhere but a git checkout; only `tars.yaml` and `mcp.json` have a user overlay |
| Hardware | llama.cpp built for a GTX 16xx (`61-virtual`, MMQ, CUDA 12 `nvcc` needed), context 10,240, Whisper on CUDA | No NVIDIA card, a bigger card, or no GPU: nothing works or fits badly |
| Python | venv on 3.11; `gen_llama_swap.sh` hard-codes `python3.11` | Ubuntu 26.04's own Python is 3.14; the dependency wheels are untested there |
| Desktop | GNOME extension declares `shell-version: ["50"]`; Firefox is assumed to be the snap (geckodriver and profile paths); `ADP1` power supply; PipeWire `wpctl` | Ubuntu 24.04 (GNOME 46) is refused by the extension; deb Firefox, other power supply names |
| Entry points | `scripts/*.sh`, `.venv` inside the repo, no console script | No `pip install` / `apt install`; every script assumes the repo layout |
| Identity | author, repo URL (`Voxd`), `user_name`, test fixtures with personal names | Tidy-up only |
| Licence | MIT, but `PyQt6` (GPL-3.0-only), `piper-tts` (GPL-3.0+), `phonemizer` (GPL-3+) and Kokoro's `espeak-ng` library (GPL) are dependencies | Distributing a bundle of these under MIT is not clean: see Decisions |

## Principles

1. **Defaults ship with the software; everything personal lives in `~/.config/tars/`.** A user file
   adds to or overrides a default, never edits it.
2. **No change of behaviour on the maintainer's laptop.** Before a personal value leaves the repo, a
   migration writes it into `~/.config/tars/`, and a test proves it still applies (above all the blocked
   blocked sites, a hard rule for the maintainer).
3. **Every system change is shown and confirmed** (service install, GNOME extension, portal grants,
   packages), as it is today. Setup never does one silently.
4. **Only what a machine can use is loaded.** Tools for apps that aren't installed are not registered,
   which also gives smaller machines more of the context.
5. **Fail clearly.** `tars doctor` says what is missing and the one command that fixes it.

## Target design

```
defaults (in the package)  →  hardware profile  →  app packs  →  ~/.config/tars/ (the user's own)
```

- **Core:** voice, agent loop, policy, files, shell sandbox, system, screen, keyboard, browser, research,
  memory, routines. Works on any Ubuntu desktop with the portals.
- **Hardware profile**, picked by `tars setup` from what it detects and overridable:

  | Profile | Detected | Brain | Context | Whisper | llama.cpp |
  |---|---|---|---|---|---|
  | `nvidia-4gb` (today) | NVIDIA, 4 GB | Qwen3.5-4B Q4_K_M | 10,240 | small.en on GPU | CUDA build, MMQ for GTX 16xx |
  | `nvidia-8gb+` | NVIDIA, 8 GB or more | larger or higher-quality quant | 16k+ | medium.en on GPU | CUDA build |
  | `cpu` | no usable GPU | Qwen3.5-2B or 0.8B | 8,192 | small.en on CPU | CPU or Vulkan build |
  | `vulkan` | AMD or Intel GPU | as VRAM allows | as VRAM allows | CPU | Vulkan build |

  Every number is measured with the existing benchmarks before it is published, not assumed.
- **App packs:** `audacious`, `super-productivity`, `termius`, `terminal` (the default terminal, not
  only Ghostty) move out of the core into `tars/packs/`. A pack is enabled when its app is installed
  and the user hasn't turned it off. Generic fallbacks keep the basics working without packs:
  `xdg-open`/`gio open` for files, MPRIS for media, the default terminal, systemd timers for reminders.
- **User-added apps, declared not coded:** a YAML entry in `~/.config/tars/apps.yaml` gives launch
  command, spoken names, file types, and optional named `commands:` (shell templates run through the
  same policy and sandbox as everything else). Anything beyond that is a small Python pack in
  `~/.config/tars/packs/`, with a documented API (register tools, tiers, tests).
- **CLI**, replacing `scripts/*.sh`:

  ```
  tars setup [--profile P]        detect hardware, fetch models and binaries, offer each system step
  tars doctor                     check permissions, services, models, versions; print the fix for each
  tars apps list | add | remove   what TARS can drive, yours included
  tars sites block | allow | list your site rules
  tars start | stop               (start is what `tars` does today)
  tars uninstall                  remove services, extension, grants; keep or delete your data
  ```

## Packaging

| Option | For | Against |
|---|---|---|
| **A. wheel + `pipx install` + `tars setup`** | simplest; works on any Ubuntu; the same code as the repo | system pieces (root key service, GNOME extension, apt packages) come from `tars setup`, not the installer |
| **B. `.deb` with a bundled virtualenv in `/opt/tars`** | `apt install ./tars.deb` pulls apt dependencies (bubblewrap, tesseract, tmux, poppler); clean uninstall; the service and extension ship in place | heavier to build; needs a build per Ubuntu release |
| C. snap or Flatpak | store distribution | confinement blocks input devices, portals as TARS's own app id, bubblewrap and the sandboxed shell: not viable |

**Recommendation:** build A first (it is also what B wraps), then publish B on GitHub Releases from CI on
each tag; an apt repository or PPA only later, if people ask. Models are never inside a package: they
download at setup, with sizes and sources shown, as the downloads rule requires. llama.cpp binaries are built
in CI (no GPU needed to compile) and attached to Releases per backend, so users don't need a 3 GB CUDA
toolkit just to run `setup`.

## Support matrix for the first release

| | Supported | Best effort | Out |
|---|---|---|---|
| Ubuntu | 24.04 LTS, 26.04 LTS | later releases | older |
| Desktop | GNOME on Wayland | GNOME on X11 | KDE, XFCE, others |
| Browser | Firefox (snap or deb) | | Chrome-family automation |
| Audio | PipeWire | | PulseAudio-only |

## Roadmap

Each stage ends with the checks green (ruff, black, mypy, pytest) and the maintainer's laptop working
as before. Order matters: the early stages are the safe, invisible ones.

| # | Stage | Done when |
|---|---|---|
| 1 | **Config layering.** Defaults become package data; `sites`, `apps` and `mcp` get a user overlay like `tars.yaml`; XDG paths; a migration copies the maintainer's personal sites and apps into `~/.config/tars/` first | blocked sites still blocked (test); the behaviour on this laptop is unchanged; nothing reads `<repo>/config` |
| 2 | **App packs and generic fallbacks.** App tools move into packs that load only when enabled and installed; user-declared apps with `commands:` | tool count drops on a machine without the apps; the eval suite passes with all packs on |
| 3 | **`tars` CLI** (`doctor`, `apps`, `sites`, `setup` skeleton) and a package layout with console scripts | `pipx install .` then `tars doctor` works in a clean container |
| 4 | **Hardware profiles and prebuilt binaries.** Detection, per-profile model, context and Whisper device, llama.cpp from Releases, a CPU-only profile | the benchmark numbers for each profile are published; CPU profile runs the agent eval |
| 5 | **Desktop integration for other machines.** Extension for GNOME 46–50, Firefox deb and snap, power-supply discovery, Python 3.12–3.14 matrix | install and `tars doctor` pass on 24.04 and 26.04 |
| 6 | **Licence and Qt.** Decide the licence; move the avatar from PyQt6 to PySide6 (LGPL) if staying MIT; document the GPL pieces | `LICENSES.md` lists every dependency and its terms |
| 7 | **`.deb` and release CI.** Build wheel and `.deb` on tag; install smoke tests in Ubuntu 24.04 and 26.04 containers (CPU profile); checksums | a tagged release installs from the attached file |
| 8 | **Project hygiene.** Generic README, `CONTRIBUTING.md`, `SECURITY.md` and a threat model, issue templates, `CHANGELOG`, versioning, personal handover notes moved under `docs/maintainers/` | a stranger can install, add an app, report a bug |

## Repository layout after stage 8

```
src/tars/            the package (core, tools, perception, voice, ui, llm, mcp, memory, skills)
src/tars/data/       default config: tars.yaml, sites.yaml (neutral), apps.yaml, mcp.json
src/tars/packs/      audacious/ super_productivity/ termius/ terminal/ (and a template for new ones)
packaging/           deb/, systemd units, .desktop, GNOME extension, VS Code extension
docs/                user docs, plus docs/maintainers/ (handover, status, plans)
tests/  evals/  bench/
.github/             CI, release, issue templates
```

## Risks

- **Small models and unknown apps:** a user-declared app is only as reliable as its description; keep
  the documented path to "type the command" over "click through the GUI".
- **A public agent that controls a desktop:** the default stays conservative (approval tiers, sandbox,
  blocked secrets); `SECURITY.md` and a published threat model come before the first release.
- **Wheels on Python 3.14:** `ctranslate2`, `onnxruntime` and the Qt wheels need checking; the 3.11
  virtualenv remains the fallback.
- **GNOME changes:** the window extension and portal behaviour changed between releases already
  (GNOME 50's screenshot prompt); keep the matrix small and tested.
- **Model licences and sizes:** downloads show source, size and licence before they start.

## Decisions needed from the maintainer

1. **Licence.** Keep MIT and replace the GPL pieces where possible (PySide6 for the avatar; Piper's and
   Kokoro's GPL parts can't simply be swapped), or relicense TARS under GPL-3.0 so the whole bundle is
   consistent. This should be settled before the first public release.
2. **Packaging.** A then B as recommended, or only A.
3. **Public name.** The GitHub repository is still called `Voxd`; renaming it to `tars` is outward-facing,
   and the old URL would redirect.
4. **First supported releases.** 24.04 and 26.04, or only 26.04 to start.
