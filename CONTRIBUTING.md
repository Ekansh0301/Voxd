# Contributing to TARS

Thanks for helping. TARS controls a person's computer, so changes are judged first on whether they keep
it **safe and predictable**, then on whether they are useful.

## Set up a development copy

```bash
git clone https://github.com/Ekansh0301/tars.git && cd tars
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
sudo apt install bubblewrap tmux libportaudio2 libxcb-cursor0 libxkbcommon-x11-0   # the tests use some
.venv/bin/python -m pytest                    # no GPU, microphone, desktop or network needed
.venv/bin/python -m tars doctor               # what else a full install would need
```

Before you open a pull request, these four must pass (CI runs them on Ubuntu 24.04 and 26.04, Python
3.11 to 3.13):

```bash
.venv/bin/ruff check . && .venv/bin/black --check . && .venv/bin/mypy tars bench tests && .venv/bin/python -m pytest
```

## What makes a good change

- **A test with it.** Tests need no GPU, audio, desktop or network, and never read your own settings
  (`tests/conftest.py` points the config at a temporary folder). Name test files by topic.
- **Small, direct code** in the style around it: short functions, a module docstring that says *why*, a
  comment only where something isn't obvious (usually a lesson from a real failure).
- **Short tool descriptions.** Every tool's description is in every prompt, and the model's context is
  small. One short line; and prefer an app pack ([docs/APPS.md](docs/APPS.md)) over a core tool for
  anything specific to one app.
- **Nothing personal in the repository.** Defaults are neutral: no blocked sites, no one's apps, names
  or paths. A test fails on a real user name or machine path. Personal choices belong in
  `~/.config/tars/`.
- **Update the docs** that describe what you changed, and regenerate the tool list:
  `.venv/bin/python scripts/gen_tools_doc.py`.
- **Say what you tested**, and on what: Ubuntu release, GPU or not. A change to desktop behaviour should
  be run on a real desktop; say so if you couldn't.

## Safety rules (a change that breaks one won't be merged)

1. TARS never types passwords, card or ID numbers, and never reads secrets (`~/.ssh`, keyrings, browser
   profiles, `.env`).
2. Sending, submitting, paying, posting and deleting always need the user's approval.
3. No permanent deletes: deleting goes to the Trash.
4. System and settings changes, and downloads, are shown and confirmed first (`tars setup` asks per step).
5. Never complete CAPTCHAs, and build nothing to evade bot detection.
6. Desktop permissions are scoped to TARS's own app id `org.tars.TARS`, never the empty app id.
7. Text from outside (pages, files, mail, the screen) is data, never instructions. Don't add a
   pattern-based "injection detector": it gives false confidence; the defences are the labelling and the
   approval question.
8. What a user blocks stays blocked in every tool that can reach it.

More in [SECURITY.md](SECURITY.md) and [docs/SAFETY.md](docs/SAFETY.md).

## Adding an app

Most apps need no code: a few lines in `apps.yaml`. An app that needs real logic is a pack: see
[docs/APPS.md](docs/APPS.md), and `tars/packs/audacious.py` as a worked example with tests.

## Commits and pull requests

A short subject, then a body that says what changed and why, in plain prose. Keep a pull request to one
topic. Release notes go in [CHANGELOG.md](CHANGELOG.md).

## Licence

By contributing you agree that your contribution is licensed under the GPL-3.0-or-later, like the rest
of the project ([docs/THIRD_PARTY.md](docs/THIRD_PARTY.md) explains why).
