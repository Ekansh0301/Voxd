# CLAUDE.md: TARS maintainer and AI handover

Read this first. It is written for a Claude Code session (or a new contributor) with no access to
earlier conversations. It says what TARS is, how it is built, the rules that must not be broken, and
how to work on it. Personal context of the maintainer (machine, accounts, preferences) is not in the
repository: it lives in `CLAUDE.local.md`, which is git-ignored and loaded automatically when present.
Plans and progress are in `docs/maintainers/`.

---

## 1. What TARS is

A local, hands-free desktop agent for Ubuntu (GNOME). Hold **Right Ctrl** and talk (or type in a small
box); TARS hears you (Whisper), reads the screen through real UI structure (accessibility trees, the
browser DOM, the terminal, VS Code), works out the steps with a small local language model, operates
apps and the user's logged-in Firefox, and answers out loud (Kokoro) through an avatar with subtitles.
It asks before anything risky. Everything runs on the machine; nothing is uploaded.

Judge every change by whether it moves toward: a reliable multi-step agent loop, real screen
understanding and control, a good voice experience, and a **simple install on any supported Ubuntu**, all
inside a small hardware budget (the reference machine has a 4 GB GPU; a CPU-only profile exists).

Supported: Ubuntu 24.04 and 26.04, GNOME on Wayland (X11 best effort), Firefox, PipeWire.

---

## 2. Repository map

```
tars/                   the package (import name `tars`; PyPI-style name `tars-agent`)
  cli.py doctor.py      the `tars` command: start, setup, doctor, apps, sites, avatar
  setup/                `tars setup`: steps, resumable downloads, model-server config
  hardware.py models.py detect the machine, choose a profile; where each model lives
  paths.py config.py    folders (XDG, TARS_CONFIG_DIR, TARS_HOME) and layered settings
  userconfig.py         safe edits of the user's own yaml files (keeps comments, writes .bak)
  agent/                loop (agent loop, context budget, guards), policy, tools (registry, tiers)
  tools/                core tools: files, shell, screen, keys, locate, vision, context, desktop,
                        apps, browser, site_actions, ask_ai, research, documents, forms, code,
                        memory, routines, system
  packs/                app packs: audacious, super_productivity, termius, vscode (loaded when the app
                        is installed; users add their own in ~/.config/tars/packs)
  perception/           atspi, keyboard (portal), screenshot (portal), windows (extension), vscode
  voice/                entry, service (turn loop, approvals, kill switch), stt, tts, audio, chunker,
                        ptt, pttd (the root key watcher), commands, text
  ui/                   avatar window (built-in orb; optional Live2D), bus (WebSocket)
  skills/ memory/ llm/ mcp/   routines, SQLite memory, model client + swap, MCP client
  persona.py router.py sites.py privacy.py profile.py timeparse.py cuda.py gpu.py
  data/                 shipped defaults: tars.yaml sites.yaml apps.yaml mcp.json profiles.yaml
                        versions.yaml; system/ (key service, launcher), gnome-extension/, vscode-extension/
packaging/              build_deb.py: the tars-system .deb
install.sh              one-command install (asks before every sudo step; --dry-run)
scripts/                tars (dev launcher), firefox-tars.sh, gen_tools_doc.py, build-llama-mmq.sh
tests/                  unit tests: no GPU, audio, desktop or network (hermetic: see tests/conftest.py)
evals/                  agent_eval (fixture config, all packs), screen_eval, skill_eval, live_eval
bench/                  model, speech and voice benchmarks; results feed docs/BENCHMARKS.md
docs/                   user docs; docs/maintainers/ holds the plan, status and to-dos
```

Outside the repo: `~/.local/share/tars/` (models, `opt/` binaries, databases, logs) and
`~/.config/tars/` (the user's own settings). **Nothing personal is committed**; a test
(`tests/test_config_layers.py`) fails if a real user name or machine path appears.

### Settings are layered

Defaults ship in `tars/data/`; the user's file in `~/.config/tars/` is laid over them (dictionaries
merge key by key; a list or value replaces). The defaults are neutral: **no site is blocked and no
personal app is listed.** Never put a person's choices in the defaults; add them to that person's own file
(or `tars sites` / `tars apps`). Tests never read the real config: `tests/conftest.py` points
`TARS_CONFIG_DIR` and `TARS_HOME` at a temp folder with fixture sites.

### Hardware profiles

`tars/data/profiles.yaml` (nvidia-4gb is the measured reference; nvidia-8gb, vulkan and cpu are
estimates until measured). The profile sets the model, context window, speech-recognition device and
whether screen vision is on; `llm.context` and `voice.stt.*` default to `auto`.

---

## 3. Hard rules (never break these)

1. **TARS never types passwords** (AT-SPI role, the page's field type and the focused field), never fills
   card/CVV/OTP/PIN/national-ID/bank fields, and never reads secrets (`~/.ssh`, keyrings, browser
   profiles, `.env`).
2. **Send / submit / pay / post / delete always need the user's approval** (Tier 3).
3. **No permanent deletes.** TARS deletes to the Trash (`trash_path`); `rm`, `rmdir`, `unlink`,
   `find -delete`, `git clean -f` are refused by the policy. Do the same in your own work: `gio trash`.
4. **Ask before downloads and before system or settings changes** (gsettings, portal permissions,
   packages, services, keybindings). `tars setup` asks before every step and says if it changes the system.
5. **Never complete CAPTCHAs / "verify you are human" pages**, and build nothing to evade bot detection.
6. **Desktop permissions are scoped to TARS's own app id `org.tars.TARS`**, never the empty app id `""`
   (a grant under `""` applies to every non-Flatpak app). Register through
   `org.freedesktop.host.portal.Registry` first. Never revoke the user's grants in tests.
7. **Do not write a pattern-based prompt-injection detector.** The defences are: tool output labelled as
   data, and the "careful, you didn't ask for this" approval prefix.
8. Spoken replies: plain sentences, no em dashes, no markdown.
9. **Defaults stay neutral** (see §2). Sites the user blocks are theirs to choose; the code must keep
   honouring them everywhere (browser, research, read_screen, shortcuts).

---

## 4. Architecture (details in `docs/ARCHITECTURE.md`)

Right Ctrl → `tars-pttd` (system service, only that key) → voice service: Whisper → agent loop (tools,
routines, policy, approvals) → Kokoro, sentence-streamed. The agent talks to `llama-swap` (:8090) which
starts llama.cpp's server. The voice service publishes state to the avatar window over a WebSocket
(127.0.0.1:8765, per-run token in `TARS_WS`).

**One turn** (`voice/service.py` → `skills/runner.py` → `agent/loop.py`): key released → Whisper; a taught
routine, a personality command or an unambiguous fast-path command (`router.py`) runs without the model;
otherwise system prompt + tool schemas + last 8 turns + the message (time stamp and remembered facts go
**in the user message** so the prefix stays byte-identical for llama.cpp's prompt cache). A learned
routine replays its tool calls first. Every tool call passes the **policy** (`agent/policy.py`; tiers in
`agent/tools.py`): T0 read-only runs; T1 runs and is logged; T2 asks; T3 always asks. Shell commands are
classified with `shlex` (global flags don't hide the subcommand; a `|` inside quotes isn't a pipe) and run
in **bubblewrap**. History keeps the answer plus a compact action note **on the user's side**
(`user_msg + "\n(actions taken for this request: tool(args))"`): in the assistant's reply the model copied
`[done: …]` instead of acting.

**Context budget (every new tool shrinks it).** The system prompt and tool schemas are ~5-6k tokens of a
10,240 context on the reference profile. `run_turn` computes the remaining budget from the real prefix
size and `_fit` shortens older results, drops the oldest history, and cuts the newest result last. Keep
tool descriptions to one short line. Tools for apps that aren't installed aren't registered (packs).

| Need | How |
|---|---|
| Read desktop apps | AT-SPI tree (`perception/atspi.py`), compact unique names, change diffs after actions |
| Apps that expose nothing | screenshot → Tesseract OCR / vision box (`click_on_screen`), `look_at_screen` |
| Type / keys / click | RemoteDesktop portal (`perception/keyboard.py`), restore token in `~/.local/share/tars/remote-desktop.token` |
| Focus a window | GNOME extension `tars-windows@tars.local` (`org.tars.Windows`: List, Activate) |
| "Explain the error on my screen" | `screen_context` (tmux, VS Code bridge, Firefox page, AT-SPI, vision) |
| Firefox | `tools/browser.py` wraps firefox-devtools-mcp with site rules and approvals |
| Research / web AIs | `web_search`, `read_page`, `deep_research`; `ask_ai` with details redacted (`privacy.py`) |
| Music | Audacious pack via `audtool`; pause/next/previous for any player via MPRIS |

---

## 5. Working on TARS

### Commands

```bash
# checks (CI runs these on Ubuntu 24.04 and 26.04, Python 3.11-3.13; keep them green)
.venv/bin/ruff check . && .venv/bin/black --check . && .venv/bin/mypy tars bench tests && .venv/bin/python -m pytest

tars doctor              # what is installed and what to fix; `tars setup --dry-run` shows the install plan
.venv/bin/python scripts/gen_tools_doc.py     # regenerate docs/TOOLS.md after tool changes
.venv/bin/python -m evals.agent_eval          # needs the model server; fixture config, all packs
python packaging/build_deb.py dist            # the tars-system .deb
```

`agent_eval` doesn't start the model server itself: wrap it with `tars.llm.swap.ensure_llm` (see the
function). Run evals plugged in: on battery the GPU slows ~7×.

### Conventions

- Python 3.11+, black (line length 100), ruff, mypy; `# fmt: skip` on dense one-line registrations. Match
  the surrounding style: short functions, module docstrings explaining the *why*, comments only where
  something is non-obvious (usually a lesson from a real failure).
- Tool registration: `reg.tool(name, description, obj([...required], **props), tier=…, speak=…)(handler)`.
  Handlers get `ctx: Context` first and are a dry run when `ctx.desktop` is false.
- Unit tests need no GPU, audio, desktop or network, and never touch the user's real folders. Keep
  audio-free helpers out of `voice/service.py` (see `voice/text.py`). Name test files by topic.
- Don't use `# fmt: skip` on implicitly concatenated strings (black crashes on them); use one string.
- Docs: plain, direct English; update `docs/maintainers/STATUS.md` and `TODO.md`, counts in the README,
  and regenerate `TOOLS.md`. Check links still resolve. Things outside git go to the Trash.
- Commits: a short subject, then a body saying what and why. No AI attribution lines. Scan for secrets and
  personal data before pushing (the repo is public).

### Testing on a live desktop (rules learned the hard way)

- Close only windows **you** opened, by title. Never "the newest process".
- Never `pkill -f` (it matched the agent's own shell); use exact PIDs or `pgrep -x`. Snap apps refuse
  signals: stop them via their systemd scope from `/proc/<pid>/cgroup`.
- **Never kill Firefox**: quit it cleanly, and don't cycle it in tests (each restart pushes the user's tabs
  out of "Restore Previous Session"). Run `python3 -m tars.firefox_prefs --check` after browser work.
- A live "pass" can be false: check the **tool result**, not just the model's answer.
- Use throwaway stores (temp home and databases); never write test data into the user's
  `~/.local/share/tars/*.db` or `~/.config/tars/`. For Audacious, use a throwaway headless instance with a
  temp `XDG_CONFIG_HOME` and silent files, never the user's own.
- Restore state afterwards (volume, paused music, test folders). Tell the user before evals that open
  windows or play sound. Don't keep screenshots of unrelated windows.
- A new unquoted shell heredoc that contains backticks runs them as commands: quote the delimiter.

### Releases

Bump `__version__` in `tars/__init__.py`, add a section to `CHANGELOG.md`, tag `vX.Y.Z`: the release
workflow tests, builds the wheel, the sdist and `tars-system_X.Y.Z_all.deb`, writes `SHA256SUMS`, and
publishes. `install.sh` installs from the latest release.

---

## 6. Key decisions and why

| Decision | Why |
|---|---|
| Brain Qwen3.5-4B Q4_K_M on llama.cpp via llama-swap, native tool calling | 92% tool choice on 60 prompts, ~31-37 tok/s, fits next to Whisper in 4 GB; hybrid attention keeps the KV cache small. Rejected: IQ4_XS, Qwen3-4B-2507, Qwen3.5-2B (kept for the cpu profile) |
| GTX 16xx need llama.cpp built with `GGML_CUDA_FORCE_MMQ=ON` (`scripts/build-llama-mmq.sh`) | No tensor cores: the default CUDA path prefills ~3× slower. Other NVIDIA cards use the ready-made build `tars setup` downloads |
| CUDA 12 runtime libraries come from NVIDIA's wheels inside TARS's environment (`tars/cuda.py`) | The system CUDA may be 13, which broke both llama-server and CTranslate2 |
| STT faster-whisper small.en, short hotword list | ~0.5 s on the GPU; long hotword lists biased it ("TARS" heard as "WhatsApp") |
| Kokoro v1.0 fp32 voice, Piper fallback | Natural enough at real-time speed on the CPU |
| Push-to-talk via `tars-pttd` watching only Right Ctrl | Wayland gives apps no global keys; joining `input` would expose every keystroke |
| One agent, learned and taught routines, no helper agents | Switching role prompts costs ~10 s each on a small GPU |
| App tools are packs, loaded only when the app is installed | Keeps the prompt small and the default install general |
| Built-in orb avatar; Live2D optional | Every install has a face without a proprietary download |
| Web AIs (`ask_ai`) instead of a paid API, with redaction | No provider chosen |
| Firefox (TARS) = the user's profile started with remote control (`tars/data/firefox-tars.sh`) | Lets TARS use the logged-in browser; the launcher sets `remote.prefs.recommended=false` so automation prefs never stick |
| Distribution: GPL-3.0-or-later; wheel + `tars-system` .deb; no snap/Flatpak | GPL dependencies (Qt, phonemizer, eSpeak NG, Piper); snap confinement blocks input devices, portals and the sandbox |
| Calculator: type the expression instead of clicking keys | Clicking digit buttons slipped |
| `toolkit-accessibility` = true | Firefox, Electron and Qt apps expose their trees only then |

---

## 7. Known limits

- The 4B model occasionally misreads an ambiguous follow-up or follows planted text (~1 in 11 in the
  injection eval; the approval prefix catches it).
- Audacious plays only songs in its playlists. GTK 4 popup menus aren't in AT-SPI.
- Reminder alarms (systemd user timers) don't survive a reboot.
- After an NVIDIA driver update the first answer takes ~1 min once (PTX JIT, then cached).
- The vulkan and nvidia-8gb profiles and Ubuntu 24.04 / GNOME 46-49 are tested only by CI installs, not on
  real hardware yet.

Where things stand and what is queued: `docs/maintainers/STATUS.md`, `TODO.md`, `DISTRIBUTION.md`.
