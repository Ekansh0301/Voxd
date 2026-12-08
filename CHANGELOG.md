# Changelog

All notable changes to TARS. The format follows [Keep a Changelog](https://keepachangelog.com/);
versions follow [Semantic Versioning](https://semver.org/). A tag `vX.Y.Z` publishes the matching section.

## [Unreleased]

### Added
- `tars` command: `setup`, `uninstall`, `doctor`, `apps`, `sites`, `avatar`.
- `tars setup`: installs models, a pinned llama.cpp build for your hardware, the model switcher, the
  Right Ctrl service, the GNOME window extension, the launcher and the permissions, asking before each
  step; `--dry-run` shows everything first. `tars uninstall` takes it back.
- `tars doctor`: checks the system, hardware, programs, models, desktop integration and audio, and prints
  the exact fix for each problem.
- Hardware profiles (`nvidia-4gb`, `nvidia-8gb`, `vulkan`, `cpu`) chosen from the detected hardware.
- `install.sh` and the `tars-system` package (`.deb`) with the programs, the GNOME extension and the
  launcher; releases carry SHA-256 checksums.
- A built-in animated avatar: every install has a face, and Live2D is now optional.
- App packs: tools for Audacious, Super Productivity, Termius and VS Code load only when the app is
  installed; users add apps with a few lines of `apps.yaml`, declared commands, or their own pack.
- Layered settings: shipped defaults overlaid by the user's own files in `~/.config/tars/`.
- Support for Ubuntu 24.04 and 26.04 (CI runs both, on Python 3.11 to 3.13).
- Music through Audacious (`audtool`), replacing the Spotube automation.

### Changed
- TARS is licensed under the GPL-3.0-or-later (its dependencies are GPL); `docs/THIRD_PARTY.md` lists
  every licence.
- The defaults block no sites and list no personal apps; what to block is each user's choice.
- The default terminal is the system's, not only Ghostty; "terminal" means whichever is open.
- The Python distribution is named `tars-agent`; the command and the package are `tars`.

### Fixed
- Shell commands: a flag before the subcommand (`systemctl --user stop x`) no longer makes a changing
  command look read-only; `git branch -D`, `ip addr add` and `env <program>` ask first; a `|` inside quotes
  no longer crashes the classifier.
- Reported (not hidden) when a GPU is present but its driver fails.

## Earlier work

TARS grew through phases 0-5 of its plan (voice, agent loop, screen reading and control, routines, web and
research, documents, forms, coding); see `docs/maintainers/STATUS.md`.
