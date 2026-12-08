# TARS

[![CI](https://github.com/Ekansh0301/tars/actions/workflows/ci.yml/badge.svg)](https://github.com/Ekansh0301/tars/actions/workflows/ci.yml)
[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0--or--later-blue.svg)](LICENSE)
[![Ubuntu 24.04 and 26.04](https://img.shields.io/badge/Ubuntu-24.04%20%7C%2026.04-orange.svg)](docs/SETUP.md)

A local voice assistant that operates your Ubuntu desktop. Hold a key and talk (or type), and TARS
reads your screen through real UI structure, works out the steps, uses your apps and your logged-in
Firefox, and answers out loud. It asks before anything risky, and **everything runs on your computer**:
no cloud, no account, nothing uploaded.

> "Explain the error on my screen." "Move the PNGs on my Desktop into Pictures/screens."
> "Remind me to submit the report tomorrow at 9." "Open my project in VS Code." "Play Believer."

## Install

On Ubuntu 24.04 or 26.04 with the GNOME desktop:

```bash
curl -fsSL https://raw.githubusercontent.com/Ekansh0301/tars/main/install.sh -o install.sh
less install.sh          # read it first; it asks before every step that needs sudo
bash install.sh
```

It installs the system part (the programs TARS uses, a GNOME extension, the launcher), the assistant
itself (with `pipx`, for your user only), and then runs `tars setup`, which downloads the models and asks
before each remaining step. Then:

```bash
tars doctor     # checks everything and prints the exact fix for anything missing
tars            # start; hold Right Ctrl and talk
```

Prefer to do it by hand, or want to see what changes? See **[docs/SETUP.md](docs/SETUP.md)**; every
step is shown by `tars setup --dry-run` first, and each says how to undo it.

**What you need:** about 6 GB of disk for the models; 4 GB of free RAM; ideally an NVIDIA GPU with 4 GB
or more (any other machine runs a smaller model on the CPU, more slowly). A microphone and speakers.

## What it can do

- **Talk or type:** push-to-talk on Right Ctrl, local speech recognition, a natural voice, subtitles, a
  text box, a top-bar menu, and a small animated avatar.
- **See your screen:** accessibility trees, your Firefox page, terminals (via tmux), VS Code through a
  small read-only extension; OCR and a vision model for apps that expose nothing.
- **Use your computer:** files (deleting goes to the Trash), sandboxed commands, keyboard and mouse,
  windows, volume, media, timers and reminders, memory of what you tell it.
- **The web:** your Firefox (open, read, fill, click, with per-site rules you control), cited research in
  a hidden browser, and questions to ChatGPT, Gemini or Claude with your personal details removed first.
- **Your documents:** search your notes and PDFs. **Coding:** explain errors, check code, fix with a shown
  diff and your approval, undo.
- **Your apps:** music in Audacious, tasks in Super Productivity, SSH hosts in Termius, VS Code, and any
  app you add yourself with one line: [docs/APPS.md](docs/APPS.md).
- **Learn routines:** a multi-step task that worked is replayed next time (about 3× faster for desktop
  tasks), and you can teach named routines ("study mode").
- **Stay in control:** tap Right Ctrl to stop at once; an orange border shows whenever TARS is clicking or
  typing; the window lists each step as it happens.

## Your settings stay yours

TARS ships neutral defaults. Your own choices (sites it may use or must never touch, your apps, the
words it should recognise) live in `~/.config/tars/` and are never part of the program:

```bash
tars sites block intranet.example.org      # TARS will never open, read or click it
tars sites add wiki.example.org --access full
tars apps add notes --launch "gnome-text-editor" --alias notes --handles .md .txt
```

See [docs/CONFIGURATION.md](docs/CONFIGURATION.md).

## Safe by design

The rules that keep it safe are written in code, not left to the model: permission tiers, a sandbox for
shell commands, no permanent deletes, no passwords typed, nothing sent without your yes, text from outside
treated as data, and permissions scoped to TARS alone, each with a way to revoke it.
Read **[docs/SAFETY.md](docs/SAFETY.md)** and the [security policy](SECURITY.md).

## Documentation

| | |
|---|---|
| [SETUP.md](docs/SETUP.md) | Installing, every permission, and how to undo each |
| [USAGE.md](docs/USAGE.md) | Talking, typing, stopping, and what to ask |
| [CONFIGURATION.md](docs/CONFIGURATION.md) | Settings files, sites, hardware profiles |
| [APPS.md](docs/APPS.md) | Using and adding apps and commands |
| [AVATAR.md](docs/AVATAR.md) | The built-in avatar and the optional Live2D character |
| [SAFETY.md](docs/SAFETY.md) | What it refuses, what asks first, how to revoke access |
| [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Problems and their fixes |
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it works |
| [TOOLS.md](docs/TOOLS.md) | Every tool the model can use (generated) |
| [TESTING.md](docs/TESTING.md) · [BENCHMARKS.md](docs/BENCHMARKS.md) | Tests, evals, speed and accuracy numbers |
| [THIRD_PARTY.md](docs/THIRD_PARTY.md) | The licences of everything it uses |
| [CONTRIBUTING.md](CONTRIBUTING.md) · [CHANGELOG.md](CHANGELOG.md) | Helping out, what changed |

## Speed

Measured on the reference laptop: an Intel i5-11400H, 16 GB RAM and an NVIDIA GTX 1650 with 4 GB.

| | Measured |
|---|---|
| Language model (Qwen3.5-4B Q4_K_M, GPU) | ~37 tokens/s, 92% right tool on 60 test commands, 3.05 GB VRAM |
| Speech recognition (Whisper small.en, GPU) | ~0.5 s |
| Voice (Kokoro, CPU), first chunk | 0.7-0.9 s |
| First word of a reply (prompt cached) | ~0.35 s |
| Key release → first speech | ~1.6 s |

`tars doctor` tells you which hardware profile your machine gets. Profiles for other GPUs and for no GPU
are estimates until measured on real hardware ([docs/BENCHMARKS.md](docs/BENCHMARKS.md)). Plug in a laptop
for agent work: on battery the GPU slows to a fraction of its speed.

## Repository layout

```
tars/          the program (agent, tools, app packs, perception, voice, ui, setup, doctor)
  data/        shipped defaults and the system files (key service, GNOME extension, launcher)
packaging/     the tars-system .deb
install.sh     one-command install
docs/          documentation; docs/maintainers/ holds the plan and status
tests/ evals/ bench/   unit tests, model evals, benchmarks
```

## License

GNU General Public License, version 3 or (at your option) any later version. See [LICENSE](LICENSE) and
[docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). Live2D's SDK and models are not included and have their own
licence; TARS works without them.
